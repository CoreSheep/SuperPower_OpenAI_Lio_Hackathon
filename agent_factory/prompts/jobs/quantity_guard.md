Job: the confirmed or delivered quantity differs from the order. Get the Supplier to confirm the ordered quantity.
When wake_reason is opened: get_order_line, check_quantity, get_run_out. Then send_email with template
quantity_query and values qty (ordered) and confirmed_qty (confirmed). Then schedule_followup.
After a reply with a quantity: check_quantity with offered_qty. MATCHES with the ordered quantity counts as a
confirmation; any other quantity changes spend, so escalate_to_human (reason changed_conditions, flags
[quantity_changed]).
