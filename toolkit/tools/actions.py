"""Action tools (doc 03): send_email, reply_email, draft_email, send_rfq, escalate_to_human.

No `to` argument anywhere: the address comes from the supplier row. Bodies are rendered from templates and
structured facts. When the ToolContext has a writer (agent_factory.mail_writer), the model rewrites the mail from a
prompt filled with the same facts; the template version is the fallback whenever the writer fails, leaves out a
fact, or the review rejects its mail. Evidence stays in the case record, not in the mail. Mail leaves only through
ctx.outbox (MailTransport).
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from toolkit import casestore as cs
from toolkit import data
from toolkit import policy as P
from toolkit.core import ErrorCode, ToolContext, ToolError, tool
from toolkit.transport import OutboundMail, case_token, with_case_token

Template = Literal["late_confirmation", "shipment_delay", "price_pushback", "quantity_query", "no_reply_followup"]
ReplyTemplate = Literal["accept", "counter", "clarify", "thanks_close"]


class EvidenceRef(BaseModel):
    source_file: str
    row: int | None = None
    fact: str
    value: str


class EmailRef(BaseModel):
    message_id: str
    thread_id: str
    status: Literal["sent", "dry_run", "drafted", "duplicate", "blocked"]


class EmailFacts(BaseModel):
    order_number: str
    line_number: str | None = None
    part_id: str
    ask: str | None = Field(None, description="e.g. 'confirm delivery date'")
    values: dict[str, str] = Field(default_factory=dict, description="qty, need_date, ordered_price, contract_price, new_date, ...")
    deadline: date | None = Field(None, description="Reply-by date")


class RfqResult(BaseModel):
    refs: list[EmailRef]


class Draft(BaseModel):
    draft_id: str
    subject: str
    body: str
    lang: str
    to: str
    checks: list[str]


class RfqConditions(BaseModel):
    part_id: str
    quantity: Decimal
    need_date: date
    target_price: Decimal | None = None
    currency: str
    incoterm: str | None = None


# ---------------- templates (en, de built in; other languages from toolkit/templates/<lang>.json; en is the fallback)

T: dict[str, dict[str, tuple[str, str]]] = {
    "late_confirmation": {
        "en": ("Order {order_ref}: confirmation missing",
               "We have not received your order confirmation for {part_id}, quantity {qty}, requested for {requested_date}. "
               "Please confirm quantity, price and delivery date by {deadline}."),
        "de": ("Bestellung {order_ref}: Auftragsbestätigung fehlt",
               "Uns liegt noch keine Auftragsbestätigung für {part_id}, Menge {qty}, gewünscht zum {requested_date} vor. "
               "Bitte bestätigen Sie Menge, Preis und Liefertermin bis {deadline}.")},
    "shipment_delay": {
        "en": ("Order {order_ref}: delivery date at risk",
               "Our records show {old_date} for this line, and your latest data shows {new_date}. This part is needed by "
               "{need_date}. Can you ship earlier or in partial deliveries? Please reply with the earliest date you can "
               "commit to by {deadline}."),
        "de": ("Bestellung {order_ref}: Liefertermin gefährdet",
               "Unsere Unterlagen zeigen {old_date}, Ihre aktuellen Daten zeigen {new_date}. Der Artikel wird bis {need_date} "
               "benötigt. Ist eine frühere Lieferung oder Teillieferung möglich? Bitte nennen Sie uns bis {deadline} den "
               "frühesten verbindlichen Termin.")},
    "price_pushback": {
        "en": ("Order {order_ref}: price differs from agreed terms",
               "Your confirmation shows {ordered_price} {currency}. Our agreed terms show {contract_price} {currency}"
               "{delta_txt}. Please confirm the agreed price or send the basis for the change by {deadline}. "
               "We cannot accept the change until this is clarified."),
        "de": ("Bestellung {order_ref}: Preis weicht von den vereinbarten Konditionen ab",
               "Ihre Bestätigung zeigt {ordered_price} {currency}. Unsere vereinbarten Konditionen zeigen {contract_price} "
               "{currency}{delta_txt}. Bitte bestätigen Sie den vereinbarten Preis oder nennen Sie bis {deadline} die "
               "Grundlage der Änderung. Die Änderung können wir bis zur Klärung nicht akzeptieren.")},
    "quantity_query": {
        "en": ("Order {order_ref}: quantity differs",
               "Your confirmation shows quantity {confirmed_qty}; our order shows {qty} for {part_id}. Please confirm the "
               "ordered quantity or tell us the reason for the difference by {deadline}."),
        "de": ("Bestellung {order_ref}: Menge weicht ab",
               "Ihre Bestätigung nennt die Menge {confirmed_qty}; unsere Bestellung nennt {qty} für {part_id}. Bitte "
               "bestätigen Sie die bestellte Menge oder nennen Sie bis {deadline} den Grund der Abweichung.")},
    "no_reply_followup": {
        "en": ("Re: Order {order_ref}",
               "We wrote on {first_sent_date} and have not yet received an answer. This part is needed by {need_date}. "
               "Please reply by {deadline}, otherwise we will pass the case to our procurement lead."),
        "de": ("Re: Bestellung {order_ref}",
               "Wir haben Ihnen am {first_sent_date} geschrieben und noch keine Antwort erhalten. Der Artikel wird bis "
               "{need_date} benötigt. Bitte antworten Sie bis {deadline}, sonst übergeben wir den Fall an unsere Einkaufsleitung.")},
    "rfq": {
        "en": ("Request for quotation: {part_id}",
               "We request a quote for {part_id}: quantity {qty}, delivery by {need_date}, target price {target_price} "
               "{currency}, {incoterm}. Please reply with price, lead time and earliest delivery date by {deadline}. "
               "This is a request for quotation, not an order."),
        "de": ("Angebotsanfrage: {part_id}",
               "Wir bitten um ein Angebot für {part_id}: Menge {qty}, Lieferung bis {need_date}, Zielpreis {target_price} "
               "{currency}, {incoterm}. Bitte nennen Sie uns bis {deadline} Preis, Lieferzeit und frühesten Liefertermin. "
               "Dies ist eine Anfrage, keine Bestellung.")},
    "accept": {
        "en": ("Re: Order {order_ref}", "Thank you. We note your confirmation for {part_id}: {ask}. {note}"),
        "de": ("Re: Bestellung {order_ref}", "Vielen Dank. Wir nehmen Ihre Bestätigung für {part_id} zur Kenntnis: {ask}. {note}")},
    "counter": {
        "en": ("Re: Order {order_ref}", "Regarding {part_id}: {ask}. Our agreed terms remain: {terms}. {note}"),
        "de": ("Re: Bestellung {order_ref}", "Zu {part_id}: {ask}. Unsere vereinbarten Konditionen bleiben: {terms}. {note}")},
    "clarify": {
        "en": ("Re: Order {order_ref}", "Regarding {part_id}: {ask}. Please reply by {deadline}. {note}"),
        "de": ("Re: Bestellung {order_ref}", "Zu {part_id}: {ask}. Bitte antworten Sie bis {deadline}. {note}")},
    "thanks_close": {
        "en": ("Re: Order {order_ref}", "Thank you, your confirmation for {part_id} matches our order. No further action needed. {note}"),
        "de": ("Re: Bestellung {order_ref}", "Vielen Dank, Ihre Bestätigung für {part_id} entspricht unserer Bestellung. {note}")},
}
SIGNATURE = {"en": "Kind regards,\n{sender}", "de": "Freundliche Grüße\n{sender}"}
GREETING = {"en": ("Dear {name},", "Dear Sir or Madam,"), "de": ("Guten Tag {name},", "Sehr geehrte Damen und Herren,")}
ENGLISH_COPY = "--- English version ---"
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"   # <lang>.json, written by translate_templates
LANG_CODE = re.compile(r"[a-z]{2,3}(-[a-z0-9]{2,8})?")
CHASE_TEMPLATES = ("late_confirmation", "no_reply_followup")
FINANCIAL_KEYS = ("new_price", "new_unit_price", "ordered_price", "payment_terms", "new_payment_terms", "spend",
                  "total", "new_supplier")
ACCEPT_LANG = re.compile(r"\b(we accept|accepted|we agree to|we agree|counter[- ]?offer|we will order|we place[d]? the order|"
                         r"wir akzeptieren|wir stimmen zu|wir bestellen)\b", re.I)


class _Safe(dict):
    def __missing__(self, key):
        return "(not specified)"


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _slots(facts: EmailFacts, extra: dict, note: str | None) -> dict:
    v = dict(facts.values)
    slots = {"order_number": facts.order_number, "line_number": facts.line_number or "",
             "part_id": facts.part_id, "ask": facts.ask or "", "deadline": _s(facts.deadline) or "(not specified)",
             "note": note or "", **v, **extra}
    slots["order_ref"] = facts.order_number + (f"/{facts.line_number}" if facts.line_number else "")
    try:
        a, b = Decimal(v["ordered_price"]), Decimal(v["contract_price"])
        slots["delta_txt"] = f" ({((a - b) / b * 100):.1f}% difference)"
    except Exception:
        slots["delta_txt"] = ""
    return slots


def _load_language(lang: str) -> None:
    """Add toolkit/templates/<lang>.json to T, SIGNATURE and GREETING, once per process. No file: English."""
    if lang in SIGNATURE or not LANG_CODE.fullmatch(lang or "") or not (p := TEMPLATE_DIR / f"{lang}.json").exists():
        return
    d = json.loads(p.read_text(encoding="utf-8"))
    for name, (subject, body) in d["templates"].items():
        if name in T:
            T[name][lang] = (subject, body)
    GREETING[lang] = tuple(d["greeting"])
    SIGNATURE[lang] = d["signature"]


def render(template: str, lang: str, facts: EmailFacts, case_id: str, sender: str, note: str | None = None,
           extra: dict | None = None, body_override: str | None = None, recipient: str = "") -> tuple[str, str, str, list[str]]:
    """Returns (subject, body, lang_used, checks). The case token is added here, never by the LLM."""
    checks: list[str] = []
    if template not in T:
        raise ToolError(ErrorCode.INVALID_INPUT, f"unknown template {template}", hint=f"Use one of {sorted(T)}")
    _load_language(lang)
    used = lang if lang in T[template] else "en"
    if used != lang:
        checks.append(f"language_fallback_en:{lang or 'unknown'}")
    subj_t, body_t = T[template][used]
    slots = _Safe(_slots(facts, extra or {}, note))
    subject = with_case_token(subj_t.format_map(slots), case_id)
    body = body_override if body_override else body_t.format_map(slots)
    if used != "en" and not body_override:     # suppliers read their language; the Customer's team reads English
        body = f"{body}\n\n{ENGLISH_COPY}\n{T[template]['en'][1].format_map(slots)}"
    body = re.sub(r"[ \t]+", " ", body).strip()
    if "(not specified)" in body:
        checks.append("missing_slots")
    hello = GREETING[used][0].format(name=recipient) if recipient else GREETING[used][1]
    body = f"{hello}\n\n{body}\n\n" + SIGNATURE[used].format(sender=sender)
    return subject, body, used, checks


# ------------------------------------------------------------------ helpers

def _con(ctx: ToolContext) -> sqlite3.Connection:
    if ctx.case_db is None:
        raise ToolError(ErrorCode.INTERNAL, "no case database in context")
    return ctx.case_db


def _case(ctx: ToolContext, case_id: str) -> dict:
    if ctx.case_id and case_id != ctx.case_id:
        raise ToolError(ErrorCode.NOT_ALLOWED, "case_id does not match this connection's case",
                        hint="You can only act on your own case.")
    try:
        return cs.get_case(_con(ctx), case_id)
    except cs.NotFound as e:
        raise ToolError(ErrorCode.NOT_FOUND, e.message) from e


def _supplier(ctx: ToolContext, supplier_id: str) -> dict:
    row = None
    if ctx.claims_db is not None:
        cur = ctx.claims_db.cursor()
        cur.row_factory = sqlite3.Row
        row = cur.execute("SELECT * FROM supplier WHERE supplier_id=?", (supplier_id,)).fetchone()
    if row is None or not row["email"]:
        raise ToolError(ErrorCode.UNKNOWN_SUPPLIER, f"{supplier_id} is not a known supplier with an address",
                        hint="Only suppliers in memory can be contacted. Escalate instead.")
    return dict(row)


def _signoff(ctx: ToolContext, people: dict | None = None) -> str:
    """The lines under "Kind regards,": the signature saved in Settings, else sender name, role, company, address."""
    p = people or {"sender_email": _sender(ctx)}
    return ((ctx.config or {}).get("mail") or {}).get("signature") or "\n".join(
        p[k] for k in ("sender_name", "sender_role", "company", "sender_email") if p.get(k))


def _rows(path: Path) -> list[dict]:
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            return [{k: (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]
    except (OSError, UnicodeDecodeError, csv.Error):
        return []


def _people(ctx: ToolContext, case: dict, sup: dict) -> dict:
    """Who writes to whom, from the Customer's files under config data_root: the Supplier's profile (contact name,
    company), the order line's source row (its buyer) and the contacts list (the buyer's role). Without them: no
    name, and "<Customer> Procurement".
    ponytail: reads the raw files because the Claims carry no names yet; move into the pipeline once they do."""
    cfg = ctx.config or {}
    out = {"recipient_name": "", "recipient_company": sup.get("name") or "", "sender_email": _sender(ctx),
           "sender_name": f"{str(cfg.get('customer') or '').title()} Procurement".strip(), "sender_role": "",
           "company": cfg.get("company") or ""}
    root = Path(cfg["data_root"]) if cfg.get("data_root") else None
    if root is None or not root.is_dir():
        return out
    prof = next((r for p in sorted(root.glob("suppliers/*/profile.csv")) for r in _rows(p)
                 if r.get("supplier_id") == sup["supplier_id"]), {})
    out["recipient_name"] = prof.get("contact_name") or ""
    out["recipient_company"] = prof.get("name") or out["recipient_company"]
    line = (data.order_rows(ctx.claims_db, case["order_number"], case.get("part_id")) or [None])[0] \
        if ctx.claims_db is not None and case.get("order_number") else None
    src = _rows(root / line["src_file"]) if line and line.get("src_file") else []
    i = int(line.get("src_row") or 0) - 2 if line else -1          # src_row 2 is the first row under the header
    buyer = src[i].get("buyer", "") if 0 <= i < len(src) else ""
    if buyer:
        role = next((r.get("role", "") for p in sorted(root.rglob("*.csv")) for r in _rows(p)
                     if r.get("name") == buyer and "role" in r), "")
        out.update(sender_name=buyer, sender_role=role)
    return out


def _sender(ctx: ToolContext) -> str:
    s = ((ctx.config or {}).get("mail") or {}).get("sender") or ""
    if not s or s.startswith("${"):
        s = "procurement@example.invalid"
    reg = (ctx.config or {}).get("registered_senders")
    if reg and s not in reg:
        raise ToolError(ErrorCode.NOT_ALLOWED, "sender is not a registered address", hint="Escalate; do not retry.")
    return s


def _need_evidence(evidence: list[EvidenceRef]) -> None:
    if not evidence:
        raise ToolError(ErrorCode.INVALID_INPUT, "no_evidence: at least one EvidenceRef is required",
                        hint="Cite the Claims (source file and row) behind the mail.")


def _financial_guard(ctx: ToolContext, case: dict, template: str, facts: EmailFacts, texts: list[str | None]) -> None:
    """Accept or counter language is blocked for anything financial. Restating Agreed Terms is allowed."""
    terms = case.get("original_terms") or {}
    agreed = str(terms.get("unit_price")) if terms.get("unit_price") is not None else None

    def differs(k: str, v: str) -> bool:
        if k in ("ordered_price", "new_price", "new_unit_price"):
            try:
                return agreed is None or Decimal(v) != Decimal(agreed)
            except Exception:
                return True
        return True

    fin_change = [k for k, v in facts.values.items() if k in FINANCIAL_KEYS and differs(k, v)]
    if template in ("price_pushback",):      # quoting the supplier's price while pushing back is allowed
        fin_change = [k for k in fin_change if k not in ("ordered_price", "new_price")]
    cl = cs._last_inbound_class(_con(ctx), case["case_id"]) or {}
    ex = cl.get("extracted") or {}
    fin_inbound = bool(ex.get("price_changed") or ex.get("quantity_changed"))
    text = " ".join(t for t in texts if t)
    if P.approval_for(_con(ctx), case["case_id"], facts.values, [*texts, facts.ask]):
        return   # a person approved exactly these figures; the manager spends the approval once it is sent
    if template in ("accept", "counter") and (fin_change or fin_inbound):
        raise ToolError(ErrorCode.NEEDS_APPROVAL, "needs_escalation: accept or counter is blocked for financial changes",
                        hint="Call escalate_to_human (reason changed_conditions). Restating Agreed Terms is allowed.")
    if ACCEPT_LANG.search(text) and (fin_change or fin_inbound or "price" in text.lower()):
        raise ToolError(ErrorCode.NEEDS_APPROVAL, "needs_escalation: accept or counter wording in a financial context",
                        hint="Remove it, or call escalate_to_human. Restating Agreed Terms is allowed.")
    if "new_supplier" in facts.values:
        raise ToolError(ErrorCode.NEEDS_APPROVAL, "needs_escalation: a supplier switch is a human decision",
                        hint="Call escalate_to_human (reason switch_supplier).")


def _key(ctx: ToolContext, case_id: str, tool_name: str, template: str, target: str) -> str:
    return ctx.idempotency_key or f"{case_id}:{tool_name}:{template}:{target}:{ctx.round}"


def _dup(ctx: ToolContext, case_id: str, key: str) -> EmailRef | None:
    r = _con(ctx).execute("SELECT message_id, thread_id FROM message WHERE case_id=? AND idempotency_key=?",
                          (case_id, key)).fetchone()
    return EmailRef(message_id=r["message_id"], thread_id=r["thread_id"] or f"CASE-{case_id}", status="duplicate") if r else None


def _transport_send(ctx: ToolContext, mail: OutboundMail) -> tuple[str, str]:
    if ctx.outbox is None:
        raise ToolError(ErrorCode.NOT_ALLOWED, "no mail transport in this bundle")
    try:
        mid = ctx.outbox.send(mail)
    except ConnectionError as e:
        raise ToolError(ErrorCode.UPSTREAM_FAILED, str(e), retryable=True, hint="Retry later.") from e
    return mid, ("dry_run" if getattr(ctx.outbox, "is_dry_run", False) else "sent")


def _lang(sup: dict) -> str:
    return (sup.get("language") or "").lower()


def _deliver(ctx: ToolContext, case: dict, sup: dict, *, template: str, subject: str, body: str, key: str,
             to_state: str | None, in_reply_to: str | None = None, tool_name: str,
             written: tuple[str, str] | None = None, path: str = "template") -> EmailRef:
    """Send through the transport, store the message row and apply the transition in one commit. A written mail
    goes first; if the review rejects it, the template mail goes instead. `path` records which one left."""
    con = _con(ctx)
    cid = case["case_id"]
    thread = f"CASE-{cid}"
    if to_state and (case["state"], to_state) not in cs._T:
        raise ToolError(ErrorCode.NOT_ALLOWED, f"cannot send in state {case['state']}",
                        hint=f"Allowed next states: {cs.legal_targets(case['state'], 'agent')}")

    def mail(subj: str, text: str) -> OutboundMail:
        return OutboundMail(sender=_sender(ctx), to=sup["email"], subject=subj, body=text, thread_id=thread,
                            in_reply_to=in_reply_to, headers={"X-Case-Id": cid})
    sent = None
    if written:
        try:
            sent = _transport_send(ctx, mail(*written))
            subject, body, path = *written, "written"
        except ToolError as e:
            if not e.message.startswith("review:"):
                raise
            path = f"template (written mail rejected by {e.message})"[:300]
    mid, status = sent or _transport_send(ctx, mail(subject, body))
    now = ctx.now()
    mid_row = cs.add_message(con, case_id=cid, direction="out", supplier_id=sup["supplier_id"], status="sent",
                             subject=subject, body=body, channel_msg_id=mid, in_reply_to=in_reply_to,
                             thread_id=thread, template=template, idempotency_key=key, now=now)
    actor = f"agent:{ctx.agent_id}" if ctx.agent_id else "agent"
    if to_state:
        cs.transition(con, cid, to_state, actor=actor, note=f"{template} sent", now=now, tool=tool_name,
                      extra_audit={"message_id": mid_row, "mail": path})
    else:
        cs.audit_write(con, actor=actor, case_id=cid, tool=tool_name, decision="sent", now=now, commit=False,
                       state_before=case["state"], state_after=case["state"], output={"message_id": mid_row, "mail": path},
                       idempotency_key=key)
        con.commit()
    return EmailRef(message_id=mid_row, thread_id=thread, status=status)


def _extra(ctx: ToolContext, case: dict) -> dict:
    t = case.get("original_terms") or {}
    first = _con(ctx).execute("SELECT at FROM message WHERE case_id=? AND direction='out' ORDER BY at, rowid LIMIT 1",
                              (case["case_id"],)).fetchone()
    ex = {"need_date": case.get("need_date") or t.get("requested_date") or "", "qty": t.get("quantity", ""),
          "requested_date": t.get("requested_date") or "",
          "currency": t.get("currency") or "", "first_sent_date": first["at"][:10] if first else "",
          "terms": f"{t.get('quantity', '?')} units at {t.get('unit_price', '?')} {t.get('currency', '')}, "
                   f"requested {t.get('requested_date', '?')}"}
    return {k: v for k, v in ex.items() if v != ""}


LABELS = {"qty": "ordered quantity", "confirmed_qty": "quantity in the Supplier's confirmation",
          "requested_date": "delivery date in our order", "old_date": "delivery date in our order",
          "new_date": "arrival date the Supplier's latest data shows",
          "need_date": "Run-out Day: the day our production runs out of this part without this delivery",
          "ordered_price": "unit price in the Supplier's confirmation", "contract_price": "agreed unit price",
          "first_sent_date": "date of our first email", "target_price": "target unit price",
          "new_price": "new unit price a person at our company approved",
          "new_quantity": "new quantity a person at our company approved"}
PURPOSE = {
    "late_confirmation": "We have not received their order confirmation. Ask them to confirm quantity, price and delivery date.",
    "shipment_delay": "Their latest data shows the delivery arriving later than ordered. Ask whether they can ship "
                      "earlier or send a partial delivery first, and for the earliest date they can commit to.",
    "price_pushback": "Their confirmation shows a different price than our agreed terms. Ask them to confirm the agreed "
                      "price or explain the basis for the change. Do not accept or counter any price.",
    "quantity_query": "Their confirmation shows a different quantity than we ordered. Ask them to confirm the ordered "
                      "quantity or tell us the reason for the difference.",
    "no_reply_followup": "We wrote before and have no answer yet. Remind them politely and ask for a reply.",
    "rfq": "Ask for a quotation (price, lead time, earliest delivery date). Make clear it is a request, not an order.",
    "accept": "Thank them and note their confirmation as stated.",
    "counter": "Restate our agreed terms and ask them to keep to them.",
    "clarify": "Answer or ask exactly what the ask line says.",
    "thanks_close": "Thank them: their confirmation matches our order, nothing more is needed.",
}
FACT = re.compile(r"\d[\d.,-]*")


def _mentions(text: str, v: str) -> bool:
    """v (an ISO date or a figure) appears in text as written, as '16 December 2026', or with thousands commas."""
    forms = {v}
    try:
        d = date.fromisoformat(v)
        forms |= {f"{d.day} {d:%B %Y}", f"{d:%B} {d.day}, {d.year}"}
    except ValueError:
        try:
            n = float(v)
            forms |= {f"{n:g}", f"{n:,g}", f"{n:,.2f}", f"{n:.2f}"}
        except ValueError:
            pass
    return any(f in text for f in forms)


def _write(ctx: ToolContext, case: dict, sup: dict, template: str, facts: EmailFacts, slots: dict, people: dict,
           standard: dict) -> tuple[tuple[str, str] | None, str]:
    """Ask ctx.writer for a human mail from this case's facts. ((subject, body), "written") or (None, why not)."""
    if ctx.writer is None:
        return None, "template"
    part = (data.query(ctx.claims_db, "select name from part where part_id=?", (facts.part_id,)) or [{}])[0] \
        if ctx.claims_db is not None else {}
    keys = [k for k in (*facts.values, "requested_date", "need_date", "first_sent_date") if slots.get(k)]
    lines = [("order and line", slots["order_ref"]), ("part number", facts.part_id), ("part name", part.get("name")),
             *[(LABELS.get(k, k.replace("_", " ")), slots[k]) for k in dict.fromkeys(keys)],
             ("line stopper", "yes: without this part our assembly line stops" if case.get("trigger_type") == "line_stopper" else None),
             ("reply by", str(facts.deadline) if facts.deadline else None), ("what we ask", facts.ask), ("note", slots.get("note"))]
    must = [str(v) for k, v in [*facts.values.items(), ("deadline", facts.deadline)] if v and FACT.fullmatch(str(v))]
    brief = {"template": template, "purpose": PURPOSE.get(template, ""), "language": _lang(sup) or "en",
             "facts": "\n".join(f"- {k}: {v}" for k, v in lines if v), "must_include": must,
             "standard_text": standard["en"], "standard_text_local": standard.get("local", ""), **people}
    try:
        w = ctx.writer(brief)
        local, english, subject = (str(w.get(k) or "").strip() for k in ("body_local", "body_english", "subject"))
    except Exception as e:   # noqa: BLE001 - any writer failure means the template goes
        return None, f"template (writer failed: {type(e).__name__})"
    lang = brief["language"]
    english = english or (local if lang == "en" else "")
    if not (local and english and subject):
        return None, "template (writer returned an empty part)"
    if missing := [v for v in must if not _mentions(english, v)]:
        return None, f"template (written mail leaves out {', '.join(missing)})"
    if ACCEPT_LANG.search(f"{subject}\n{local}\n{english}"):
        return None, "template (written mail uses accept wording)"
    lang = lang if lang in GREETING else "en"     # greeting and closing from the reviewed templates, as in render
    hello = GREETING[lang][0].format(name=people["recipient_name"]) if people.get("recipient_name") else GREETING[lang][1]
    body = local if lang == "en" else f"{local}\n\n{ENGLISH_COPY}\n{english}"
    return (with_case_token(subject, case["case_id"]),
            f"{hello}\n\n{body}\n\n{SIGNATURE[lang].format(sender=_signoff(ctx, people))}"), "written"


