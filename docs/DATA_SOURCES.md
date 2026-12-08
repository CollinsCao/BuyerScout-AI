# BuyerScout AI — Data sources

Status: Phase 0 planning.
Last updated: 2026-12-01.

This document separates source roles from vendor behavior that still has to be checked. On 2026-12-01 the planning session did not retrieve current vendor documentation. No paid or authenticated API call was made. Anything below the heading “Unverified” is an assumption, not an integration contract.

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

Planning assumption: Tavily is the first `SearchProvider` because the project selected a search API intended for application and agent use.

Unverified until Phase 8:

- Current base URL and authentication header.
- Operation names, query parameters, and result fields.
- Whether an extract or crawl operation exists and how it differs from search.
- Snippet length, result count limits, and pagination.
- Rate limits, retries, and pricing.
- Whether the service fetches pages itself and how it treats robots.txt and blocked sites.

The adapter will map the vendor response into `title`, `url`, `snippet`, `rank`, and `retrieved_at`. Extra vendor fields stay inside the adapter. A result with no URL is dropped.

## Firecrawl

Planning assumption: Firecrawl is the rendered-page adapter behind `PageFetchProvider`, used when a direct fetch does not yield usable text and the operator has enabled rendering.

Unverified until Phase 8:

- Current base URL, authentication, and operation names for scrape, crawl, and map.
- JavaScript rendering behavior and failure modes.
- Robots.txt, sitemap, and anti-bot behavior. The project will not configure a bypass if one exists.
- Maximum payload size, timeout behavior, and pricing.
- Whether the service can be limited to a single URL that our policy has already accepted.

The workflow passes a URL to Firecrawl only after the same SSRF and denylist checks used for direct fetch. A rendered document is stored as `page_extract` evidence with the Firecrawl provider name.

## Direct fetch

This adapter is our code, using httpx, and it is the default `PageFetchProvider` in live mode. Its behavior is specified by this project:

- HTTP and HTTPS only.
- Connect timeout 5 seconds, read timeout 20 seconds, at most 3 redirects.
- Maximum 1,000,000 bytes.
- Re-check every redirect target with the URL policy.
- One user-agent string that identifies BuyerScout AI.
- No cookies, no authentication, and no attempt to solve challenges.

If a site refuses automated access, the fetch is recorded as blocked or upstream and the company remains partial.

## SAM.gov

Planning assumption: the public opportunities API is the `ProcurementProvider` for federal notices.

Unverified until Phase 8:

- The current public API version, base URL, and API-key registration steps.
- Request fields for keywords, dates, and pagination.
- Response fields needed to identify a contracting office, a notice date, a description, and a notice URL.
- Rate limits and any change in access policy.
- Whether notice text is complete enough to support a direct buying signal.

Confirmed product boundary: a SAM.gov hit supports a federal signal. It does not establish that a commercial operator buys a product. Matching a notice to a company requires the notice or its URL to identify that organization. A name collision is not a match.

State and local procurement sources are a future decision. They are not hidden inside the SAM.gov adapter.

## Anthropic

Planning assumption: Claude is the first `LlmProvider`, accessed through a provider-agnostic port. The model name is an environment setting. Phase 0 does not pin a model id.

Unverified until Phase 8:

- The current model ids suitable for structured extraction.
- Token usage fields required for the cost metric.
- Request timeout behavior and pricing.

The workflow sends task name, schema, and bounded source excerpts. Page text is passed as data. Provider errors use the shared error codes in the architecture.

## Public websites

Allowed when the URL policy accepts the host and the response is public. The stored document is normalized text plus a content hash and a bounded excerpt. HTML script and style content are not sent to the LLM.

The project respects posted access limits. It does not rotate identities, solve interstitials, or reuse session cookies.

## Fixture provider

Tests and the local dashboard demo use checked-in responses that implement the same ports. Fixture URLs use reserved example hosts. Phase 3 fake search, fetch, and procurement responses set `provider_mode` to `fake` and are not live provider output. The dashboard catalog is the same kind of checked-in provider output, and it is served only when `BUYERSCOUT_DEMO_MODE` is true. Ordinary fake mode can return no companies. A fixture run cannot be reported as a live discovery. The fake payloads are not a seed company list for discovery.

## Verification required before Phase 8

For each live provider, the implementation phase records:

1. The official documentation URL and the date it was read.
2. The base URL, auth scheme, and operations the adapter calls.
3. Published limits and the pricing inputs needed for a non-null dollar cost.
4. Robots, terms, and data-retention constraints that change our client behavior.
5. A secret-free recorded response fixture checked into tests.
6. Confirmation that GitHub Actions does not receive the credential.

Until those notes land in this file, the adapter is not ready for a live smoke.

## Credentials reserved for later phases

These names are not read in Phase 1 and must not be committed:

- `BUYERSCOUT_LIVE_MODE`
- `BUYERSCOUT_TAVILY_API_KEY`
- `BUYERSCOUT_FIRECRAWL_API_KEY`
- `BUYERSCOUT_SAM_GOV_API_KEY`
- `BUYERSCOUT_ANTHROPIC_API_KEY`
- `BUYERSCOUT_ANTHROPIC_MODEL`

`BUYERSCOUT_LIVE_MODE` defaults off. Rendering through Firecrawl also requires its key. Absence of a key disables that adapter and is reported on the run. It does not cause a fake result.
