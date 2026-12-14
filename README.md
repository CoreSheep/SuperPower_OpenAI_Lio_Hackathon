# Super Power

An enterprise AI agent for procurement automation. It finds the best supplier prices, confirms deliveries by email in **one click** and builds the data pipeline in **seconds**.

🏆 **We won the 2nd prize in the [Lio](https://www.linkedin.com/company/lio-ai/home/) track at the [CSEE](https://csee.tech/) × OpenAI Hackathon** in Munich (11 to 13 December 2026), challenge "Keep the Line Running".

**You bring the data, we bring the intelligence.**

**Demo video:** [watch on Google Drive](https://drive.google.com/file/d/1CQnOWb1HlR365y42mEEIns8I_ZUYPhle/view)

![Overview: the globe with Acme's plant, its Suppliers and the shipments on their lanes](docs/img/overview.gif)

## Core features

- **Best supplier price.** Compares Suppliers and finds the best price for every Part.
- **One-click supplier emails.** Confirms delivery dates, quantities and contracts with a single click. The agent writes the email in the Supplier's language, checks it against the data and sends it.
- **Reads every reply.** Turns free-text and PDF answers into structured facts (date, quantity, price) and follows up or escalates when needed.
- **Data pipeline and warehouse in seconds.** Point it at your orders, documents and emails; it builds the pipeline and the warehouse for you.
- **Humans stay in control.** The agent never agrees to a price, cancels an order or commits money. Those decisions go to a person.
- **Custom agents.** A new agent fitted to a client's own context and data within weeks.

For Acme, our pilot customer, Super Power saves **€150,000 a day**.

## Business idea

**The pain.** Every manufacturer that builds from bought parts has the same risk: one missing part stops the line. Today, keeping parts on time is manual work:

- Buyers have to spot late or unconfirmed orders themselves, across hundreds of order lines.
- They chase Suppliers by email, often in a language that is not the Supplier's own, and wait.
- Replies arrive as free text or PDFs in Chinese, Korean, Polish or English, and someone has to type them into the system by hand.
- Nobody tracks how often a Supplier was asked, so a small delay turns into a line stop before anyone escalates.
- Supplier prices and confirmations often disagree with the ERP, and nobody has time to check.

**Our answer.** Super Power does the chasing, reading and checking, and only hands a case to a person when a decision is needed.

**Who pays.** The head of procurement, out of the cost of line stops and expediting. We charge per active Supplier per month. Every manufacturer has this problem, so the product works for the next customer without changes: it reads whatever orders, documents and emails they already have.

## Highlight of our Agent

**All cases.** Every open case in priority order, with the Run-out Day, attempts, next action and state.

![All cases](docs/img/all-cases.jpg)

**Your tasks.** Cases handed to a person, with what is known so far and the agent's recommended options.

![Your tasks](docs/img/your-tasks.jpg)

## Quick start

Python 3.11 or newer.

```bash
cp .env.example .env    # fill in LIO_TOKEN and OPENAI_API_KEY
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m data_factory.sync && python -m data_factory.pipeline && python -m data_factory.radar
uvicorn app.main:app    # UI on http://localhost:8000
```

Mail is a dry run until `SMTP_HOST` is set. See [.env.example](.env.example) for all settings.

## Tech stack

[OpenAI Agents SDK](https://github.com/openai/openai-agents-python), [FastAPI](https://fastapi.tiangolo.com/), [three.js](https://threejs.org/), [MCP](https://modelcontextprotocol.io/), [Langfuse](https://langfuse.com/).