def _compose(ctx: ToolContext, case: dict, sup: dict, template: str, facts: EmailFacts, note: str | None,
             extra: dict, body_override: str | None = None):
    """Template mail plus, when a writer is set, the written one: (subject, body, lang, checks, written, path)."""
    people = _people(ctx, case, sup)
    subject, body, lang, checks = render(template, _lang(sup), facts, case["case_id"], _signoff(ctx, people), note,
                                         extra, body_override, people["recipient_name"])
    if body_override or "missing_slots" in checks:
        return subject, body, lang, checks, None, "template"
    slots = _Safe(_slots(facts, extra, note))
    standard = {"en": T[template]["en"][1].format_map(slots)}
    if lang != "en":   # the reviewed translation from toolkit/templates/<lang>.json sets terms and register
        standard["local"] = T[template][lang][1].format_map(slots)
    written, path = _write(ctx, case, sup, template, facts, dict(slots), people, standard)
    return subject, body, lang, checks, written, path


def _prepare(ctx: ToolContext, case: dict, sup: dict, template: str, facts: EmailFacts, evidence: list[EvidenceRef],
             note: str | None, body_override: str | None = None):
    _need_evidence(evidence)
    _financial_guard(ctx, case, template, facts, [note, body_override])
    extra = _extra(ctx, case)
    extra.update({k: v for k, v in facts.values.items()})
    return _compose(ctx, case, sup, template, facts, note, extra, body_override)


