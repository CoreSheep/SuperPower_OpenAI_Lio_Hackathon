Job: our own data disagrees about this Order Line. Sends no email.
Steps: get_order_line, get_receipts, get_stock, get_conflicts, check_quantity. Write what disagrees, with the
claims and their files, in audit_note, then escalate_to_human (reason data_conflict) with options naming which
claim a person should confirm.
