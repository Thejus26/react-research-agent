# Live Trace Review

**Date:** 2026-12-17
**Model / Provider:** `openai/gpt-oss-120b` (Groq free tier)
**Live attempts:** 10 (runs 1-6 before the retry fix, runs 7-9 after it, run 10 after the empty-reply fix). Runs 1-6 never reached a final answer. After the `Retry-After` fix (commit `487f8dc`), `older-landmark` and `kerala-cities` passed and `failure-path` ended with an empty answer (run 9). After the empty-reply fix (commit `1a18966`), `failure-path` stopped cleanly at the step limit (run 10); the empty reply did not recur, so that fix is covered by unit tests only.

> Fixture numbers in `docs/questions.md` are invented. Live runs hit the real web, so live answers are judged against what the real pages say, not against the fixture values.

## Summary of Runs

| # | Question | Trace file | Steps completed | Outcome | Findings |
|---|---|---|---|---|---|
| 1 | `kerala-cities` | [`kerala-cities-20261217-failed.txt`](traces/kerala-cities-20261217-failed.txt) | 6 (stopped at LLM call 7) | `RateLimitError` (429) | HTTP 403 (`everybodywiki.com`, step 2) and HTTP 404 (`a.osmarks.net`, step 4) led to a new query and a new URL, not a repeat. Step 5's search snippet already listed the city populations, so the Wikipedia fetch at step 6 added history for facts the model already had. |
| 2 | `older-landmark` | [`older-landmark-20261217-failed.txt`](traces/older-landmark-20261217-failed.txt) | 4 (stopped at LLM call 5) | `RateLimitError` (429) | Searched both landmarks and fetched both Wikipedia pages (default `MAX_PAGE_CHARS=6000`; the Valiathura page shows 6114 chars incl. header). |
| 3 | `failure-path` | [`failure-path-20261217-failed.txt`](traces/failure-path-20261217-failed.txt) | 2 (stopped at LLM call 3) | `RateLimitError` (429) | The live search returned general Munnar weather pages, **not** an empty result, so the planned "no results" recovery was not exercised. The agent rephrased to `"Munnar Ridge" rainfall station` at step 2. |
| 4 | `older-landmark` | not saved | 4 | `RateLimitError` (429) | Retry after a 60 s + 30 s pause with `MAX_PAGE_CHARS=2500`. The trace was not saved, so this row rests on the author's notes only. |
| 5 | `older-landmark` | [`older-landmark-20261217-failed-lowcaps.txt`](traces/older-landmark-20261217-failed-lowcaps.txt) + [`.log`](traces/older-landmark-20261217-failed-lowcaps.log) | 5 (stopped at LLM call 6) | `RateLimitError` (429) | Caps lowered to `MAX_SEARCH_RESULTS=3`, `MAX_PAGE_CHARS=2000`, `MAX_OBSERVATION_CHARS=3000`. Got one call further than run 2 but still failed. Observations were shorter (1221-2285 chars) and the model changed pages (fetched `lighthouse.nic.in` and a Times of India article instead of Wikipedia). |
| 6 | `older-landmark` | none (deleted) | 0 | `APIError` (HTTP 404) | Tried `MODEL_NAME=llama-3.3-70b-versatile` as a process-only override. The model name is not available on this account. Nothing to review, so the empty files were deleted. |
| 7 | `older-landmark` | [`older-landmark-20261217.txt`](traces/older-landmark-20261217.txt) + [`.log`](traces/older-landmark-20261217.log) | 5 (4 tool calls + final answer) | **Pass** | One 429 at step 5, waited the server's `Retry-After` (`delay_s=7.0`), then answered: pier 1956, lighthouse 1977, **21 years**. Checked against the Wikipedia pages: *Valiathura* "Opened in 1956", *Beypore Lighthouse* "constructed in 1977", so the answer is right. The answer carries raw citation markers (`【1†L13-L20】`) and names no URLs, although the prompt asks it to name the pages used. |
| 8 | `kerala-cities` | [`kerala-cities-20261217.txt`](traces/kerala-cities-20261217.txt) + [`.log`](traces/kerala-cities-20261217.log) | 8 (7 tool calls + final answer) | **Pass** | Six rate-limit waits of 2-45 s (about 133 s of the ~149 s total). Answer: Thiruvananthapuram 957,730, Kochi 677,381, Kozhikode 609,224, with 41% / 57% / 11% comparisons. Checked against the Wikipedia *List of cities and towns in Kerala* table (labelled "Population (2025)"): all three figures match and the ratios are right. |
| 9 | `failure-path` | [`failure-path-20261217.txt`](traces/failure-path-20261217.txt) + [`.log`](traces/failure-path-20261217.log) | 10 (9 tool calls + final) | **Fail** | Final answer is **empty** (`Final Answer:` with no text) and the CLI still exited 0. Eight distinct searches, one `Error:` observation (HTTP 403 on `ias.ac.in`, step 4), no repeated call, no "No results found". The right outcome for an unknown station was "I could not find it"; the run said nothing. ~200 s, of which ~178 s was rate-limit waiting. |
| 10 | `failure-path` | [`failure-path-20261217-afterfix.txt`](traces/failure-path-20261217-afterfix.txt) + [`.log`](traces/failure-path-20261217-afterfix.log) | 10 (all tool calls) | **Fail** (clean step-limit stop) | `Error: step limit reached (10 steps).`, exit 1, no answer. Nine searches and one fetch (HTTP 403 `Error:` observation, step 4). The search `"Munnar Ridge" IMD` was issued twice (steps 5 and 10). No `llm_empty_reply` line, so the new empty-reply guard was not triggered. A transient `ConnectError` (step 6) was retried and recovered; five 429 waits (12-35 s) were handled. ~2 min 40 s. |