@tool(layer="action", side_effect="write", approval="none")
def draft_email(ctx: ToolContext, case_id: str, supplier_id: str, template: str, facts: EmailFacts,
                evidence: list[EvidenceRef], body_override: str | None = None) -> Draft:
    """Prepare an email without sending it. Use when approval is needed or you are unsure.
    A human or the review step sends it; the draft is re-validated at send time. The case moves to
    awaiting_human (approval). Free text (body_override) passes the same checks as templates."""
    case = _case(ctx, case_id)
    sup = _supplier(ctx, supplier_id)
    subject, body, lang, checks, _w, _p = _prepare(ctx, case, sup, template, facts, evidence, None, body_override)
    key = _key(ctx, case_id, "draft_email", template, supplier_id)
    con = _con(ctx)
    prev = con.execute("SELECT message_id FROM message WHERE case_id=? AND idempotency_key=?", (case_id, key)).fetchone()
    if prev:
        return Draft(draft_id=prev["message_id"], subject=subject, body=body, lang=lang, to=sup["email"],
                     checks=[*checks, "duplicate"])
    if (case["state"], "awaiting_human") not in cs._T or case["state"] == "awaiting_reply":
        raise ToolError(ErrorCode.NOT_ALLOWED, f"cannot draft in state {case['state']}",
                        hint="Drafts need approval: allowed from opened, reply_received, sourcing.")
    now = ctx.now()
    mid = cs.add_message(con, case_id=case_id, direction="out", supplier_id=supplier_id, status="draft",
                         subject=subject, body=body, thread_id=f"CASE-{case_id}", template=template,
                         idempotency_key=key, now=now)
    cs.transition(con, case_id, "awaiting_human", actor=f"agent:{ctx.agent_id}" if ctx.agent_id else "agent",
                  human_reason="approval", pending_action={"draft_message_id": mid}, note=f"draft {template}",
                  now=now, tool="draft_email")
    return Draft(draft_id=mid, subject=subject, body=body, lang=lang, to=sup["email"], checks=checks)


