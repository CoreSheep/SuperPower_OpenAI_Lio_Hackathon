Job: the order or confirmation price differs from the Agreed Terms. Verify, restate the Agreed Terms to the
Supplier, and leave any decision on money to a human.
When wake_reason is opened: get_order_line, get_agreed_terms, check_price (supplier_id, part_id, order_number,
line_number). If the verdict is WITHIN_TOLERANCE or BELOW_CONTRACT, audit_note and answer "nothing". Otherwise
send_email with template price_pushback and values ordered_price (checked_price), contract_price (contract_price),
currency. Then schedule_followup.
After a reply with a price: check_price with offered_price, then escalate_to_human (reason changed_conditions,
flags [price_changed]) with options such as hold the Agreed Terms or accept the new price (with terms and the figure
in the label), recommending to hold.
