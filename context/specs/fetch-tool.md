# Spec S4-T3: Fetch Tool

- **Task**: S4-T3 `fetch-tool` · Sprint 4 Research Tools · ~3h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S4-T1 `url-guard`, S4-T2 `html-to-text`, S2-T2 `tool-registry`, S1-T3 `config-loading`
- **Branch**: `feature/fetch-tool`

## Goal
The `fetch` tool: download one web page safely (guarded URL, timeout, byte cap, redirect cap) and return its cleaned, length-capped text for the model to read.

## Deliverables
1. `src/assistant/tools/fetch.py`
2. `tests/test_fetch.py`

## Key Signatures
```python
FETCH_SCHEMA = ToolSchema(
    name="fetch",
    description="Download a web page and return its readable text. Use it to read a page "
                "found with search when the snippet is not enough.",
    parameters={
        "type": "object",
        "properties": {"url": {"type": "string", "description": "Full http(s) URL of the page"}},
        "required": ["url"],
        "additionalProperties": False,
    },
)

def make_fetch_tool(
    client: httpx.Client, *, max_bytes: int, max_redirects: int, max_chars: int,
    resolver: Resolver = default_resolver,
) -> ToolFunction: ...        # returns a function fetch(url: str) -> str
```

## Behavior / Design Notes
Flow of `fetch(url)`:
1. `current = check_url(url, resolver=...)`.
2. Up to `max_redirects + 1` requests: `client.stream("GET", current, follow_redirects=False)` with headers `User-Agent: react-research-agent/0.1` and `Accept: text/html,text/plain;q=0.9`. The client's timeout (`HTTP_TIMEOUT_SECONDS`) applies to connect, read and write.
3. Status 301, 302, 303, 307, 308 with a `Location` header: `current = check_url(urljoin(current, location))`, then loop. More redirects than `max_redirects` -> `ToolExecutionError("fetch failed: too many redirects")` (this also stops redirect loops).
4. Status >= 400 -> `ToolExecutionError(f"fetch failed: HTTP {status}")`. Never `str(exc)`, because `httpx` messages can contain the URL.
5. Content type must be `text/html`, `application/xhtml+xml` or `text/plain` (missing header is treated as HTML). Anything else (`application/pdf`, images) -> `ToolExecutionError("fetch failed: unsupported content type 'application/pdf'")`. A declared `Content-Length` over `max_bytes` does not skip the download; the **stream is read up to `max_bytes` and then stopped**.
6. **Byte cap:** read chunks until `max_bytes` is reached, then close the response. The partial body is used and the output ends with a note `"[page cut at N bytes]"`, because the main content is usually early in the page.
7. Decode with the charset from the header (or `utf-8`). An unknown charset label -> `ToolExecutionError("fetch failed: unsupported text encoding")`. Undecodable bytes are replaced (U+FFFD), not fatal.
8. `text/plain` is used as is. HTML goes through `extract_text`.
9. Result: `f"Title: {title}\nURL: {current}\n\n{text}"` (title line omitted when empty), passed through `clean_text(..., max_chars)` so control and invisible characters are removed and the length is capped with a marker. The URL shown has its query string removed.
10. **Empty page** (no readable text): return `f"No readable text found at {url_without_query}."`, log a `WARNING`, and do **not** raise. The model sees this as an observation and can try another page.
- Network errors: `httpx.TimeoutException` -> `"fetch failed: timed out"`; other `httpx.HTTPError` -> `"fetch failed: could not connect"`. Chain with `from exc`.
- The shared client is created by `build_default_registry` (S4-T5) with the timeout and `follow_redirects=False`. The tool does not create its own client.
- Logging: `fetch url_host=%s url_path=%s status=%d bytes=%d duration_ms=%.0f` at INFO. Host and path only, never the query string.

## Errors
`ToolExecutionError` for: blocked URL, redirects over the cap, HTTP error, unsupported content type, timeout, connection failure, unsupported encoding. Empty page is **not** an error.

## Test Scenarios (Definition of Done)
Use `make_client` with canned routes and a fake resolver (no network).
1. A normal HTML page returns `Title:`, `URL:` and the body text; scripts are gone.
2. A `text/plain` page is returned as text; `application/pdf` raises `unsupported content type`.
3. 404 and 500 raise errors that contain the status code and not the URL query.
4. A request that times out (handler raises `httpx.ReadTimeout`) raises `timed out`; a connect error raises `could not connect`.
5. A body larger than `max_bytes` is cut, the result ends with the cut note, and the transport was not asked for more than the cap (use a generator body that counts yielded chunks).
6. A redirect chain within the cap is followed and the final page is returned; a loop (A to B to A) raises `too many redirects`.
7. A redirect to `http://169.254.169.254/` and one to `http://127.0.0.1/` raise `URL not allowed` (checked on the redirect, not only on the first URL).
8. A blocked first URL (`file:///etc/passwd`, `http://localhost`) raises before any request is sent (the transport records zero calls).
9. A declared charset of `x-unknown` raises `unsupported text encoding`; invalid UTF-8 bytes do not raise.
10. An empty page and a scripts-only page return the "No readable text found" message (no exception) and log a WARNING.
11. Output longer than `max_chars` ends with the truncation marker; control and zero-width characters in the page are gone.
12. The schema passes `check_schema`, and registering it then calling with `{}` or an extra field is rejected by the registry (`InvalidArgumentsError`).

## Subtasks
- [ ] S4-T3.1 Define the schema and the factory.
- [ ] S4-T3.2 Implement the guarded, capped download with manual redirects.
- [ ] S4-T3.3 Connect HTML conversion and text cleaning; handle the empty page.
- [ ] S4-T3.4 Write the tests.

## Out of Scope
JavaScript-rendered pages, PDFs, cookies and login, `robots.txt`, caching, retries (the model can retry by calling again), and proxies.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