@tool(layer="action", side_effect="external_send", approval="recommend")
def send_email(ctx: ToolContext, case_id: str, supplier_id: str, template: Template, facts: EmailFacts,
               evidence: list[EvidenceRef], note: str | None = None) -> EmailRef:
    """Send a first email to a known supplier about one case. Pass structured facts and the evidence Claims;
    the system picks the template for the case type and writes it in the supplier's language.
    Use for chase, delay, price pushback, quantity questions. Do not use to answer an incoming mail
    (use reply_email). Returns status duplicate if the same message was already sent."""
    case = _case(ctx, case_id)
    key = _key(ctx, case_id, "send_email", template, supplier_id)
    if d := _dup(ctx, case_id, key):
        return d
    sup = _supplier(ctx, supplier_id)
    if supplier_id != case["supplier_id"]:
        raise ToolError(ErrorCode.NOT_ALLOWED, "supplier is not the counterpart of this case",
                        hint="Use send_rfq for candidates, or escalate.")
    con = _con(ctx)
    caps = (ctx.config or {}).get("caps") or {}
    if template in CHASE_TEMPLATES:
        n = con.execute("SELECT COUNT(*) FROM message WHERE case_id=? AND direction='out' AND template IN (?,?)",
                        (case_id, *CHASE_TEMPLATES)).fetchone()[0]
        if n >= int(caps.get("max_chases_per_case", 2)):
            raise ToolError(ErrorCode.NOT_ALLOWED, "chase_limit: maximum chases reached for this case",
                            hint="Call escalate_to_human (reason no_reply).")
    gap = float(caps.get("min_gap_hours_per_supplier", 0) or 0)
    if gap:
        last = con.execute("SELECT at FROM message WHERE case_id=? AND direction='out' AND status='sent' "
                           "ORDER BY at DESC, rowid DESC LIMIT 1", (case_id,)).fetchone()
        if last and (ctx.now() - cs._parse_ts(last["at"])).total_seconds() < gap * 3600:
            raise ToolError(ErrorCode.NOT_ALLOWED, "too_soon: minimum gap to this supplier not reached", retryable=True,
                            hint=f"Wait {gap:g} hours after the last mail, or schedule_followup.")
    st = case["state"]
    to_state = {"opened": "awaiting_reply", "reply_received": "awaiting_reply", "sourcing": None,
                "awaiting_reply": "awaiting_reply" if template in CHASE_TEMPLATES else None}.get(st, "ILLEGAL")
    if to_state == "ILLEGAL":
        raise ToolError(ErrorCode.NOT_ALLOWED, f"cannot send in state {st}", hint="The case waits for a person or is closed.")
    subject, body, _lang_used, _checks, written, path = _prepare(ctx, case, sup, template, facts, evidence, note)
    return _deliver(ctx, case, sup, template=template, subject=subject, body=body, key=key, to_state=to_state,
                    tool_name="send_email", written=written, path=path)


