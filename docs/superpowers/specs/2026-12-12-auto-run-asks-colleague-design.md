# Auto-run: the agent asks the colleague instead of the buyer

## Intent
With Auto-run on for a case, the buyer should not spend time choosing between options. When the agent cannot settle
something under its rules (money, an order, a supplier switch, unclear facts), it emails the responsible colleague,
acts on what they answer, and asks again by itself when the answer does not settle it. With Auto-run off nothing changes.

## Goals / non-goals
- Goal: Auto-run escalations go to the colleague by email (existing path); their reply, in words or as an option number,
  is guidance for the agent, which decides and acts on its next run. No decision cards for the buyer in "Your tasks".
- Goal: if the answer does not settle it, the agent escalates again with a narrower question (prompt rule), and a
  silent or empty reply is re-asked by reminder email (4 h, up to 2; `ASK_REMIND_HOURS`, `ASK_REMINDERS`).
- Goal: when the reminders are used up the case falls back to "Your tasks", so it cannot be forgotten.
- Non-goal: the agent never picks an option for money, orders or supplier switches by itself. The financial rule
  (`financial: human`, `commit: escalate`) stays; a named colleague's emailed answer is the human input.
- Non-goal: no new agent tool or case state. Auto-off cases keep today's cards and today's meaning of a reply.

## Approaches
A. Reuse escalation + colleague email; in Auto-run a reply becomes an answered question and the case returns to the
   agent (picked). B. A new "ask colleague" agent tool and waiting state: bigger, touches the toolkit. C. A triage step
   per escalation: extra model calls for a judgement the agent already makes when it escalates.

## Calls made (builder's, correctable)
- An emailed "close" on an Auto-run escalation does not close the case; it is guidance, the agent decides.
- Approval drafts and pauses by email behave as before; they only stop being buyer cards while a colleague is asked.
- In Auto-run, an agent that answers "waiting" is not escalated as "no progress"; it just waits for the next reply.
