# Spec S4-T4: Search Tool

- **Task**: S4-T4 `search-tool` · Sprint 4 Research Tools · ~2.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S2-T4 `search-api-decision`, S2-T3 `text-cleaning`, S2-T2 `tool-registry`
- **Branch**: `feature/search-tool`

> The request URL and the response parser depend on the API chosen in S2-T4 (`docs/search-api.md`). Everything else is fixed here. Fill the two provider-specific places when starting this task.

## Goal
The `search` tool: send a query to the chosen search API and return a short numbered list of results (title, URL, snippet) as clean text. No hits is a normal answer, not an error.

## Deliverables
1. `src/assistant/tools/search.py`
2. `tests/test_search.py`
3. Canned JSON in `tests/fixtures/` (from the S2-T4 sample: a normal response and an empty one)

## Key Signatures
```python
SEARCH_SCHEMA = ToolSchema(
    name="search",
    description="Search the web. Returns a numbered list of results with title, URL and a short "
                "snippet. Use fetch to read a result in full.",
    parameters={
        "type": "object",
        "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 300,
                                 "description": "Search keywords"}},
        "required": ["query"],
        "additionalProperties": False,
    },
)

@dataclass(frozen=True)
class SearchHit:
    title: str
    url: str
    snippet: str

def parse_response(payload: Any) -> list[SearchHit]: ...      # provider-specific (from S2-T4)

def make_search_tool(client: httpx.Client, *, api_key: str | None,
                     max_results: int) -> ToolFunction: ...    # returns search(query: str) -> str
```

## Behavior / Design Notes
- `search(query)`:
  1. Build the request for the chosen API. The key goes in a **header** if the API allows it. If it must go in the query string, the key must never appear in any message or log (see the error rules below).
  2. Send it with the shared client (timeout from `HTTP_TIMEOUT_SECONDS`).
  3. `parse_response` turns the JSON into `SearchHit`s; keep at most `max_results` (`MAX_SEARCH_RESULTS`). Hits missing a URL are skipped.
  4. Format each hit, cleaned with `clean_text` (title up to 150 characters, snippet up to 300):
     ```
     1. <title>
        <url>
        <snippet>
     ```
  5. **No hits** (empty list): return `f"No results found for '{query}'. Try different keywords."` and log a `WARNING`. This is an observation, not an exception, so the model can rephrase (`coding-standards.md` section 4).
- Result URLs are shown as returned (the model may pass them to `fetch`, which re-checks them).
- **Error mapping** (messages are built from the status code only, never from `str(exc)` or the request URL, because both can contain the key):
  - `httpx.TimeoutException` -> `ToolExecutionError("search failed: timed out")`
  - HTTP 429 -> `ToolExecutionError("search failed: rate limited, try again later")`
  - 401/403 -> `ToolExecutionError("search failed: not authorized (check SEARCH_API_KEY)")`
  - other >= 400 -> `ToolExecutionError(f"search failed: HTTP {status}")`
  - non-JSON or unexpected shape -> `ToolExecutionError("search failed: unexpected response")`
  - other `httpx.HTTPError` -> `ToolExecutionError("search failed: could not connect")`
- A missing key when the chosen API requires one is a configuration problem and is caught at startup by `load_settings`/`build_default_registry` (S4-T5), not on each call.
- Logging: `search query_chars=%d results=%d duration_ms=%.0f` at INFO. The query text is not logged at INFO (it is user content); DEBUG may include it.
- The query is cleaned before use (control characters removed, whitespace collapsed) so odd characters do not reach the API.

## Errors
`ToolExecutionError` for all failures above. Empty results are a normal return.

## Test Scenarios (Definition of Done)
Use `make_client` with canned JSON (no network).
1. A normal response gives a numbered list with title, URL and snippet for each hit.
2. More hits than `max_results` are cut to `max_results`.
3. Hits without a URL are skipped; missing snippets are tolerated.
4. An empty result list returns the "No results found" text (no exception) and logs a WARNING.
5. Titles and snippets with control characters, zero-width characters or very long text come out cleaned and capped.
6. Timeout, 429, 401, 500, a non-JSON body and a connection error each raise `ToolExecutionError` with the messages above.
7. The API key does not appear in any exception message or log record, including when the key is sent in the query string (assert on `caplog` and `str(exc)`).
8. The request carries the query and the key in the places the chosen API expects (inspect the recorded `httpx.Request`).
9. The schema is valid; an empty query or one over 300 characters is rejected by the registry before the tool runs.

## Subtasks
- [ ] S4-T4.1 Define the schema and the response parser for the chosen API.
- [ ] S4-T4.2 Implement the call with timeout and error mapping.
- [ ] S4-T4.3 Write the tests with canned JSON.

## Out of Scope
Pagination, filters (date, language, site), image or news search, result caching, and fallback to a second provider.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D1 | A missing key is caught at startup (S4-T5), not on each call | `make_search_tool` still builds with `api_key=None`; the returned `search` raises `ToolExecutionError("search failed: SEARCH_API_KEY is not set")` before any request | `docs/search-api.md` section 3 says S4-T4 raises a clear error when the key is missing. Startup validation stays in S4-T5, so both hold |
| D2 | Query cleaned before use | A query that is empty after cleaning (spaces, zero-width or control characters only) raises `ToolExecutionError("search failed: query is empty")` and sends no request | The schema's `minLength: 1` accepts such queries; sending them wastes an API credit and gives an opaque HTTP 400 |
| D3 | Hits cleaned with `clean_text` | Titles and snippets are also flattened to one line, and hits whose URL has whitespace, control or format characters or is over 2000 characters are skipped | `clean_text` keeps newlines, so an untrusted snippet could forge extra numbered entries. Non-dict items in `results` are skipped instead of failing the whole response |
| D4 | (not specified) | `make_search_tool` raises `ValueError` when `max_results < 1` | `0` returned a misleading "No results found" and a negative value silently dropped hits |