@tool(layer="action", side_effect="external_send", approval="recommend")
def reply_email(ctx: ToolContext, case_id: str, in_reply_to: str, template: ReplyTemplate, facts: EmailFacts,
                evidence: list[EvidenceRef], note: str | None = None) -> EmailRef:
    """Answer a supplier mail that is already in the case thread (accept, counter, clarify, thanks_close).
    Keeps the thread. The recipient is fixed to the original sender. Accept or counter is blocked for
    anything financial: escalate_to_human instead. Restating the Agreed Terms is allowed."""
    case = _case(ctx, case_id)
    key = _key(ctx, case_id, "reply_email", template, in_reply_to)
    if d := _dup(ctx, case_id, key):
        return d
    con = _con(ctx)
    orig = con.execute("SELECT * FROM message WHERE case_id=? AND message_id=? AND direction='in'",
                       (case_id, in_reply_to)).fetchone()
    if orig is None:
        raise ToolError(ErrorCode.NOT_FOUND, f"no inbound message {in_reply_to} in this case",
                        hint="Use a message_id from case_get(include_thread=true).")
    sup = _supplier(ctx, orig["supplier_id"])
    if case["state"] not in ("reply_received", "sourcing"):
        raise ToolError(ErrorCode.NOT_ALLOWED, f"cannot reply in state {case['state']}")
    subject, body, _l, _c, written, path = _prepare(ctx, case, sup, template, facts, evidence, note)
    to_state = None if (template == "thanks_close" or case["state"] == "sourcing") else "awaiting_reply"
    return _deliver(ctx, case, sup, template=template, subject=subject, body=body, key=key, to_state=to_state,
                    in_reply_to=orig["channel_msg_id"], tool_name="reply_email", written=written, path=path)


