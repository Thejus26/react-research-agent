# Tool-Use Message Format (Groq Chat Completions API)

**Date**: 2026-12-16
**Chosen Provider**: Groq OpenAI-Compatible Chat Completions API (`POST https://api.groq.com/openai/v1/chat/completions`)
**Client Name**: `GroqClient`

## Authentication & Required Headers
- `Authorization`: `Bearer <LLM_API_KEY>` (API key is always sent in this header, never in the URL)
- `Content-Type`: `application/json`

## Request Shape
```json
{
  "model": "llama-3.3-70b-versatile",
  "messages": [
    {"role": "system", "content": "Optional system prompt"},
    {"role": "user", "content": "What is the weather in San Francisco?"},
    {
      "role": "assistant",
      "content": "Let me check.",
      "tool_calls": [
        {
          "id": "call_01A2B3C4",
          "type": "function",
          "function": {
            "name": "get_weather",
            "arguments": "{\"location\": \"San Francisco, CA\"}"
          }
        }
      ]
    },
    {
      "role": "tool",
      "tool_call_id": "call_01A2B3C4",
      "content": "62F and partly cloudy"
    }
  ],
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "get_weather",
        "description": "Get the current weather for a given city.",
        "parameters": {
          "type": "object",
          "properties": {"location": {"type": "string"}},
          "required": ["location"]
        }
      }
    }
  ]
}
```
- `system` is prepended as `{"role": "system", "content": system}` when non-empty.
- `tools` is omitted when empty.
- `Message(role="tool", tool_result=...)` maps to `{"role": "tool", "tool_call_id": ..., "content": ...}`.

## Response Shape
```json
{
  "id": "chatcmpl-01Xxx",
  "object": "chat.completion",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "Let me check.",
        "tool_calls": [
          {
            "id": "call_01A2B3C4",
            "type": "function",
            "function": {
              "name": "get_weather",
              "arguments": "{\"location\": \"San Francisco, CA\"}"
            }
          }
        ]
      },
      "finish_reason": "tool_calls"
    }
  ]
}
```
- **Stop reasons (`finish_reason`)**: `"stop"`, `"tool_calls"`, `"length"`, `"content_filter"`.
- `choices[0].message.content` (or `""` if `None`) becomes `LLMResponse.text`.
- Each entry in `choices[0].message.tool_calls` becomes a `ToolRequest(id=..., name=..., arguments=...)` in order; `function.arguments` is parsed with `json.loads` (keeping the raw string on `JSONDecodeError`).

## Error Codes
- `401`: invalid/missing API key -> `APIError(status_code=401)` (fail immediately, do not retry)
- `400` / `403` / `404`: client error -> `APIError(status_code=...)` (fail immediately)
- `429`: rate limit exceeded -> `RateLimitError` (retryable)
- `500` / `502` / `503`: server error -> `APIError(status_code=...)` (retryable)
- `httpx.TimeoutException` -> `LLMTimeoutError` (retryable)
- Other `httpx.HTTPError` -> `APIError(status_code=None)` (retryable)
- Non-JSON body or unexpected shape -> `APIError("malformed reply", status_code=<HTTP status>)`. It keeps the status so the retry wrapper does not treat it as a connection failure; it is never retried.
- Empty tool-call `id` or `name`, or a non-string/non-list `content` -> same `APIError("malformed reply")`.

## Known Limitations
- The retry wrapper does not read the `Retry-After` header on 429 and adds no jitter; it uses the fixed exponential backoff only.
- `null` tool-call `arguments` are treated as `{}`; a `content` list of parts has its `text` parts joined.

## Sources
- Groq Tool Use & OpenAI Compatibility documentation: `https://console.groq.com/docs/tool-use` and `https://console.groq.com/docs/openai`
- Groq API Errors: `https://console.groq.com/docs/errors`
