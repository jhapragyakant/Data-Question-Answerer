# CLAUDE.md

Guidance for Claude (and any collaborator) working in this repository.

## What this project is

**Data Question Answerer** is Project 02 of the CampusX *100 Days of AI Engineering* course.
It lets someone ask plain-language questions about a real dataset and get a trustworthy answer,
using text-to-SQL: an LLM turns the question into a SQL query, the query runs read-only against
a database, and the app shows the query, the result, and a plain-language explanation of the figures.

It builds on the course modules on LLM APIs / LangChain, prompt engineering, and RAG
(text-to-SQL is treated as retrieval over structured data).

## Status

The Olist data loads into SQLite (`db/build_db.py`), with descriptions in `db/descriptions.yaml`.
A baseline app (plan step 4) answers questions typed at a prompt (`python -m app`), using Google's
Gemini through the `google-genai` SDK, and `evals/run_known_answers.py` scores it. Other choices are
still open. Anything below marked **(guess)** is a starting suggestion to
discuss, not a decision. When a decision is made, replace the guess and record it under
"Decisions log".

## How we work together

Pragya and Claude are building this together, step by step. Follow these rules:

- **Propose before building.** For any new module, dependency, or design choice, explain the
  options briefly, recommend one, and wait for agreement before writing a lot of code.
- **Small steps.** Make one focused change at a time, run it, and show the result before moving on.
- **Explain as you go.** This is a learning project. When introducing a concept (prompt
  structure, SQL guardrails, eval harness), say why, in a sentence or two.
- **Keep the eval honest.** Never tune prompts against the test set's answers in a way that
  leaks them. Record baseline numbers before changing anything. The app reads only the database
  and `db/descriptions.yaml`, never anything in `evals/`, and descriptions give no exact figures
  that a test asks for.
- **Secrets stay out of git.** API keys live in `.env` (gitignored). Provide `.env.example`
  with placeholder names only.
- **Update this file** when the stack, layout, commands, or decisions change.

## Requirements (from the project spec)

Core:

1. Answer plain-language questions over a real dataset (suggested source: data.gov.in).
2. Load the data into a database, with plain-language descriptions of every table and column
   (these descriptions are fed to the LLM as schema context).
3. Generate SQL from the question and execute it **read-only**.
4. Show the generated query, the result, and a plain-language explanation of the figures.
5. Retry on failure (SQL error, empty/invalid result) with a **bounded** number of attempts.
6. Say clearly when the data cannot answer the question, instead of guessing.
7. **Block writes**: no INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, ATTACH, PRAGMA writes, etc.
8. **Cap returned rows** (e.g. a LIMIT enforced by the app, not just requested in the prompt).

Stretch:

- Charts for suitable results.
- Mixing database answers with related documents (RAG over text alongside SQL).

**Done when:** accurate on **30+ known-answer questions** covering joins, totals/aggregations,
and filters.

## Course-wide deliverables (apply to every project)

- Build a simple **baseline first**, then improve.
- A **test set of 30+ cases**, scored before and after each improvement.
- **10+ blocked attacks** (prompt injection, write attempts, data exfiltration, oversized
  results) that the app demonstrably refuses.
- A **live link** (deployed app).
- **Cost and latency per request**, measured and shown.
- A **README** explaining the project, setup, results, and limitations.
- A **2-3 minute demo video**.

## Safety design (planned)

Defence in layers, so no single check is trusted alone:

- Read-only database connection / read-only user (e.g. SQLite opened with `mode=ro`, or a
  Postgres role with only SELECT). **(guess, depends on DB choice)**
- SQL parsed and validated before execution: single statement, SELECT/WITH only, allowed
  tables only. **(guess: `sqlglot` for parsing)**
- App-enforced row cap and query timeout.
- User question treated as data in the prompt, never as instructions.

## Proposed stack (all guesses, to be decided together)

- Language: Python 3.11+ **(guess)**
- Database: SQLite, one file at `data/olist.db` (decided 2026-12-21)
- LLM access: Google's `google-genai` SDK directly, free tier, model set in `.env` (decided 2026-12-21).
  The model is swappable in `app/llm.py`; open models (Ollama, Groq, OpenRouter) may be added later.