@tool(layer="action", side_effect="external_send", approval="recommend")
def send_rfq(ctx: ToolContext, case_id: str, candidate_supplier_ids: list[str], conditions: RfqConditions,
             evidence: list[EvidenceRef]) -> RfqResult:
    """Ask known alternative suppliers for a quote on the original conditions (part, quantity, need date,
    target price from Agreed Terms). One mail per supplier, each in its own language. Candidates must be
    attached to the case first. Does not place an order."""
    case = _case(ctx, case_id)
    _need_evidence(evidence)
    con = _con(ctx)
    cands = {c["supplier_id"] for c in cs.list_candidates(con, case_id)}
    bad = [s for s in candidate_supplier_ids if s not in cands]
    if bad:
        raise ToolError(ErrorCode.NOT_ALLOWED, f"not on the case candidate list: {bad}",
                        hint="Attach them first with case_attach_candidates.")
    t = case.get("original_terms") or {}
    problems = []
    if t.get("quantity") is not None and conditions.quantity < Decimal(str(t["quantity"])):
        problems.append("quantity below the original order")
    # The latest date that still protects production: the original order date, or the case's need date (when the
    # line runs out) if that is later.
    latest = max((date.fromisoformat(str(d)[:10]) for d in (t.get("requested_date"), case.get("need_date")) if d), default=None)
    if latest and conditions.need_date > latest:
        problems.append("need date later than the original order and the case need date")
    if t.get("unit_price") is not None and conditions.target_price is not None \
            and conditions.target_price > Decimal(str(t["unit_price"])):
        problems.append("target price above the Agreed Terms")
    if problems:
        raise ToolError(ErrorCode.NOT_ALLOWED, "conditions must equal or tighten the original order: " + "; ".join(problems))
    cap = int(((ctx.config or {}).get("caps") or {}).get("max_rfqs_per_case", 5))
    if len(candidate_supplier_ids) > cap:
        raise ToolError(ErrorCode.NOT_ALLOWED, f"rfq_limit: at most {cap} suppliers per case")
    if case["state"] not in ("opened", "reply_received", "sourcing"):
        raise ToolError(ErrorCode.NOT_ALLOWED, f"cannot send RFQs in state {case['state']}")
    out: list[EmailRef] = []
    for sid in candidate_supplier_ids:
        key = _key(ctx, case_id, "send_rfq", "rfq", sid) if not ctx.idempotency_key else f"{ctx.idempotency_key}:{sid}"
        if d := _dup(ctx, case_id, key):
            out.append(d)
            continue
        sup = _supplier(ctx, sid)
        facts = EmailFacts(order_number=case["order_number"] or "", line_number=case["line_number"],
                           part_id=conditions.part_id,
                           values={"qty": str(conditions.quantity), "need_date": str(conditions.need_date),
                                   "target_price": str(conditions.target_price) if conditions.target_price is not None else "open",
                                   "currency": conditions.currency, "incoterm": conditions.incoterm or "incoterm open"},
                           deadline=None)
        extra = _extra(ctx, case)
        extra.update(facts.values)
        extra["deadline"] = str(ctx.now().date() + timedelta(days=3))
        facts = facts.model_copy(update={"deadline": date.fromisoformat(extra["deadline"])})
        state = cs.get_case(con, case_id)
        subject, body, _l, _c, written, path = _compose(ctx, state, sup, "rfq", facts, None, extra)
        ref = _deliver(ctx, state, sup, template="rfq", subject=subject, body=body, key=key,
                       to_state="sourcing" if state["state"] != "sourcing" else None, tool_name="send_rfq",
                       written=written, path=path)
        cs.set_candidate(con, case_id, sid, "rfq_sent", now=ctx.now())
        out.append(ref)
    return RfqResult(refs=out)