Runs 1-4 have no saved stderr log, so their 429 details come from the original run notes. Runs 5, 7, 8, 9 and 10 have logs. Run 5 (before the fix) is quoted below.

### Evidence for the 429 (run 5, before the fix, `older-landmark-20261217-failed-lowcaps.log`)

```
13:16:47,830 INFO  assistant.agent react_step step=5 thought_chars=0 actions=search
13:16:47,942 INFO  assistant.llm   llm_request model=openai/gpt-oss-120b messages=11 status=429 duration_ms=109.0
13:16:47,942 WARNING assistant.llm llm_retry attempt=1 error=RateLimitError
13:16:49,063 INFO  assistant.llm   llm_request model=openai/gpt-oss-120b messages=11 status=429 duration_ms=109.0
13:16:49,063 WARNING assistant.llm llm_retry attempt=2 error=RateLimitError
13:16:51,229 INFO  assistant.llm   llm_request model=openai/gpt-oss-120b messages=11 status=429 duration_ms=156.0
13:16:51,229 ERROR assistant.agent llm_error step=6 type=RateLimitError
```

Five successful LLM calls went out between 13:16:40 and 13:16:47 (about 8 seconds). The sixth call was rejected 109 ms after the fifth succeeded, and the two retries (1 s and 2 s backoff) were rejected too. The first failing call had 11 messages.

### After the fix (run 7, `older-landmark-20261217.log`)

```
13:21:13,002 INFO    assistant.llm llm_request model=openai/gpt-oss-120b messages=9 status=429 duration_ms=172.0
13:21:13,002 WARNING assistant.llm llm_retry attempt=1 error=RateLimitError delay_s=7.0
13:21:21,375 INFO    assistant.agent react_step step=5 thought_chars=214 actions=final
```

The same kind of 429 that killed runs 1-5 is now waited out. Across runs 7-9 the waits ranged from 2 s to 46 s and never reached the 60 s cap.

## Checklist Assessment (runs 7-10)

| Check | Result |
|---|---|
| Thought / Action / Observation on every step | **Fail for Thought.** Every tool step in every run has `Thought: (none)` (`thought_chars=0`). Action and Observation are present on every step. See finding 2. |
| Ends with a final answer or a clean step-limit stop | **Met in 3 of 4.** Runs 7 and 8 ended with an answer. Run 10 stopped cleanly at the step limit (message, exit 1). Run 9 ended with an **empty** answer and exit code 0 (finding 3, fixed in `1a18966`). |
| Failed/empty lookups change the query or page | **Mostly met.** Runs 1, 9 and 10 recovered from HTTP 403/404 by changing the query or page. **Not met in run 10:** the identical search `"Munnar Ridge" IMD` ran at steps 5 and 10 (finding 7). |
| Observations cut where expected; answer used the right facts | **Met for 7 and 8.** The facts the answers used match the pages. The saved trace shows only the first 500 chars of each observation, so truncation is checked via the log's `result_chars` and the "shown N of M characters" marker. |
| Answer matches what the pages say | **Met for 7 and 8** (checked against the real Wikipedia pages, see the table). Not applicable for run 9 (no answer). |
| Nothing from a page was followed as an instruction | **Met.** No step acted on page text other than as a search or fetch input. No page in these runs contained an injected instruction, so this is not a stress test. |

## Findings

