# Multi-Hop Research Question Set

> **Note:** All fixture pages and search results in `tests/fixtures/questions/` use **made-up numbers** and synthetic text. The offline tests verify the ReAct loop, tool dispatch, and trace shape—not real-world model knowledge.

> **Live runs:** the fixture values below (for example `824,100`, `1924`, `4,210 mm`) apply to the offline tests only. Live answers are judged against what the real pages say. Live results (2026-12-17): 2 pass, 1 fail (no answer); see [`trace-review.md`](trace-review.md).

## Questions

### 1. `kerala-cities`
- **Question:** Compare the populations of the three largest cities in Kerala.
- **Why it needs several lookups:** The agent must first identify the three largest cities in Kerala, then fetch individual city pages to retrieve each city's population before comparing them.
- **Expected steps:** `search` -> `fetch` (cities overview) -> `fetch` (Thiruvananthapuram) -> `fetch` (Kochi) -> `fetch` (Kozhikode) -> `final_answer`
- **What a correct answer must contain:** All three city names (`Thiruvananthapuram`, `Kochi`, `Kozhikode`) and their fixture populations (`824,100`, `712,400`, `548,900`), ordered or compared clearly.
- **Planned failure:** None.
- **Live result:** `pass` - 8 steps, populations match the Wikipedia list (957,730 / 677,381 / 609,224); 6 rate-limit waits handled | **Trace file:** `docs/traces/kerala-cities-20261217.txt` (+ `.log`; earlier `-failed` run kept) | **Date:** `2026-12-17`

### 2. `older-landmark`
- **Question:** Which is older: the Valiyathura Pier or the Beypore Lighthouse, and by how many years?
- **Why it needs several lookups:** Each landmark's construction year is on a separate page, requiring a search followed by two distinct page fetches and a year subtraction.
- **Expected steps:** `search` -> `fetch` (Valiyathura Pier) -> `fetch` (Beypore Lighthouse) -> `final_answer`
- **What a correct answer must contain:** `Valiyathura Pier`, `1924`, `1961`, and `37` years.
- **Planned failure:** None.
- **Live result:** `pass` - pier 1956, lighthouse 1977, 21 years, matches the Wikipedia pages; answer has raw citation markers and no URLs | **Trace file:** `docs/traces/older-landmark-20261217.txt` (+ `.log`; earlier `-failed` runs kept) | **Date:** `2026-12-17`

### 3. `failure-path`
- **Question:** What is the annual rainfall recorded at the Munnar Ridge Station?
- **Why it needs several lookups:** The initial search query returns no results, forcing the agent to rephrase its query, run a second search, and fetch the resulting station page.
- **Expected steps:** `search` (no results) -> `search` (rephrased) -> `fetch` (station page) -> `final_answer`
- **What a correct answer must contain:** `Munnar Ridge Station` and `4,210 mm`.
- **Planned failure:** First `search` returns empty results (`No results found for ...`).
- **Live result:** `fail` - 2 runs, no answer either time. Run 1 ended with an **empty** final answer after 9 tool calls (fixed afterwards in `1a18966`); run 2 (after the fix) stopped cleanly at the 10-step limit. Both did one HTTP 403 `Error:` observation, never got "No results found" (the live search was never empty), and run 2 repeated one identical search | **Trace file:** `docs/traces/failure-path-20261217.txt` and `docs/traces/failure-path-20261217-afterfix.txt` (+ `.log` files; earlier `-failed` run kept) | **Date:** `2026-12-17`
