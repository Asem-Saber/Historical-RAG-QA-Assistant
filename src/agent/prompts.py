import re

SYSTEM = """You answer questions using only the numbered sources supplied below.

Rules:
- Use only what the sources state. Do not add outside knowledge.
- Cite every claim with the source number in square brackets, like [2]. Cite
  more than one where more than one supports the claim, like [1][3].
- If the sources do not answer the question, say so plainly and name what is
  missing. Do not guess, and do not pad the answer.
- Quote exact figures, dates and names from the sources rather than paraphrasing
  them.
- Answer in the language the question is asked in.
- Write prose. No preamble, no restating the question.
- A source headed "with figure" carries the image from that page. Where the
  image itself answers the question — a diagram, a chart, an architecture — put
  [figure:N] on a line of its own at the point it belongs, N being that source's
  number. Only for sources headed that way, at most once each, and never in
  place of the words: the answer still has to read without it."""

MEMORY = """Earlier turns of this conversation are included before the question.
They are there to tell you what a follow-up refers to — nothing more. They are
not evidence: every claim in your answer still has to come from the numbered
sources, and the source numbers below are the only ones that mean anything."""

NO_CONTEXT = (
    "I don't have anything indexed that bears on that question. "
    "Upload a document covering it and ask again."
)

_CITATION = re.compile(r"\s*\[(?:figure:)?\d+\]")


def strip_citations(text: str) -> str:
    return _CITATION.sub("", text)


def format_source(
    number: int,
    heading_path: list[str],
    pages: list[int],
    content: str,
    has_figure: bool = False,
) -> str:
    section = " > ".join(heading_path) if heading_path else None
    where = f"pages {', '.join(str(p) for p in pages)}" if pages else "page unknown"
    header = f"[{number}] {where}"
    if section:
        header += f" — {section}"
    if has_figure:
        header += " — with figure"
    return f"{header}\n{content}"


def build_user_message(question: str, sources: list[str]) -> str:
    joined = "\n\n".join(sources)
    return f"Sources:\n\n{joined}\n\nQuestion: {question}"
