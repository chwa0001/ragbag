# Workflow State

# Workflow State

## Current Status (2026-10-04) — `search_web` re-save `IntegrityError` fix (`_record_web_document` upsert): COMPLETE & VERIFIED
- **Task:** Fix the `app.services.rag_service - WARNING - Audit/DB record for
   web doc failed: IntegrityError` raised when the `search_web` tool persists the
   top hit of a page whose title has been saved before.
- **Root cause:** `_persist_top_hit` derives a deterministic, title-based filename
   (`web-<slug>.md`, via `_slugify`). Re-saving the same-titled page produces the
   same filename, and `_record_web_document` did a **plain insert**
   (`session.add(DbDocument(...))` then `await session.flush()`) with no
   existence check. The `documents` table has `UniqueConstraint(space_id,
   filename)` (`uq_documents_space_filename`, `app/db/models.py:94`), so the
   second insert of the same `(space_id, filename)` violated the constraint and
   `flush()` raised `IntegrityError`, caught + logged at
   `app/services/rag_service.py:444`. The error was **non-fatal** — the file is
   already written to disk and ingested into ChromaDB via `ingest_file` (which
   is idempotent, deleting chunks by `source` first); only the `Document` row +
   audit `transactions` entry failed to persist.
- **Note on ChromaDB filtering:** the `IntegrityError` was **not** in ChromaDB.
   ChromaDB retrieval is already correct — it scopes to a space via an
   **exact-match `where`-filter on the scalar string `space_id`**
   (`_space_filter`, `{"space_id": "5"}`), because ChromaDB 1.5.x only supports
   exact-match filters (no prefix / `$contains`). Each chunk also carries a
   composite `source = sp_<space_id>/<filename>` (used solely for per-source
   delete-then-add idempotency in `upsert_file`, `list_knowledge_base`, and
   `purge_source`); the filename is *embedded* in `source`, not a separate
   metadata field.
- **`app/services/rag_service.py` (`_record_web_document`):** convert the plain
   insert into an **upsert**. Before inserting, look up an existing row with
   `select(DbDocument).where(space_id == ..., filename == ...).scalar_one_or_none()`.
   If `None`, insert a new `DbDocument` (unchanged); if present, update its
   `file_path`, `size_bytes`, `mime_type`, `content_hash`, and `chroma_source`
   and flush. The audit `Transaction.action` is now `"create"` for a new row and
   `"update"` for a re-save. Added `from sqlalchemy import select` (third-party
   import, before the `app.*` block).
- **`tests/test_rag_service.py` (new test):**
   `test_record_web_document_upserts_on_re_save` — seeds a space, calls
   `_record_web_document` twice for the **same** `(space_id, filename)`, and
   asserts exactly **one** `Document` row plus two `Transaction`s with actions
   `["create", "update"]`. (Before the fix this raised `IntegrityError`.)
- **Verification (2026-10-04, all green):**
   - `uv run pytest tests/ -q` → 119 passed (118 prior + 1 new).
   - `uv run ruff check app/services/rag_service.py tests/test_rag_service.py`
      → All checks passed.
   - `ast.parse` OK on all changed modules.
- **Note:** the pre-existing `.env.example` change
   (`GUARDRAIL_PII_ENTITIES=EMAIL_ADDRESS,PHONE_NUMBER,CREDIT_CARD,IP_ADDRESS,
   US_SSN,SG_NRIC_FIN`) was already in the working tree from earlier work; it was
   left as-is.

## Current Status (2026-10-03) — `search_web` tool (Firecrawl): COMPLETE & VERIFIED
- **Task:** Finish the second planned agent tool — `search_web` — wiring the
   local Firecrawl server (`localhost:3002`) as a **LangChain `StructuredTool`**
   the Deep Agents agent can invoke. It web-searches for current/external
   information, returns a concise, model-readable summary of the top hits, and —
   when a `space_id` is given — saves the top hit's full Markdown page into the
   space's documents folder and ingests it into ChromaDB (so it becomes
   retrievable by `search_knowledge_base`). This was the only item left from the
   2026-10-01 plan (it had been "deferred by request").
- **Status: backend + config + docker + tests complete and fully verified (all green).**
- **`app/services/firecrawl_service.py` (new):** thin `httpx` client wrapper
   against `settings.firecrawl_base_url`:
     - `search(query, limit=5) -> {status, hits[], error?}` — `POST /v1/search`
       with `scrapeOptions={"formats": ["markdown"]}`; parses both the live
       `data: [hits]` shape and the nested `data: {"web": [hits]}` shape
       (`_extract_hits`); clamps `limit` to `[1, firecrawl_max_limit]`.
     - `scrape(url) -> {status, hit, error?}` — `POST /v1/scrape` with
       `formats=["markdown"]`; rejects non-http(s) URLs (no local-path/schemeless
       fetches).
     - Helpers `get_url` / `get_title` / `get_markdown_text` (strips inline
       `![alt](data:...)` image data-URIs via `_strip_data_uris`) /
       `get_description`. Every function returns a `{status, ...}` dict and never
       raises — non-200, transport error, or `success=false` → a safe
       `{"status": "error", ...}` (no raw traceback; the server URL is never
       surfaced to the model).
