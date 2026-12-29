"""AskMySales (project DataPilot): ask questions about a sales CSV or Excel file and get answers calculated by checked Python code.

Start with:  streamlit run app.py
"""

import asyncio
import hashlib
from pathlib import Path

import streamlit as st

from config import settings as config
from core.data_loader import ALL_SHEETS, DataLoadError, is_excel, load_csv, load_excel, matching_sheets, read_sheets
from core.data_validator import validate
from core.insights import overview
from core.language import LANGUAGES, interpret, localise
from core.session_manager import Session, Turn
from core.workflow import explain_error, run_analysis
from sandbox.executor import clear_stale_runs
from ui import html
from ui.components import dashboard, dataset_details, draw_answer, draw_step
from ui.text import TEXT, t
from ui.voice import microphone, scroll_here
from utils.logger import get_logger

ROOT = Path(__file__).parent
SAMPLE = ROOT / "data" / "sample_sales.csv"
SUGGESTIONS = ["q_summary", "q_top", "q_unusual"]

st.set_page_config(page_title=f"{config.APP_NAME}: ask your sales anything", page_icon=str(ROOT / "static" / "logo.svg"),
                   layout="wide")
st.html(ROOT / "ui" / "style.css")
settings = config.load_settings()
state = st.session_state
state.setdefault("session", None)        # the current Session: dataset, questions, decisions
state.setdefault("source_id", None)      # identifies the file that session was made from
state.setdefault("file_size", 0)
state.setdefault("use_sample", False)
state.setdefault("next_question", None)  # (as shown, in English or None) from a button instead of typing
state.setdefault("language", "en")
lang = state.language


@st.cache_resource
def tidy_workspace() -> None:
    clear_stale_runs()


@st.cache_data(show_spinner=False, max_entries=3)
def workbook(raw: bytes, name: str) -> dict:
    return read_sheets(raw, name)


def choose_sheet(sheets: dict, file_id: str) -> str:
    """Ask which sheet to use. A file with one table needs no question."""
    options = ([ALL_SHEETS] if matching_sheets(sheets) else []) + sorted(sheets, key=lambda n: -len(sheets[n]))
    if len(options) == 1:
        return options[0]
    return st.selectbox(t("sheet", lang), options, key=f"sheet_{file_id}", help=t("sheet_help", lang),
                        format_func=lambda n: t("all_sheets", lang, count=len(matching_sheets(sheets))) if n == ALL_SHEETS else n)


def queue(shown: str, english: str | None = None) -> None:
    state.next_question = (shown, english)


def decide(approve: bool) -> None:
    asyncio.run(state.session.decide(approve, state.get("decision_comment", "")))


def clear_chat() -> None:
    state.session = Session(state.session.dataset, state.session.report)
    st.toast(t("chat_cleared", state.language), icon=":material/check:")


def choose_sample() -> None:
    state.use_sample = True


def use_heard_text() -> None:
    """Put recognised speech into the chat box, so it can be corrected before it is sent."""
    if heard := state.microphone.heard:
        state.chat = heard
        st.toast(t("mic_check", state.language), icon=":material/edit:")


def open_dataset(uploaded) -> None:
    """Start a session when the chosen file changes. Reruns with the same file keep the session."""
    raw = uploaded.getvalue() if uploaded else SAMPLE.read_bytes()
    name = uploaded.name if uploaded else SAMPLE.name
    source_id = f"{name}:{hashlib.sha256(raw).hexdigest()}"
    sheets, sheet = None, ""
    try:
        if is_excel(name):
            sheets = workbook(raw, name)
            sheet = choose_sheet(sheets, source_id[-12:])
            source_id += f":{sheet}"
        if source_id == state.source_id:
            return
        state.session, state.source_id = None, None
        dataset = load_excel(sheets, name, sheet) if sheets else load_csv(raw, name)
    except DataLoadError as exc:
        state.session, state.source_id = None, None
        st.error(f"{exc}\n\n{t('upload_formats', lang)}", title=t("bad_file", lang), icon=":material/error:")
        return
    state.session, state.source_id, state.file_size = Session(dataset, validate(dataset)), source_id, len(raw)


def run_turn(session: Session, shown: str, english: str | None) -> None:
    """Run the agents and draw each message as it arrives."""
    history = session.history()
    turn = session.start_turn(english or shown)
    turn.shown, turn.language = shown, lang
    scroll_here(f"{session.id}-{turn.number}")
    question = st.empty()
    question.html(html.asked(turn, lang))

    async def consume(track) -> None:
        if english is None:
            turn.question = await interpret(shown, lang, session.dataset, settings)
            question.html(html.asked(turn, lang))
        async for item in run_analysis(turn.question, session.dataset, settings, session.folder(turn), history):
            session.record(turn, item)
            track.html(html.track(turn, lang))
            if turn.outcome is None:
                draw_step(item)
        if lang != "en" and turn.outcome.answer:
            try:
                turn.local = await localise(turn.outcome.answer, lang, session.dataset, settings)
            except Exception as exc:  # the checked answer is still shown, in English
                get_logger().warning("Translation failed: %s", type(exc).__name__)

    with st.container(key=f"reply_{turn.number}"):
        track = st.empty()
        track.html(html.track(turn, lang))
        with st.spinner(t("working", lang), show_time=True):
            try:
                asyncio.run(consume(track))
            except Exception as exc:  # shown to the user in plain words
                get_logger().error("Analysis failed: %s: %s", type(exc).__name__, exc)
                turn.status, turn.error = "failed", explain_error(exc)
    st.rerun()


