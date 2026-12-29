"""Layer 2 of the sandbox: runs INSIDE the child process, around the generated script.

It loads the plotting libraries, records what each saved chart contains, then installs a
Python audit hook that cannot be removed. From then on, opening files outside the run
folder, using the network, starting programs or loading native libraries raises
PermissionError.

Usage (by sandbox/executor.py only): python -I -B runner.py <run_dir> <site_packages>
"""

import json
import os
import sys
import traceback

RUN_DIR = os.path.realpath(sys.argv[1])
SITE_PACKAGES = os.path.realpath(sys.argv[2])
sys.path.append(SITE_PACKAGES)
sys.argv = ["analysis.py"]

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402,F401
from matplotlib import font_manager  # noqa: E402,F401
from matplotlib.figure import Figure  # noqa: E402

CHARTS = {}
_original_savefig = Figure.savefig


def _savefig(self, fname, *args, **kwargs):
    """Save as usual, and note titles, labels and tick text so the chart can be reviewed."""
    result = _original_savefig(self, fname, *args, **kwargs)
    axes = []
    for ax in self.axes:
        if not ax.has_data():
            continue
        legend = ax.get_legend()
        axes.append({
            "title": ax.get_title() or ax.get_title("left") or (self.get_suptitle() if len(self.axes) == 1 else ""),
            "xlabel": ax.get_xlabel(),
            "ylabel": ax.get_ylabel(),
            "xticks": [t.get_text() for t in ax.get_xticklabels()][:12],
            "yticks": [t.get_text() for t in ax.get_yticklabels()][:12],
            "legend": [t.get_text() for t in legend.get_texts()][:12] if legend else [],
            # Bars drawn one at a time are one series: the axis already names each bar.
            "series": max(sum(len(ln.get_xdata()) > 2 for ln in ax.lines),
                          sum(len(c) > 1 for c in ax.containers), 1),
        })
    CHARTS[os.path.basename(str(fname))] = {"file": os.path.basename(str(fname)),
                                            "suptitle": self.get_suptitle(), "axes": axes}
    return result


Figure.savefig = _savefig

_fold = os.path.normcase
_READ_ROOTS = tuple(_fold(os.path.realpath(p)) + os.sep for p in
                    (RUN_DIR, SITE_PACKAGES, sys.base_prefix,
                     os.path.join(os.environ.get("SYSTEMROOT", "/usr/share"), "Fonts")))
_WRITE_ROOT = _fold(RUN_DIR) + os.sep
_BLOCKED = ("socket.", "subprocess.", "ctypes.", "winreg.", "_winapi.Create", "os.system", "os.exec", "os.spawn",
            "os.posix_spawn", "os.fork", "os.startfile", "os.kill", "os.putenv", "os.link", "os.symlink", "urllib.",
            "ftplib.", "smtplib.", "http.", "shutil.", "webbrowser.", "mmap.", "sys.setprofile", "sys.settrace")
_WRITES = {"os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.truncate", "os.chmod", "os.chown", "os.utime"}
_READS = {"os.listdir", "os.scandir", "os.chdir", "glob.glob"}


def _resolve(path):
    return _fold(os.path.realpath(os.fsdecode(path)))


def _guard(event, args, _resolve=_resolve, _reads=_READ_ROOTS, _write=_WRITE_ROOT, _fold=_fold, _sep=os.sep,
           _writeflags=os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
    if event == "open":
        path, mode, flags = args
        if isinstance(path, int):
            return
        target = _resolve(path)
        writing = any(c in mode for c in "wax+") if isinstance(mode, str) else bool((flags or 0) & _writeflags)
        if not (target.startswith(_write) if writing else (target + _sep).startswith(_reads)):
            raise PermissionError("Sandbox: only files in the current analysis folder may be used.")
    elif event in _WRITES or event in _READS:
        for arg in args[:2] if event == "os.rename" else args[:1]:
            if isinstance(arg, (str, bytes)):
                target = _resolve(arg) + _sep
                if not target.startswith(_write if event in _WRITES else _reads):
                    raise PermissionError("Sandbox: that folder is outside the analysis folder.")
    elif event.startswith(_BLOCKED):
        raise PermissionError(f"Sandbox: '{event}' is not permitted.")


def main():
    os.chdir(RUN_DIR)
    with open("analysis.py", encoding="utf-8") as handle:
        source = handle.read()
    report = {"ok": True, "error_type": None, "message": ""}
    sys.addaudithook(_guard)
    try:
        exec(compile(source, "analysis.py", "exec"), {"__name__": "__main__"})
    except SystemExit as exc:
        if exc.code not in (None, 0):
            report = {"ok": False, "error_type": "SystemExit", "message": f"SystemExit: {exc.code}"}
    except BaseException as exc:  # noqa: BLE001 - every failure must reach the Coder
        report = {"ok": False, "error_type": type(exc).__name__, "message": _describe(exc, source)}
    plt.close("all")
    sys.stdout.flush()
    report["charts"] = list(CHARTS.values())
    with open("_report.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle)


def _describe(exc, source):
    """Error type, message and the failing line of the script, without library internals."""
    text = f"{type(exc).__name__}: {str(exc)[:1200]}"
    lines = source.splitlines()
    numbers = [f.lineno for f in traceback.extract_tb(exc.__traceback__) if f.filename == "analysis.py"]
    if isinstance(exc, SyntaxError) and exc.lineno:
        numbers = [exc.lineno]
    if numbers and 0 < numbers[-1] <= len(lines):
        text += f"\nFailing line {numbers[-1]}: {lines[numbers[-1] - 1].strip()}"
    return text


if __name__ == "__main__":
    main()
