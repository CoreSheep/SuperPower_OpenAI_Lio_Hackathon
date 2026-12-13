# Super Power: Multi-Agent Procurement Manager

An enterprise intelligent agent for procurement management. Built at the **CSEE × OpenAI Hackathon** in Munich (11 to 13 December 2026) for the Lio challenge "Keep the Line Running". Acme Corporation is our pilot customer, not our product.

**You bring the data, we bring the intelligence.**

- **Best supplier price.** Super Power compares Suppliers and finds the best price for every Part.
- **One-click emails.** Confirming delivery information or a contract with a Supplier takes a single click: the agent writes the email, checks it and sends it.
- **Data pipeline and warehouse in seconds.** Point it at your orders, documents and emails, and it builds the pipeline and the warehouse for you.
- **Real savings.** For Acme, our pilot customer, it saves €150,000 a day.
- **Custom agents.** We also build customized agents: a client gets a new agent fitted to its own context and data within weeks.

**Demo video:** [watch the demo on Google Drive](https://drive.google.com/file/d/1CQnOWb1HlR365y42mEEIns8I_ZUYPhle/view)

**How we use Langfuse:** [watch the 1-minute walkthrough on Google Drive](https://drive.google.com/file/d/1f1wE08Gmn6m57PHj9B4TwOKRok3RkMTT/view)

![Overview: the globe with Acme's plant, its Suppliers, the shipments on their lanes and the Line Stoppers](docs/img/overview.gif)

*The Overview page: Acme's plant in Hamburg, its Suppliers, every shipment on its lane by air, sea or road, and the count of Line Stoppers. The ticker at the top rolls through what the agent did last.*

## Screenshots

**All cases.** Every open case in Chase Priority order, with its trigger, Supplier, Part, Run-out Day, attempts, next action and state.

![All cases: the case board with Line Stoppers, Run-out Days and the next action for each case](docs/img/all-cases.jpg)

**Overview.** The globe with Acme's plant in Hamburg, its Suppliers in Asia and the shipments on their lanes.

![Overview: the globe with Acme's plant, its Suppliers and the shipment lanes](docs/img/overview.jpg)

**Your tasks.** Cases the agent has handed to a person, with what is known so far, the agent's recommended options and a box to tell it what to do instead.

![Your tasks: cases waiting for a person, with the agent's recommendations](docs/img/your-tasks.jpg)

> Status: working end to end on the Acme pilot data. Portal sync, Recipes, Claims, the Shortage Radar, the toolkit, the chase agents, colleague emails and the web app are built. Sections marked **Owner** say who owns each part.

## The problem

Every manufacturer that assembles its products from bought parts has the same risk: one missing part stops the line. Take Acme, our pilot: it assembles electric coolant pumps in one plant and buys every part from a handful of suppliers on three continents. A pump ships complete, so a missing label stops the line as surely as a missing motor board.

Chasing suppliers is how a buyer keeps that from happening, and today it is manual:

- A buyer has to notice that an order has no confirmation, that the promised date is later than the requested one, or that a due order has no shipment booked.
- They write to the supplier, in a language that is often not the supplier's own, and wait.
- The answer comes back as free text or a PDF in Korean, Chinese, Polish or English. Somebody has to read it and update the system by hand.
- Nobody tracks how many times a supplier has been asked, so a slip turns into a shortage before anyone escalates.

Our pilot data from Acme shows this at scale. Dozens of open order lines are promised later than requested, several have no confirmation on file, and the confirmations that do exist sometimes disagree with the ERP on date, price or drawing revision.

## What the agent does

For every open order line the agent decides whether it needs chasing, chases, reads the reply and closes the loop.

1. **Detect.** After each data sync, find order lines that need attention: no confirmation, promised date after requested date, due soon with no shipment, past due, or a confirmation that disagrees with the order.
2. **Prioritise.** Rank by what the customer cares about, in this order:
   1. **Time.** Will the part arrive before the line runs out? Days of cover against the plan.
   2. **Quantity.** Is the right amount coming? Partial and short deliveries.
   3. **Price.** Is the confirmed price the contracted one?
3. **Chase.** Write to the supplier contact by email, in their own language with an English copy below, with the order facts attached. Ask one clear question with a deadline.
4. **Read the reply.** Parse the supplier's answer into structured facts (new date, quantity, price, reason) and attach the evidence.
5. **Review.** A reviewer step checks every outbound email and every parsed reply against hard rules before anything is sent or recorded.
6. **Decide.**
   - **Resolved.** The answer meets the need. Close the case and record the new facts.
   - **Chase again.** No answer, or a vague one. Follow up on a fixed cadence, up to the attempt limit.
   - **Escalate.** The attempt limit is reached, or the answer means a shortage. Hand the case to the right person at the customer, as the customer's approval policy defines it, with a short brief.
7. **Ask a colleague.** An escalation, or records that disagree, become an email to the colleague at the customer who can decide or fix it (found by role in the customer's own contact files). Their emailed answer guides the agent's next step; silence or an unclear answer gets a reminder. The agent asks people at most 3 times per case, then hands the case to its owner.

The agent acts on its own for routine chasing. It never agrees to a price, cancels an order or commits the customer to money. Those go to a human, by email or with the decision buttons in the app, and a decision is confirmed once more before it is saved.

### Case lifecycle

A case lives in `cases.sqlite` (`toolkit/casestore.py`, design in [docs/toolkit/04-case-memory.md](docs/toolkit/04-case-memory.md)):

```
detect ──► opened ──send──► awaiting_reply ──reply──► reply_received ──► closed (outcome)
              │                  │ no reply: scheduled follow-up            │
              │                  ▼                                          ▼
              └──────────► awaiting_human ◄──── money, unclear reply, review rejected
                                 │
                                 └──► sourcing (alternative supplier) ──► closed
```

Follow-up cadence, attempt limits and working hours come from the Customer's config (`toolkit/config/<customer>.yaml`).

## Architecture

One implementation per layer. Each layer reads the one below it and nothing else.

```
  Lio portal ──► sync.py ──► pipeline.py + documents.py ──► radar.py ──► claims.sqlite
                 mirror      Recipes → Claims; PDFs → Claims   resolve      order_state, shipment_state,
                                                                            order_confirmation, run_out, conflicts
                                                                    │
                                                                    ▼
                         toolkit/  state · judgment · action · case tools, ToolManager bundles + gates
                                                                    │
                                                                    ▼
                         agent_factory/  detect → one case per Order Line → bundle agent (Agents SDK) → review → send
                                                                    │
                                                                    ▼
                         app/ + web/  globe overview, case board, your tasks, insights, data health, settings
```

The app runs two background jobs while it is up: it rebuilds Claims and the Radar every 5 minutes (`PIPELINE_REFRESH_MINUTES`), and every 5 seconds (`INBOX_POLL_SECONDS`) it reads new mail, emails colleagues, and runs the agent on each case switched to Auto-run.

- **Words.** [CONTEXT.md](CONTEXT.md) defines Part, Order Line, Run-out Day, Line Stopper, Claim and the rest. Code and UI use them.
- **Evidence.** Every value an agent states comes from a Claim with its source file and row. The review step checks emails against it, and the UI links each fact to its file.

## Components and owners

### 1. Data. **Owner: Davin**

`sync.py`, `pipeline.py`, `documents.py`, `radar.py`. See [docs/architecture.md](docs/architecture.md).

- Tables are read through AI-written Recipes found by content (ADR 0001). PDFs are sorted and read once per fingerprint.
- Raw Claims live in `claim_<object>` tables. `radar.py` resolves them, newest Claim wins (ADR 0002), into the tables the toolkit reads.
- Rows we refuse to trust go to the Needs-a-Look List. Nothing is guessed.

### 2. Tools. **Owner: Chia**

`toolkit/`. See [docs/toolkit/README.md](docs/toolkit/README.md) and [docs/toolkit/](docs/toolkit/).

- Tools in four layers: state (reads), judgment (checks), action (email, RFQ, escalate), cases (memory).
- The ToolManager gives each agent one bundle per trigger (`toolkit/bundles.yaml`) and gates every call. Anything financial needs a human.
- Mail goes through a transport: dry run by default, SMTP/IMAP when `SMTP_HOST` is set. Also served over MCP.

### 3. Agent framework. **Owner: Jackson**

`agent_factory/`, on the OpenAI Agents SDK.

- **Agent = spec.** `AgentSpec(name, instructions, output_type, bundle, max_turns, model)`, one per bundle in `specs.py`. The factory builds an SDK Agent whose tools are exactly its bundle, routed through `ToolManager.call`.
- **Detect.** Finds triggers with the judgment tools and opens one case per Order Line, idempotently. Chase Priority puts Line Stoppers first, then the earliest Run-out Day.
- **Review.** Deterministic checks on every outgoing mail before it leaves: facts match the data, the recipient is the Supplier's known address, an English copy is included, no commitments. A rejection sends nothing and hands the case to a person.
- **Mail writer.** Supplier emails are written by the model from `agent_factory/prompts/supplier_email.md`, using the translated templates in `toolkit/templates/` for greeting, closing and terminology. If the model fails, a fixed template is sent instead.
- **Runner.** `python -m agent_factory.runner [--limit N] [--case ID]` reads inbound mail, detects, runs due cases and follow-ups. Each run gets its own OpenAI client, so cases can run in parallel.
- **Tracing.** Every agent run is traced to [Langfuse](https://langfuse.com) when `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set. Traces hold prompts and tool results, so they contain customer data.

### 4. UI and 3D. **Owner: Wen**, with Jackson, Davin and Chia

`app/` (FastAPI) and `web/` (no build step, three.js globe from `globes/`). `app/colleagues.py` emails colleagues and reads their answers; `app/places.py` places Suppliers on the globe.

- **Overview.** The globe: the plant, Suppliers, lanes and shipments riding them. The bottom bar counts shipments on the way, Line Stoppers and Suppliers; click By air, By sea or By road to highlight those shipments. A ticker rolls through the latest agent activity, and **Sync** pulls the portal, rebuilds the data and opens new cases (it sends no mail).
- **All cases.** Board in Chase Priority order with the Run-out Day and Line Stoppers; case detail with the email thread, questions, held drafts, evidence links and the audit trail. **Run agent** runs one case now; **Auto-run** lets the app run it whenever something changes.
- **Your tasks.** What waits for a person: decisions with the agent's options or your own instruction, and what is known so far.
- **Insights.** What a stopped line costs per day, how reliably each Supplier delivers, and what each Part has cost over time.
- **Data.** Conflicts and the Needs-a-Look List: the Customer's data health check.
- **Settings and Account.** Agent name, email signature, data API address and token (with a connection test); the profile of the person using the app (a profile only, no login). Both are saved in `data/settings.json`.
- **Rule.** Every number on screen comes from `claims.sqlite` or `cases.sqlite`. No mock data. Human actions go through the case store as `human`.

## Repository layout

```
data_factory/    sync, pipeline, documents, radar, backend: portal -> Claims -> resolved tables   (Davin)
toolkit/         tools, bundles, case store, MCP   (Chia)
agent_factory/   agent specs, detect, review, runner (Jackson)
app/, web/, globes/   API, UI, 3D           (Wen, with Jackson, Davin and Chia)
tests/           one folder per package (data_factory, toolkit, agent_factory, app); made-up Customers only
docs/            architecture, ADRs, toolkit design docs, img/ for the README
data/            Customer data, git-ignored
```

The agent package is `agent_factory/`, not `agents/`, because `agents` is the import name of the OpenAI Agents SDK.

## Setup

Python 3.11 or newer.

```bash
cp .env.example .env    # fill in LIO_TOKEN and OPENAI_API_KEY
python -m venv .venv && source .venv/bin/activate         # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m data_factory.sync && python -m data_factory.pipeline && python -m data_factory.radar   # build data/claims.sqlite
uvicorn app.main:app                                      # UI on http://localhost:8000
python -m agent_factory.runner --limit 5                  # one chase cycle from the command line
python e2e.py --offline                                   # whole chain on a made-up Customer, prints a transcript
python e2e.py --live                                      # same on real data with the OpenAI API (dry-run mail; --send for SMTP)
python -m pytest                                          # tests, made-up Customers only
```

Mail is a dry run until `SMTP_HOST` is set: every message is recorded in `data/cases.sqlite` and nothing leaves. Replies are read over IMAP (`IMAP_*`).

Other settings in `.env` (all optional, see [.env.example](.env.example)):

| Variable | Default | What it does |
|---|---|---|
| `PIPELINE_REFRESH_MINUTES` | `5` | How often the app rebuilds Claims and the Radar; `0` = never |
| `INBOX_POLL_SECONDS` | `5` | How often the app reads mail and runs Auto-run cases; `0` = off |
| `ASK_COLLEAGUES` | `1` | `0` stops emailing colleagues; the app's decision buttons still work |
| `ASK_REMIND_HOURS`, `ASK_REMINDERS` | `4`, `2` | Remind a silent colleague after 4 hours, at most twice |
| `OPENAI_DATA_MODEL`, `OPENAI_AGENT_MODEL`, `MAX_TURNS` | | Models for the data pipeline and the agents, and the agent's turn limit |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | empty | Turn on Langfuse tracing of agent runs |
| `SUPERPOWER_TODAY` | today | Pin "today" (e.g. `2026-12-12`) for a repeatable demo |

The Acme data lives in `data/` and is git-ignored. Lio's rules: use it only for this hackathon and never share it outside the team.

## Tech stack

- [OpenAI SDK](https://github.com/openai/openai-python): LLM calls and document extraction
- [OpenAI Agents SDK](https://github.com/openai/openai-agents-python): agent loop, tools, typed outputs
- [FastAPI](https://fastapi.tiangolo.com/): backend
- [three.js](https://threejs.org/): the globe
- [MCP](https://modelcontextprotocol.io/): the toolkit is also served as an MCP server (`toolkit/mcp_server.py`)
- [Langfuse](https://langfuse.com/): optional tracing of agent runs

Globe icons: plane and truck from [Font Awesome Free](https://fontawesome.com) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)); cargo ship by Delapouite from [game-icons.net](https://game-icons.net) ([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)).

## Business model

Who pays: the head of procurement, out of the cost of line stops and expediting. A pilot charges per active supplier per month. The pitch number is shortages prevented and buyer hours saved per month. Every manufacturer that buys parts has the same chasing problem, so the product sells beyond Acme without changes: it reads whatever orders, documents and emails the next customer has.

## Open questions

Settled: replies are read over IMAP; the agents run on the OpenAI Agents SDK; mail goes out after review only on Run agent or for cases switched to Auto-run.

- **Interviews.** Ask Felix Brunner and Raj Patel how they chase today, what cadence they use, and what they would never let an agent send.
