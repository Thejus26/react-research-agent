# Research Prompt: Search API Choice

## Question
Which web search API should `02-react-research-agent` use for its `search` tool (S4-T4)?

## Candidates to Compare
1. **Tavily Search API** (answer/agent-oriented search API)
2. **Brave Search API** (commercial web search API with free monthly credits)
3. **DuckDuckGo** (keyless Instant Answer / HTML fallback, for contrast)

## Evaluation Criteria
For each candidate, document with dated sources:
- **Auth & free tier**: Key or sign-up needed, free quota or price, credit card requirement.
- **Rate limits & signalling**: Requests per minute/second, status codes (`429`), and headers (`Retry-After`, `X-RateLimit-*`).
- **Response shape**: Where `title`, `url`, and snippet/content live, and whether snippets are long enough for an LLM agent without always needing a `fetch`.
- **Terms of use**: Whether automated agent/LLM use is permitted.
- **Key transport**: Header-based auth (preferred over query string to avoid leaking keys in logs/URLs).
- **Latency & reliability**: Expected response time and operational notes.

## Target Query Context
First lookup of the Kerala benchmark question (`context/specs/question-set.md`):
`"three largest cities in Kerala"` / `"Compare the populations of the three largest cities in Kerala."`

## Outcome
Findings, the decision and all sources are in `docs/search-api.md`. Candidates read from their own pages on 2026-12-16 were Tavily and Brave; DuckDuckGo was not researched. No live request was run (no key available), so latency and snippet quality are unmeasured.
