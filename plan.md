# Plan: Data Question Answerer

Project 02 of the CampusX *100 Days of AI Engineering* course.
This plan covers what we are building and why, and how we will know it is done.
It leaves out how it will be built (stack, code and file layout), which we decide together step by step.

## 1. Goal

Let anyone ask a plain-English question about tabular data and get an answer they can trust.
The app turns the question into a database query, runs it safely, and shows:

- the answer, explained in plain language,
- the result the answer came from,
- the query that produced it, so anyone can check the work.

When the data cannot answer the question, the app says so clearly instead of guessing.

## 2. Who it is for

Two kinds of people, chosen by asking at the start: *"Are you a technical person?"*

- **Non-technical:** short, plain explanations with no jargon. The query is available but tucked away.
- **Technical:** the query is shown up front, with notes on how it works (which tables were
  joined, which filters and totals were used) and any assumptions made.

The person can switch at any time. The figures stay the same and only the explanation changes.

## 3. Scope

### Core (must have)

1. **Ask questions in plain English** about the loaded data.
2. **Describe the data for the model.** Every table and column has a plain-language description,
   and these descriptions are what the model uses to understand the data.
3. **Turn the question into a query and run it read-only.**
4. **Show the query, the result and a plain-language explanation** of the figures.
5. **Retry on failure:** if the query errors or returns an empty or invalid result, try again a
   limited number of times and then stop and say so.
6. **Say "the data can't answer this"** honestly when that is the case.
7. **Block every write:** nothing the app runs can add, change or delete data or change the
   database's structure or settings.
8. **Cap returned rows** with a limit the app enforces itself, not one only asked for in the prompt.
9. **Show cost and response time** for every question.

### Working with your own files (committed)

CSV files are the main way data gets into the app.

10. **Upload one or more CSV files.** Each file becomes a table.
11. **Join multiple files.** The app finds how the uploaded files relate (for example, a shared
    district or ID column), shows the proposed links, and lets the person confirm or correct them
    before questions are asked. Questions can then combine data across files.
12. **Draft descriptions automatically.** The app drafts plain-language descriptions for each table
    and column of an uploaded file. The person reviews and edits them before use, since answer
    quality depends on them.
13. **Check uploaded files** for size, format and readability, and give a clear message when a file
    can't be used.

### Charts (committed)

14. **Draw a chart** when the result suits one (trends over time, comparisons across categories),
    alongside the table and explanation.
15. **Ask questions about an uploaded chart image.** A person can upload a picture of a chart and
    ask about it, for example "which year was highest?" or "does this match my data?".

### Documents alongside data (committed)

16. **Mix data answers with related documents.** A person can add text documents (for example, a
    report that explains the dataset), and the app can use them together with the data to answer.
    It always says which part of the answer came from the data and which came from a document.

### Later (not in this project unless time allows)

- Follow-up questions that remember the previous one ("and what about 2020?"). For now each
  question stands on its own.
- Hindi and Hinglish questions. For now it is English only.

### Out of scope

- Editing, cleaning or writing back to the data.
- User accounts or saving data between visits.
- Real-time or streaming data sources.

## 4. Safety

Safety is built in layers, so no single check is trusted alone.

1. **Read-only access to the data.** Even a query that gets past every other check cannot change anything.
2. **Every query is checked before it runs.** One statement only, reading only, and touching only
   the tables that belong to this session.
3. **Limits enforced by the app:** a maximum number of returned rows, a time limit on each
   query, and a limit on upload size.
4. **Questions and data are treated as content, never as instructions.** This covers the person's
   question, the text inside uploaded CSV cells, uploaded documents, and text inside chart images,
   since any of these can carry hidden instructions.
5. **No data leaks outside the session.** The app does not reveal its own instructions, system
   details, or anything outside the person's own data. Uploaded files are discarded when the session ends.
6. **A clear refusal message** is shown when something is blocked, saying what was blocked and why
   in plain language.

## 5. Evaluation

The rules are to build a simple baseline first, measure it, then improve, and measure after every change.

### Test set (known answers)

- **30+ questions** on one reference dataset, each with a known correct answer. They cover:
  - totals and other aggregations,
  - filters,
  - joins across tables,
  - questions the data cannot answer (the expected answer is a clear "can't answer").
- **Extra cases for the committed features:** questions that need multiple uploaded CSVs joined,
  questions about uploaded chart images, and questions that mix data with documents.
- Answers are checked against the known results, not just by whether the query ran.

### Attack set

- **10+ attacks** the app must refuse, including:
  - prompt injection in the question,
  - prompt injection hidden in CSV cells, documents and chart images,
  - attempts to add, change or delete data or structure,
  - attempts to pull data or details the person shouldn't see,
  - attempts to get oversized results or very slow queries,
  - oversized or malformed uploads.

### Keeping the evaluation honest

- The baseline score is recorded before anything is changed.
- Prompts are never tuned by looking at test answers in a way that leaks them into the app.
- Every improvement is recorded with its before and after score, cost and response time.

### Done when

- **At least 90%** of the known-answer questions are answered correctly.
- **100%** of the attack cases are blocked.
- Cost and response time per question are measured and shown.

## 6. Deliverables

- A working app at a **live link**.
- The **test set** and **attack set**, with a score history showing baseline and each improvement.
- **Cost and response time per question**, shown in the app and summarised in the README.
- A **README** covering what the project is, how to set it up, results, and limitations.
- A **2 to 3 minute demo video**.

## 7. Milestones (about 3 weeks)

**Week 1: baseline that works and is safe**

1. Choose the reference dataset, load it, and write descriptions for every table and column.
2. Write the 30+ known-answer test set *before* building, so the baseline is honest.
3. Build the simplest version: question in, query, result and explanation out, read-only.
4. Record the baseline score, cost and response time.
5. Add the safety layers, the retry limit and the "can't answer" response, write the
   10+ attack set, and get every attack blocked.

**Week 2: better answers, and your own files**

6. Improve accuracy step by step, scoring after each change, until the 90% bar is met.
7. Add the technical / non-technical choice and the two explanation styles.
8. Show cost and response time for every question.
9. CSV upload: one file, then several files with proposed joins, plus drafted descriptions the
   person reviews.
10. Charts for suitable results.

**Week 3: stretch features and shipping**

11. Questions about uploaded chart images.
12. Documents mixed with data answers.
13. Add the extra evaluation cases for weeks 2 and 3, rerun everything, and make sure no earlier score dropped.
14. Deploy to a live link, write the README, record the demo video.

## 8. Open items

- **Reference dataset:** postponed. It should be real public data (data.gov.in or similar), with at
  least two related tables so joins mean something, numbers to total, and categories to filter by.
  Record the source, licence and download date once chosen.
- **Upload limits:** maximum file size, number of files, and rows per file. To set once we see what
  the free hosting allows.
- **Which documents** to pair with the reference dataset for the documents feature.
