# BuyerScout AI — Security and cost controls

Status: Phase 8 pins the live direct fetch to a validated address. Live mode stays off unless it is set and the required credentials are present. The dashboard stays on the local machine.
Last updated: 2026-12-08.
Related: [ARCHITECTURE.md](ARCHITECTURE.md), [DATA_SOURCES.md](DATA_SOURCES.md).

## Credentials

- Secrets come from the process environment.
- `.env.example` documents variable names and empty values.
- `.env` is gitignored and is never required for the offline test suite.
- Logs, error bodies, and evaluation reports do not include credential values. The API redacts database passwords, full database URLs, and bearer tokens before writing a log line.
- Provider keys listed in [DATA_SOURCES.md](DATA_SOURCES.md) are introduced in the phase that reads them.
- GitHub Actions runs the offline suite without those keys.

The local Compose password is a development default for PostgreSQL on the local machine. It is not a production credential and must not be reused outside local Compose. Persistence tests refuse every database except loopback `buyerscout_test` and `buyerscout_migration_test`. CI uses an ephemeral `buyerscout_test` database with that same local password. The API does not connect or migrate when `BUYERSCOUT_DATABASE_URL` is unset.

## Network exposure

The API binds to `127.0.0.1` by default. The dashboard is a local Next.js app and calls only the API origin baked in at build time (`NEXT_PUBLIC_BUYERSCOUT_API_ORIGIN`, default `http://127.0.0.1:8000`). CORS allows `BUYERSCOUT_WEB_ORIGIN` (default `http://127.0.0.1:3000`) and the localhost alias of that same port. The allowlist is not `*`. Allowed methods are GET, POST, and OPTIONS. Allowed request headers are `Content-Type` and `Idempotency-Key`. The MVP has no user authentication. Do not publish the API or the dashboard to the public internet in this configuration. A later ADR is required before authentication and a non-local deployment are added.

Outbound calls are limited to:

- The configured search, rendering, procurement, and LLM endpoints.
- Public HTTP and HTTPS URLs accepted by the URL policy.

Any other destination is a defect.

## URL policy

Before a request, and again for every redirect, the client resolves the host and rejects the URL when any address is:

- Loopback or unspecified.
- Private or shared address space, including RFC 1918 and carrier-grade NAT.
- Link-local, including cloud metadata addresses.
- A non-global IPv6 address, including unique local and link-local ranges.

Schemes other than `http` and `https` are rejected. DNS answers are checked at request time so a public name that resolves privately is rejected. Redirect chains are limited to three hops. A redirect that fails the policy stops the fetch.

The denylist is applied to the configured domain and its subdomains. It blocks fetches to LinkedIn, Facebook, Instagram, X, and Twitter. This match is not a public-suffix-list implementation. Search results may still store those URLs as references that were not fetched.