- **`app/services/rag_service.py`:** new `_make_search_web_tool(space_id)` builds
   an async `StructuredTool` (name `search_web`, args `query: str`,
   `limit: int = 5`). Blocking HTTP runs in a thread via
   `asyncio.to_thread(search, ...)`. On a non-empty result it builds a numbered
   summary (title + URL + a ≤1000-char content snippet per hit) and, when
   `space_id is not None`, calls `_persist_top_hit` to save + ingest the top hit.
   New `_persist_top_hit(hit, space_id)`: slugifies a filename
   (`web-<slug>.md`, `_slugify` strips traversal chars `/`/`.` and caps length),
   writes the Markdown under `<DATA_DIRECTORY>/spaces/<space_id>/documents/` with a
   path-traversal guard mirroring the `/ingest` route, ingests via
   `ingest_file` (idempotent per source), then records the doc + audit via
   `_record_web_document` (a `Document` row + a `transactions` entry with
   per-field `TransactionChange`s, mirroring the `/ingest` route). All failures
   are logged and swallowed (return `""`), never raised. `answer_question_stream`
   now assembles `tools = [rag]` and appends `_make_calculate_tool()` (when
   `settings.calculate_enabled`) and `_make_search_web_tool(space_id)` (when
   `settings.firecrawl_enabled`).
- **`app/rag/chain.py`:** `SYSTEM_PROMPT` gains a `search_web` bullet and an
   "only call it when the answer needs current/time-sensitive/external info not in
   the user's documents or my own knowledge" guideline (mirroring the `calculate`
   and RAG guidance).
- **`app/config/__init__.py` + `.env.example`:** new Firecrawl settings —
   `firecrawl_base_url` (`http://localhost:3002`), `firecrawl_enabled` (bool,
   default `true`), `firecrawl_search_limit` (int, `5`),
   `firecrawl_max_limit` (int, `10`), `firecrawl_max_query_length` (int, `1024`),
   `firecrawl_timeout_seconds` (int, `30`). `httpx` is already a dependency
   (no new package for this tool).
- **`docker-compose.yml`:** the `backend` service now sets
   `FIRECRAWL_BASE_URL: http://host.docker.internal:3002` (mirrors how
   `OLLAMA_BASE_URL` is overridden), so the backend container reaches the host's
   Firecrawl server. `docker compose config` validates.
- **`tests/test_firecrawl_service.py` (new, 15 tests):** success shapes (list +
   nested `web`), `limit` clamped to `firecrawl_max_limit`, empty/oversized
   query, non-200, transport error, unexpected response, `scrape` success +
   non-http rejection + non-200 + no-content, and data-URI stripping. All network
   access is mocked via `httpx`.
- **`tests/test_rag_service.py` (extended, +2 tests):**
   `test_search_web_tool_is_added_when_firecrawl_enabled` (all three tools present
   when both toggles are on) and
   `test_search_web_tool_omitted_when_firecrawl_disabled` (only
   `search_knowledge_base` present when both toggles are off).
- **Verification (2026-10-03, all green):**
     - `uv run pytest tests/ -q` → 118 passed (103 prior + 15 new).
     - `uv run ruff check app/services/rag_service.py
       app/services/firecrawl_service.py tests/test_firecrawl_service.py
       tests/test_rag_service.py` → All checks passed.
     - `uv run mypy app/services/rag_service.py app/services/firecrawl_service.py`
       → Success, no issues.
     - `ast.parse` OK on all changed modules.
- **Note:** the `answer_question_stream` docstring still only enumerates
   `sources`/`thinking`/`token`/`blocked`/`replace`/`error`/`done` — the web tool
   surfaces its results as a ToolMessage + a saved-KB note in the answer (plus the
   in-band `sources` event from the RAG tool when the agent re-retrieves the saved
   page), so no new stream event type was added.

## Current Status (2026-10-01) — `calculate` tool (numexpr): COMPLETE & VERIFIED
- **Task:** Add a `calculate` agent tool that safely evaluates a numeric
   expression via `numexpr` (sandboxed), so the agent can do on-demand
  arithmetic (e.g. `(3 + 4) * sqrt(9) / 100`).
- **Status: backend + config + tests complete and fully verified (all green).**
- **`app/services/calculation_service.py` (new):** `evaluate_expression(expr) ->
  {status, value, error}`. Wraps `numexpr.evaluate` (verified API). Caps
  expression length at `settings.calc_max_length`; rejects non-`str`/empty/oversized
  input; catches all exceptions and returns a safe error message (never leaks a
  raw traceback). Coerces the 0-d `numexpr`/numpy result to a native Python
  scalar via a helper.
- **`app/services/rag_service.py`:** new `_make_calculate_tool()` builds a
  `StructuredTool` (name `calculate`, one `expression: str` arg) whose body calls
  `evaluate_expression` and returns a short, model-readable string
  (`"<expr> = <value>"` on success, `"Could not calculate '<expr>': <err>"` on
  failure). `answer_question_stream` assembles `tools = [_make_rag_tool(...)]` and
  appends `_make_calculate_tool()` when `settings.calculate_enabled` is true.
- **`app/rag/chain.py`:** `SYSTEM_PROMPT` now lists the `calculate` tool and
  guides the model to use it only for genuine numeric computation.
