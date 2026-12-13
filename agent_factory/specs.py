"""The Supplier Chaser's agents: one per toolkit bundle, plus the reply reader.

The prompts are the behaviour. They live in prompts/ as Markdown templates; AgentCatalog fills them into one
AgentSpec per bundle.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Literal

from pydantic import BaseModel

from agent_factory.spec import AgentSpec
from agent_factory.templates import PROMPTS, PromptTemplates
from toolkit.casestore import ReplyClassification


class CaseOutcome(BaseModel):
    """What the agent did on this run. The case store stays the source of truth; this is the agent's account."""
    action: Literal["sent", "replied", "escalated", "closed", "waiting", "nothing"]
    summary: str


class AgentCatalog:
    """Every AgentSpec, built from the prompt templates.

    A case agent is prompts/case_agent.md filled with the shared rules (common.md), its job (jobs/<bundle>.md) and,
    for the bundles that chase a Supplier, the reply steps (reply_steps.md). A combined bundle
    ("delivery_watch+price_guard") is prompts/combined_agent.md with the jobs in bundle order.
    """

    BUNDLES = ("confirmation_chase", "delivery_watch", "price_guard", "quantity_guard", "supplier_fallback",
               "data_check")
    WITH_REPLIES = frozenset({"confirmation_chase", "delivery_watch", "price_guard", "quantity_guard"})

    def __init__(self, prompts: PromptTemplates = PROMPTS):
        self.prompts = prompts
        self.common = prompts.text("common")
        self.reply_steps = prompts.text("reply_steps")
        self.jobs = {b: prompts.text(f"jobs/{b}") for b in self.BUNDLES}
        self.specs = {b: self._case_agent(b) for b in self.BUNDLES}
        self.reply_reader = AgentSpec(name="reply_reader", output_type=ReplyClassification, max_turns=2,
                                      instructions=prompts.text("reply_reader"))

    def _case_agent(self, bundle: str) -> AgentSpec:
        steps = self.reply_steps if bundle in self.WITH_REPLIES else ""
        instructions = self.prompts.render("case_agent", common=self.common, job=self.jobs[bundle],
                                           reply_steps=steps).rstrip()
        return AgentSpec(name=bundle, bundle=bundle, output_type=CaseOutcome, instructions=instructions)

    def spec_for(self, bundle: str) -> AgentSpec:
        """Spec for a bundle or a combined bundle ("delivery_watch+price_guard"): the jobs in bundle order."""
        names = bundle.split("+")
        if len(names) == 1:
            return self.specs[bundle]
        instructions = self.prompts.render("combined_agent", common=self.common,
                                           jobs="\n\n".join(self.jobs[n] for n in names),
                                           reply_steps=self.reply_steps)
        return replace(self.specs[names[0]], name=bundle, bundle=bundle, instructions=instructions)


CATALOG = AgentCatalog()

# The names the runner, e2e.py and the tests use.
JOBS = CATALOG.jobs
REPLY_STEPS = CATALOG.reply_steps
WITH_REPLIES = CATALOG.WITH_REPLIES
SPECS = CATALOG.specs
REPLY_READER = CATALOG.reply_reader
spec_for = CATALOG.spec_for
