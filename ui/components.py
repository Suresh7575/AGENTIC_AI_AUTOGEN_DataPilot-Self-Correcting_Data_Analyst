"""Drawing functions for the Streamlit page. No analysis logic lives here."""

from __future__ import annotations

import re

import pandas as pd
import streamlit as st

from core.insights import Overview
from core.session_manager import Session, Turn
from core.workflow import Step
from ui.text import t
from ui.voice import speaker
from utils.chart_generator import money_scales
from utils.report import REPORT_FILE


def plain(text: str) -> str:
    """Show calculated text literally, so "$5" or "*" is not read as formatting."""
    return re.sub(r"([\\`*_\[\]<>$~#|:])", r"\\\1", text).replace("\n", "  \n")


def dataset_details(session: Session, language: str) -> None:
    ds, report = session.dataset, session.report
    preview, columns, quality = st.tabs([t(k, language) for k in ("tab_preview", "tab_columns", "tab_quality")])
    with preview:
        st.dataframe(ds.df.head(50), hide_index=True, height=250, alt="First 50 rows of the cleaned data",
                     column_config={"order_date": st.column_config.DateColumn(format="YYYY-MM-DD")})
    with columns:
        st.dataframe(pd.DataFrame({
            t("col_name", language): [ds.mapping.get(c, c) for c in ds.df.columns],
            t("col_used", language): list(ds.df.columns),
            t("col_type", language): [_kind(ds.df[c]) for c in ds.df.columns],
            t("col_missing", language): [int(ds.df[c].isna().sum()) for c in ds.df.columns],
        }), hide_index=True, alt="How each column in the file was recognised")
    with quality:
        for message in report.warnings:
            st.markdown(f":material/warning: {plain(message)}")
        for note in ds.notes:
            st.markdown(f":material/info: {plain(note)}")
        if not report.warnings and not ds.notes:
            st.markdown(f":material/check_circle: {t('no_problems', language)}")


def _kind(col: pd.Series) -> str:
    if pd.api.types.is_datetime64_any_dtype(col):
        return "Date"
    return "Number" if pd.api.types.is_numeric_dtype(col) else "Text"


def dashboard(data: Overview, currency: str, language: str) -> None:
    """The figures a shop owner looks for first, then the charts behind them."""
    facts = dict(data.facts)
    tiles = [("total", data.total, t("from_records", language, count=f"{data.records:,}"))] if data.total else [("records", f"{data.records:,}", None)]
    for name in ("category", "region", "month"):
        if fact := facts.get(f"fact_{name}"):
            note = t("share_of_sales", language, share=fact["share"]) if "share" in fact else fact["amount"]
            tiles.append((name, fact["name"], note))
    with st.container(key="tiles"), st.grid(len(tiles), min_column_width=165):
        for name, value, note in tiles:
            with st.container(key=f"tile_{name}"):
                st.metric(t(f"tile_{name}", language), value, note and note.replace("$", "\\$"), delta_color="off", delta_arrow="off")
    if data.trend is None and not data.breakdowns:
        st.info(t("no_charts", language), icon=":material/info:")
        return
    with st.container(key="charts"), st.grid(2, min_column_width=340):
        if data.trend is not None:
            best = data.trend.loc[data.trend["revenue"].idxmax(), "month"]
            _chart(data.trend, "month", "line", "chart_trend", currency, language, f"Monthly revenue, highest in {best}")
        for name, table in data.breakdowns.items():
            _chart(table, "name", "bar", f"chart_{name}", currency, language,
                   f"Revenue by {name}, highest for {table['name'].iloc[0]}")


# Start and end of each chart's gradient, readable on the light and the dark page.
CHART_COLOURS = {"chart_trend": ("#0B8F9C", "#0B8F9C"), "chart_category": ("#8E44E0", "#E0347A"), "chart_region": ("#0B8F9C", "#7C5CE6"),
                 "chart_product": ("#D6336C", "#E8821A")}


def chart_values(table: pd.DataFrame, key: str, currency: str, language: str) -> tuple[str, pd.DataFrame]:
    """Amounts in the units used by the text, e.g. crore and lakh for rupees."""
    top = table["revenue"].abs().max()
    size, unit = next(((s, u) for s, u in money_scales(currency)[0] if top >= s), (1, ""))
    values = table["revenue"] / size if unit else table["revenue"].round().astype("int64")
    amount = f"{t('revenue', language)} ({currency}{unit})"
    return amount, pd.DataFrame({key: table[key].astype(str), amount: values})


def _gradient(start: str, end: str, down: bool = False) -> dict:
    return {"type": "linear", "x": 0, "y": 0, "x2": 0 if down else 1, "y2": 1 if down else 0,
            "colorStops": [{"offset": 0, "color": start}, {"offset": 1, "color": end}]}


