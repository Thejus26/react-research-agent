# Spec S5-T4: Question Set

- **Task**: S5-T4 `question-set` · Sprint 5 CLI, Questions & Delivery · ~2.5h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S4-T6 `loop-e2e-tests`, S5-T1 `research-system-prompt`
- **Branch**: `feature/question-set`

## Goal
A small, documented set of multi-hop test questions, each replayed offline with scripted fakes, so the expected trace shape of each question is checked on every test run. This is the "small set of multi-hop test questions" deliverable.

## Deliverables
1. `docs/questions.md`
2. `tests/test_questions.py`
3. Fixtures under `tests/fixtures/questions/<slug>/` (canned search JSON and HTML pages)

## Key Signatures
```python
@dataclass(frozen=True)
class QuestionCase:
    slug: str
    question: str
    llm_script: list[LLMResponse]           # what a sensible model would do, step by step
    routes: dict[tuple[str, str], Route]    # canned search and page responses
    expected_actions: list[str]             # tool names in order, e.g. ["search", "fetch", "search"]
    expected_answer_contains: list[str]
    expects_error_observation: bool = False
```

## Behavior / Design Notes
- **At least 3 questions**, in `docs/questions.md`, each with: id/slug, the question text, why it needs several lookups, the expected steps (search -> fetch -> ...), what a correct answer must contain, and any planned failure. Candidates (confirm or replace in S5-T4.1):
  1. **Kerala (from `project-overview.md`):** "Compare the populations of the three largest cities in Kerala." Needs: find the three cities, then a population for each, then compare.
  2. **Two-fact comparison:** a question that needs one fact from each of two different pages (for example which of two landmarks is older, and by how many years).
  3. **Failure-path question:** one where the first search returns nothing useful or a page 404s, so the agent must rephrase or pick another page. This question must hit an `Error:` or "No results found" observation.
- **Replay tests are mechanical.** The scripted LLM plays a sensible model. The fixture pages use **made-up numbers** (they are not real facts), so the tests check the loop, the tools and the trace, never the model's knowledge. Say so at the top of `docs/questions.md` and in the test module docstring.
- Each case is parametrized in one test: build the agent with `FakeLLM(case.llm_script)` and `build_default_registry(settings, client=make_client(case.routes))`; run the question; assert:
  - the trace's action names equal `expected_actions`, then a final step;
  - the answer contains each `expected_answer_contains` string;
  - an error or empty observation is present exactly when `expects_error_observation`;
  - the history is valid and no step limit was hit.
- **Real behavior is checked later, live, in S5-T5.** Keep a field in `docs/questions.md` for each question: "live result: pass / partly / fail, trace file, date".
- Keep the whole set small (3 to 5 questions). More questions mean more fixtures to maintain.

## Errors
Not applicable.

## Test Scenarios (Definition of Done)
1. `docs/questions.md` has at least three questions, including the Kerala one, with all fields above, and at least one failure-path question.
2. `tests/test_questions.py` has one parametrized test over all cases, and each case passes offline.
3. The failure-path case contains an error or empty observation and still ends with a final answer.
4. Removing one canned route makes its case fail with the "unexpected request" assertion (checked once by hand, not as a test).
5. The tests pass in the default `pytest -q` run with no network and no key.

## Subtasks
- [ ] S5-T4.1 Choose the questions and note the expected steps in `docs/questions.md`.
- [ ] S5-T4.2 Create the scripted fixtures.
- [ ] S5-T4.3 Write the replay tests.

## Out of Scope
Answer-quality scoring, automatic grading with a second model, and a large benchmark.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
