# Current Feature: question-set

## Status
In Progress

## Goals
Spec: `context/specs/question-set.md` (S5-T4, branch `feature/question-set`). Depends on `loop-e2e-tests` and `research-system-prompt` (both done).

A small documented set of 3-5 multi-hop questions, each replayed offline with a scripted `FakeLLM` and canned search/page routes, so each question's expected trace shape is checked on every `pytest -q` run.

### Deliverables
1. `docs/questions.md` - at the top, state that fixture pages use made-up numbers and the tests check the loop, tools and trace, not model knowledge. Per question: slug, question text, why it needs several lookups, expected steps (search -> fetch -> ...), what a correct answer must contain, planned failure, and a "live result: pass / partly / fail, trace file, date" field (left blank; filled by S5-T5).
2. `tests/test_questions.py` - one parametrized test over all cases; module docstring repeats the made-up-numbers note.
3. `tests/fixtures/questions/<slug>/` - canned search JSON (Tavily shape, see `tests/fixtures/search_ok.json`) and HTML pages per question.

### Questions (confirm or replace in S5-T4.1)
1. `kerala-cities` - "Compare the populations of the three largest cities in Kerala." (search cities -> search/fetch a population per city -> compare)
2. `older-landmark` - two-fact comparison, one fact from each of two pages (which landmark is older, by how many years): search -> fetch A -> fetch B -> answer.
3. `failure-path` - first search returns no results (or a page 404s), the agent rephrases or picks another page, then answers. Must hit an `Error:` or "No results found" observation.

### Key Signatures
```python
# tests/test_questions.py
@dataclass(frozen=True)
class QuestionCase:
    slug: str
    question: str
    llm_script: list[LLMResponse]
    routes: dict[tuple[str, str], Route]
    expected_actions: list[str]            # tool names in order, e.g. ["search", "fetch", "search"]
    expected_answer_contains: list[str]
    expects_error_observation: bool = False

# existing helpers (tests/fakes.py)
FakeLLM(script: Iterable[LLMResponse | Exception])           # .calls records each send()
tool_call(name, arguments, *, thought="", call_id=None) -> LLMResponse
tool_calls(*requests, thought="") -> LLMResponse
final_answer(text: str) -> LLMResponse
assert_history_valid(messages) -> None
Route = httpx.Response | Callable[[httpx.Request], httpx.Response]
make_client(routes: Mapping[tuple[str, str], Route], **kwargs) -> httpx.Client
# unmatched request -> AssertionError("unexpected request: METHOD url")

# src
build_default_registry(settings: Settings, *, client: httpx.Client | None = None, resolver=...) -> ToolRegistry
Agent(llm, registry, *, max_iterations, max_observation_chars); Agent.run(user_input: str) -> str
Agent.trace -> tuple[TraceStep, ...]; Agent.history
TraceStep(index, thought, actions, observations, final_answer); .is_final
ToolResult(tool_call_id, name, content, is_error=False)
```
Reuse the setup pattern from `tests/test_agent_research.py` (`_settings`, `_fake_resolver`, `_research_agent`, `SEARCH_URL = "https://api.tavily.com/search"`, `Settings(llm_api_key=..., model_name=..., search_api_key=...)`). Do not import private helpers across test modules; copy the few lines needed, or move them to `tests/fakes.py` only if two modules need them.

### Tool Schema
Existing tools, unchanged: `search {"query": str}` (Tavily POST; no hits -> "No results found for '<q>'. Try different keywords."), `fetch {"url": str}` (GET; HTTP >= 400 -> `ToolExecutionError("fetch failed: HTTP <status>")`, surfaced as an `Error: ...` observation).

### Errors
None new. A 404 page reaches the model as an `Error:` observation via the dispatch boundary; an empty search is a normal observation, not an error.

### Test Scenarios (Definition of Done)
1. `docs/questions.md` has >= 3 questions, includes the Kerala one, has all fields above, and at least one failure-path question.
2. One parametrized test over all cases; each passes offline.
3. Per case assert: action names of `trace[:-1]` equal `expected_actions` and `trace[-1].is_final`; answer contains each `expected_answer_contains`; an error or empty observation is present exactly when `expects_error_observation` (error = `is_error` or content starting `Error:`; empty = content starting `No results found`); `assert_history_valid(agent.history)`; no `MaxIterationsError`.
4. The failure-path case contains an error/empty observation and still ends with a final answer.
5. Manual check, not a test: remove one canned route and confirm the case fails with "unexpected request".
6. Passes in default `pytest -q` with no network and no key.

## Notes
- Subtasks: S5-T4.1 choose questions and write `docs/questions.md`; S5-T4.2 create fixtures; S5-T4.3 write replay tests.
- Import direction: tests import `assistant.*` and `tests.fakes`; no production code changes expected.
- Boundaries: offline only (network-block fixture is active; no `live` marker). Use `settings.max_iterations` and `settings.max_observation_chars` defaults; fixture pages stay small, under the byte and char caps.
- Fixture numbers are invented, not real facts. Do not use real figures.
- Keep the set at 3-5 questions. Out of scope: answer-quality scoring, second-model grading, a large benchmark; live runs are S5-T5.
- After implementation, fill the Deviations table in `context/specs/question-set.md`.
- Quality gates (all via `.venv`): `-m pytest -q`, `-m ruff check .`, `-m ruff format --check .`, `-m mypy src`.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **cli** (2026-12-17): Added `src/assistant/cli.py`, `src/assistant/__main__.py`, and 10 offline tests in `tests/test_cli.py` (single-question and interactive modes, `--trace`, `--save-trace`, `-v`/`-vv`, exit codes, secret-safe error formatting); all 4 quality gates passing (586 tests).
- **trace-rendering** (2026-12-17): Added `render_trace`, `trace_to_json`, and `save_trace` in `src/assistant/trace.py` (importing only `assistant.models` and stdlib) plus 11 offline tests in `tests/test_trace.py`; all 4 quality gates passing (535 tests).
- **research-system-prompt** (2026-12-17): Replaced `DEFAULT_SYSTEM_PROMPT` in `src/assistant/agent.py` with the 7-point ReAct research prompt and added 5 offline tests in `tests/test_agent_prompt.py`; all 4 quality gates passing (524 tests).
- **loop-e2e-tests** (2026-12-17): Added 11 offline end-to-end ReAct loop test scenarios (13 cases) in `tests/test_agent_research.py` with canned Tavily search JSON and HTML page fixtures using `build_default_registry`, `FakeLLM`, and `make_client`; all 4 quality gates passing (518 tests).
- **default-registry** (2026-12-17): Added `build_default_registry` in `src/assistant/tools/__init__.py` wiring `search` and `fetch` with a shared `httpx.Client` and fail-fast `ConfigError` on missing `SEARCH_API_KEY`, plus 6 offline tests in `tests/test_default_registry.py`; all 4 quality gates passing (499 tests).
- **search-tool** (2026-12-17): Added `SEARCH_SCHEMA`, `SearchHit`, `parse_response`, and `make_search_tool` in `src/assistant/tools/search.py` (Tavily Search API) and offline tests in `tests/test_search.py`; all 4 quality gates passing (466 tests).
