"""Writes a supplier email from the prompt template prompts/supplier_email.md and the facts the toolkit hands over.

The toolkit (toolkit.tools.actions) builds the brief from its own data, checks that the written mail keeps every
fact, composes signature and case token, and falls back to its template whenever this fails or the review rejects
the written mail. This module only fills the prompt and asks the model.
"""
from __future__ import annotations

from pathlib import Path
from string import Template

from pydantic import BaseModel

from data_factory import sync

PROMPT = Template((Path(__file__).parent / "prompts" / "supplier_email.md").read_text(encoding="utf-8"))
LANGUAGES = {"en": "English", "de": "German", "zh": "Simplified Chinese", "ko": "Korean", "pl": "Polish",
             "fr": "French", "it": "Italian", "es": "Spanish", "ja": "Japanese", "cs": "Czech"}


class WrittenMail(BaseModel):
    subject: str
    body_local: str
    body_english: str


def fill(brief: dict) -> str:
    """The prompt with this mail's brief filled in."""
    lang = brief.get("language") or "en"
    name = LANGUAGES.get(lang, f'the language with ISO 639 code "{lang}"')
    return PROMPT.safe_substitute(
        recipient_name=brief.get("recipient_name") or "(no name on file)",
        recipient_company=brief.get("recipient_company") or "the supplier",
        sender_name=brief.get("sender_name") or "Procurement",
        sender_role_line=f", {brief['sender_role']}" if brief.get("sender_role") else "",
        company=brief.get("company") or "our company",
        purpose=brief.get("purpose") or "",
        facts=brief.get("facts") or "",
        standard_text=brief.get("standard_text") or "",
        must_include=", ".join(brief.get("must_include") or []) or "(none)",
        standard_text_local=(f'Our approved {name} wording of this email. In the {name} version use its terms for '
                             f'order, delivery date and confirmation and its level of formality, but write your own '
                             f'sentences:\n"{brief["standard_text_local"]}"') if brief.get("standard_text_local") else "",
        language_name=name)


def write(brief: dict) -> dict:
    """{subject, body_local, body_english} from the model. Raises on any failure; the caller falls back."""
    from openai import OpenAI
    client = OpenAI(api_key=sync.env("OPENAI_API_KEY"), timeout=90, max_retries=1)
    r = client.responses.parse(model=sync.env("OPENAI_AGENT_MODEL") or "gpt-5.6-terra", input=fill(brief),
                               text_format=WrittenMail)
    return r.output_parsed.model_dump()