- **`app/config/__init__.py` + `.env.example`:** `CALCULATE_ENABLED` (bool, default
  `true`) and `CALC_MAX_LENGTH` (int, default `4096`).
- **`pyproject.toml`:** added `numexpr` via `uv add` (numexpr==2.14.2).
- **`tests/test_calculation_service.py` (new, 20 tests):** valid arithmetic,
  math functions (sqrt/log/sin), edge cases (empty, whitespace, oversized,
  malformed), and sandbox isolation (no `__import__`/`os`/`eval`/attribute access
  → all return a safe error, no traceback leakage).
- **Verification (2026-10-01, all green):**
  - `uv run pytest tests/ -q` → 103 passed (83 prior + 20 new).
  - `uv run ruff check app/ ... tests/test_calculation_service.py` → All checks passed.
  - `uv run mypy app/services/calculation_service.py` → Success, no issues.
  - `ast.parse` OK on all changed modules; 0 non-multiple-of-4 leading-space lines,
    0 tabs in the new files.
  - Smoke test: `_make_calculate_tool().invoke(...)` returns
    `"(3 + 4) * sqrt(9) / 100 = 0.21"`, `"2 ** 10 = 1024"`, and a safe error for
    `'__import__("os")'`.
- **Note:** The pre-existing `chain.py` mypy errors (33) and the
  `tests/test_rag_service.py` ruff import-sort error are unrelated to this change
  (present before it; touched by no code in this task).
- **Remaining (per the 2026-10-01 plan):** none — the `search_web` (Firecrawl)
   tool was implemented on 2026-10-03 (see the `## Current Status (2026-10-03)`
   block above). Both planned tools are now complete.

## Plan (2026-10-01) — Two new agent tools: `calculate` (numexpr) + `search_web` (Firecrawl)

> **Status: BOTH TOOLS IMPLEMENTED (2026-10-01 `calculate`, 2026-10-03 `search_web`).**
> This section records the original design. The recommended defaults under **Open
> questions** are the ones the implementation followed (see the 2026-10-01 and
> 2026-10-03 status blocks). The **LOCKED** decisions were kept as-is.

### Goal
Add two more tools the same way `search_knowledge_base` was added — as
**LangChain `StructuredTool` objects** the Deep Agents agent can invoke (not
standalone MCP servers). Both are space-scoped and added to the agent's tool
list in `app/services/rag_service.py::answer_question_stream`.

