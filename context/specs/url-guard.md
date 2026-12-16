# Spec S4-T1: URL Guard

- **Task**: S4-T1 `url-guard` · Sprint 4 Research Tools · ~2h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: S1-T2 `error-hierarchy`
- **Branch**: `feature/url-guard`

## Goal
A single function that decides whether a URL chosen by the model may be fetched, so the `fetch` tool cannot be used to read local files, internal services or cloud metadata (SSRF).

## Deliverables
1. `src/assistant/tools/_urlguard.py`
2. `tests/test_urlguard.py`

## Key Signatures
```python
Resolver = Callable[[str], Sequence[str]]     # host name -> list of IP address strings

def default_resolver(host: str) -> list[str]: ...        # socket.getaddrinfo, all addresses

def check_url(url: str, *, resolver: Resolver = default_resolver) -> str: ...
# returns the normalized URL if allowed; raises ToolExecutionError otherwise
```

## Behavior / Design Notes
[`coding-standards.md`](../coding-standards.md) section 3, rule 4. `check_url` rejects, with a short reason in the message (`"URL not allowed: <reason>"`):
1. **Scheme** other than `http` or `https` (`file:`, `ftp:`, `gopher:`, `data:`, `javascript:`, empty).
2. **Credentials** in the URL (`user:pass@host`).
3. **No host**, or a host that cannot be parsed.
4. **Blocked address.** The host is resolved with the resolver (an IP literal is used directly, in any common spelling such as `127.1`, `0x7f000001`, `2130706433`, or IPv6 `[::1]` and IPv4-mapped IPv6). **Every** address returned must be public. Reject if any address is loopback, private (RFC 1918 and unique-local), link-local (includes `169.254.169.254`), multicast, reserved, unspecified (`0.0.0.0`, `::`), or a carrier-grade NAT address (`100.64.0.0/10`). Use `ipaddress` and `is_global`.
5. Host names `localhost` and anything ending `.localhost`, `.local`, `.internal` are rejected even before resolving.
6. Resolution failure (host does not exist) -> `ToolExecutionError("URL not allowed: host could not be resolved")`.
- URL length over 2048 characters is rejected (a simple bound on model input).
- Returns the URL with the fragment removed; the host is not rewritten.
- **Reuse for redirects:** `fetch` calls `check_url` again for every `Location` target (S4-T3), so a public page cannot bounce the tool to an internal address.
- The resolver is injectable so tests never do real DNS (the network-block fixture would stop them anyway).
- **Known limit (document it in the module docstring):** the check resolves the name, then `httpx` resolves it again when it connects, so a malicious DNS server could answer differently the second time (DNS rebinding). Pinning the connection to the checked IP is out of scope for this learning project. Mitigations in place: only public pages are expected, redirects are re-checked, byte and time caps apply. Note it in the README lessons.
- Imports: `errors`, standard library only.

## Errors
`ToolExecutionError` for every rejection (it becomes the observation `Error: URL not allowed: ...`). The message never includes the full URL (it may carry tokens); it names the reason and, for blocked addresses, the category.

## Test Scenarios (Definition of Done)
Use a fake resolver (a dict from host to addresses).
1. Allowed: `https://example.com/page?q=1` with a public address returns the URL (fragment removed); `http://` also allowed.
2. Scheme: `file:///etc/passwd`, `ftp://x`, `javascript:alert(1)`, `data:text/html,x`, and a URL with no scheme are rejected.
3. Credentials: `https://user:pw@example.com` is rejected.
4. Literals: `http://127.0.0.1`, `http://127.1`, `http://2130706433`, `http://0x7f000001`, `http://[::1]`, `http://0.0.0.0`, `http://169.254.169.254/latest/meta-data/`, `http://10.0.0.5`, `http://192.168.1.1`, `http://172.16.0.1`, `http://100.64.0.1`, `http://[::ffff:127.0.0.1]` are all rejected.
5. `http://localhost` and `http://something.internal` are rejected without calling the resolver.
6. A name that resolves to a public **and** a private address is rejected (all addresses must pass).
7. A name that resolves to nothing, or raises, is rejected with the "could not be resolved" reason.
8. Over-long URLs and empty strings are rejected.
9. No error message contains the query string of the rejected URL.

## Subtasks
- [ ] S4-T1.1 Implement scheme, credential and host checks.
- [ ] S4-T1.2 Resolve host names and check every resulting address.
- [ ] S4-T1.3 Write the hostile-URL tests.

## Out of Scope
Pinning the connection to the checked IP, allow-lists per domain, `robots.txt`, and rate limiting.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