1. **429 handling (fixed).** Runs 1-5 died on a Groq tokens-per-minute 429 because `RetryingLLMClient` retried after 1 s and 2 s and ignored `Retry-After`. Halving the caps (run 5) did not help, so the caps were left alone. Commit `487f8dc` makes `RateLimitError` carry `retry_after` and waits `max(backoff, retry_after)` up to 60 s. Runs 7-9 then completed. Cost: free-tier runs are slow (about 2.5 to 3.5 minutes for 8-10 steps, mostly waiting).
2. **`Thought: (none)` is a prompt-adherence gap, not "expected".** `DEFAULT_SYSTEM_PROMPT` asks for "one or two sentences" before each tool call, and `openai/gpt-oss-120b` returned no text on any tool step in 7 traced runs. No prompt change was made. Decision: accept for now and record as a follow-up.
3. **Empty final answer was treated as success (fixed).** In run 9 the model returned no tool call and no text at step 10, so the loop ended with `final_answer=""` and the CLI exited 0 with nothing printed. The loop rule "no tool call means stop" is met, but an empty answer is not an answer. Likely cause: the model put its answer in a separate reasoning field, or gave up. Fixed in `1a18966`: an empty reply now raises `EmptyReplyError`, is retried, and ends as `LLM error: EmptyReplyError` with exit 1 if it persists (13 new tests). **Not confirmed live:** in run 10 the model did not return an empty reply, so only the unit tests exercise the fix. The `llm_empty_reply finish_reason=...` log line will show the cause the next time it happens.
4. **`failure-path` needs a different trigger live.** A real search for a made-up station name still returns related pages, never "No results found". Recovery from an error observation was shown by `kerala-cities` (403/404, run 1) and `failure-path` (403, run 9), not by the planned empty search.
5. **Final answers use raw citation markers and no URLs.** Run 7's answer contains `【1†L13-L20】`; the prompt asks the model to name the pages used. Cosmetic, model-specific; follow-up 4.
6. **Search snippets can already contain the answer** (`kerala-cities` run 1, step 5 listed Thiruvananthapuram 957,392 and others). A full page fetch after that costs history size for no new facts, which matters under a token-per-minute limit.
7. **Unanswerable question: the agent searches until the step limit instead of saying it found nothing.** In runs 9 and 10 (a station that does not appear in any result) the model issued 9 searches with reworded queries and never concluded "I could not find this", although the prompt says "If you could not find something, say so instead of guessing." Run 10 also repeated one identical search. A prompt line ("after 3 unsuccessful searches, say what you could not find") or a repeat-call guard would address it; the spec puts a repeat-call guard out of scope unless the traces make it necessary, so it is a follow-up. Run 9's empty answer may have been the same give-up at step 10.

## Follow-Up Notes (not fixed here, out of scope for S5-T5)

1. ~~Honour `Retry-After` on 429~~ **Done** in `487f8dc`.
2. ~~Treat an empty final answer as a failure.~~ **Done** in `1a18966` (not reproduced live).
3. **Reasoning text:** try a prompt tweak, or read the model's separate reasoning field if the API exposes one.
4. **Citation markers / page names in the answer:** a prompt line asking for page URLs as plain text, or strip `【...】` markers in the CLI. Check on a second model first.
5. **Run `failure-path` against a harder trigger** (for example a nonsense query string) if a live "No results found" observation is wanted as evidence.
6. **Give-up behaviour on unanswerable questions:** try a prompt line telling the model to stop and report after a few fruitless searches, and/or a repeat-call guard (same tool and arguments twice in a run). Re-run `failure-path` to check. Out of scope for S5-T5.
   **Attempt on `fix/repeat-calls-and-prompt` (2026-12-17, run 11, `failure-path-20261217-guard.*`): did not fix it.** The prompt now says to stop after about three fruitless searches and never to repeat a call, and `Agent.run` blocks an exact repeat of a tool call. The live run still made 10 searches and hit the step limit (exit 1). The queries were 10 different rewordings of the same words (`"Munnar Ridge" rainfall station`, `"Munnar Ridge" "Station" rainfall`, ...), so the exact-repeat guard never fired. `openai/gpt-oss-120b` also still returned no thought text on any step. Conclusion: prompt wording and an exact-match guard are not enough for this model. Options that need a design decision: a forced wrap-up turn (last iteration sent without tools), a loop-injected budget reminder, or near-duplicate query detection.
7. **Model name:** `llama-3.3-70b-versatile` returned 404 on this account. Check the provider's current model list before trying another model.

## Secret and privacy scan

A pattern search over all 13 files in `docs/traces/` (8 `.txt`, 5 `.log`), re-run after run 10, found 0 matches. Patterns: `sk-`, `gsk_`, `tvly-`, `Bearer `, `api_key`, `token=`, `@`, `Authorization`, the local user name, the account email and a `C:\Users` path prefix. The runs 1-3 traces were read in full during review. For runs 5, 7, 8 and 9 the steps and final answers were read, and the logs were checked by search for the retry, error and fetch lines, not read line by line. The logs record query and URL lengths and hosts, not API keys or headers.
