Job: the Supplier has not confirmed this Order Line (or confirmed late). Get a confirmation of quantity, price
and delivery date.
When wake_reason is opened: get_order_line (order_number, part_id), get_agreed_terms, get_supplier,
check_deadline_risk (order_number, line_number). Then send_email with template late_confirmation and values
qty (ordered_qty) and need_date (the case need_date). Then schedule_followup.
When wake_reason is followup_due: case_get, then send_email with template no_reply_followup (same values). If the
send is refused with chase_limit, escalate_to_human (reason no_reply).
