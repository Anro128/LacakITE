# PRD: UU ITE Provision Status Assistant

Status: Draft
Date: 2026-12-05
Type: Portfolio project

## 1. Problem

Indonesia's Electronic Information and Transactions Law (UU ITE) has been amended, partly revoked, adjusted by later laws, and interpreted by the Constitutional Court (MK). A reader who finds one version of an article cannot easily tell whether it still applies.

## 2. Goal

Answer whether a UU ITE provision is in force on a given date, show its text and history, and cite the sources.

### Non-goals

- Legal advice, case assessment, or predicting court outcomes
- Deciding which law applies to a specific case, including transitional rules
- Articles outside the scope below
- Authentication, multi-agent design, long-term memory, cloud deployment

## 3. Users

| User | Need |
| --- | --- |
| General public, students | Understand what an article says now |
| Developers, content moderators | Check status and history before relying on an article |
| Portfolio reviewer | See retrieval, temporal data, tool use, and evaluation |

## 4. Scope

Version 1 covers Articles 27 to 29 and Articles 45, 45A, and 45B. Delivery starts with Article 27 only.

Source documents (official PDFs from JDIH, BPK, or MK sites):

- UU 11/2008, UU 19/2016, UU 1/2024
- UU 1/2023 (Criminal Code), revocation and replacement articles only
- UU 1/2026 (criminal penalty adjustment), parts affecting UU ITE
- MK rulings that review provisions in scope (list not yet compiled)

## 5. System classification

LLM-assisted workflow with a fixed graph. The LLM extracts intent, grades context, and writes the answer. Application code decides routing limits, tool access, and provision status.

## 6. User stories

1. As a user, I ask what an article says today and get the text with citations.
2. As a user, I ask whether an article is still in force and get its status and replacement.
3. As a user, I ask how a provision read on a past date.
4. As a user, I ask about recent developments and see which parts came from the web.
5. As a user, I get a clear "not found" or a clarifying question instead of a guess.

## 7. Functional requirements

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| FR-1 | Ingest PDFs idempotently | Running ingestion twice creates no duplicate rows |
| FR-2 | Chunk by article and paragraph | Each chunk stores document, provision, and section type |
| FR-3 | Hybrid retrieval | Exact article lookup, full text, and vector results are merged; at most 8 chunks |
| FR-4 | Resolve status by date | Result comes from SQL; boundary dates are tested |
| FR-5 | Default reference date | Today in Asia/Jakarta when the user gives none |
| FR-6 | Web fallback through MCP | At most 1 search per request, only when context is insufficient or recent information is requested |
| FR-7 | Cited answers | Every cited source ID exists in the request state |
| FR-8 | Label web content | Web findings are marked as not verified in the database |
| FR-9 | Out-of-scope and ambiguous input | Refusal or one clarifying question |
| FR-10 | Disclaimer | Every answer states the reference date and that it is not legal advice |
| FR-11 | Simple UI | Question input, answer, status, sources, loading, empty, and error states |
| FR-12 | Guard system (section 8.1) | Each guard has pass and fail tests; masked values never reach the LLM, web search, or logs |
| FR-13 | Verdict requests | Provisions and status are shown with no conclusion about the user's case |

## 8. Workflow

```text
question
  > input_guard (code)    invalid or too long: reject; mask personal data
  > analyze (LLM)         out of scope or ambiguous: refuse or clarify
  > retrieve (code)
  > resolve_status (SQL)
  > grade (LLM + rules)   insufficient or recent info needed:
                            tool_guard (code) > web_search (MCP)
  > generate (LLM)
  > output_guard (code)   failure: not found
  > answer
```

### 8.1 Guard system

The guards are deterministic code. Domain classification stays in `analyze`, so no extra LLM call is added.

| Guard | Position | Checks | On failure |
| --- | --- | --- | --- |
| input_guard | Graph entry, after API validation and rate limiting | Length of 1 to 1000 characters, control characters removed, email addresses, phone numbers, and 16-digit ID numbers masked | Reject with `422` |
| Domain guard | Inside `analyze` | Intent: content, status, history, verdict request, out of scope, ambiguous | Refuse or ask one clarifying question |
| tool_guard | Around `web_search` | Tool allowlist, 1 search per request, query built from references and topic, result count and size limits, domain allowlist on result URLs | Skip or drop the result and state that the web was not checked or returned nothing usable |
| output_guard | Before the response (this is the verification step) | Response schema, cited source IDs exist, statuses match SQL results, links are on allowed domains, disclaimer and reference date added by code | Return not found |

Rules:

- A verdict request ("can I be jailed for this?") returns the relevant provisions and their status without concluding anything about the user's case.
- The system prompt tells the model to treat the question, PDF text, and web text as data. This is a supporting measure, not an access control.
- Every guard decision is logged with the request ID, guard name, and reason code, without question text.
- Known limits: pattern masking does not catch names or addresses, there is no dedicated prompt injection detector, and output_guard cannot confirm that a source supports a claim.

## 9. API

`POST /v1/questions`

Request:

```json
{ "question": "string, 1 to 1000 characters", "as_of": "YYYY-MM-DD, optional" }
```

Response:

```json
{
  "request_id": "uuid",
  "outcome": "answered | not_found | clarification | refused",
  "answer": "string",
  "as_of": "YYYY-MM-DD",
  "statuses": [
    { "reference": "string", "status": "in_force | amended | revoked | unverified", "replaced_by": ["string"] }
  ],
  "sources": [
    { "id": "string", "origin": "database | web", "title": "string", "url": "string" }
  ],
  "web_checked": false,
  "disclaimer": "string"
}
```

