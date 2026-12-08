# ADR 005: Pin live fetch, and keep Firecrawl and SAM.gov optional

Date: 2026-12-08
Status: Accepted

## Context

Phase 3 stored a pinned address on the fetch request and left the socket unbound. A DNS answer can change between that check and the connection. Phase 8 adds the live fetch.

httpcore 1.0.9 `AsyncConnectionPool` accepts `network_backend`. `connect_tcp` is called with the origin host, and TLS uses that host as the server name unless an extension overrides it. HTTPX's public `AsyncHTTPTransport` constructor does not take a network backend.

Firecrawl fetches from its own network. A local pin does not apply there. SAM.gov is a federal notice source, not a directory of commercial buyers.

## Decision

1. The direct fetcher builds an httpcore pool whose backend dials the pinned address and ignores the host argument. The Host header and TLS server name stay on the URL hostname. TLS hostname verification stays on. Environment proxies stay off. Redirects are not followed inside the adapter.
2. If this httpcore build has no `network_backend` parameter, and Firecrawl is not explicitly enabled, live mode fails closed.
3. `robots.txt` is read on the same pin. The cache key is `scheme://host:port`. HTTP 404 allows the page. A disallow, a redirect, HTTP 401/403, any other non-200 response, an HTML body, or a failed robots request blocks the page. Those failures do not fall through to Firecrawl.
4. Firecrawl is used only when `BUYERSCOUT_FIRECRAWL_ENABLED` is true and its key is present. The request uses the basic proxy. The response must include a source URL matching the request and a final URL. The final URL is checked by the URL policy. Firecrawl is not a bypass for a policy, robots, or authorization failure.
5. SAM.gov is used only when `BUYERSCOUT_SAM_GOV_ENABLED` is true and its key is present. A disabled procurement provider raises. It does not return fixture notices. A notice does not create a company.

## Consequences

- Direct fetch contract tests can inject a transport and prove the dialed address is the pin.
- A Firecrawl document can still come from an address our resolver never saw. That is why the path is opt-in and why missing provenance is rejected.
- Dollar cost remains unknown. Reported credits and token counts are stored only when the provider returns them.