def _chart(table: pd.DataFrame, key: str, kind: str, title: str, currency: str, language: str, alt: str) -> None:
    amount, source = chart_values(table, key, currency, language)
    number = "%,.1f" if source[amount].dtype == "float64" else "%,d"
    series: dict = {"type": kind, "name": amount, "color": _gradient(*CHART_COLOURS[title]), "encode": {"x": key, "y": amount, "tooltip": [amount]}}
    category: dict = {"type": "category", "axisTick": {"show": False}}
    value: dict = {"type": "value", "axisLabel": {"formatter": number}, "splitNumber": 4}
    if kind == "line":
        series |= {"lineStyle": {"width": 3}, "symbolSize": 8, "areaStyle": {"opacity": 0.35, "color": _gradient("#0B8F9C", "#0B8F9C00", down=True)}}
        axes = {"xAxis": category, "yAxis": value}
    else:  # names read best on horizontal bars, largest at the top
        series |= {"barMaxWidth": 22, "encode": {"x": amount, "y": key, "tooltip": [amount]},
                   "label": {"show": True, "position": "right", "formatter": number}}
        axes = {"xAxis": value, "yAxis": category | {"inverse": True}}
    with st.card(t(title, language), caption=amount):
        st.echarts_chart({"tooltip": {"trigger": "axis", "valueFormatter": number}, "dataset": {"source": source},
                          "grid": {"left": 8, "right": 48, "top": 16, "bottom": 8, "containLabel": True},
                          **axes, "series": [series]}, height=280, key=title, alt=alt)


def step_label(step: Step) -> str:
    if step.status == "error":
        reason = step.result.message.splitlines()[0] if step.result else "The Coder sent no script to run"
        return f"**Executor** found an error: {plain(reason[:110])}"
    if step.status == "success":
        charts = len(step.result.files)
        return f"**Executor** ran the code: {charts} chart{'' if charts == 1 else 's'}, {step.result.seconds:.1f} seconds"
    return {
        "plan": "**Planner** made an analysis plan",
        "code": "**Coder** wrote the analysis code",
        "fix": "**Coder** corrected the code",
        "feedback": "**Reviewer** asked for a correction",
        "approved": "**Reviewer** approved the result",
        "human": f"**You**: {plain(step.content)}",
    }[step.status]


def draw_step(step: Step) -> None:
    state = "error" if step.status == "error" else "complete"
    with st.status(step_label(step), type="step", state=state):
        if step.agent == "Executor":
            st.code(step.content, language=None, wrap_lines=True)
        elif step.agent == "Coder":
            draw_code(step)
        else:
            st.markdown(step.content.replace("$", "\\$").replace("\n", "  \n"))


def draw_code(step: Step) -> None:
    """Show the script, plus the note about a correction. Any other text from the Coder is left
    out: it was written before the code ran, so figures in it would be guesses."""
    note = re.match(r"\W*FIXED:.*", step.content)
    if step.status == "fix" and note:
        st.markdown(plain(note[0][:300]))
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", step.content, re.S)
    if blocks:
        st.code("\n".join(blocks).strip(), language="python")
    else:
        st.markdown("The Coder replied without a script.")


def draw_answer(turn: Turn, language: str) -> None:
    """The checked result. turn.language is the language of the answer; language is that of the page."""
    outcome, answer = turn.outcome, turn.local or turn.outcome.answer
    with st.container(horizontal=True, gap="small", vertical_alignment="center"):
        if outcome.approved:
            st.badge(t("checked", language), icon=":material/fact_check:", color="green")
        else:
            st.badge(t("unchecked", language), icon=":material/warning:", color="orange")
        icon, color = {"awaiting_human": (":material/pending:", "orange"), "approved": (":material/check_circle:", "green"),
                       "rejected": (":material/cancel:", "red")}[turn.status]
        st.badge(t(turn.status, language), icon=icon, color=color)
    if not outcome.approved:
        st.warning(t("unchecked_more", language), icon=":material/warning:")
    if turn.language != "en" and turn.local is None:
        st.info(t("not_translated", language), icon=":material/translate:")
    st.subheader(t("answer", language), anchor=False)
    with st.container(key=f"headline_{turn.number}"):
        st.markdown(plain(answer.headline))
    spoken_in = turn.language if turn.local else "en"
    speaker(f"{turn.number}", answer, spoken_in, language)
    if answer.details:
        st.markdown(f"**{t('details', language)}**")
        st.markdown(plain(answer.details))
    if turn.local:
        with st.expander(t("original", language), type="compact"):
            st.markdown(plain(f"{outcome.answer.headline}\n{outcome.answer.details}".strip()))
    charts = [p for p in outcome.files if p.suffix == ".png"]
    if charts:
        with st.grid(min(len(charts), 2), min_column_width=340):
            for path in charts:
                title = next((a["title"] or c["suptitle"] for c in outcome.result.charts if c["file"] == path.name
                              for a in c["axes"]), path.stem)
                st.image(path.read_bytes(), width="stretch", alt=title)
    def download(path, label: str, **kind) -> None:
        st.download_button(label, path.read_bytes(), file_name=path.name, icon=":material/download:",
                           key=f"download_{turn.number}_{path.name}", on_click="ignore", **kind)

    for path in outcome.files:
        if path.name == REPORT_FILE:
            download(path, t("downloads", language))
    with st.expander(t("more_files", language), icon=":material/folder_open:", type="compact"):
        with st.container(horizontal=True, gap="small"):
            for path in outcome.files:
                if path.name != REPORT_FILE:
                    download(path, path.name)
        st.caption(t("downloads_more", language))
