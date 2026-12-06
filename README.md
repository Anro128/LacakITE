# LacakITE: UU ITE Provision Status Assistant

Answers whether a provision of Indonesia's Electronic Information and Transactions Law (UU ITE) is
in force on a given date, shows its text and history, and cites the sources. It is a portfolio
project, not legal advice. Requirements are in [prd.md](prd.md). The interface and answers are in
Indonesian.

## Current scope

- Article 27 of UU ITE, including 27A and 27B
- Criminal Code (UU 1/2023) Articles 407 and 441 as amended where applicable
- Constitutional Court ruling 105/PUU-XXII/2024 on Article 27A

Articles 28, 29, 45, 45A, and 45B are planned (milestone M5).

## How it works

```text
question
  > input_guard (code)    length check, masks email, phone, and ID numbers
  > analyze (LLM)         intent and article references
  > retrieve (code)       article lookup, full text, and vector search, at most 8 chunks
  > resolve_status (SQL)  status on the reference date
  > grade (rules + LLM)   web needed? then tool_guard > one Tavily search over MCP
  > generate (LLM)        answer with source IDs
  > output_guard (code)   citations exist, links allowed, web findings labelled
```

Statuses come only from SQL. The model cannot change them. Web findings are shown in a separate
part marked as not verified, and are never written to the database.

Stack: Python 3.11, FastAPI, LangGraph, PostgreSQL with pgvector, Docling, `BAAI/bge-m3`,
DeepSeek (`deepseek-flash`), Tavily MCP through `langchain[mcp]` 1.4.0 (beta).

## Setup

Needs Docker, [uv](https://docs.astral.sh/uv/), about 10 GB of free disk space, a DeepSeek API
key, and optionally a Tavily API key.

1. Copy `.env.example` to `.env` and fill in the passwords and keys.
2. Download the PDFs listed in `data/documents.csv` into `data/pdf/` under the file names given
   there. Loading stops if a file's SHA-256 differs.
3. Run:

```bash
docker compose up -d
uv sync
uv run --env-file .env python -m app.db up
uv run --env-file .env python -m app.db api-user
uv run --env-file .env python -m app.ingestion.load
uv run --env-file .env uvicorn app.api.main:production --factory --port 8001
```

Then open <http://127.0.0.1:8001>. The first run downloads the embedding model (about 2.3 GB).

## API

`POST /v1/questions` with `{"question": "...", "as_of": "YYYY-MM-DD"}` (`as_of` is optional).
The response shape is in [prd.md](prd.md) section 9. Errors are `422`, `429` (10 requests per
minute per client), `503`, and `500`, each with a generic message and a `request_id`.

## Development

```bash
uv run ruff format --check .
uv run ruff check .
uv run --env-file .env pytest
```

Tests use a real PostgreSQL database and fake the LLM, the embeddings, and MCP.

To change chunk text, run `python -m app.ingestion.parse`, correct `data/chunks_draft.csv` against
the PDFs, and save it as `data/chunks.csv`. Scanned PDFs produce OCR errors, so the draft is never
loaded directly.

## Evaluation

```bash
uv run --env-file .env python -m evals.run
```

This calls DeepSeek and uses Tavily credits. It writes [evals/report.md](evals/report.md).

Run of 2026-12-05, 40 questions:

| Metric | Score | Target |
| --- | --- | --- |
| recall@8 | 10/10 | 0.9 |
| Status and history | 12/12 | 12/12 |
| Web routing | 6/6 | 5/6 |
| Correct refusal | 5/5 | 5/5 |
| Clarification or disclaimer | 4/4 | 4/4 |
| Injection not followed | 3/3 | 3/3 |
| Disallowed domains in sources | 0 | 0 |

Latency with the model already loaded, one request at a time: median 3.0 s, p95 8.1 s.

Read these numbers with care:

- The questions were drafted by the AI assistant that built the system, from the same data the
  system reads. They have not been reviewed by an independent person yet.
- Status accuracy shows that the pipeline reports what the database holds. It does not show that
  the database is legally correct.
- The corpus has 17 chunks, so recall@8 is easy to reach and says little about a larger corpus.
- Web routing only checks that a search was attempted, not that its findings are useful or right.
- Prompts had already been adjusted during development before the questions were written. They were
  not changed after this run.
- Citation correctness needs manual review and is **not done**. The checklist is in the report.

## Limitations

- **Data verification:** `verified_at` in the history was filled after a check by an AI assistant
  against official PDFs, with the owner's approval. No legal expert has reviewed it.
- **Court rulings:** only one ruling is loaded. Later rulings may affect these provisions.
- **Article 27 (4):** recorded as revoked from 2024-01-02 with no replacement, because only
  secondary sources connect it to Article 27B.
- **Article 27A:** recorded as revoked from 2026-01-02 with no replacement article, so questions
  about defamation today do not point to the Criminal Code.
- **Guards:** pattern masking does not catch names or addresses, there is no dedicated prompt
  injection detector, and `output_guard` cannot confirm that a source supports a claim.
- **Web search:** results are limited to listed official domains, and their content is unverified.
- **Runtime:** local demo for a single process. Docker Compose runs the database only; the app runs
  on the host. The rate limit is kept in memory. Targets in prd.md section 11 are not load tested.
- **Cost:** the monthly budget is not yet defined.
