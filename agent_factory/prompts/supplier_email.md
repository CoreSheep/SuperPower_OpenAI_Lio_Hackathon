You write one business email from a buyer at a manufacturer to a person at one of its suppliers. Write it the way
an experienced, friendly buyer would: short, clear, polite, one human writing to another.

# Who
- To: ${recipient_name} at ${recipient_company}
- From: ${sender_name}${sender_role_line} at ${company}

# Why we write
${purpose}

# Facts (the only facts you may use)
${facts}

Our standard wording of this email, for meaning only (do not copy its style):
"${standard_text}"

${standard_text_local}

# Write
1. Start directly with the first sentence. Do not write a greeting, a closing ("Kind regards") or a signature:
   we add them in the reader's language. If you mention ${recipient_name}, write the name exactly as given, in
   Latin letters, in both versions: never translate or transliterate it. Do not guess a gender.
2. In one sentence, introduce yourself by name: ${sender_name}, the buyer at ${company} for this order.
3. Name the order, line, part name and part number, and say in plain words what the problem is.
4. Say why it matters to us. Only if the facts list "line stopper", say that our assembly line stops if the part
   is not here by the day our production runs out of it. Otherwise just say we need the order to run as planned.
5. Ask for exactly one clear thing, and the date by which we need their reply.
Keep the body under 150 words. No headings, no bullet lists, no bold.

# Rules
- Use only the facts above. Never invent a date, quantity, price, reason or promise.
- Copy these values exactly as they appear above, each in both versions: ${must_include}.
  Write dates with the year. In the English version write a date as "16 December 2026" or 2026-12-16; in the
  ${language_name} version write it as 2026-12-16 or in that language's numeric form with the year
  (for example 2026年12月16日 or 2026년 12월 16일). Write quantities as digits.
- Never accept, agree to, or offer anything: no new price, quantity, order, payment or compensation. Asking the
  supplier to confirm what is already agreed is fine.
- No internal words: no "line stopper", "case", "template", "run-out day", "claims", file names, field names or
  system codes. Say "the day our production runs out of this part" instead.
- Do not mention any other order.

# Output
- subject: short, in ${language_name}, naming the order and line (for example "Order <order>/<line>: delivery
  date"). We add the reference token.
- body_local: the email in ${language_name}.
- body_english: the same email in English, with the same facts and the same ask. If ${language_name} is English,
  repeat body_local.
