# Search API Decision

**Decision:** **Tavily Search API** (`POST https://api.tavily.com/search`)  
**Date:** 2026-12-16  
**Status:** Accepted (unblocks S4-T4 `search-tool`)

How to read this document: every fact carries a source tag such as `[T1]`, resolved in section 5 to the exact page and the date it was read (all 2026-12-16). "Not stated" means the pages read do not say. **No live request was made** (no key was available), so response times are not measured and the fixtures are built from the documented schema.

---

## 1. Candidates Compared

| Criterion | Tavily Search API | Brave Search API | DuckDuckGo (keyless) |
|---|---|---|---|
| **Sign-up / key** | Key required (`tvly-...`). Free "Researcher" plan: "No credit card required" [T1] | Key required. "A credit card is required to subscribe" [B2]. FAQ: "To prevent abuse. Brave uses prepaid credits, not subscriptions" [B1]. Whether a card is needed to claim the free credit: not stated | Not researched in this task |
| **Free quota / price** | 1,000 API credits per month free [T1]. `basic` search = 1 credit, `advanced` = 2 [T2]. Pay as you go: $0.008 per credit [T1] | "Free credits: $5 every month" per plan, including Search [B2]. The marketing page says "Up to $20 in free calls every month", which is the headline across four plans (our inference; the pages do not say so) [B1]. Search price: $5.00 per 1,000 requests [B2]. Whether the monthly credit rolls over: not stated. Service credits expire after one year or on account closure [B6 s2.6] | Not researched in this task |
| **Rate limits and signalling** | 100 requests per minute on the free Researcher plan; over the limit the API returns `429 Too Many Requests`, and `Retry-After` gives seconds to wait "if present" [T3]. The Search spec also lists plan-limit statuses 432 and 433, and 434 for flex-tier capacity [T2, T3] | Search plan capacity: 50 requests per second [B2], enforced on a 1-second sliding window; over the limit returns `429` with `error.code` `RATE_LIMITED`. Monthly quota exhaustion returns `429 QUOTA_LIMITED`; credit exhaustion returns `402`. Headers: `X-RateLimit-Limit`, `X-RateLimit-Policy`, `X-RateLimit-Remaining`, `X-RateLimit-Reset` (comma-separated, per-second then monthly). "The API does not send a `Retry-After` header." [B4] | Not researched in this task |
| **Response shape** | JSON: `results[]` with `title`, `url`, `content`, `score`, plus optional `raw_content`; top level `query`, `answer` (only when `include_answer` is requested), `images`, `response_time`, `usage`, `request_id` [T2] | JSON: `web.results[]` with `title`, `url`, `description`, optional `extra_snippets`; `query.more_results_available` signals paging [B3]. The full response schema was not read | Not researched in this task |
| **Terms for automated use** | Acceptable Use Policy s2 prohibits accessing the services "by automated means, except as expressly permitted by the Services or in writing by Tavily" [T4]. Terms s3.2(viii) prohibits robots and data extraction "provided, that reasonable use of Tavily APIs in accordance with this Agreement will not constitute a violation" [T5]. The rest of the Terms (storage and caching of results, third-party use) was not read in full | Terms of Use (updated 1 Sep 2026): results may be used "with the Customer Applications" (s3(a)(ii)). Prohibited: storing or caching results "other than transient storage required for operation" (s3(b)(i)); training or improving AI models with results (s3(b)(xiii)); redistributing them (s3(b)(xii)); keeping them after termination (s3(b)(xiv)). The FAQ says storing results is allowed "with a custom plan" [B1, B5]. Brave also says Web Search results are "intended for human consumption" and recommends its separate LLM Context endpoint for agents [B3] | Not researched in this task |
| **Key transport** | `Authorization: Bearer <key>` header [T2] | `X-Subscription-Token` header [B3] | Not applicable |
| **Latency / reliability** | Not measured | Not measured | Not measured |

---

## 2. Decision and Rationale

We choose **Tavily Search API**:
1. **No credit card to start:** the free Researcher plan gives 1,000 credits per month with no card [T1]. Brave requires a card to subscribe [B2].
2. **Content snippet per result:** each result has a `content` field alongside `title` and `url` [T2]. If those snippets are rich enough, `fetch` calls on multi-hop questions (for example the Kerala population question) may be reduced, but snippet quality is not measured here.
3. **Key stays out of URLs:** the key goes in an `Authorization: Bearer` header [T2], so it cannot leak through a logged URL. `429` responses may carry `Retry-After` [T3].
4. **Simple response:** a top-level `results` array with `title`, `url` and `content` maps directly onto the search tool's result list.

