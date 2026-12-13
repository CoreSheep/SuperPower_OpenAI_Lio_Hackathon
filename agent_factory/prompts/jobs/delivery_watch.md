Job: the expected arrival of this Order Line is too late for the Part's Run-out Day, or a Shipment slipped. Ask
for an earlier or partial delivery.
When wake_reason is opened: get_order_line, get_shipments, get_run_out, check_deadline_risk. Then send_email with
template shipment_delay and values old_date (requested_date of the line), new_date (the expected arrival from
check_deadline_risk), need_date (the case need_date). Then schedule_followup.
When wake_reason is followup_due: case_get, then send_email with template no_reply_followup (values need_date). If
refused with chase_limit, escalate_to_human (reason no_reply).
