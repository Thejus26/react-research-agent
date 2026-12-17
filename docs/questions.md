# Multi-Hop Research Question Set

> **Note:** All fixture pages and search results in `tests/fixtures/questions/` use **made-up numbers** and synthetic text. The offline tests verify the ReAct loop, tool dispatch, and trace shape—not real-world model knowledge.

## Questions

### 1. `kerala-cities`
- **Question:** Compare the populations of the three largest cities in Kerala.
- **Why it needs several lookups:** The agent must first identify the three largest cities in Kerala, then fetch individual city pages to retrieve each city's population before comparing them.
- **Expected steps:** `search` -> `fetch` (cities overview) -> `fetch` (Thiruvananthapuram) -> `fetch` (Kochi) -> `fetch` (Kozhikode) -> `final_answer`
- **What a correct answer must contain:** All three city names (`Thiruvananthapuram`, `Kochi`, `Kozhikode`) and their fixture populations (`824,100`, `712,400`, `548,900`), ordered or compared clearly.
- **Planned failure:** None.
- **Live result:** `pass / partly / fail` | **Trace file:** `<blank>` | **Date:** `<blank>`

### 2. `older-landmark`
- **Question:** Which is older: the Valiyathura Pier or the Beypore Lighthouse, and by how many years?
- **Why it needs several lookups:** Each landmark's construction year is on a separate page, requiring a search followed by two distinct page fetches and a year subtraction.
- **Expected steps:** `search` -> `fetch` (Valiyathura Pier) -> `fetch` (Beypore Lighthouse) -> `final_answer`
- **What a correct answer must contain:** `Valiyathura Pier`, `1924`, `1961`, and `37` years.
- **Planned failure:** None.
- **Live result:** `pass / partly / fail` | **Trace file:** `<blank>` | **Date:** `<blank>`

### 3. `failure-path`
- **Question:** What is the annual rainfall recorded at the Munnar Ridge Station?
- **Why it needs several lookups:** The initial search query returns no results, forcing the agent to rephrase its query, run a second search, and fetch the resulting station page.
- **Expected steps:** `search` (no results) -> `search` (rephrased) -> `fetch` (station page) -> `final_answer`
- **What a correct answer must contain:** `Munnar Ridge Station` and `4,210 mm`.
- **Planned failure:** First `search` returns empty results (`No results found for ...`).
- **Live result:** `pass / partly / fail` | **Trace file:** `<blank>` | **Date:** `<blank>`
