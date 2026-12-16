# Spec S4-T5: Default Registry

- **Task**: S4-T5 `default-registry` · Sprint 4 Research Tools · ~1h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S4-T3 `fetch-tool`, S4-T4 `search-tool`
- **Branch**: `feature/default-registry`

## Goal
One function that builds the registry with both research tools and a shared, correctly configured HTTP client, so `cli.py` wires everything without importing any tool module.

## Deliverables
1. `src/assistant/tools/__init__.py` (`build_default_registry`)
2. `tests/test_default_registry.py`

## Key Signatures
```python
def build_default_registry(settings: Settings, *, client: httpx.Client | None = None,
                           resolver: Resolver = default_resolver) -> ToolRegistry: ...
```
`client` and `resolver` exist so tests can inject a mock transport and a fake DNS lookup (the network is blocked in tests). Real runs use the defaults.

## Behavior / Design Notes
- Creates a `ToolRegistry` and registers, in this order: `search`, then `fetch`.
- **Shared client.** If no `client` is passed, it creates `httpx.Client(timeout=settings.http_timeout_seconds, follow_redirects=False, headers={"User-Agent": "react-research-agent/0.1"})`. `follow_redirects=False` is required because `fetch` follows redirects itself and checks each target. Tests always pass their own client built on `MockTransport`. The default client lives for the whole process (a CLI run), which is acceptable; it is not closed by this function.
- Passes the limits from `settings`:
  - `fetch`: `max_bytes=settings.max_fetch_bytes`, `max_redirects=settings.max_redirects`, `max_chars=settings.max_page_chars`;
  - `search`: `api_key=settings.search_api_key`, `max_results=settings.max_search_results`.
- If the chosen search API needs a key and `settings.search_api_key` is `None`, raise `ConfigError("SEARCH_API_KEY is required for the search tool. See .env.example.")` at build time (fail fast at startup, not on the first search). If S2-T4 chooses a keyless API this check is skipped.
- This is the only place in the package that imports the tool modules together; `cli.py` imports only `build_default_registry` (`project-structure.md` section 3).
- Imports allowed: `tools.registry`, the tool modules, `config`, `models`. Not `agent` or `llm`.

## Errors
`ConfigError` for a missing required search key. Registration errors (`ValueError`) cannot happen with the built-in tools and indicate a bug.

## Test Scenarios (Definition of Done)
1. `build_default_registry(settings, client=mock_client).names() == ["search", "fetch"]`.
2. Every returned schema passes JSON Schema `check_schema`, and has `additionalProperties: false`.
3. A search call through `registry.execute("search", {"query": "x"})` reaches the mock transport; a fetch call through `registry.execute("fetch", {"url": ...})` does the same (with the fake `resolver` argument).
4. The limits from `Settings` reach the tools (set `max_results=1` and check a two-hit response is cut to one).
5. Without a client, the created client has the configured timeout and `follow_redirects` is false (inspect the attributes; do not make requests).
6. A required search key that is missing raises `ConfigError` whose message does not contain any key value.

## Subtasks
- [ ] S4-T5.1 Implement `build_default_registry`.
- [ ] S4-T5.2 Write the wiring tests.

## Out of Scope
Adding more tools, plug-in discovery, and closing the client (a later cleanup if the CLI becomes long-lived).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
