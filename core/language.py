"""English, Tamil and Thanglish around an analysis that always runs in English.

The agents, their prompts and the Reviewer's checks stay exactly as they are. This layer turns a
question into English before the run, and rewords the checked answer after it. Every figure is
replaced by a marker such as {1} before the model sees the answer and put back afterwards, so
rewording cannot change a number. A reply that loses a marker, adds a figure or drops a name from
the data is not used.
"""

from __future__ import annotations

import re

from autogen_core.models import ChatCompletionClient, SystemMessage, UserMessage

from agents.model_client import create_model_client
from config.settings import Settings
from core.data_loader import Dataset
from core.quality_gate import Answer, parse_answer

LANGUAGES = {"en": "English", "ta": "தமிழ்", "tl": "Thanglish"}

_TAMIL = re.compile(r"[\u0B80-\u0BFF]")
# Everyday Tamil words in English letters that are not also English words.
_THANGLISH = re.compile(
    r"\b(indha|intha|inda|andha|antha|enna|yenna|evlo|evvalavu|evalavu|ethana|ethanai|irukk?a|irukk?u|irukkaa|endha|entha|"
    r"edhu|ethu|yedhu|yethu|kaa?tt?u|kaa?tt?unga|sollu|sollunga|adhigam|adhigama|athigam|kammi|kuraivu|eppadi|epdi|eppo|"
    r"yaaru|yaar|pannu|pannunga|venum|vendum|kudu|kudunga|aachu|vithrukku|maasam|varusham|mattum)\b", re.I)
_FIGURE = re.compile(
    r"(?<![\w{.])(?:\d{4}-\d{2}(?:-\d{2})?|-?(?:(?:Rs\.?|INR)\s?|[₹$€£])?-?\d+(?:,\d+)*(?:\.\d+)?(?:\s?(?:Cr|L|M|K)\b|%)?)")
_MARKER = re.compile(r"\{\s*(\d+)\s*\}")

_TO_ENGLISH = """Rewrite the user's question about a sales table as one clear English question.
The question may be in Tamil, in Tamil written with English letters, or in a mix with English.
Thanglish words: endha/edhu = which, indha = this, andha = that, enna = what, evlo/evvalavu = how much, ethana = how many,
yaaru = who, eppo = when, yen = why, adhigam/adhigama = most, kammi = least, koranjudhu or kammi aachu = fell, irukka = is there, kaattu = show, -la = in or of,
-ku = for, -oda = of, vida = compared with, vithrukku/panniruku = sold/did.
The word after endha is what is being asked for. The word before -la or -ku only narrows it down.
Examples:
"Endha product adhigama vithrukku?" becomes "Which product sold the most?"
"Andha category-la endha region top?" becomes "In that category, which region did best?"
"March-a vida April-la endha product kammi aachu?" becomes "Which product fell from March to April?"
Keep names, column names, months, numbers and dates unchanged. Do not answer it and do not add anything.
Columns in the table: COLUMNS
Reply with the English question only."""

_STYLE = {
    "ta": """Write natural, simple Tamil in Tamil script, the way a helpful shop accountant would explain it.
Avoid stiff word-for-word translation. Common business words such as sales, dataset or discount may stay in English.
Example: "Toys earned the most: {1}." becomes "Toys தான் அதிக வருமானம் தந்துள்ளது: {1}.\"""",
    "tl": """Write conversational Thanglish: spoken Tamil in English letters only, never Tamil script.
Example: "Toys earned the most: {1}." becomes "Toys thaan adhigama sales kuduthirukku: {1}.\"""",
}

_REWORD = """You reword a finished sales analysis for a customer. Do not add, remove or judge any fact.
STYLE
Rules:
- {1}, {2} and so on stand for figures. Keep every marker exactly as it is, in the place where its meaning fits.
- Never write any other number.
- Keep these names exactly as written, in English letters: NAMES
- Keep the English heading lines ANSWER:, WHERE IT CAME FROM: and SUGGESTED NEXT QUESTION: unchanged.
Reply with the reworded text only."""


def detect(text: str) -> str:
    if _TAMIL.search(text):
        return "ta"
    return "tl" if _THANGLISH.search(text) else "en"


async def _ask(client: ChatCompletionClient, system: str, user: str) -> str:
    result = await client.create([SystemMessage(content=system), UserMessage(content=user, source="user")])
    return result.content.strip() if isinstance(result.content, str) else ""


async def to_english(question: str, language: str, columns: list[str], client: ChatCompletionClient) -> str:
    """The question in English for the agents. Unclear results fall back to the original wording."""
    if language == "en" and detect(question) == "en":
        return question
    reply = (await _ask(client, _TO_ENGLISH.replace("COLUMNS", ", ".join(columns)), question)).strip("\"' \n")
    return reply if reply and len(reply) <= max(300, 4 * len(question)) and detect(reply) == "en" else question


async def translate_answer(answer: Answer, language: str, names: list[str],
                           client: ChatCompletionClient) -> Answer | None:
    """The answer in Tamil or Thanglish, or None when no faithful version was produced."""
    source = f"ANSWER:\n{answer.headline}"
    if answer.details:
        source += f"\nWHERE IT CAME FROM:\n{answer.details}"
    if answer.next_question:
        source += f"\nSUGGESTED NEXT QUESTION:\n{answer.next_question}"
    figures: list[str] = []

    def lock(match: re.Match) -> str:
        figures.append(match[0])
        return f"{{{len(figures)}}}"

    masked = _FIGURE.sub(lock, source)
    used = [n for n in names if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", masked)]
    system = (_REWORD.replace("STYLE", _STYLE[language]).replace("NAMES", ", ".join(used) or "none"))
    for _ in range(2):
        reply = await _ask(client, system, masked)
        if _is_faithful(reply, masked, len(figures), used, bool(answer.details)):
            return parse_answer(_MARKER.sub(lambda m: figures[int(m[1]) - 1], reply))
    return None


def _is_faithful(reply: str, masked: str, count: int, names: list[str], needs_details: bool) -> bool:
    parsed = parse_answer(reply)
    if parsed is None or (needs_details and not parsed.details):
        return False
    shown = f"{parsed.headline}\n{parsed.details}\n{parsed.next_question}"
    if {int(n) for n in _MARKER.findall(shown)} != set(range(1, count + 1)):
        return False
    known = set(re.findall(r"\d+", _MARKER.sub("", masked)))  # digits inside names, e.g. "Earbuds X2"
    return set(re.findall(r"\d+", _MARKER.sub("", shown))) <= known and all(n in shown for n in names)


def names_in(ds: Dataset) -> list[str]:
    """Category, region and product names, which must survive rewording."""
    found: list[str] = []
    for column in ("category", "region", "product"):
        if column in ds.df:
            found += [str(v) for v in ds.df[column].dropna().unique()[:500]]
    return found


async def interpret(question: str, language: str, ds: Dataset, settings: Settings) -> str:
    if language == "en" and detect(question) == "en":
        return question
    client = create_model_client(settings)
    try:
        return await to_english(question, language, list(ds.df.columns), client)
    finally:
        await client.close()


async def localise(answer: Answer, language: str, ds: Dataset, settings: Settings) -> Answer | None:
    client = create_model_client(settings)
    try:
        return await translate_answer(answer, language, names_in(ds), client)
    finally:
        await client.close()
