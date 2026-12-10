# Commercial search, content quality, and partial results

## Status

Accepted for Phase 8.2.

## Context

The second controlled live research run, `aa07d3f6-d2c9-499f-aa5e-9d9262578352`, finished `completed_partial` with `budget_exhausted` and zero qualified buyers. The first run, `1f9d3eef-79bb-45d6-b618-ebeb1364361c`, was also partial and found no qualified buyer. The full Anthropic company-extraction schema was accepted during the second live request. The retrieved page did not support a commercial claim.

The first ranked query was a generic company search. It returned a product roundup and a market outlook. Those pages were classified as unknown and fetched with the same priority as a buyer site. A timeout retry then used two of the three smoke fetch units. A later candidate was discovered and not stored when the next fetch reservation failed. One HTTP 200 page was a cookie notice and repeated navigation, and the scorer still awarded evidence-quality points because the extract had a content hash. Directory text produced fused names such as `AAlmo Corporation` and product-category phrases such as `Major Appliances`.

## Decision

The home-appliances pack is version 3. Its first queries ask for a wholesale catalog, a distributor listing, a dealer network, a wholesale account application, a vendor partnership, private-label sourcing, and commercial distribution. The generic engine does not contain buyer names, domains, or dishwasher-specific branches. The qualification threshold stays 60. Ordinary production budgets stay unchanged.

Market outlooks, forecasts, industry statistics, and product roundups are contextual sources. Directories stay discovery records. An unknown source can still be fetched, after a page with commercial organization language. A domain is not a permanent exclusion.

Organization-name normalization may remove a fused list marker. A product-category phrase is not an organization name. The original snippet is kept. The normalized name is provisional until a retrieved page supports it. Normalization does not invent a domain or confirm a company.

When another useful search iteration remains and more than one fetch unit is left, one unit stays reserved. A lower-priority page does not start a retry in that case. Every started attempt, retry, and redirect still consumes its budget and is not refunded. SSRF checks, DNS pinning, robots, redirect validation, response-size limits, and website access denials stay in force.

Visible navigation, footers, and cookie elements are omitted from extracted text. A deterministic content check then labels the text substantive, boilerplate, or insufficient. Company extraction runs only for substantive text. The four evidence-quality points for a hashed page require substantive content. Historical scores, excerpts, and qualification outcomes are not rewritten.

A discovered candidate that never receives a score is stored as `unprocessed`, with null scores and no fabricated claims. Fetched pages that exist are stored as evidence. Budget exhaustion, cancellation, and deadline expiry keep those rows. Concurrent runs keep separate records.

## Consequences

The second live run's defects are covered by offline fixtures. Those fixtures do not establish real-world buyer-discovery accuracy. The final validation, run `ec9d3313-c91e-4578-aa74-0b277e31c76c`, finished `completed_partial` with `iterations_exhausted`. It persisted all three discovered candidates, reserved a fetch unit for the second iteration, and assessed one page as substantive. Extraction kept no commercial claim. No qualified buyer has been found. Run `1f9d3eef-79bb-45d6-b618-ebeb1364361c` persisted both of the two candidates it discovered. The dropped third candidate belongs to the second run only.

## Alternatives considered

Raising the fetch ceiling would have hidden the scheduling defect. Treating HTTP 200 as evidence would have kept awarding points for a cookie page. Confirming `AAlmo Corporation` as a seeded buyer would have invented a company the directory text did not establish. A browser or a new scraping provider is outside this phase.
