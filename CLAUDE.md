# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

This repo is a job-assessment deliverable (SCB AI Engineer test, verbal brief — no written spec): a Gmail email triage tool. The team receives 150-200 emails/day and can't read/sort them fast enough, so this tool auto-classifies each email's **category** (fixed list) and **priority** (3 levels) via Claude, then (a) applies real Gmail labels and (b) persists the result for a dashboard. Full design rationale and the list of decisions that are deliberate trade-offs (not defaults) live in `PLAN.md` — read it before making structural changes.

**Status:** implemented. Dependency set (`requirements.txt`): `langgraph`, `langchain-anthropic`, `fastapi`, `uvicorn[standard]`, `python-dotenv`, `google-api-python-client`, `google-auth-httplib2`, `google-auth-oauthlib`.

## Commands

```bash
pip install -r requirements.txt
python main.py                          # runs one sync cycle end-to-end (Gmail OAuth consent on first run)
uvicorn api:app --reload --port 8000    # dashboard at http://localhost:8000
```

`ANTHROPIC_API_KEY` must be set (via `.env`, copied from `.env.example`). `credentials.json` (Google OAuth Desktop-app client, downloaded from Google Cloud Console) must be placed at repo root before first run — this is a manual prerequisite, not something the code can generate.

## Architecture

A LangGraph `StateGraph` with 3 nodes wired sequentially, defined in `services/agents.py`, sharing one state object defined in `models/schemas.py` (`GraphState`: `emails`, `classifications`, `fetched`, `classified`, `labeled`). The flow has no branches/loops/conditionals — every run goes `START → fetch_node → classify_node → label_node → END` — LangGraph is used anyway for the same reason the sibling `../Ai-assessment-BangkokBank` project uses it: making each step's boundary explicit in code reads better than a plain function chain, even though graph semantics (branching, cycles) aren't structurally required. See `PLAN.md`'s "Key decisions" for the full reasoning, including the earlier (reverted) decision to skip LangGraph.

1. **`fetch_node`** (calls `services/gmail_client.py: fetch_new_emails()`) — pulls `is:unread` messages from the Gmail API, skips any message ID already marked processed in SQLite (`services/store.py: is_processed`), returns raw dicts (`id`, `sender`, `subject`, `snippet`, `date`) into state. No LLM involved.
2. **`classify_node`** (calls `services/classifier.py: classify_email(email)` per email) — calls Claude (`claude-haiku-4-5` via `langchain-anthropic`'s `ChatAnthropic.with_structured_output(EmailClassification)`) to pick a category from the fixed list, a priority (Urgent/Normal/Low), and a short reason.
3. **`label_node`** — loops over the classifications from state, applies real Gmail labels (`gmail_client.apply_labels`, auto-creating nested labels like `AI/Priority/Urgent` if missing) and persists the result (`store.py: save_classification`) for the dashboard to read.

`config.py` centralizes all constants (`ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `GMAIL_CREDENTIALS_PATH`, `GMAIL_TOKEN_PATH`, `GMAIL_SCOPES`, `DB_PATH`, `CATEGORIES`, `PRIORITIES`, `LABEL_PREFIX`) — no other file should hardcode these. `services/agents.py: build_graph()` is called once at module load in both `main.py` and `routers/emails.py` (not rebuilt per request), matching the BKB project's pattern.

Sync is **on-demand** via `POST /sync`, triggered by a "Sync now" button in the dashboard — there is no background worker, cron, or Gmail push/Pub-Sub subscription. That's a deliberate scope cut for an assessment-level prototype, not an oversight.

### Folder layout rationale (see `PLAN.md` for full discussion)

- `services/` mirrors the sibling BKB project's convention (business logic separate from `main.py`/`api.py`), but the specific files differ because the domain differs:
  - `gmail_client.py` replaces BKB's `retriever_tool.py` + `vector_store.py` — there is no vector store here.
  - `classifier.py` holds the single `classify_email` function that `agents.py`'s `classify_node` calls — split out from the node itself so the pure LLM call can be tested independently of graph state.
  - `agents.py` holds 3 nodes (`fetch_node`, `classify_node`, `label_node`) + `build_graph()`, one more node than BKB's 2 because "apply the Gmail label" is split out as its own step from classification.
  - `store.py` has no BKB equivalent — this project needs state that survives across runs (dedup + persisted results for the dashboard); BKB's RAG assistant answers one query at a time and needs nothing to persist.
- `models/schemas.py` holds `EmailClassification` (the structured-output shape from Claude) plus the FastAPI request/response models — no ORM-backed models, since the only persistent store is SQLite accessed directly via `sqlite3`.

## Key non-obvious design decisions (see `PLAN.md` for full rationale)

- **Web-based login instead of CLI OAuth consent** — `routers/emails.py` adds `GET /login` (redirects to Google consent), `GET /oauth2callback` (exchanges the code for a token via `gmail_client.handle_oauth_callback`, writes `token.json`), and `GET /auth/status` (used by the dashboard to show login state and enable/disable "Sync now"). Reuses the same `credentials.json` (Desktop app client) rather than provisioning a separate Web-application OAuth client — Google accepts any `http://localhost:<port>` redirect URI for Desktop-app clients. Still single-tenant: only the one Gmail account added as a Test user can complete login; this is not a multi-user app (no per-user token storage).
- **Fetch is watermarked by time, not a raw `is:unread` scan** — an untested `is:unread` query would process the entire pre-existing unread backlog on first run (real Claude cost risk, discovered during manual testing). `store.get_last_sync_at()` / `set_last_sync_at()` persist a unix-timestamp watermark in a `sync_meta` SQLite table; the very first sync ever just records "now" and fetches nothing, and every subsequent sync queries `is:unread after:{last_sync_at}` then advances the watermark. `config.MAX_EMAILS_PER_SYNC` (50) is a hard cap on top of that as a second safety net.
- **LangGraph despite a fully linear flow** — no branch/loop/conditional exists, so graph semantics aren't structurally required; kept anyway because splitting fetch/classify/label into explicit nodes reads more clearly than one long function (same trade-off BKB made).
- **No ChromaDB/sentence-transformers** — this is classification of individual emails, not retrieval over a knowledge base.
- **Priority is LLM-judged, not rule-based** — fixed signals (sender lists, keywords) don't reliably capture urgency; Claude reads subject+snippet+sender and decides in context.
- **Category is a fixed list, not LLM-invented** — keeps the Gmail label set small, predictable, and easy to evaluate.
- **SQLite via stdlib `sqlite3`, no ORM** — the only need is dedup + persisting classification results for the dashboard; no complex entities that would justify an ORM.
- **Nested Gmail labels** (`AI/Priority/Urgent`, `AI/Category/Customer`) — uses Gmail's `/`-nesting so related labels group together in the sidebar instead of appearing as flat, unrelated labels.
- **OAuth scope is `gmail.modify`, not `gmail.readonly` or full `mail.google.com`** — only reading and labeling are needed; no delete/send capability should be requested.