### Costs and risks
- **Quota:** 1,000 credits per month on the free plan; a `basic` search costs 1 credit [T1, T2]. Beyond that, pay as you go at $0.008 per credit [T1].
- **Required key:** running the live agent needs `SEARCH_API_KEY`. Tests stay offline with `httpx.MockTransport` and the fixtures in `tests/fixtures/`.
- **Privacy:** every query is sent to a third party. The search tool must never put secrets or personal data in a query.
- **Stored results (open):** S5-T5 saves live traces under `docs/traces/`, and traces include search results. Brave's terms forbid storing results beyond transient use [B5 s3(b)(i)]. Tavily's terms on storing results were **not read in full**; read them before S5-T5 saves live traces.
- **Unmeasured:** latency and snippet quality on the real question have not been tested. Do this once during S4-T4 or S5-T5 with a real key.

### What would make us switch
- Tavily removes or sharply reduces the card-free free tier, its terms turn out to forbid storing results for our traces, or snippet quality is poor in the live run.
- **Brave is not a drop-in replacement.** It uses a different endpoint (`GET` or `POST https://api.search.brave.com/res/v1/web/search`), a different header (`X-Subscription-Token`), a different response (`web.results[].description`), no `Retry-After`, and a different recommended endpoint for agents (`/res/v1/llm/context`, response format not researched) [B3, B4]. Switching means rewriting `tools/search.py` and its fixtures.

---

## 3. Integration Facts for S4-T4 (`tools/search.py`)

- **Endpoint:** `https://api.tavily.com/search`, method `POST` [T2].
- **Request headers:** `Content-Type: application/json`, `Authorization: Bearer <SEARCH_API_KEY>` [T2].
- **Request body:**
  ```json
  {
    "query": "<query>",
    "search_depth": "basic",
    "max_results": 5
  }
  ```
  `query` is required. `search_depth` defaults to `basic`. `max_results` defaults to 10 and accepts 0 to 20 [T2]. Send `Settings.max_search_results` (env `MAX_SEARCH_RESULTS`, default 5) rather than a literal.
- **Response fields used:** `results[].title`, `results[].url`, `results[].content`. Ignore `answer`: it is absent unless `include_answer` is requested [T2].
- **Errors the tool must handle:** `429` (read `Retry-After` only when present), `432` and `433` (plan limits), `434` (flex-tier capacity), plus timeouts and non-JSON bodies [T2, T3]. Map them to `ToolExecutionError` with a short message that never includes the key or the request headers.
- **Environment variable:** `SEARCH_API_KEY`.
- **Required?:** yes for live `search` execution. It stays optional in `Settings` at config-load time so offline tests and runs without search still work; S4-T4 raises a clear `ToolExecutionError` when it is missing.

---

## 4. Fixtures

`tests/fixtures/search_sample.json` and `tests/fixtures/search_empty.json` follow the documented Tavily schema [T2]. They are **synthetic**: the text and the `example.*` URLs are invented, and they contain no real facts, keys or account data. Do not assert on their wording as if it were real search output.

---

## 5. Sources (all read 2026-12-16)

| Tag | Page |
|---|---|
| T1 | https://tavily.com/pricing |
| T2 | https://docs.tavily.com/documentation/api-reference/endpoint/search |
| T3 | https://docs.tavily.com/documentation/rate-limits |
| T4 | https://tavily.com/acceptable-use-policy |
| T5 | https://tavily.com/terms (the part after about 40,000 characters was only available as a summary and is not relied on) |
| B1 | https://brave.com/search/api/ |
| B2 | https://api-dashboard.search.brave.com/app/documentation/web-search/pricing |
| B3 | https://api-dashboard.search.brave.com/app/documentation/web-search/get-started |
| B4 | https://api-dashboard.search.brave.com/app/documentation/web-search/rate-limiting |
| B5 | https://api-dashboard.search.brave.com/terms-of-service |
| B6 | https://api-dashboard.search.brave.com/terms-of-service/credit-terms |

DuckDuckGo was listed as a keyless contrast but **no DuckDuckGo source was consulted**, so its cells say "not researched" instead of repeating claims from memory.