1. **`calculate`** — evaluate a math expression string using
   [`pydata/numexpr`](https://github.com/pydata/numexpr), so the agent can do
   arithmetic/numeric computation on demand (e.g. "(3 + 4) * sqrt(9) / 100").
2. **`search_web`** — connect to the **local Firecrawl server at
   `localhost:3002`**, search/scrape the web, and **save the relevant
   document(s) into the space folder** (so they become part of that space's
   knowledge base, retrievable by `search_knowledge_base` afterwards).

### Tool 1 — `calculate` (numexpr)  ✅ IMPLEMENTED (2026-10-01; see status block above)
> **Implemented.** Built inline in `app/services/rag_service.py` (not the planned
> `app/rag/tools.py`), consistent with the existing `_make_rag_tool`. See the
> `## Current Status (2026-10-01) — calculate tool` block at the top for details.
- **What:** a tool that takes an expression string and returns the computed
  numeric result (or an error message on malformed/oversized input).
- **How:**
    - New file `app/services/calculation_service.py` (or
      `app/services/numexpr_service.py`) with `evaluate_expression(expr: str) ->
      dict` returning `{status, value, error}`. Wrap `numexpr.evaluate`
      (verified API: `import numexpr; numexpr.evaluate(expr)`).
    - `app/rag/tools.py` (new) — build the `StructuredTool`
      `calculate` via `StructuredTool.from_function`, exposing a single
      `expression: str` arg; return a short string the model can read.
    - Wire into `answer_question_stream`: add `calculate` to the
      `tools=[...]` list passed to `create_assistant`.
    - Update `SYSTEM_PROMPT` in `app/rag/chain.py` to describe the new tool and
      when to use it (only for genuine arithmetic/numeric computation).
- **Security / robustness:**
    - numexpr is **sandboxed** (no Python builtins), but still cap expression
      length (e.g. reject > 4096 chars → reuse `GUARDRAIL_INPUT_MAX_TOKENS` or a
      new `CALC_MAX_LENGTH`) and catch exceptions → return a safe "invalid
      expression" message; never leak raw tracebacks.
    - `numexpr` is added via **`uv add numexpr`** (per the uv-only rule).
- **New config:** optional `CALCULATE_ENABLED=true` and `CALC_MAX_LENGTH=4096`
   (defaults; documented in `.env.example`).

### Tool 2 — `search_web` (Firecrawl, local server `localhost:3002`)   ✅ IMPLEMENTED (2026-10-03; see the `## Current Status (2026-10-03)` block above)
- **What:** a tool that queries the local Firecrawl HTTP API to search/scrape
  the web, then **persists the relevant document into the space folder** and
  **ingests it into ChromaDB** (idempotently, like `/ingest`).
- **Confirmed Firecrawl HTTP contract** (probed against the live server at
   `localhost:3002` on 2026-10-01):
    - `POST /v1/search` body `{"query", "limit", "scrapeOptions":{"formats":["markdown"]}}`
      → `{"success": true, "data": [{url, title, description, markdown, metadata}]}`.
      (Note: `scrape` / `scrape_options` are **rejected** — only `scrapeOptions`
      is accepted.)
    - `POST /v1/scrape` body `{"url", "formats": ["markdown"]}` →
      `{"success": true, "data": {markdown, metadata:{url, title, ...}}}`.
- **How:**
    - `app/services/firecrawl_service.py` (new) — a thin **`httpx`** (or
      `requests`) HTTP client wrapper:
       `search(query, limit) -> list[SearchHit]` and
       `scrape(url) -> {markdown, url, title}`. Uses an `httpx.Client` against
       `settings.firecrawl_base_url`. Handle `success=false`, non-200, and
       timeouts with a safe empty/`error` result (no raw traceback).
    - New file `app/rag/tools.py` (shared) — build the `search_web`
      `StructuredTool` via `StructuredTool.from_function`. Args: `query: str`,
      optional `limit: int`, optional `scrape: bool` (whether to scrape top
      result(s) for full text). On call:
       1. call `firecrawl_service.search(query, limit)` (with
          `scrapeOptions.formats=["markdown"]` so each hit already carries
          `markdown`);
       2. turn the relevant hit(s) into a Markdown file and **save it into the
          space folder**: `<DATA_DIRECTORY>/spaces/<space_id>/documents/web-
          <slug>.md` (the same dir the `/ingest` route uses — see
          `app/api/routes.py:158-162`);
       3. **ingest it** via `app/rag/pipeline.py::ingest_file(path, space_id)`
          so it becomes retrievable by `search_knowledge_base`;
       4. persist a `Document` row (mirror the `/ingest` route,
          `app/api/routes.py:180-192`) so the KB listing shows the saved web doc;
       5. emit an in-band `sources` event (like the RAG tool, via
          `get_stream_writer`) with the saved file + URL for citation;
       6. return a short summary (title + a snippet + the saved filename) as the
          ToolMessage.
    - Wire into `answer_question_stream`: the `search_web` tool needs
      `space_id`, so build it inside `answer_question_stream` exactly like
      `_make_rag_tool` (closure over `space_id`), and add it to the
      `tools=[...]` list passed to `create_assistant`.
    - Update `SYSTEM_PROMPT` in `app/rag/chain.py` to describe `search_web` and
      when to use it (only when the answer needs up-to-date / external info not
      in the user's documents).
- **Saving into the space folder — reuse existing plumbing (LOCKED approach):**
    - Reuse `space_documents_dir` logic:
      `Path(settings.data_directory).resolve() / "spaces" / str(space_id) /
      "documents"`, with the same **path-traversal guard** as `/ingest`
      (`app/api/routes.py:165`).
    - Reuse `ingest_file(path, space_id)` from `app/rag/pipeline.py` (stamps
      space-scoped `source = sp_<space_id>/<filename>` + scalar `space_id`
      metadata) — so the saved web doc is automatically retrievable by
      `search_knowledge_base`.
    - Reuse the `Document`-row insert + a `Transaction`/`TransactionChange` audit
      entry (mirror `/ingest` route) so the saved web doc is tracked and
      survives in the audit log; on re-save of the same URL, `ingest_file` is
      idempotent (replaces prior chunks for that source), so no duplicates.
- **Security / robustness:**
    - Validate `query`/`url` (non-empty; cap length; reject empty).
    - `httpx` timeout + retry-off; on failure return a safe `error` string;
      never leak the Firecrawl server URL or raw tracebacks to the model.
    - Slugify the saved filename from the URL title (reuse the same
      filename-sanitization the `/ingest` route applies) to block traversal.
    - The saved file is **Markdown (.md)** so `ingest_file`/`load_file`
      (which already handles `.md` and `.pdf`) accepts it — no loader change
      needed.

### Wiring summary (both tools)
- `answer_question_stream` (in `app/services/rag_service.py`) becomes the single
  place that assembles `tools=[rag_tool, calculate_tool, search_web_tool]` and
  passes them to `create_assistant`. Each tool is built via a small factory
  (`_make_rag_tool` already exists; add `_make_calculate_tool`,
  `_make_search_web_tool`) — `search_web` needs `space_id` (closure), matching
  the RAG tool.
- `app/rag/chain.py::SYSTEM_PROMPT` gains two more bullet lines describing the
  new tools and their "only use when …" guidance (mirroring the existing RAG +
  skill guidance).
- `app/rag/tools.py` (new, optional) — if we centralize tool construction here
  instead of inline in `rag_service.py`; decide in open questions.

### New config (add to `.env.example`, `app/config/__init__.py`)
- `FIRECRAWL_BASE_URL=http://localhost:3002`  (LOCKED: new setting, default is
  the local server).
- `FIRECRAWL_SEARCH_LIMIT=5` (optional default top-k for search hits).
- `FIRECRAWL_ENABLE=true` / `CALCULATE_ENABLE=true` (optional feature toggles;
  if disabled, the tool is omitted from the agent's tool list).
- `CALC_MAX_LENGTH=4096` (optional cap for numexpr expressions).
- **Docker (LOCKED, per user's choice):** add `FIRECRAWL_BASE_URL:
  http://host.docker.internal:3002` to the `backend` service's `environment`
  block in `docker-compose.yml` (mirrors how `OLLAMA_BASE_URL` is overridden to
  `host.docker.internal`), so the backend container reaches the host's Firecrawl
  server. Local `uvicorn` uses `http://localhost:3002` from `.env`.

### New dependency
- `uv add numexpr` (LOCKED — the only new package; `httpx` is already a
  dependency for the Firecrawl HTTP client).

### Tests (pytest, mirror existing style)
- `tests/test_calculation_service.py` — valid expr → value; malformed /
  oversized / empty → error dict; sandboxed (no `__import__` / attribute
  access).
- `tests/test_firecrawl_service.py` — patch `httpx.Client` (or the httpx
  calls) to return the confirmed JSON shapes; assert `search`/`scrape` parse
  `data`; `success=false` and timeout → safe error result.
- `tests/test_rag_service.py` (extend) — assert the new tools are added to the
  agent tool list and the stream still produces `token`/`sources`/`done`; patch
  `create_assistant` as the existing tests do.
- Verify existing 81 tests stay green.

### Verification (after implementation)
- `uv run ruff check . && uv run ruff format --check . && uv run mypy app/ &&
   uv run pytest tests/ -q`
- `ast.parse` all new/modified modules; 0 non-multiple-of-4 leading-space lines;
   0 tabs.
- Live smoke test: run the server, call the agent with an arithmetic question
   (`calculate`) and a "search the web for X" question (`search_web`), confirm a
   `web-*.md` file appears under `shared_volumes/data/spaces/<id>/documents/` and
   is retrievable via `search_knowledge_base`.

### Open questions — RESOLVED (2026-10-03, implementation followed the recommended default)
1. **Tool-call granularity for `search_web`** → **all-in-one** (single
   `search_web` tool = search + auto-save top hit + auto-ingest). Implemented in
    `_make_search_web_tool` + `_persist_top_hit`.
2. **Filename/slug scheme** → **`web-<slug-from-title>.md`** (`_slugify` strips
   traversal chars `/`/`.` and caps length). Idempotent on re-save of the same
    title/URL.
3. **Hits saved / content source** → **only the top hit** (
    `_persist_top_hit(hits[0], space_id)`); uses the Markdown already returned by
    `/v1/search`'s `scrapeOptions` (no separate `/v1/scrape` call on the hot path).
4. **Tool file layout** → **inline factories in `app/services/rag_service.py`**
   (no `app/rag/tools.py`); the Firecrawl HTTP client lives in its own module
    `app/services/firecrawl_service.py` (a service, not a tool factory).
5. **Feature toggles** → **both** `FIRECRAWL_ENABLED` and `CALCULATE_ENABLED`
   added; each omits its tool from the agent's tool list when false.


## Current Status (2026-09-30) — Conversation context + thinking display: COMPLETE & VERIFIED
- **Task:** (1) Pass conversation `history` (prior turns) to the deep agent so it
  is aware of the conversation; (2) surface the model's reasoning as a `thinking`
  stream event and display it in the frontend.
- **Status: backend + frontend + tests complete and fully verified (all green).**
- **Backend (conversation context):**
    - `app/models/chat.py`: `ChatRequest` gains an optional
      `history: list[ChatMessage]` (`ChatMessage` = `role`/`content`).
    - `app/api/routes.py`: `/chat` forwards `body.history` into the stream
      (`_stream_response(..., body.history)` → `answer_question_stream(...,
      history=history)`).
    - `app/services/rag_service.py`: `answer_question` / `aggregate_stream` /
      `answer_question_stream` all accept `history`; a new
      `_build_conversation_messages(history, query)` turns prior turns into
      `AIMessage`/`HumanMessage` (user→`HumanMessage`, assistant→`AIMessage`) and
      appends the current query last, then passes the full list to
      `agent.astream({"messages": conversation}, ...)`.
- **Backend (thinking):**
    - `app/config/__init__.py`: new `ollama_reasoning: bool = True` setting
      (env `OLLAMA_REASONING=true`, also in `.env.example`).
    - `app/rag/chain.py`: `ChatOllama(..., reasoning=settings.ollama_reasoning)`.
    - `app/services/rag_service.py`: new `_extract_thinking(token)` reads
      `additional_kwargs["reasoning_content"]` and emits a
      `{"type": "thinking", "content": ...}` event (before the `token` event for
      that chunk). The `answer_question_stream` docstring lists the `thinking`
      event.
- **Frontend:**
    - `frontend/src/types/index.ts`: `Message` gains `thinking?: string`; the
      stream-event union gains `{ type: 'thinking'; content: string }`.
    - `frontend/src/hooks/useChat.ts`: sends prior turns (from a `messagesRef`
      snapshot, excluding the current message) as `history` in the request body; a
      `case 'thinking'` in `handleEvent` appends to `m.thinking`.
    - `frontend/src/components/MessageBubble.tsx`: a collapsible "Thought
      process" panel (toggled by a lightbulb button; italic text in a bordered
      box) renders when `message.thinking` is non-empty.
- **Verification (2026-09-30, all green):**
    - `uv run pytest tests/ -q` → 83 passed (includes
      `test_answer_question_stream_emits_thinking_event` and
      `test_answer_question_stream_passes_history_to_agent`).
    - `npm run build` + `npm run lint` (frontend) → clean.
    - `ast.parse` OK on `app/services/rag_service.py`; 0 tabs.
- **Note:** `thinking` events only populate when the selected Ollama model
  supports reasoning (a `?c=thinking` model). With the current default
  `gemma4:26b-mlx`, reasoning deltas may be empty — set `OLLAMA_LLM` to a
  thinking-capable model to see them.
- **`AGENTS.md`:** Retrieval Pipeline + API Requirements sections updated to
  document the `history` request field and the `thinking` stream event.

## Current Status (2026-09-30) — Native Deep Agents skill loading: COMPLETE & VERIFIED
- **Task:** Replace the custom `load_skill` tool with Deep Agents' *native*
  skill mechanism so skills are exposed through `SkillsMiddleware` + a read-only
  `FilesystemMiddleware`, and the agent loads each `SKILL.md` on demand via its
  built-in read-only file tools — no write/edit/delete/execute capability.
- **Status: backend + tests complete and fully verified (all green).**
- **`app/rag/chain.py`:** `create_assistant(tools, skills_dir=None)` now, when
  `skills_dir` is set, builds a `FilesystemBackend(root_dir=skills_dir,
  virtual_mode=True)` (all access confined to the space skills directory; `..` /
  absolute / `~` traversal rejected) and calls
  `create_deep_agent(**common, skills=["/"], backend=backend,
  middleware=[FilesystemMiddleware(backend=backend, tools=["ls","read_file",
  "glob","grep"])])`. `SkillsMiddleware` then lists every `<name>/SKILL.md` in
  the confined dir and injects its metadata (name/description/path) into the
  system prompt; `SYSTEM_PROMPT` updated to describe the read-only file tools.
  When `skills_dir is None`, no skills are exposed.
- **`app/services/rag_service.py`:** `answer_question_stream` now computes
  `skills_dir = space_skills_dir(space_id)` (or `None`) and passes it to
  `create_assistant(tools=[rag_tool], skills_dir=skills_dir)`. Removed the dead
  `_make_load_skill_tool` + `_load_skill_catalogue` helpers, the `_TOOL_LOAD_SKILL`
  constant, and the now-unused imports (`sqlalchemy.select`,
  `app.db.models.Skill`, `app.db.session.get_session_factory`). Module/`answer_*`
  docstrings updated to describe native skill loading.
- **`app/services/skill_service.py`:** un-privatized `_space_skills_dir` →
  `space_skills_dir` so `rag_service` can import it.
- **Verification (2026-09-30, all green):**
    - `uv run pytest tests/ -q` → 81 passed.
    - `uv run ruff check app/rag/chain.py app/services/rag_service.py
      app/services/skill_service.py` → All checks passed.
    - `ast.parse` OK on all three; 0 non-multiple-of-4 leading-space lines, 0 tabs.
    - 0 lingering references to `_make_load_skill_tool` / `_load_skill_catalogue`
     / `_TOOL_LOAD_SKILL` anywhere in the repo.
- **`AGENTS.md`:** Retrieval Pipeline section + the `## IMPORTANT` whitespace
  note updated to the native skill-loading design and to require programmatic
  leading-space measurement (never eyeball indentation / miscount the Read
  tool's `N: ` display or `repr()`).
- **Frontend:** no change — the NDJSON event contract is unchanged; skills are
  now loaded inside the agent loop, not via a stream event.

## Current Status (2026-09-29) — RAG-as-tool agent: COMPLETE & VERIFIED
- **Task:** Default chat answers from the model's own general knowledge; RAG is a
  callable tool (`search_knowledge_base`) the model invokes only when a question
  needs the user's own ingested documents. A second tool, `load_skill`, provides
  progressive-disclosure loading of the space's saved Agent Skills.
- **Status: backend + tests complete and fully verified (all green).**
- **Deep Agents:** `app/rag/chain.py::create_assistant(tools)` now builds the agent
  via `deepagents.create_deep_agent` (was `langchain.agents.create_agent`). It is
  bound to a `ChatOllama` (`langchain_ollama`) + the supplied tools +
   `SYSTEM_PROMPT`, and returns a compiled `StateGraph` exposing `astream` (Deep
  Agents is built on LangGraph, so streaming is unchanged).
- **Architecture:**
   1. `app/rag/chain.py` — `create_assistant(tools)` → `create_deep_agent(
      model=ChatOllama(...), tools=tools, system_prompt=SYSTEM_PROMPT)`.
   2. `app/services/rag_service.py` — `answer_question_stream` runs the agent with
      `astream(..., stream_mode=["messages", "custom"], version="v2")`:
      - v2 `messages` chunks (`{"type":"messages","data":(AIMessageChunk,{...})}`)
       carry answer tokens (node `"model"`); `tools`-node chunks are skipped.
      - v2 `custom` chunks (`{"type":"custom","data":{...}}`) carry in-band data
       emitted by a tool. `_make_rag_tool` retrieves via `_run_rag_retrieval`
        (space-scoped `filter={'space_id': str(space_id)}`) and emits the `sources`
       event through `langgraph.config.get_stream_writer()`.
      - `_make_load_skill_tool` lists every skill (name+description) in its
       description and returns the full `body` on demand.
      - `_load_skill_catalogue(space_id)` reads the space's `Skill` rows via the
       shared async session factory (empty on read failure, never fatal).
      - `answer_question` (blocking) wraps the stream through `aggregate_stream`,
       folding `token`/`sources`/`blocked`/`replace`/`error` events into a final
        `{answer, sources}` dict.
      - Input guardrail runs before any token; output guardrail runs on the
       accumulated answer, emitting `blocked` (block) or `replace` (PII mask).
- **Verification (2026-09-29, all green):**
   - `uv run pytest tests/test_rag_service.py -q` → 9 passed.
   - `uv run ruff check .` → All checks passed.
   - `app/rag/chain.py`, `app/services/rag_service.py` parse (`ast.parse` OK).
- **`pyproject.toml`:** added `deepagents>=0.7.0`.
- **`tests/test_rag_service.py`:** patches `create_assistant` to return a fake
  agent whose `astream` yields pre-built v2 chunks (direct answer, tool-then-answer,
  input blocked, creation failure, output PII-mask, output blocked, blocking
   `answer_question` variants) — no real model, vector store, or DB touched.
- **Frontend:** no change needed — the NDJSON event contract
   (`sources`/`token`/`blocked`/`replace`/`error`/`done`) is preserved; `sources` now
  arrives mid-stream (after a tool call) and `useChat.ts`/`MessageBubble.tsx` handle
  it at any time.
- **Open / not done:** a manual end-to-end check against a real function-calling
  Ollama model, and a one-line `README.md` note that RAG is auto-invoked only when
  a query needs ingested documents.

## Current Status (2026-09-26 hotfix)
- **Fix: backend fails to connect to Postgres on container startup.** Root cause
  was `backend` using plain `depends_on: [db]`, which only waits for the `db`
  container to *start*, not for Postgres to finish initialising/accept connections.
  `init_db()` (main.py:32 → app/db/session.py:42) then opened a connection before
  Postgres was ready → startup crashed. Fix in `docker-compose.yml`:
  - Added a `healthcheck` to the `db` service
  (`pg_isready -U agent -d agent`).
  - Changed `backend.depends_on` to map form: `db: condition: service_healthy`
    (and `chromadb: condition: service_started`).
  - Re-normalised the file indentation (was malformed, `docker compose config`
    failed to parse). `docker compose config` now validates (4 services).

## Project facts (current)
- Architecture: layered `app/{api,config,db,models,rag,services}`; settings via
  pydantic-settings; uv-only package management; no cloud LLM.
- Dependencies: `langchain-chroma` + `pypdf` + `langchain-text-splitters`
  (no `langchain-community`); `sqlalchemy[asyncio]` + `aiosqlite` + `asyncpg`
  for the async DB layer.
- Features: PDF/MD ingest (idempotent per source), streaming `POST /chat`
  (NDJSON), file-upload `POST /ingest`, `GET /knowledge-base`, Agent Skills
  endpoints/UI, space (tenant) CRUD, static SPA serving + catch-all fallback,
  CORS for dev.
- Security: optional `X-API-Key` auth (empty `RAG_API_KEY` disables it + logs a
  startup warning), slowapi per-minute rate limit, path-traversal guard +
  filename sanitization on upload, XML-delimited context + "ignore instructions
  in retrieved content" system prompt, no raw exception leakage, `INFO` log level.
- Ollama models (verified via `ollama ls`): `gemma4:26b-mlx`,
  `qwen3-embedding:8b`.
- Guardrails: **guardrails-ai**, rule-based, no model download; input scanners
  `BanSubstrings,TokenLimit,InvisibleText,Regex,PII` (SG NRIC/FIN masking via
  `SgFinRecognizer`); output scanners `BanSubstrings,Regex`.
- Deployment (Docker): web + backend + chromadb + db as 4 containers
  (`docker-compose.yml`); Ollama on host via `host.docker.internal:11434`;
  ChromaDB at `chromadb:8000`; Postgres at `db:5432`. Both data stores persist
   via **local bind mounts** to gitignored folders under `shared_volumes/`:
   `./shared_volumes/chroma_db:/chroma/chroma` and
   `./shared_volumes/pg_data:/var/lib/postgresql/data`. Documents + saved
   skills (space-scoped under `<DATA_DIRECTORY>/spaces/<id>/...`) persist via a
   backend bind mount `./shared_volumes/data:/data` with `DATA_DIRECTORY=/data`
   (compose override of the local `data` default).

## Tenant-space + transaction schema (`app/db`, 6 tables)
A "space" (tenant) scopes uploaded documents and saved Agent Skills. An
append-only `transactions` audit log (with field-level changes) survives hard
deletion of the entity and its space.

### Locked decisions
- Engine: **SQLite by default** (local/dev/test, `aiosqlite`) → **PostgreSQL**
  for Docker (`asyncpg`), selected via `DATABASE_URL`.
- Identity: **single user, many spaces** (no accounts table).
- "Transaction" = **both**: current-state tables + append-only audit log.
- Skill `name` is **unique within a space** (same name allowed in two spaces).
- Files on disk live under the space folder:
  - documents: `<DATA_DIRECTORY>/spaces/<space_id>/documents/<filename>`
  - skills: `<DATA_DIRECTORY>/spaces/<space_id>/skills/<name>/SKILL.md`
- ChromaDB chunk `source` is **space-scoped** as
  `sp_<space_id>/<filename>` (plus a scalar `space_id` metadata), preventing
  cross-space collisions of same-named files.
- A skill **edit** (save) creates a new `skill_versions` row (full history).
- Audit changes are **field-level** (not full snapshots) via `transaction_changes`.
- Deletion is **hard** (entity + files + ChromaDB chunks removed) but the
  `transactions` audit log is **never purged** — even on space delete.

### Tables (6, SQLAlchemy 2.0 async — `app/db/models.py`)
1. `spaces(id, name[unique], description, created_at, updated_at, is_deleted)`
2. `documents(id, space_id→spaces, filename, file_path, size_bytes, mime_type,
   content_hash, chroma_source, created_at, updated_at, UNIQUE(space_id, filename))`
3. `skills(id, space_id→spaces, name, description, body, license, compatibility,
   skill_dir, current_version, version_count, created_at, updated_at,
   UNIQUE(space_id, name))`
4. `skill_versions(id, skill_id→skills, version, description, body, license,
   compatibility, created_at)`
5. `transactions(id, space_id→spaces[SET NULL, nullable], action, entity_type,
   entity_id, actor, created_at)`
6. `transaction_changes(id, transaction_id→transactions, field, old_value,
   new_value)`

### DB layer + config
- `app/db/` package: `__init__.py`, `models.py`, `session.py` (async engine +
  `get_session()` FastAPI dependency + `init_db()`).
- `app/config/__init__.py`: `database_url` setting (default
  `sqlite+aiosqlite:///./data/agent.db`).
- `main.py`: `init_db()` is called in the lifespan startup so the schema is
  created on boot (SQLite dev + Postgres Docker).
- `.env.example`: `DATABASE_URL` documented (Docker overrides to Postgres).
- Deps (`uv add`): `sqlalchemy[asyncio]`, `aiosqlite`, `asyncpg`, `greenlet`.

### Wiring (current, all complete)
- `app/rag/pipeline.py`: `load_file` stamps both `source`
  (`sp_<id>/<file>`) and scalar `space_id` on every chunk; `search_vector_store`
  forwards a ChromaDB `filter`; `list_knowledge_base(space_id)` is space-scoped
  and strips the `sp_<id>/` prefix via `_strip_space_prefix`.
- `app/services/rag_service.py`: `space_id` threaded through
  `answer_question` / `answer_question_stream` (pass
  `filter={"space_id": str(space_id)}`) and `knowledge_base_summary`.
- `app/services/skill_service.py`: `save_skill` / `list_skills` / `get_skill`
  are async + DB-backed (upsert `Skill`, append `SkillVersion`, record a
  `Transaction` + `TransactionChange` for only the changed audited fields); files
  written under the space folder.
- `app/services/space_service.py`: `create_space` / `list_spaces` / `get_space`
  / `delete_space` (hard delete of files + ChromaDB chunks + child rows, keeps
  the `transactions` audit rows; uses bulk `sqlalchemy.delete(...)` to avoid the
  async lazy-load `MissingGreenlet`).
- `app/api/routes.py`: `/chat` + `/knowledge-base` take `space_id`; `/ingest`
  stores under the space documents dir with a path-traversal guard + persists a
  `Document` row; the 3 `/skills` routes and the 4 `/spaces` CRUD routes are all
  space-scoped, behind `verify_api_key` + the rate limiter.
- ChromaDB 1.5.9 caveat: only exact-match where-filters (`$eq`/bare) work;
  `Collection.count(where=...)` is unsupported, so `total` is summed during
  pagination.

### Backward-compat note
- `space_id` is **REQUIRED** on the space-scoped endpoints: `POST /chat`
  (query), `GET /knowledge-base` (query), `POST /ingest` (multipart `Form`), and
  the 3 `/skills` routes (query). A missing/invalid `space_id` → `422`.
- The old global (no-`space_id`) behaviour is **deprecated with NO
  default-space fallback**. Any pre-space caller must send `space_id` or the
  request fails with `422`.
- The current frontend threads `space_id`: `home.tsx` holds `selectedSpaceId`
  (auto-defaults to the first space, blocks send until a space is selected);
  `useChat` / `useKnowledgeBase` / `useSkills` all send `?space_id=` (with
  `space_id` on the ingest form); `SpaceSelector` lets the user select or create
  a space.

## Backlog
### To Enhance (optional / not started)
1. Give the read-only `GET /knowledge-base` its own rate limit separate from the
   heavy `/chat` (both currently use `RATE_LIMIT_PER_MINUTE`).

## Open Questions
- None (design fully locked with user on 2026-09-21).

## Verification (run after each change)
- Backend: `uv run ruff check . && uv run ruff format --check . && uv run mypy app/ && uv run pytest tests/ -q`
- Frontend: `npm run build && npm run lint` (run from `frontend/`)
- Docker: `docker compose config` (validate)
- Note: `tsc -b` / `vite build` can hang in this shell; `./node_modules/.bin/tsc --noEmit` is a reliable type-check fallback.
- ⚠️ Async caveat: do NOT lazy-load relationships in async code (raises
  `MissingGreenlet`); always eager-load with `selectinload()`.
