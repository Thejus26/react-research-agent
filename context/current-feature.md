# Current Feature: url-guard

## Status
In Progress

## Goals
Spec: `context/specs/url-guard.md` (S4-T1, Sprint 4, ~2 h). Branch: `feature/url-guard`. Depends on S1-T2 `error-hierarchy` (done).

A single function that decides whether a model-supplied URL may be fetched, so `fetch` cannot be used for SSRF (local files, internal services, cloud metadata).

### Deliverables
1. `src/assistant/tools/_urlguard.py`
2. `tests/test_urlguard.py`

### Key Signatures
```python
Resolver = Callable[[str], Sequence[str]]   # host name -> list of IP address strings

def default_resolver(host: str) -> list[str]: ...   # socket.getaddrinfo, all addresses

def check_url(url: str, *, resolver: Resolver = default_resolver) -> str: ...
# returns the normalized URL (fragment removed, host not rewritten); raises ToolExecutionError otherwise
```

### Rejections (message `"URL not allowed: <reason>"`)
1. Scheme other than `http`/`https` (`file:`, `ftp:`, `gopher:`, `data:`, `javascript:`, empty, missing).
2. Credentials in the URL (`user:pass@host`).
3. No host, or a host that cannot be parsed.
4. Blocked address: every resolved address must be public (`ipaddress`, `is_global`). Reject loopback, private (RFC 1918, unique-local), link-local (incl. `169.254.169.254`), multicast, reserved, unspecified, CGNAT `100.64.0.0/10`. IP literals are used directly in any spelling (`127.1`, `0x7f000001`, `2130706433`, `[::1]`, `[::ffff:127.0.0.1]`).
5. `localhost`, `*.localhost`, `*.local`, `*.internal` are rejected before resolving (resolver not called).
6. Resolution failure or empty result -> `"URL not allowed: host could not be resolved"`.
7. URL longer than 2048 characters, or empty string.

### Test Scenarios (Definition of Done)
Use a fake resolver (dict host -> addresses); never real DNS.
1. Allowed: `https://example.com/page?q=1` (public address) returns the URL with the fragment removed; `http://` is allowed too.
2. Schemes: `file:///etc/passwd`, `ftp://x`, `javascript:alert(1)`, `data:text/html,x` and a no-scheme URL are rejected.
3. Credentials: `https://user:pw@example.com` is rejected.
4. Literals rejected: `127.0.0.1`, `127.1`, `2130706433`, `0x7f000001`, `[::1]`, `0.0.0.0`, `169.254.169.254/latest/meta-data/`, `10.0.0.5`, `192.168.1.1`, `172.16.0.1`, `100.64.0.1`, `[::ffff:127.0.0.1]`.
5. `http://localhost` and `http://something.internal` are rejected without calling the resolver.
6. A name resolving to a public **and** a private address is rejected.
7. A name resolving to nothing, or whose resolver raises, is rejected with "could not be resolved".
8. Over-long URLs and empty strings are rejected.
9. No error message contains the query string of the rejected URL.

### Subtasks
- [ ] S4-T1.1 Implement scheme, credential and host checks.
- [ ] S4-T1.2 Resolve host names and check every resulting address.
- [ ] S4-T1.3 Write the hostile-URL tests.

## Notes
- **Errors**: `ToolExecutionError` (subclass of `ToolError`, `src/assistant/errors.py:23`) for every rejection. At the dispatch boundary the registry/agent turns it into the observation `Error: URL not allowed: ...`. The message never contains the full URL (it may carry tokens), only the reason and, for blocked addresses, the category. Chain the cause (`raise ... from exc`) when the resolver raises.
- **Imports**: `assistant.errors` and the standard library only (`ipaddress`, `socket`, `urllib.parse`, `collections.abc`). No `httpx`, no `models`, no other `tools` modules.
- **Redirects**: `fetch` (S4-T3) calls `check_url` again for every `Location` target, so keep the function pure and reusable.
- **Testing**: the autouse network-block fixture in `tests/conftest.py` blocks `socket.getaddrinfo`, so tests must inject a resolver. Literal IPs must not call the resolver.
- **Known limit** (document in the module docstring and note for the README lessons): DNS rebinding. The name is resolved here and again by `httpx` on connect, and pinning the connection to the checked IP is out of scope. Mitigations: public pages only, redirects re-checked, byte and time caps.
- **Out of scope**: connection pinning, per-domain allow-lists, `robots.txt`, rate limiting.
- **Standards**: type hints everywhere, docstrings on public items, ruff line length 100, `mypy src`, no `print`, no bare `except`.
- **Next after this**: `html-to-text` (S4-T2), then `fetch-tool` (S4-T3).
- **Deviations**: fill in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **live-llm-smoke-test** (2026-12-16): Added opt-in `@pytest.mark.live` smoke tests (`test_live_llm_returns_text`, `test_live_llm_returns_tool_request`) in `tests/test_live_llm.py`, verified live run against `openai/gpt-oss-120b` (2 passed), and recorded the run in `README.md`; all 4 quality gates passing (299 tests).
- **search-api-decision** (2026-12-16): Chose Tavily Search API in `docs/search-api.md`, added `context/research/search-api-choice.md`, `tests/fixtures/search_sample.json` & `search_empty.json`, and updated `.env.example`, `config-loading.md`, `project-overview.md`, and `spec-roadmap.md`; all 4 quality gates passing (297 tests).
- **text-cleaning** (2026-12-16): Added `clean_text` and `truncation_marker` in `src/assistant/tools/_text.py` and `tests/test_text.py` (14 tests); all 4 quality gates passing (297 tests).
- **loop-logging** (2026-12-16): Added structured `tool_call` logging and `_summarize_arguments` in `src/assistant/tools/registry.py`, `react_step` / `react_thought` / `llm_error` logging in `src/assistant/agent.py`, and `tests/test_logging.py`; all 4 quality gates passing (244 tests).
- **reasoning-trace** (2026-12-16): Added `Agent.trace`, per-step `TraceStep` recording in `src/assistant/agent.py`, `MaxIterationsError.trace` attachment, and `tests/test_agent_trace.py`; all 4 quality gates passing (228 tests).
