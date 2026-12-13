"""Prompt templates: Markdown files under prompts/, filled with string.Template ($name placeholders).

The prompts are the agents' behaviour, so they live as text files a reviewer can read and diff, not as Python strings.
"""
from __future__ import annotations

from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).parent / "prompts"


class PromptTemplates:
    """Reads prompts/<name>.md and fills its placeholders."""

    def __init__(self, root: Path = PROMPTS_DIR):
        self.root = Path(root)

    def text(self, name: str) -> str:
        """The file's text, without the final newline every file ends with."""
        return (self.root / f"{name}.md").read_text(encoding="utf-8").removesuffix("\n")

    def template(self, name: str) -> Template:
        return Template(self.text(name))

    def render(self, name: str, /, **values: str) -> str:
        """Fill every placeholder; a missing value raises KeyError instead of leaving "$name" in a prompt."""
        return self.template(name).substitute(values)


PROMPTS = PromptTemplates()