def draw_turn(session: Session, turn: Turn) -> None:
    is_last = turn is session.turns[-1]
    st.html(html.asked(turn, lang))
    with st.container(key=f"reply_{turn.number}"):
        if turn.status == "failed":
            st.error(turn.error or t("failed", lang), icon=":material/error:")
        else:
            draw_answer(turn, lang)
        if turn.steps:
            with st.expander(t("technical", lang, count=len(turn.steps)), icon=":material/route:", type="compact"):
                st.html(html.track(turn, lang))
                for step in turn.steps:
                    draw_step(step)
        if not is_last:
            return
        if turn.status == "failed":
            st.button(t("try_again", lang), icon=":material/refresh:", on_click=queue,
                      args=(turn.shown or turn.question, turn.question if turn.steps else None))
        elif turn.status == "awaiting_human":
            decision_controls()
        elif turn.status == "rejected":
            shown = f"{turn.shown or turn.question}\n\nCorrection from the user: {turn.comment}" if turn.comment else turn.shown
            st.button(t("again_comment" if turn.comment else "again", lang), icon=":material/refresh:", on_click=queue,
                      args=(shown, None if turn.comment else turn.question))
        elif english := turn.outcome.answer.next_question:
            shown = turn.local.next_question if turn.local and turn.local.next_question else english
            st.caption(t("next", lang))
            st.button(shown.replace("$", "\\$"), icon=":material/chat:", on_click=queue, args=(shown, english))


def decision_controls() -> None:
    with st.container(key="step_4"):
        st.subheader(t("accept", lang), anchor=False)
    st.text_input(t("comment", lang), key="decision_comment", placeholder=t("comment_hint", lang))
    with st.container(horizontal=True, gap="small"):
        st.button(t("approve", lang), type="primary", icon=":material/check:", on_click=decide, args=(True,))
        st.button(t("reject", lang), icon=":material/close:", on_click=decide, args=(False,))


tidy_workspace()

# Header
with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", key="header"):
    st.html(html.brand(lang), width="content")
    st.segmented_control(t("language", lang), list(LANGUAGES), format_func=LANGUAGES.get, key="language", required=True,
                         label_visibility="collapsed")

# Step 1. The file is opened first, so the page knows whether to show the large uploader or fold it away.
welcome, notices = st.container(), st.container()
st.html('<div id="file"></div>')
upload_box = st.container()
if state.get("file") is not None or state.use_sample:
    open_dataset(state.get("file"))
else:
    state.session = state.source_id = None
session: Session | None = state.session

if session is None:
    with upload_box.container(key="upload"):
        chooser, sample = st.columns([3, 2], gap="large", vertical_alignment="center")
        chooser.file_uploader(t("upload_label", lang), key="file", help=t("upload_formats", lang))
        sample.markdown(t("no_file", lang))
        sample.button(t("use_sample", lang), type="primary", icon=":material/storefront:", on_click=choose_sample)
else:
    with upload_box.expander(t("change_file", lang), icon=":material/upload_file:"):
        st.file_uploader(t("upload_label", lang), key="file", help=t("upload_formats", lang))

with notices:
    for problem in settings.problems():
        st.warning(problem, icon=":material/key:")
if session is None:
    with welcome:
        st.html(html.welcome(lang))
        st.html(html.guide(None, lang))
    st.caption(t("privacy", lang, model=settings.model))
    st.stop()

welcome.html(html.guide(session, lang))

# Step 2: the numbers first, then the file itself for anyone who wants to check it
dataset, report = session.dataset, session.report
currency = dataset.currency or settings.currency
with st.container(key="step_2"):
    st.header(t("dashboard", lang), anchor="dashboard")
with st.container(horizontal=True, gap="small", vertical_alignment="center"):
    st.html(html.file_line(dataset.filename, len(dataset.df), len(dataset.df.columns), state.file_size, lang), width="content")
    if issues := len(report.errors) + len(report.warnings):
        st.badge(t("to_check", lang, count=issues), icon=":material/info:", color="orange")
    else:
        st.badge(t("ready", lang), icon=":material/check_circle:", color="green")
for message in report.errors:
    st.error(message, icon=":material/error:")
dashboard(overview(dataset, report, settings.currency), currency, lang)
with st.expander(t("file_details", lang), icon=":material/table_view:"):
    dataset_details(session, lang)

# Step 3 and 4: ask, then approve
st.space("small")
with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", key="step_3"):
    st.header(t("ask", lang), anchor="ask", width="content")
    if session.turns:
        st.button(t("clear_chat", lang), icon=":material/delete_sweep:", on_click=clear_chat, help=t("clear_chat_help", lang))

# A turn still marked as running here was stopped part-way, for example by a page refresh.
for old in session.turns:
    if old.status == "running":
        old.status, old.error = "failed", t("interrupted", lang)

ready = session.can_ask and not settings.problems()
with st.bottom, st.container(horizontal=True, vertical_alignment="center", gap="small", key="ask_bar"):
    microphone(lang, disabled=not ready, on_heard=use_heard_text)
    typed = st.chat_input(t("chat_pending" if session.pending else "chat_ready", lang), key="chat", disabled=not ready,
                          submit_mode="disable")
asked = state.next_question or ((typed, None) if typed and typed.strip() else None)
state.next_question = None

for past in session.turns:
    draw_turn(session, past)

if asked and ready:
    run_turn(session, asked[0].strip(), asked[1])
elif not session.turns:
    st.markdown(t("ask_empty", lang))
    with st.container(horizontal=True, gap="small", key="suggestions"):
        for key in SUGGESTIONS + (["q_drop"] if dataset.filename == SAMPLE.name else []):
            st.button(t(key, lang), key=key, icon=":material/chat:", on_click=queue, args=(t(key, lang), TEXT[key][0]),
                      disabled=not ready, wrap=True)

st.caption(t("privacy", lang, model=settings.model))