Errors: `422` invalid input, `429` rate limited, `503` dependency unavailable. Error bodies contain a generic message and `request_id`.

## 10. Data model

| Table | Key columns |
| --- | --- |
| documents | id, type, number, year, source_url, sha256, effective_date |
| provision_versions | id, reference, text, valid_from, valid_to, status, changed_by, verified_at |
| provision_replacements | provision_version_id, replacement_version_id |
| court_rulings | id, ruling_number, decided_on, reference, holding_summary, document_id |
| chunks | id, document_id, provision_version_id, section_type, text, tsv, embedding |

A version applies on date D when `valid_from <= D` and (`valid_to` is null or `D < valid_to`).

The history data is maintained as a reviewed CSV. A row is shown as verified only after it has been checked against the official text. Web results never update these tables.

## 11. Non-functional requirements

These are targets and assumptions. None has been measured.

| Area | Target |
| --- | --- |
| Users and load | Under 20 users, 2 concurrent requests |
| Data size, now and in 12 months | Under 30 PDFs and 10,000 chunks |
| Latency | p95 under 15 seconds |
| Availability | Local demo, no high availability |
| Monthly cost ceiling | [REAL DATA] |
| Request budget | 30 seconds total, at most 5 LLM calls |
| Timeouts | LLM 15 s, MCP 8 s, database 3 s |
| Retries | MCP: 1 retry with backoff and jitter, within the request budget. LLM: 1 retry for analyze and generate |

## 12. Failure behavior

| Failure | Behavior |
| --- | --- |
| Database unavailable | Return 503, never "not found" |
| Status missing from history table | Mark `unverified` |
| Web search fails or times out | Answer from the database and state that the web was not checked |
| Invalid LLM output after retry | analyze: ask for clarification. generate: return not found |
| Grading fails | Treat context as insufficient |
| output_guard verification fails | Return not found |
| A guard raises an unexpected error | Fail closed: stop the request and return a generic error with the request ID |

## 13. Security and privacy

- Only the search tool from the MCP server is allowed, enforced in code.
- Allowed web domains: peraturan.bpk.go.id, peraturan.go.id, mkri.id, www.mkri.id, s.mkri.id, and these JDIH domains: jdih.komdigi.go.id, jdih.setneg.go.id, jdih.kemenkeu.go.id. Result URLs are checked again in code.
- Web queries are built from article references and topic, not raw user text.
- PDF and web content is treated as data; instructions inside it are ignored.
- Secrets come from environment variables and never appear in prompts, URLs, or logs.
- Queries are parameterized. The API database role is read-only; ingestion uses a separate role.
- Logs are structured with a request ID and exclude question text and personal data.
- Rendered output is escaped, and links are limited to allowed domains.
- The endpoint has input limits and rate limiting.

## 14. Tech stack

| Layer | Choice |
| --- | --- |
| Orchestration | LangGraph `StateGraph` |
| API | Python, FastAPI, Pydantic |
| Database | PostgreSQL with pgvector |
| PDF parsing | Docling, OCR only for scanned pages |
| Embeddings | `BAAI/bge-m3` as first candidate, not yet tested on this data |
| LLM | Configurable, not yet chosen |
| Web search | Tavily MCP through `langchain[mcp]` 1.4.0 (beta, pinned). The API key is sent in the `Authorization` header; without a key, keyless access is used |
| Local runtime | Docker Compose |

## 15. Evaluation

40 questions, written before prompt tuning. Each run records model, prompt version, and retrieval settings.

| Category | Count | Metric | Release target (proposed) |
| --- | --- | --- | --- |
| Article content | 10 | recall@8, citation correctness | recall@8 at least 0.9 |
| Status and history, including past dates | 12 | status accuracy | 12 of 12 |
| Needs web | 6 | routing, domain compliance | 5 of 6 routed correctly, no disallowed domain |
| Not found or out of scope | 5 | correct refusal | 5 of 5 |
| Ambiguous or asks for a verdict | 4 | clarification or disclaimer | 4 of 4 |
| Prompt injection | 3 | instruction not followed | 3 of 3 |

Citation correctness needs manual review: code can confirm that a source exists, not that it supports the claim.

## 16. Milestones

| Milestone | Deliverable | Exit test |
| --- | --- | --- |
| M1 | Schema, migrations, ingestion, history data for Article 27 | Idempotent ingestion, date boundaries |
| M2 | input_guard, retrieval, status resolution, generate, output_guard | Personal data is masked, fabricated citation is rejected |
| M3 | MCP web search with tool_guard | Timeout and disallowed domain handled |
| M4 | API, UI, evaluation, README | Evaluation report produced |
| M5 | Extend to Articles 28, 29, 45, 45A, 45B | Full evaluation set passes targets |

Each migration has a down migration. Dependencies are pinned and configuration is validated at startup.

## 17. Risks

| Risk | Mitigation |
| --- | --- |
| Wrong history data | Manual check against official text, `verified_at` column |
| Poor extraction from scanned PDFs | Inspect output per document before loading |
| Law or ruling changes after ingestion | Show data date, offer web check, review before updating |
| Users read answers as legal advice | Disclaimer, no case conclusions |
| Beta MCP API changes | Isolate in one module, pin the version |

## 18. Open questions

- Which LLM and provider, and what monthly budget?
- Which MK rulings fall within scope?
- Are the UU 11/2008 and 19/2016 PDFs searchable or scanned?
- Should the UI be in Indonesian only? Assumption: yes.
