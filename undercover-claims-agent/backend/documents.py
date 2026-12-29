"""The claims manual and the policy wording, one section at a time."""

import re

from fastapi import HTTPException

from backend.models import Section, SectionSummary
from backend.seed import DATA

DOCUMENTS = ("claims_manual", "policy_wording")
HEADING = re.compile(r"^## (?=\d+\. )", re.MULTILINE)
TOPIC = re.compile(r"^(?:- )?\*\*(.+?)[.:]\*\*", re.MULTILINE)


def split(document: str) -> list[str]:
    """Return the text before the first section, then each section in order."""
    text = (DATA / f"{document}.md").read_text(encoding="utf-8")
    return HEADING.split(text)


def list_sections() -> list[SectionSummary]:
    return [
        SectionSummary(
            document=document,
            number=number,
            title=_title(text),
            topics=TOPIC.findall(text),
        )
        for document in DOCUMENTS
        for number, text in enumerate(split(document)[1:], 1)
    ]


def get_section(document: str, number: int) -> Section:
    if document not in DOCUMENTS:
        raise HTTPException(
            404, f"There is no document {document}. Use {' or '.join(DOCUMENTS)}."
        )
    sections = split(document)[1:]
    if not 1 <= number <= len(sections):
        raise HTTPException(
            404, f"There is no section {number}. Use 1 to {len(sections)}."
        )
    text = sections[number - 1]
    return Section(document=document, number=number, title=_title(text), text=text)


def _title(text: str) -> str:
    """Return a section's heading without its number."""
    return text.splitlines()[0].split(". ", 1)[1]
