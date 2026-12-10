# BuyerScout AI — Data sources

Status: Phase 8 contracts recorded from official docs on 2026-12-08.
Last updated: 2026-12-08.

The notes below were read from the vendor pages on 2026-12-08. No paid or authenticated API call was made. A published unit price is recorded only when that page stated it. An account-specific rate, and any price the page did not state, stays unknown. A behavior that was not on those pages stays unknown.

## Source roles

| Source | Role in the product | Not used for |
| --- | --- | --- |
| Search API, planned adapter Tavily | Discover public pages and candidate companies | Verifying a material claim from a snippet alone |
| Direct public HTTP fetch | Read allowed public pages with the project URL policy | Login-gated, denied, or denylisted hosts |
| Rendered-page API, planned adapter Firecrawl | Read pages that the direct fetcher cannot represent as text | Bypassing access controls, and as a silent fallback that ignores the URL policy |
| SAM.gov | Federal procurement signals and federal buyer evidence | A general directory of appliance importers, distributors, or retailers |
| Public company websites | Business description, geography, products, and public business contacts | Private personal contact details |
| Anthropic Claude | Structured language understanding | Scoring, dedup, URL approval, and qualification |
| Industry pack | Roles, keywords, exclusions, and characteristic ids | Evidence about a real company |
| Checked-in fixtures | Offline tests, the local demo, and Phase 9 metrics | Claims that a live company was discovered |

Discovery does not start from a user-supplied company list. The search adapter supplies candidate URLs. SAM.gov enriches matching federal opportunities. It is not the primary company index.

## Confirmed constraints

These constraints come from the product and from stable public facts. They do not depend on a vendor’s current JSON schema.

- The MVP geography is the United States. Qualification requires verified U.S. market presence. Unknown, missing, and contradicted presence stay off the qualified shortlist. A company headquartered outside the United States remains eligible when verified evidence shows relevant U.S. commercial activity. [adr/004-us-market-presence-qualification.md](adr/004-us-market-presence-qualification.md) records that gate. The scoring weights are unchanged.
- SAM.gov is the U.S. federal procurement system. Federal opportunities are in scope for buying signals. State, city, university, and private procurement portals are not implied by a SAM.gov integration.
- Appliance importers, distributors, retailers, and foodservice dealers will usually be found through public web pages, not through SAM.gov.
- Pages retrieved from the public web are untrusted input.
- Search snippets can justify why a URL was opened. Verification requires a page extract or a procurement notice.
- LinkedIn, Facebook, Instagram, X, and Twitter pages are not fetched. A search result may store those URLs as unfetched references.
- The system does not buy data from contact-enrichment brokers and does not operate an email sender.

## Tavily

Classification: IMPLEMENTED_AND_CONTRACT_TESTED. One later basic search was accepted. That does not live-verify every error path.