class Option(BaseModel):
    key: str
    label: str
    consequence: str
    cost_delta: Decimal | None = None
    terms: dict[str, str] | None = Field(None, description=(
        "For an option that accepts new terms: the exact figures, e.g. {'unit_price': '23.10', 'currency': 'EUR'}, "
        "plus 'quantity' or 'date' if they change; the label must show them ('Accept 23.10 EUR'). A person's choice "
        "lets exactly one email with these figures through."))


class Escalation(BaseModel):
    escalation_id: str
    owner: str
    status: Literal["open"] = "open"


_REASON_TO_HUMAN = {"commit": "approval", "switch_supplier": "approval", "unclear": "question",
                    "question_or_partial": "question"}


@tool(layer="action", side_effect="write", approval="none")
def escalate_to_human(ctx: ToolContext,
                      case_id: str,
                      reason: Literal["commit", "switch_supplier", "cannot_deliver", "changed_conditions",
                                      "question_or_partial", "unclear", "no_reply", "data_conflict", "policy_block"],
                      brief: str,
                      options: list[Option],
                      evidence: list[EvidenceRef],
                      recommended: str | None = None,
                      flags: list[Literal["price_changed", "quantity_changed", "date_changed"]] = [],
                      owner: Literal["head_of_procurement", "senior_buyer"] | None = None) -> Escalation:
    """Hand the case to a person. Use for anything that commits money, switches supplier, exceeds price
    tolerance, or after a second unanswered chase. Give a short brief and 2 to 4 concrete options with a
    recommendation. The case moves to awaiting_human and you stop acting on it until a decision arrives."""
    case = _case(ctx, case_id)
    _need_evidence(evidence)
    if not options:
        raise ToolError(ErrorCode.INVALID_INPUT, "options must not be empty")
    if recommended is not None and recommended not in {o.key for o in options}:
        raise ToolError(ErrorCode.INVALID_INPUT, "recommended must be one of the option keys")
    for o in options:   # a person approves what the label says, and the approval stores the figure
        if not o.terms and {"price_changed", "quantity_changed"} & set(flags) and re.search(r"accept", f"{o.key} {o.label}", re.I):
            raise ToolError(ErrorCode.INVALID_INPUT, f"option {o.key} accepts new terms but carries no figures",
                            hint="Give it terms, e.g. {'unit_price': '23.10', 'currency': 'EUR'}, and show them in the label.")
        if o.terms and not all(re.fullmatch(r"\d+(\.\d+)?", str(v)) for k, v in o.terms.items() if k != "currency"):
            raise ToolError(ErrorCode.INVALID_INPUT, f"option {o.key}: write figures as plain numbers",
                            hint="e.g. {'unit_price': '23.10', 'quantity': '37500'}: a dot for decimals, no thousands separator.")
        if o.terms and not all(str(v) in o.label for k, v in o.terms.items() if k != "currency"):
            raise ToolError(ErrorCode.INVALID_INPUT, f"option {o.key}: the label must show its exact figures",
                            hint="e.g. label 'Accept 23.10 EUR per piece'.")
    con = _con(ctx)
    if cs.questions_asked(con, case_id) == cs.QUESTION_CAP - 1 and not P.safe_default(options) and case["state"] != "awaiting_human":
        raise ToolError(ErrorCode.INVALID_INPUT, "last_question: this is the last question to people on this case, "
                        "so it must decide: add a safe option (hold the agreed terms, or close) that applies with no reply",
                        hint="e.g. {'key': 'hold', 'label': 'Hold the agreed 22.29 EUR', 'consequence': '...'}")
    key = ctx.idempotency_key or f"{case_id}:escalate:{reason}:{ctx.round}"
    prev = con.execute("SELECT * FROM escalation WHERE case_id=? AND status='open' ORDER BY rowid DESC LIMIT 1",
                       (case_id,)).fetchone()
    if prev and case["state"] == "awaiting_human":
        return Escalation(escalation_id=prev["escalation_id"], owner=prev["owner"])
    cfg = (ctx.config or {}).get("approval") or {}
    who = owner or cfg.get("default_owner") or ("head_of_procurement" if reason in ("commit", "switch_supplier") else "senior_buyer")
    n = con.execute("SELECT COUNT(*) FROM escalation").fetchone()[0] + 1
    eid = f"E-{n:06d}"
    hr = _REASON_TO_HUMAN.get(reason, "escalation")
    if hr == "approval" and case["state"] not in ("opened", "reply_received", "sourcing"):
        hr = "escalation"
    now = ctx.now()
    con.execute("INSERT INTO escalation(escalation_id,case_id,reason,flags,brief,options,recommended,evidence,owner,created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (eid, case_id, reason, cs._j(list(flags)), brief, cs._j([o.model_dump(mode="json") for o in options]),
                 recommended, cs._j([e.model_dump() for e in evidence]), who, cs._ts(now)))
    try:
        cs.transition(con, case_id, "awaiting_human", actor=f"agent:{ctx.agent_id}" if ctx.agent_id else "agent",
                      human_reason=hr, pending_action={"escalation_id": eid, "reason": reason}, note=brief,
                      now=now, tool="escalate_to_human", extra_audit={"flags": list(flags)})
    except cs.CaseError as e:
        con.rollback()
        raise ToolError(ErrorCode.NOT_ALLOWED, e.message, hint=f"Case state is {case['state']}.") from e
    return Escalation(escalation_id=eid, owner=who)


