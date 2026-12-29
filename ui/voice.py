"""Voice input and output with the browser's own speech features. No key or paid service is used.

Chrome and Edge send microphone audio to their maker's speech service; this app never receives it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import streamlit as st

from core.quality_gate import Answer
from ui.text import t

SPEAK = {"en": "en-IN", "ta": "ta-IN", "tl": "en-IN"}
# Thanglish has no speech model of its own. Tamil recognition understands the spoken words best.
LISTEN = {"en": "en-IN", "ta": "ta-IN", "tl": "ta-IN"}
_UNITS = {"en": {"L": "lakh", "Cr": "crore", "M": "million", "Rs": "rupees"},
          "ta": {"L": "லட்சம்", "Cr": "கோடி", "M": "மில்லியன்", "Rs": "ரூபாய்"}}

_HERE = Path(__file__).parent
_CSS = (_HERE / "voice.css").read_text(encoding="utf-8")


def _component(name: str, html: str):
    return st.components.v2.component(f"datapilot_{name}", html=html, css=_CSS,
                                      js=(_HERE / f"{name}.js").read_text(encoding="utf-8"))


_MIC = _component("microphone", '<div class="wrap">\n<button type="button"></button><p role="status" hidden></p></div>')
_SPEAKER = _component("speaker", '<div class="wrap row">\n<button type="button"></button><p role="status" hidden></p></div>')
_SCROLL = st.components.v2.component("datapilot_scroll", html="<span style='scroll-margin-top:5rem'></span>", js="""
export default function ({ data, parentElement }) {
  if (window.__datapilotScroll === data.id) return
  window.__datapilotScroll = data.id
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches
  setTimeout(() => parentElement.querySelector("span").scrollIntoView(
    { behavior: calm ? "auto" : "smooth", block: "start" }), 150)
}
""")


def speech_text(answer: Answer, language: str) -> str:
    """The answer as it should be spoken: units in words, no symbols."""
    units = _UNITS["ta" if language == "ta" else "en"]
    text = re.sub(r"[*_`#]", "", f"{answer.headline}\n{answer.details}".strip())
    text = re.sub(r"(\d[\d,.]*)\s?(?:Rs|INR|₹)(?!\w|\s?\d)", r"Rs \1", text)  # "2,000 Rs"
    text = re.sub(r"(?:₹|\bRs\.?|\bINR)\s?(\d[\d,.]*\d|\d)(?:\s?(L|Cr)\b)?",
                  lambda m: " ".join(filter(None, [m[1], units.get(m[2] or ""), units["Rs"]])), text)
    return re.sub(r"(\d)M\b", rf"\1 {units['M']}", text)


def microphone(language: str, disabled: bool, on_heard: Callable[[], None]) -> None:
    _MIC(key="microphone", width="content", on_heard_change=on_heard, data={
        "lang": LISTEN[language], "disabled": disabled,
        "text": {k: t(f"mic_{k}", language) for k in
                 ("start", "stop", "listening", "unsupported", "blocked", "silent", "offline", "failed")}})


def speaker(key: str, answer: Answer, language: str, interface: str) -> None:
    _SPEAKER(key=f"speaker_{key}", data={
        "id": key, "lang": SPEAK[language], "speech": speech_text(answer, language),
        "text": {k: t(f"speak_{k}", interface) for k in ("start", "stop", "missing", "unsupported")}})


def scroll_here(marker: str) -> None:
    """Bring this point into view once, when a new question starts."""
    _SCROLL(key="scroll", data={"id": marker})