Read on 2026-12-08 from [the search endpoint](https://docs.tavily.com/documentation/api-reference/endpoint/search) and [API headers](https://docs.tavily.com/documentation/api-headers).

- `POST https://api.tavily.com/search` with `Authorization: Bearer`.
- This adapter sends `search_depth: basic` (1 API credit), `auto_parameters: false`, `include_answer: false`, `include_raw_content: false`, `include_usage: true`, and `max_results` equal to the request limit. The architecture ceiling is 5. The endpoint allows up to 20.
- A result uses `title`, `url`, and `content` as the snippet. A result without an HTTP URL is dropped. `request_id` and `score` stay in source metadata. `usage.credits` is stored when it is a non-negative integer.
- Documented errors include 400, 401, 422, 429 with `Retry-After`, and 432/433 plan limits. 429 may be retried. 432 and 433 are not retried.
- The credits page reviewed the same day states that a basic search is 1 API credit and that published pay-as-you-go is $0.008 per credit: [API credits](https://docs.tavily.com/documentation/api-credits). Monthly plans on that page list lower per-credit rates. This account's plan was not read, so `tavily_account_cost_usd` and `estimated_max_cost_usd` stay unknown. The published unit is not treated as the bill.

The adapter does not call Tavily extract or crawl.

## Firecrawl

Classification: IMPLEMENTED_AND_CONTRACT_TESTED. Not live-verified. The path is off unless `BUYERSCOUT_FIRECRAWL_ENABLED` is true.

Read on 2026-12-08 from [the v2 scrape endpoint](https://docs.firecrawl.dev/api-reference/endpoint/scrape) and [authentication](https://docs.firecrawl.dev/authentication).

- `POST https://api.firecrawl.dev/v2/scrape` with `Authorization: Bearer`.
- The request sends `formats: ["markdown"]`, `onlyMainContent: true`, `onlyCleanContent: false`, `proxy: "basic"`, `maxAge: 0`, and `blockAds: true`. It does not send cookies, actions, or an enhanced proxy.
- `metadata.sourceURL` must match the URL we sent. `metadata.url` is the final URL and is checked again by the URL policy. A response without both is rejected. Markdown is stored as `text/plain` so the existing media allowlist accepts it.
- The billing page reviewed the same day states 1 credit per markdown scrape and points to a pricing page for the dollar rate. That dollar rate was not copied. `firecrawl_dollar_price_usd` stays unknown. `metadata.provider.creditsCost` is stored when present.
- Firecrawl fetches on its own network. The local DNS pin does not constrain that fetch. This path is not used after a robots denial, an authorization failure, or `fetch_blocked`.

## Direct fetch

Classification: IMPLEMENTED_AND_CONTRACT_TESTED. Not live-verified.

This adapter is our code, using httpx 0.29.0 and httpcore 1.0.9, and it is the default `PageFetchProvider` in live mode. Timeout behavior was read from the [HTTPX timeout docs](https://www.python-httpx.org/advanced/timeouts/) and the [client API](https://www.python-httpx.org/api/) on 2026-12-08. Its behavior is specified by this project:

- HTTP and HTTPS only.
- Connect timeout 5 seconds, read timeout 20 seconds, at most 3 redirects.
- Maximum 1,000,000 bytes.
- Re-check every redirect target with the URL policy.
- One user-agent string that identifies BuyerScout AI.
- No cookies, no authentication, and no attempt to solve challenges.
- The connection dials the pinned address. The original hostname is the Host header and the TLS server name. TLS verification stays on. Environment proxies are disabled.
- `robots.txt` is fetched on the same pin first. The in-process cache key is `scheme://host:port`. HTTP 404 allows the page. A disallow, a redirect, HTTP 401/403, any other non-200 response, an HTML body, or a failed robots request blocks the page and does not fall through to Firecrawl.
- HTML is parsed with the Python 3.12 `html.parser`. Visible text is kept. `script`, `style`, `noscript`, and `template` content is omitted, including JSON-LD. An unclosed skipped element drops the rest of the page. Character references are decoded. The stored text is still capped at the request byte limit.
- httpx decodes gzip before the size check. The decompressed stream is capped at `max_bytes`. There is no separate compression-ratio cap, so one already-decoded chunk can be large before that cap rejects the response.

If a site refuses automated access, the fetch is recorded as blocked or upstream and the company remains partial. Firecrawl is not used to get around that refusal.

## SAM.gov

Classification: IMPLEMENTED_AND_CONTRACT_TESTED. Not live-verified. The path is off unless `BUYERSCOUT_SAM_GOV_ENABLED` is true.

Read on 2026-12-08 from [Get Opportunities Public API](https://open.gsa.gov/api/get-opportunities-public-api/).

- The version-control section lists production `GET https://api.sam.gov/opportunities/v2/search`. The same page also shows an older example, `https://api.sam.gov/prod/opportunities/v2/search`. The adapter uses the URL without `/prod/`. Which host answers a live call is unverified. The API key is the `api_key` query parameter. It is not written into a stored URL, a log line, or an error message.
- `postedFrom` and `postedTo` are `MM/dd/yyyy` and the range cannot exceed one year. When the request omits both, the adapter uses the last 30 days through today. `limit` is the request limit, at most 5. `offset` is 0. One page is requested. `title` is the query, truncated to 150 characters.
- A notice is kept only when `noticeId`, `title`, and an http(s) `uiLink` are present. A link containing `api_key=` is dropped. The adapter does not invent a sam.gov URL and does not fetch the description URL, because that URL needs the key.
- `currently_open` is true only when `active` is `Yes`, `type` is present and is not `Award Notice` or `Justification`, `archiveDate` is empty, and `responseDeadLine` is empty or an ISO date on or after today. An award notice is not currently open. HTTP 404 is an empty result.
- The published page describes a role-based daily limit and does not give one number. That quota stays unknown. Dollar cost stays unknown.

A SAM.gov hit supports a federal signal. It does not establish that a commercial operator buys a product. The workflow attaches a notice only to a company already discovered from search, and only when the domain or a normalized name of at least 8 characters appears in the notice. A notice does not create a company. A direct buying signal requires the notice to be currently open and dated. A dated notice that is not open is indirect. A notice without a date does not become a signal.

State and local procurement sources are a future decision. They are not hidden inside the SAM.gov adapter.

## Anthropic

Classification: IMPLEMENTED_AND_CONTRACT_TESTED. One later connectivity request was accepted. The full company-extraction schema was not part of that request.

Read on 2026-12-08 from [Messages](https://platform.claude.com/docs/en/api/messages), [structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs), and the [models overview](https://platform.claude.com/docs/en/models/overview).

- `POST https://api.anthropic.com/v1/messages` with `x-api-key` and `anthropic-version: 2026-10-21`.
- Structured output uses `output_config.format.type = json_schema`. The request sends no tools. System messages from the caller are not forwarded. The adapter system prompt says the user content is untrusted data.
- Model ids listed on the overview that day, and the only ids this process accepts: `claude-fable-5-2`, `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`. An empty or unknown `BUYERSCOUT_ANTHROPIC_MODEL` refuses live startup. The recommended extraction model is `claude-haiku-5-5`. There is no silent default.
- `usage.input_tokens` and `usage.output_tokens` are stored when they are non-negative integers, including when the payload is later rejected. A dollar price was not taken from those pages. `anthropic_token_price_usd` stays unknown.
- The structured-outputs page says numeric constraints such as `minLength` and `maxLength` return HTTP 400, `additionalProperties` must be false, and optional parameters have a complexity limit of 24. The adapter strips those numeric constraints, sets `additionalProperties` to false, and marks every listed property required on the wire. Unique enum values are matched without regard to case, because the page does not guarantee casing. `stop_reason` `max_tokens` or `refusal` rejects the payload. The adapter does not repair it. Whether the full company-extraction grammar stays inside the published complexity limits is unverified until a live call.

The workflow sends the task name, schema, and bounded source text. Page text is data. A verbatim excerpt is required and is not treated as proof by itself. A negated role, a sentence about a different company, an ambiguous role word, a cue that appears only inside the company name, or a prompt-injection sentence does not verify the fact. A denial of U.S. presence on any retrieved page leaves the claim contradicted. A newer retrieval date does not overturn that. The model cannot invent a company, a URL, a score, or a qualification.

## Public websites

Allowed when the URL policy accepts the host and the response is public. The stored document is normalized text plus a content hash and a bounded excerpt. HTML script and style content, including JSON-LD inside a script element, are not sent to the LLM.

The project respects posted access limits. It does not rotate identities, solve interstitials, or reuse session cookies.

## Fixture provider

Tests and the local dashboard demo use checked-in responses that implement the same ports. Fixture URLs use reserved example hosts. Ordinary fake search, fetch, and procurement responses set `provider_mode` to `fake`. The dashboard catalog sets `provider_mode` to `demo` and is served only when `BUYERSCOUT_DEMO_MODE` is true. Ordinary fake mode can return no companies. A research run stores that mode. A later process setting does not relabel the run. Hand-authored adapter tests are not recorded live traffic. The fake payloads are not a seed company list for discovery.

The public suffix list used for registrable domains is the vendored snapshot in `backend/app/workflow/public_suffix_list.dat` (publicsuffix.org, VERSION `2026-12-05_15-43-10_UTC`, COMMIT `e371ced15b1b762f8665f8c7e966cf57f8eb9819`). The process does not download it. Replace the file and the version assertions in `tests/test_domains.py` to update it. Source: [publicsuffix.org/list/public_suffix_list.dat](https://publicsuffix.org/list/public_suffix_list.dat).

## Live verification

The sections above are implementation contracts. Engineering validation and buyer-discovery effectiveness are separate. Three bounded research runs finished partial. None produced a verified commercial claim or a qualified buyer. Account dollar cost is unknown.

From `backend/`, `uv run python -m app.live_smoke` is preflight only. It prints credential presence, the selected model, enabled providers, request ceilings, the published Tavily unit, and `estimated_max_cost_usd: unknown`. It prints `LIVE_SMOKE_PENDING` when `BUYERSCOUT_LIVE_SMOKE_APPROVED` is not exactly `yes` or the live credentials are not ready. It does not open a provider connection in either case.

`uv run python -m app.live_smoke check tavily` and `uv run python -m app.live_smoke check anthropic` are separate one-request checks. `uv run python -m app.live_smoke research` is a separate small PostgreSQL research run. Each returns 2 and prints `LIVE_SMOKE_PENDING` when approval or credentials are missing. Research also requires `BUYERSCOUT_DATABASE_URL`. Those three commands were not run against the network in the 2026-12-08 implementation gate. Mock-transport tests cover budgets, cancellation, robots, and partial persistence. They do not show that a vendor accepted a request. The operator runs below are separate from that gate.

A later operator check made one Tavily basic search and one Anthropic connectivity request. Both succeeded. The connectivity check asked only for `{ok: true}`.

Three research runs then used the same residential-dishwasher scenario:

- `1f9d3eef-79bb-45d6-b618-ebeb1364361c` discovered two candidates and persisted both. The company-extraction schema was not sent. Both page fetches failed.
- `aa07d3f6-d2c9-499f-aa5e-9d9262578352` discovered three provisional candidates and persisted two. The full company-extraction schema was accepted. The retrieved page did not support a commercial claim.
- `ec9d3313-c91e-4578-aa74-0b277e31c76c` persisted all three discovered candidates. Direct fetch returned one substantive page. Extraction kept no claim.

Firecrawl and SAM.gov were not called. Offline schema tests do not by themselves prove live Anthropic compatibility. The second and final research runs do show that Anthropic accepted the full extraction schema.

GitHub Actions does not receive provider credentials. CI sets `BUYERSCOUT_LIVE_MODE` false.

## Credentials

These names are read when live mode is on. They must not be committed:

- `BUYERSCOUT_LIVE_MODE`
- `BUYERSCOUT_TAVILY_API_KEY`
- `BUYERSCOUT_FIRECRAWL_API_KEY`
- `BUYERSCOUT_SAM_GOV_API_KEY`
- `BUYERSCOUT_ANTHROPIC_API_KEY`
- `BUYERSCOUT_ANTHROPIC_MODEL`
- `BUYERSCOUT_FIRECRAWL_ENABLED`
- `BUYERSCOUT_SAM_GOV_ENABLED`

`BUYERSCOUT_LIVE_MODE` defaults off. Firecrawl and SAM.gov stay unused unless their enable flags are true. A missing required key, or a missing key for an enabled optional provider, refuses startup. It does not cause a fake result.
