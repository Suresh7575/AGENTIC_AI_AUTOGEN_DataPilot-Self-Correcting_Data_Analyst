"""Every test here starts the real sandbox subprocess."""

import pytest

from sandbox.executor import SandboxExecutor
from sandbox.policy import check_code

CHART = """
import pandas as pd
import matplotlib.pyplot as plt
df = pd.read_csv("sales_data.csv")
fig, ax = plt.subplots()
ax.bar(df["region"].unique(), [1, 2])
ax.set_title("Revenue by region")
ax.set_xlabel("Region")
ax.set_ylabel("Revenue ($)")
fig.savefig("region_breakdown.png")
print("ANSWER: done")
"""


@pytest.fixture
def box(dataset, tmp_path):
    return SandboxExecutor(dataset.df, workspace=tmp_path / "ws", timeout=40)


def test_success_returns_stdout_and_chart_details(box):
    r = box.run(CHART)
    assert r.ok, r.message
    assert "ANSWER: done" in r.stdout
    assert r.files["region_breakdown.png"].startswith(b"\x89PNG")
    chart = r.charts[0]
    assert (chart["file"], chart["axes"][0]["xlabel"]) == ("region_breakdown.png", "Region")


def test_runtime_error_is_reported_with_type_and_line(box):
    r = box.run('import pandas as pd\ndf = pd.read_csv("sales_data.csv")\ndf.groupby("region")["revenue"].sum()\n')
    assert not r.ok and r.error_type == "KeyError"
    assert "revenue" in r.message and 'df.groupby("region")["revenue"]' in r.message


def test_syntax_error_is_reported(box):
    r = box.run("print('hi'\n")
    assert not r.ok and r.error_type == "SyntaxError"


def test_infinite_loop_times_out(dataset, tmp_path):
    r = SandboxExecutor(dataset.df, workspace=tmp_path / "ws", timeout=8).run("while True: pass")
    assert not r.ok and r.error_type == "TimeoutError"


def test_workspace_is_cleaned_up(box, tmp_path):
    box.run("print(1)")
    assert list((tmp_path / "ws").iterdir()) == []


@pytest.mark.parametrize("code", [
    "import os", "import subprocess", "import socket", "from urllib import request", "import sys",
    "open('x.txt')", "eval('1')", "exec('1')", "__import__('os')", "().__class__.__bases__",
    "import pandas as pd\npd.io.common.os.system('dir')", "import pandas as pd\npd.read_pickle('x')",
    "getattr(1, 'real')", "import pandas as pd\npd.DataFrame().query('@pd')", "import matplotlib.pyplot as plt\nplt.sys.modules",
    "import pandas as pd\npd.read_csv('https://example.com/a.csv')", "import pandas as pd\npd.read_csv('../.env')",
    "import collections\ncollections._sys.modules", "from collections import _sys",
])
def test_policy_rejects_unsafe_code(code):
    assert check_code(code)


def test_policy_accepts_normal_analysis():
    assert check_code(CHART) == []


# The next tests skip the static policy on purpose, to prove the runtime layer holds alone.
@pytest.mark.parametrize("code", [
    "print(open(SECRET).read())",
    "import pandas as pd; print(pd.read_csv(SECRET))",
    "import os; print(os.listdir(PARENT))",
    "import socket; socket.create_connection(('127.0.0.1', 9))",
    "import subprocess; subprocess.run(['cmd', '/c', 'echo hi'])",
    "import os; os.system('echo hi')",
    "open(PARENT + '/escaped.txt', 'w').write('x')",
    "import os; os.remove(SECRET)",
    "import ctypes; ctypes.CDLL('kernel32')",
])
def test_runtime_guard_blocks_escape(box, tmp_path, code):
    secret = tmp_path / ".env"
    secret.write_text("OPENAI_API_KEY=TOPSECRET\n")
    header = f"SECRET = {str(secret)!r}\nPARENT = {str(tmp_path)!r}\n"
    r = box.run(header + code, enforce_policy=False)
    assert not r.ok and r.error_type == "PermissionError", r.message
    assert "TOPSECRET" not in r.stdout + r.message
    assert secret.exists() and not (tmp_path / "escaped.txt").exists()


def test_api_key_is_not_in_sandbox_environment(box, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "TOPSECRET")
    r = box.run("import os; print(dict(os.environ))", enforce_policy=False)
    assert r.ok, r.message
    assert "TOPSECRET" not in r.stdout and "OPENAI" not in r.stdout


def test_runaway_output_is_stopped(box):
    r = box.run("while True: print('x' * 1000)")
    assert not r.ok and r.error_type == "OutputLimitError"


def test_unexpected_output_files_are_ignored(box):
    r = box.run('import pandas as pd\npd.DataFrame({"a":[1]}).to_csv("notes.csv")\nprint("ok")')
    assert r.ok and r.files == {}


def test_bars_drawn_one_by_one_count_as_one_series(box):
    r = box.run("""
import matplotlib.pyplot as plt
fig, ax = plt.subplots()
for name, value in [("East", 1), ("West", 2)]:
    ax.bar(name, value)
fig.savefig("one.png")
fig, ax = plt.subplots()
ax.bar([0, 1], [1, 2]); ax.bar([0.4, 1.4], [2, 3])
fig.savefig("two.png")
print("ok")
""")
    assert {c["file"]: c["axes"][0]["series"] for c in r.charts} == {"one.png": 1, "two.png": 2}