Response bodies are capped at 1,000,000 bytes. URLs longer than 2,048 characters are rejected. Timeouts and attempt limits are the budget table in [ARCHITECTURE.md](ARCHITECTURE.md#15-run-budgets).

Phase 3 checks the URL before a fake fetch adapter is called. The check covers the scheme, embedded credentials, malformed hosts, decimal, octal, and hexadecimal IPv4 literals, IPv4-mapped and compatible IPv6 forms, NAT64 prefixes, loopback, private, shared (including carrier-grade NAT), link-local, multicast, reserved, and other non-global addresses, metadata hostnames, and the denylist. Every redirect is checked again. Python 3.12 does not mark `100.64.0.0/10` as private, so the policy blocks that network explicitly and also requires a global unicast address.

Hostname validation alone is not complete SSRF protection. A public name can resolve to a private address, and a later lookup can change. The policy therefore uses an injected resolver and rejects the URL when any returned address is non-public. The accepted hop is copied into a frozen `ConnectionTarget` on the fetch request: original URL, scheme, hostname, port, and pinned IP addresses.

The live direct fetcher binds that pin to the socket. httpcore 1.0.9 accepts `network_backend` on `AsyncConnectionPool`. The custom backend ignores the hostname argument and dials the first pinned address. The HTTP Host header and TLS server name stay on the original hostname. TLS verification stays on. Redirects are not followed by the adapter. The registry validates and pins every next hop. Retries resolve DNS again. If this httpcore build has no `network_backend` parameter, direct fetch fails closed. [adr/005-pinned-live-fetch.md](adr/005-pinned-live-fetch.md) records that choice.

The direct fetcher also reads `robots.txt` on the same pin before the page. The cache key is `scheme://host:port`, so two origins on the same hostname do not share a policy. HTTP 404 means the site published no policy and the page may be fetched. A disallow, a redirect, HTTP 401/403, any other robots failure, or an HTML robots body blocks the page. The denial sets `fallback_allowed` false. The registry also refuses Firecrawl for `fetch_blocked`, `provider_auth`, and HTTP 401/403. Firecrawl is eligible only after `provider_timeout` or `provider_upstream` on a page that was allowed. Firecrawl fetches on its own network, so the local pin does not constrain it. That path stays off unless `BUYERSCOUT_FIRECRAWL_ENABLED` is set, and a response without a matching source URL and a final URL is rejected.

The client sets `trust_env` false and `proxy` none, so `HTTP_PROXY` and `HTTPS_PROXY` are not used. Response bytes are capped after httpx decodes gzip. There is no separate compression-ratio cap. HTML text extraction uses `html.parser` and drops `script`, `style`, `noscript`, and `template` content before any model call. An unclosed skipped element drops the remainder of the page.

A live transport must keep these rules:

1. Call the policy immediately before each connection.
2. Connect to one pinned address. Do not resolve the hostname again for that attempt.
3. Use the original hostname only as the HTTP Host header and the TLS server name.
4. Validate and pin every redirect separately. Do not reuse the previous pin.
5. Do not keep a pin for a later request.

Offline tests inject the resolver and do not query DNS or contact internal or metadata addresses.

## Untrusted content

Fetched HTML, vendor snippets, and operator product descriptions are data. The workflow may send a bounded excerpt to the LLM only inside the user content for a named extraction task. Extraction output is JSON validated by a schema. A URL in that output is kept only when the run retrieved it. Instructions found in a page or in a product description cannot change geography, buyer roles, budgets, tools, prompts, or which company is qualified. Phase 2 enforces that boundary before any page is fetched.

Info logs record host, status, byte length, and content hash. They do not record raw page bodies.

## Personal data

Stored contacts are limited to a public contact-page URL, a generic company phone number, and a generic company inbox when that value appears in a fetched source. The extractor drops named people, personal mailboxes, and direct individual numbers before persistence. The product does not send email or messages.

## Access limits

The direct client identifies itself with a project user-agent, does not use cookies, and does not attempt to defeat access controls. If Firecrawl or another rendering provider fetches on our behalf, we still send only URLs that passed our policy, and we confirm the provider’s robots and terms behavior before enabling it. A refused page stays refused.

## Cost controls

- Live mode is off unless `BUYERSCOUT_LIVE_MODE` is enabled.
- Demo mode is off unless `BUYERSCOUT_DEMO_MODE` is enabled. The checked-in catalog is not the default fake-provider result, and those providers do not open a socket.
- Fixture mode uses checked-in data and cannot call live adapters.
- Each run copies the budget table and stops when a counter is exhausted. MVP settings may lower a limit and may not raise it above the documented default. `ProviderRun` is the only path that reserves an attempt. A retry counts. A cancellation does not refund an attempt that already started. The live smoke uses a smaller budget than an ordinary research run.
- HTTP 429 waits for `Retry-After` only inside the remaining run time, and never for more than 30 seconds.
- Usage counters are persisted even when dollar prices are unknown.
- Tests construct fakes. A test that needs a live adapter is not part of the default suite.
- CI does not have a step that exports provider credentials.

## Dependency and supply chain

Phase 1 and later pin runtime and development dependencies in the Python project. The API container uses Python 3.12. Dependency installation is part of an approved implementation phase, not part of planning.

## Failure posture

A security check fails closed: the URL is not fetched, the live adapter is not constructed, or the run ends with an error code. Partial companies that were already stored remain available and keep their evidence status. The operator can distinguish them with `completed_partial`.