# ------------------------------------------------------------------ system only (not agent tools)

def approve_draft(ctx: ToolContext, draft_id: str, approver: str) -> EmailRef:
    """System/human: re-validate and send a draft. awaiting_human(approval) -> awaiting_reply."""
    con = _con(ctx)
    m = con.execute("SELECT * FROM message WHERE message_id=? AND status='draft'", (draft_id,)).fetchone()
    if m is None:
        raise ToolError(ErrorCode.NOT_FOUND, f"no draft {draft_id}")
    case = cs.get_case(con, m["case_id"])
    if case["state"] != "awaiting_human" or case["human_reason"] != "approval":
        raise ToolError(ErrorCode.NOT_ALLOWED, "case is not waiting for approval")
    sup = _supplier(ctx, m["supplier_id"])
    _sender(ctx)
    facts = EmailFacts(order_number=case["order_number"] or "", part_id=case["part_id"] or "")
    _financial_guard_text_only(ctx, case, m["body_text"], m["template"])
    mail = OutboundMail(sender=_sender(ctx), to=sup["email"], subject=m["subject"], body=m["body_text"],
                        thread_id=m["thread_id"], headers={"X-Case-Id": case["case_id"]})
    mid, status = _transport_send(ctx, mail)
    now = ctx.now()
    con.execute("UPDATE message SET status='sent', approved_by=?, channel_msg_id=?, at=? WHERE message_id=?",
                (approver, mid, cs._ts(now), draft_id))
    cs.transition(con, case["case_id"], "awaiting_reply", actor=f"human:{approver}", note="draft approved and sent",
                  now=now, tool="approve_draft")
    return EmailRef(message_id=draft_id, thread_id=m["thread_id"], status=status)


def _financial_guard_text_only(ctx: ToolContext, case: dict, body: str, template: str | None) -> None:
    facts = EmailFacts(order_number=case["order_number"] or "", part_id=case["part_id"] or "")
    _financial_guard(ctx, case, template or "", facts, [body.split("\n\nEvidence:")[0]])


def reject_draft(ctx: ToolContext, draft_id: str, approver: str, note: str = "") -> None:
    con = _con(ctx)
    m = con.execute("SELECT * FROM message WHERE message_id=? AND status='draft'", (draft_id,)).fetchone()
    if m is None:
        raise ToolError(ErrorCode.NOT_FOUND, f"no draft {draft_id}")
    case = cs.get_case(con, m["case_id"])
    con.execute("UPDATE message SET status='rejected', approved_by=? WHERE message_id=?", (approver, draft_id))
    cs.transition(con, case["case_id"], case["return_state"] or "opened", actor=f"human:{approver}",
                  note=note or "draft rejected", tool="reject_draft")
