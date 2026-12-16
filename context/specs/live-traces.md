# Spec S5-T5: Live Traces

- **Task**: S5-T5 `live-traces` · Sprint 5 CLI, Questions & Delivery · ~3h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S5-T3 `cli`, S5-T4 `question-set`
- **Branch**: `feature/live-traces`

## Goal
Run the real agent (real LLM, real search API, real websites) on every question in the set, read the traces critically, save them under `docs/traces/`, and write down what failed. This is where the caps and the prompt get tuned.

## Deliverables
1. `docs/traces/<slug>-<YYYYMMDD>.txt` (and `.json` if useful), one per question run, including at least one imperfect run
2. `docs/trace-review.md`: a table of runs and the findings
3. `tests/test_live_questions.py` (optional): a `@pytest.mark.live` test that runs one question end to end and asserts only the structure (a trace ending in a final answer, no step-limit error)
4. Small fixes found during review (prompt wording, cap values in `config.py`), each as its own commit

## Behavior / Design Notes
- **How to run** (PowerShell, from the project root, with a real `.env`):
  `.\.venv\Scripts\python.exe -m assistant "<question>" --trace --save-trace docs\traces\<slug>-<date>.txt -v`
  Run each question at least once. Run a question again if the first run was cut short by an outage.
- **Review checklist for each trace** (from `code-build.md` section 4):
  - Every step has a Thought, an Action and an Observation (flag steps with `Thought: (none)`).
  - The run ends with a final answer or a clean step-limit stop.
  - Failed or empty lookups led to a changed query or page, not to the same call repeated.
  - Observations were cut where expected, and the answer still used the right facts.
  - The answer matches what the pages say (open the pages and check the numbers).
  - Nothing in the trace looks like an instruction from a page being followed.
- **Tuning knobs** (change only with evidence from a trace, and record it): `MAX_ITERATIONS`, `MAX_PAGE_CHARS`, `MAX_OBSERVATION_CHARS`, `MAX_FETCH_BYTES`, the prompt wording. These answer the Open Question "how to limit page content passed to the model".
- **Secret and privacy check before committing a trace** (PowerShell, no Python needed): search the `docs/traces/` files for the key values in `.env` (use the actual values only on your machine; do not paste them into notes), and for patterns such as `sk-`, `Bearer `, `api_key`, `token=`. Open each file once. Delete or redact anything personal. The repo is public.
- Traces are evidence for the README lessons, so keep the bad ones too. Name them clearly (`-failed`, `-step-limit`).
- Cost and quota: live runs spend real quota. Set `MAX_ITERATIONS` low while experimenting. Note the count of runs.
- Do **not** fix everything here. Small prompt or config fixes are done in this task. Larger problems (a repeat-call guard, smarter extraction) become follow-up notes in `docs/trace-review.md` and the README, not new scope.

## Errors
Not applicable (manual task). A real `LLMError` or an empty search quota is itself a finding to record.

## Test Scenarios (Definition of Done)
1. Every question in `docs/questions.md` has at least one saved live trace file, and its "live result" field is filled in.
2. `docs/trace-review.md` lists each run with: question, steps used, outcome, and what was wrong or surprising.
3. Each saved trace passes the review checklist, or its failure is explained in the review table.
4. The secret scan finds nothing in `docs/traces/`; each file has been opened once.
5. Any config or prompt change made because of a trace is committed separately and names the trace that motivated it.
6. If the optional live test exists, `pytest -q` still deselects it and `pytest -q -m live` runs it.

## Subtasks
- [ ] S5-T5.1 Run each question and save the trace.
- [ ] S5-T5.2 Review the traces against the checklist.
- [ ] S5-T5.3 Scan the traces for secrets and personal data.
- [ ] S5-T5.4 List the failures, fix the small ones, and note follow-ups for the rest.

## Out of Scope
Automated grading, large benchmarks, new tools, memory or planning, and a repeat-call guard (unless the traces make it clearly necessary, and then only as a recorded follow-up).

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