- SQL validation: `sqlglot` **(guess)**
- UI: Streamlit for a quick live demo **(guess)**
- Charts: Streamlit native charts or Plotly **(guess)**
- Eval: a plain Python script over a YAML/JSON file of question, expected SQL/answer pairs **(guess)**
- Deployment: Streamlit Community Cloud or Hugging Face Spaces **(guess)**

## Proposed layout (guess)

```
data/            raw downloads (large files gitignored) and a small sample
db/              build script and schema descriptions (table/column docs)
app/             core pipeline: db.py (read-only, row cap, time limit), schema.py, prompts.py,
                 llm.py (model + cost), pipeline.py, __main__.py (the question prompt)
ui/              Streamlit front end
evals/           known-answer test set, attack set, runner, results history
README.md
.env.example
```

## Dataset

Olist "Brazilian E-Commerce Public Dataset" from Kaggle
(https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licence CC BY-NC-SA 4.0,
downloaded 2026-12-08. The 9 CSVs live in `data/raw/brazilian-ecommerce/` (gitignored).

## Commands

```
pip install -r requirements.txt
python db/build_db.py        # builds data/olist.db from the raw CSVs and checks it
python evals/check_known_answers.py   # reruns every test answer's SQL on data/olist.db
python -m app                         # ask questions at a prompt (needs GEMINI_API_KEY in .env)
python -m app.llm                     # list the Gemini models your key can use
python evals/run_known_answers.py --label baseline   # score the app, record it in evals/score_history.md
python evals/report.py evals/results/<run>.json        # write every answer of a run to a readable .md
```

Copy `.env.example` to `.env` and add a free key from https://aistudio.google.com/apikey.
The free tier allows only a few requests a minute and a limited number a day; one scoring run makes
about 72 model calls. Cost is recorded at paid-tier prices even on the free tier.

The known-answer test set is `evals/known_answers.yaml` (36 questions: 9 aggregation, 8 filter,
11 join, 8 can't answer). Each has its expected answer and the SQL that produced it.

`build_db.py` checks the row counts and data traps from acceptance.md (L1-L11, L13) and
refuses to replace the database if any check fails. Re-running it is safe.

## Decisions log

- 2026-12-08: Repo created. No stack chosen yet.
- 2026-12-08: The engine is dataset-agnostic: it takes any database plus a table/column
  descriptions file, with nothing dataset-specific in the pipeline code. It is built and
  evaluated on one chosen dataset (known answers, hand-written descriptions, real joins).
  Stretch: "upload your own CSV", with LLM-drafted descriptions that the user reviews.
- 2026-12-21: Database is SQLite (built in to Python, one file, opens read-only). DuckDB was
  rejected because a plain SELECT can read local files; Postgres needs a server. Column types
  are written out by hand, not guessed. The dataset's "lenght" typo is fixed to "length" in
  products.product_name_length and products.product_description_length.
- 2026-12-21: Known-answer test set written to `evals/known_answers.yaml` before building the app,
  with `evals/check_known_answers.py` to verify it. Exact figures were taken out of
  `db/descriptions.yaml` (now in plain words) so the model can't copy test answers from it.
- 2026-12-21: Baseline app (plan step 4). Questions are typed at a prompt, not passed as command-line
  arguments. Two model calls per question (write one SQLite query from the descriptions, then explain
  the result). Read-only connection, 500-row cap and 10-second limit enforced in `app/db.py`. No query
  checking, retries or "can't answer" handling yet (step 5). Model: Gemini via `google-genai` on the
  free tier, because there is no budget for a paid API now; Claude or an open model can be swapped in later.
- 2026-12-22: Baseline (plan step 4) is the 00:18 run: 25/36 (69%) on gemini-3.5-flash-lite (aggregation 9/9,
  filter 7/8, join 9/11, can't answer 0/8), about $0.001 per question at paid prices, median 9.2 s, slowest
  24.9 s; see `evals/score_history.md` and `evals/results/2026-12-22-0018-baseline.md`. The 00:03 run
  (24/36) is kept but superseded: tests AG03, JO02 and JO10 were corrected to score only what the question
  asks. gemini-3.8-flash was the plan but was overloaded (503s) that night, so Flash-Lite is the default
  model; compare later changes on the same model. google-genai is 3.x.
