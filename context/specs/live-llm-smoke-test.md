# Spec S2-T5: Live LLM Smoke Test

- **Task**: S2-T5 `live-llm-smoke-test` · Sprint 2 LLM Client & Tool Registry · ~1h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S2-T1 `llm-client`
- **Branch**: `feature/live-llm-smoke-test`

## Goal
One opt-in test that proves the real LLM client works against the real provider. It never runs in the default `pytest -q`.

## Deliverables
1. `tests/test_live_llm.py`
2. A line in `README.md` Notes: model name, date and result of the first successful run

## Key Signatures
```python
@pytest.mark.live
def test_live_llm_returns_text() -> None: ...
```

## Behavior / Design Notes
- Marked `@pytest.mark.live`. `pyproject.toml` has `addopts = "-m 'not live'"`, so `pytest -q` deselects it. `pytest -q -m live` runs it (`code-build.md` section 3).
- Settings come from `load_settings()`, which reads `.env`. If `LLM_API_KEY` is missing, the test calls `pytest.skip("LLM_API_KEY not set")` instead of failing.
- It builds the client with `build_llm_client(settings)` and sends one tiny request, for example the user message `"Reply with one short word."`, with no tools.
- The assertion checks only that `response.text.strip()` is non-empty. It does **not** check exact wording, because model output varies.
- The network-block fixture from S1-T5 skips tests marked `live`, so this test can use the network.
- Never print or log the key, headers or the request body. Failures must show the error class and status code only.
- Optional (recommended): a second live test that sends one trivial tool schema and a prompt that asks the model to use it, and asserts that `tool_requests` has one item with the right name. This checks the riskiest part of the provider format (tool-use parsing) before S3. If it is added, keep it under the same marker.

## Errors
Not applicable. A real failure here surfaces as the `LLMError` subclass from the client, which is the point.

## Test Scenarios (Definition of Done)
1. `pytest -q` collects zero live tests and reports them as deselected.
2. `pytest -q -m live` without a key shows the test as skipped, with a clear reason.
3. `pytest -q -m live` with a real key passes.
4. Neither run prints the key (check the captured output once).

## Subtasks
- [ ] S2-T5.1 Write the live test with a skip when no key is set.
- [ ] S2-T5.2 Run it once; note the model name and date in the README notes.

## Out of Scope
Live search or fetch tests (S5-T5), cost tracking, and running live tests in CI.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
