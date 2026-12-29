"""The few parts of the page that Streamlit has no element for. All inserted text is escaped."""

from __future__ import annotations

from html import escape

from config.settings import APP_NAME
from core.session_manager import Session, Turn
from ui.progress import stages
from ui.text import t

LOGO = '<img src="app/static/logo.svg?v=2" alt="" width="52" height="52">'


def brand(language: str) -> str:
    return f'<div class="dp-brand">{LOGO}<div><strong>{APP_NAME}</strong><span>{escape(t("tagline", language))}</span></div></div>'


def welcome(language: str) -> str:
    """The banner: what the app does, shown with a real question and answer from the sample data."""
    def say(key: str) -> str:
        return escape(t(key, language))

    return f"""<section class="dp-hero {language}"><div class="dp-awning" aria-hidden="true"></div>
<div class="dp-pitch"><h1>{say("welcome")}</h1><p>{say("intro")}</p></div>
<figure class="dp-demo"><p class="dp-demo-q">{say("demo_question")}</p>
<div class="dp-demo-a"><strong>{say("demo_answer")}</strong>
<div class="dp-bar"><span>{say("demo_august")}</span><i style="width:100%">Rs 35.2 L</i></div>
<div class="dp-bar low"><span>{say("demo_september")}</span><i style="width:70.8%">Rs 24.9 L</i></div>
<small>{say("demo")}</small></div></figure></section>"""


def current_step(session: Session | None) -> int:
    if session is None:
        return 1
    return 4 if session.pending else 3


def guide(session: Session | None, language: str) -> str:
    """Four numbered steps that always show where the person is. Reachable steps are links."""
    now = current_step(session)
    anchors = {1: "file", 2: "dashboard", 3: "ask", 4: "ask"}
    items = []
    for n in range(1, 5):
        state = "now" if n == now else "done" if n < now else "next"
        note = {"now": t("you_are_here", language), "done": t("step_done", language)}.get(state, "")
        body = (f'<b>{n}</b><span><strong>{escape(t(f"step{n}", language))}</strong>'
                f'<small>{escape(note or t(f"step{n}_more", language))}</small></span>')
        reachable = session is not None and n <= now
        body = f'<a href="#{anchors[n]}" target="_self">{body}</a>' if reachable else f"<div>{body}</div>"
        items.append(f'<li class="s{n} {state}"{" aria-current=\'step\'" if state == "now" else ""}>{body}</li>')
    return f'<nav aria-label="{escape(t("guide", language))}"><ol class="dp-guide {language}">{"".join(items)}</ol></nav>'


def file_line(name: str, rows: int, columns: int, size: int, language: str) -> str:
    amount = f"{size / 1048576:.1f} MB" if size >= 1048576 else f"{size / 1024:.1f} KB"
    line = t("file_line", language, rows=f"{rows:,}", columns=columns, size=amount)
    return f'<div class="dp-file"><strong>{escape(name)}</strong><span>{escape(line)}</span></div>'


def asked(turn: Turn, language: str) -> str:
    shown = turn.shown or turn.question
    text = f'<div class="dp-asked">{escape(shown)}</div>'
    if turn.shown and turn.question != turn.shown:
        text += f'<div class="dp-understood">{escape(t("understood", language, question=turn.question))}</div>'
    return text


def track(turn: Turn, language: str) -> str:
    marks = {"done": "✓", "problem": "!", "skipped": "–"}
    items = []
    for number, stage in enumerate(stages(turn), 1):
        note = (t("state_corrected", language, count=stage.count) if stage.key == "correct" and stage.count
                else t(f"state_{stage.state}", language))
        loop = " loop" if stage.key == "correct" and stage.count else ""
        current = ' aria-current="step"' if stage.state == "active" else ""
        items.append(f'<li class="{stage.state}{loop}"{current}><i aria-hidden="true">{marks.get(stage.state, number)}</i>'
                     f"<strong>{escape(t(f'stage_{stage.key}', language))}</strong><small>{escape(note)}</small></li>")
    return f'<ol class="dp-track" aria-label="{escape(t("progress", language))}">{"".join(items)}</ol>'
