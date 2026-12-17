# 02. ReAct-style research agent

**Level:** Beginner

## Goal
Give the agent search and fetch tools and have it answer questions that need several lookups (e.g. "Compare the populations of the three largest cities in Kerala").

## You'll learn
Reasoning traces, stopping conditions, handling tool errors.

## Setup
Requires Python 3.10+.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env   # then put your real keys in .env (never commit it)
```

Run quality gates:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy src
```

Environment variables in `.env` (names only; see `.env.example` for placeholders):
- Required: `LLM_API_KEY`, `MODEL_NAME`, `SEARCH_API_KEY` (Tavily; needed for live search)
- Optional limits: `MAX_ITERATIONS`, `MAX_OBSERVATION_CHARS`, `MAX_PAGE_CHARS`, `MAX_FETCH_BYTES`, `MAX_REDIRECTS`, `MAX_SEARCH_RESULTS`, `LLM_TIMEOUT_SECONDS`, `HTTP_TIMEOUT_SECONDS`

## Usage
Single question or interactive mode:
```powershell
.\.venv\Scripts\python.exe -m assistant "Compare the populations of the three largest cities in Kerala"
.\.venv\Scripts\python.exe -m assistant
```

Useful flags:
- `--trace`: print the full `Thought -> Action -> Observation` trace after the answer.
- `--save-trace <path>`: write the trace to a text or JSON file.
- `-v` / `-vv`: enable `INFO` / `DEBUG` logging (one line per step, tool name, args summary, latency).

## Notes: what failed / what I learned
- **Reasoning traces:** Every live run with `openai/gpt-oss-120b` logged `Thought: (none)` on every tool step, even though the system prompt asks for reasoning before each call. Reading the traces still caught two real bugs: the 429 backoff gap and the empty-answer bug.
- **Stopping conditions:** Across the live runs, outcomes were: final answer (`older-landmark`, `kerala-cities`), empty answer (run 9, fixed), step limit at `MAX_ITERATIONS=10` (`failure-path` after the fix), and 5 earlier runs (1-5) that died on `RateLimitError` (429) before the backoff fix (run 6 was a wrong model name, HTTP 404). `MAX_ITERATIONS` was left at 10; halving observation caps in run 5 did not prevent 429s.
- **Handling tool errors:** HTTP 403 and 404 on `fetch` were handled as observations and the model recovered by changing the query or picking another page; one transient `ConnectError` was retried. The planned empty-search case never occurred live, and blocked URLs / oversized-page truncation were only exercised in offline tests.
- **Two production fixes found by live runs:**
  - `Retry-After` header support on HTTP 429 (`487f8dc`).
  - `EmptyReplyError` when the model returns an empty reply (`1a18966`, not reproduced live).
- **Search API choice and limits:** Uses Tavily (`docs/search-api.md`), with `MAX_PAGE_CHARS=6000`, `MAX_OBSERVATION_CHARS=8000`, and `MAX_FETCH_BYTES=1_000_000`. Live runs showed these caps were not the bottleneck.
- **Prompt-injection and SSRF defences (and known gaps):** Fetched pages stay in the `tool` role and are never executed; `fetch` restricts schemes to `http`/`https`, blocks credentials, loopback, private, link-local, and cloud-metadata hosts, and re-checks redirects. Known gaps: DNS rebinding is not prevented, and hidden `display:none` HTML text is still kept.
- **What to do differently:** Add explicit give-up guidance for unanswerable questions, a repeat-call guard when the same tool+args loop, stronger prompting for non-empty `Thought` text, and inline citation markers.
- **Trace artifacts:** See [docs/trace-review.md](docs/trace-review.md) and [docs/traces/](docs/traces/).
- **Fresh-clone check (2026-12-17, commit `38022d7`):** `git clone` into an empty folder outside the project, `python -m venv .venv`, then `pip install -r requirements.txt`, `pip install -r requirements-dev.txt` and `pip install -e .` through `.\.venv\Scripts\python.exe -m`. Result: `pytest -q` 614 passed (2 live deselected), `ruff check .` clean, `ruff format --check .` 45 files formatted, `mypy src` no issues in 17 files, and `python -m assistant --help` works. `git ls-files` (125 files) has no `.env`, `.venv/`, caches, `graphify-out/` or key-like strings (`gsk_`, `tvly-`, `sk-`, `Bearer`); `.env.example` is tracked. The check folder was deleted afterwards.
- 2026-12-16: First live LLM smoke test (`pytest -q -m live`) against `openai/gpt-oss-120b` passed (2 passed: text response and tool-use request).
- Live tests: do not run `pytest -m live` with `-l` / `--showlocals`. A failure inside the client would print its locals, including the `Authorization` header and request body.

