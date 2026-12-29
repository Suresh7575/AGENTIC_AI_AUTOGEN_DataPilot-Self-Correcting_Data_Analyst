"""The answer and its charts as a one-page PDF, for people who do not use the app."""

from __future__ import annotations

import io
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Frame, Image, KeepInFrame, Paragraph, Spacer

from config.settings import APP_NAME

REPORT_FILE = "report.pdf"
MARGIN = 18 * mm
MAX_DETAIL_LINES = 20

# Matplotlib ships DejaVu Sans, which has the rupee sign that the built-in PDF fonts lack.
_FONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
for _name, _file in (("Report", "DejaVuSans.ttf"), ("Report-Bold", "DejaVuSans-Bold.ttf")):
    pdfmetrics.registerFont(TTFont(_name, str(_FONTS / _file)))

_BODY = ParagraphStyle("body", fontName="Report", fontSize=9.5, leading=14, textColor=HexColor("#1E1B3A"))
_SMALL = ParagraphStyle("small", _BODY, fontSize=8, leading=11, textColor=HexColor("#5B5876"))
_TITLE = ParagraphStyle("title", _BODY, fontName="Report-Bold", fontSize=14, leading=19)
_HEADING = ParagraphStyle("heading", _BODY, fontName="Report-Bold", textColor=HexColor("#4338CA"), spaceBefore=9, spaceAfter=2)
_ANSWER = ParagraphStyle("answer", _BODY, fontName="Report-Bold", fontSize=11, leading=16)


def build_pdf(question: str, headline: str, details: str, next_question: str, charts: list[bytes],
              source: str, status: str) -> bytes:
    """Everything is scaled down together if it would not fit, so the report is always one page."""
    width, height = A4[0] - 2 * MARGIN, A4[1] - 2 * MARGIN
    story = [Paragraph(f"{APP_NAME} report", _SMALL), Paragraph(_text(question), _TITLE), Spacer(1, 3),
             Paragraph(_text(f"Data: {source}. {status}"), _SMALL),
             Paragraph("ANSWER", _HEADING), Paragraph(_text(headline), _ANSWER)]
    if details:
        lines = details.splitlines()
        if len(lines) > MAX_DETAIL_LINES:
            lines = [*lines[:MAX_DETAIL_LINES], f"({len(lines) - MAX_DETAIL_LINES} more lines: run analysis.py to see them)"]
        story += [Paragraph("WHERE IT CAME FROM", _HEADING), Paragraph(_text("\n".join(lines)), _BODY)]
    for chart in charts:
        pixels = ImageReader(io.BytesIO(chart)).getSize()
        scale = min(width * 0.86 / pixels[0], 82 * mm / pixels[1])
        story += [Spacer(1, 8), Image(io.BytesIO(chart), pixels[0] * scale, pixels[1] * scale)]
    if next_question:
        story += [Paragraph("SUGGESTED NEXT QUESTION", _HEADING), Paragraph(_text(next_question), _BODY)]
    story += [Spacer(1, 8), Paragraph("Every figure was calculated by analysis.py. Run it next to sales_data.csv to get the "
                                      "same result.", _SMALL)]

    out = io.BytesIO()
    canvas = Canvas(out, pagesize=A4, invariant=1)
    canvas.setTitle(f"{APP_NAME}: {question}"[:200])
    frame = Frame(MARGIN, MARGIN, width, height, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    frame.addFromList([KeepInFrame(width, height, story, mode="shrink")], canvas)
    canvas.save()
    return out.getvalue()


def _text(value: str) -> str:
    return escape(value).replace("\n", "<br/>")
