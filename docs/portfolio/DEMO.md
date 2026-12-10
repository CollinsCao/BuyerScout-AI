# Offline demo walkthrough

About two minutes. No provider credentials. Every company in this demo comes from the checked-in catalog. The domains end in `.example`. They are synthetic. They are not real discovered buyers.

## Before you start

Follow the Quick start in the [README](../../README.md). The API must be started with `BUYERSCOUT_DEMO_MODE=true` and `BUYERSCOUT_LIVE_MODE=false`. Open `http://127.0.0.1:3000`.

The banner should say this is an offline demonstration and that the companies are not real buyers. If that banner is absent, stop. You are not looking at the demo catalog.

Checked-in captures from the Phase 7 dashboard session are in [docs/images/phase-07/](../images/phase-07/). A newer local edit of those four files was reviewed and left unstaged. Use the running app as the current screen.

## Script

**0:00 — Create the request.** The home page is “Research a U.S. buyer shortlist” for home appliances. The sample description is residential dishwashers for U.S. importers, distributors, and wholesalers. Leave the market as the United States. Keep Importer, Distributor, and Wholesaler selected. Click **Start research**.

**0:20 — Progress.** The run page polls until the status is terminal. The stage, stop reason, company count, and qualified count come from the persisted run. Usage counts are fake-provider calls. Dollar cost is not estimated.

**0:40 — Ranked results.** The qualified shortlist is separate from companies that failed a gate. In the demo catalog, Harbor Appliance Imports, Rheinwerk Kitchen Supply, and Northline Appliance Supply can qualify. Harbor is an importer. Rheinwerk and Northline are distributors. Each row shows roles, U.S. presence, score, and status.

**1:05 — Foreign headquarters.** Open Rheinwerk Kitchen Supply. The score breakdown shows product relevance, buyer role, geography, buying signals, and evidence quality. The page text says the company is headquartered in Germany and that U.S. distribution is verified. The headquarters sentence is source text. It is not inferred from the word “Germany” alone. Verified U.S. presence is why this company can stay on the shortlist.

**1:25 — Evidence.** The evidence list shows the page URL, the source type, and an excerpt. A search snippet is labeled as a snippet. A snippet does not verify a claim. Buying signals, when present, show directness and a date.

**1:40 — Held and rejected companies.** Return to the run. Overseas Appliance Trading is not qualified because verified U.S. market presence is required and the page does not state it. Contested Supply Co is held when U.S. presence is contradicted. Summit Appliance Manufacturing is rejected as competitor-only. Atlas Trade Desk stays off the shortlist when presence is not found.

**1:55 — Export.** Click **Export CSV**. The file is the persisted run, including the qualification state. It is still the synthetic catalog.

## What this demo does not show

The default catalog usually scores every company it fetches, so the “Not scored” section may be empty. The UI renders that section when a company is `unprocessed` and its scores are null. The reproducible case is `unprocessed_candidate` in the fixture dataset `home_appliances_v1`, not a live buyer.

The demo does not show a live web discovery. Ordinary fake mode, with demo mode left off, can return an empty result. An empty result is valid.
