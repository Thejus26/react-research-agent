# Spec S2-T4: Search API Decision

- **Task**: S2-T4 `search-api-decision` · Sprint 2 LLM Client & Tool Registry · ~1h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S1-T1 `project-environment`
- **Branch**: `feature/search-api-decision`

## Goal
Settle the open question "which search API?" from `project-overview.md`, with the reasoning written down, so the search tool (S4-T4) is not blocked. This task produces documents and a sample payload, not code.

## Deliverables
1. `context/research/search-api-choice.md` (the `/research` prompt)
2. `docs/search-api.md` (comparison and decision, with dated sources)
3. A redacted sample response saved as `tests/fixtures/search_sample.json` (used by S4-T4 and S4-T6)
4. `.env.example` and `config-loading.md` updated with the key name (or a note that no key is needed)
5. `project-overview.md` Open questions updated; the entry removed from Open Questions in `spec-roadmap.md`

## Behavior / Design Notes
- **Compare at least two candidates** on:
  - whether a key or sign-up is needed, and the free quota or price;
  - rate limits and how it signals them (status code, headers);
  - response shape: where the title, URL and snippet are, whether snippets are long enough to help;
  - terms of use for automated agent use;
  - how the key is sent (header preferred over a query string, because query strings leak into logs and error messages);
  - latency and reliability from a quick manual test.
- Candidates to evaluate (terms change often, so verify each against its own documentation and date the notes): a commercial search API with a free tier, a meta-search or answer-oriented API, and a keyless option. Do not rely on memory for quotas or prices.
- Run **one manual live request per candidate** (no key committed, no output pasted unredacted). Use the Kerala question's first lookup as the query so snippet quality is judged on the real use case.
- Choose one. Write: the choice, why, what it costs us (quota limits, terms), and what would make us switch.
- Record the endpoint, the key name (`SEARCH_API_KEY` unless the docs say otherwise) and whether it is required, so `config.py` and `tools/search.py` can use them.
- The saved sample must have any key, account id or personal data removed. It is a fixture: keep two or three results, and one extra file with an empty-result response if the API returns one.
- Use the `/research` skill. It writes documentation only and never modifies source.

## Errors
Not applicable.

## Test Scenarios (Definition of Done)
This is a document task. Done when:
1. `docs/search-api.md` compares two or more APIs on every point above, and each factual claim has a source and date.
2. One API is chosen, with reasons and risks.
3. `.env.example` and `config-loading.md` show the final variable name and whether it is required.
4. The saved sample parses as JSON and contains no secrets (checked by reading it).
5. The open-question entries are updated in `project-overview.md` and `spec-roadmap.md`.

## Subtasks
- [ ] S2-T4.1 Write the research prompt and run `/research`.
- [ ] S2-T4.2 Record the decision, the sample payload and the config changes.

## Out of Scope
Writing `tools/search.py` (S4-T4), buying a paid plan, and building a fallback between several providers.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
