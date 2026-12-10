# BuyerScout AI — Evaluation

Status: Phase 9 offline fixture evaluation is complete. The harness scores fake provider responses. Live evaluation was not executed. No fixture score is a production or real-world effectiveness claim.
Last updated: 2026-12-10.

Feature-level checks start in the phase that introduces the behavior. A discovery change gets a discovery fixture. An evidence, classification, deduplication, or scoring change gets a fixture that locks that behavior. Those checks are regression guards. They are not the full benchmark.

Phase 9 remains the comprehensive benchmark and the only phase that publishes the metric report defined below. The first published report is the offline `home_appliances_v1` fixture report. It is not a live or production result. Phase 1 checks the API foundation only. It does not compute buyer-quality metrics.

## Principles

- A metric value is produced by code from inputs, or it is null with a reason. Reports do not contain hand-entered scores.
- Fixture results and live results are different reports. A fixture command cannot write `live: true`.
- Live web results are not a closed recall set. Recall on an open-world run is null with reason `open_world`.
- Missing labels make a metric null. They do not make it zero, and they do not make it perfect.
- The scoring rubric in [ARCHITECTURE.md](ARCHITECTURE.md) is a product rule. It is not an empirical accuracy claim.
- One anecdote, one live company, or a partial fixture is not a product benchmark.

## Datasets

A fixture dataset has an id, a version, the industry pack hash it expects, input run requests, provider responses, and gold labels. The first dataset will be `home_appliances_v1`. Phase 2 adds hand-authored offline cases for product intelligence. Those cases check the fake provider and the validators. They do not publish precision, recall, or live-model accuracy. Phase 3 provider tests use the same rule: a passing fake search, fetch, or procurement fixture is not a live-source result and is not a model-accuracy score. Its size is chosen in Phase 9 so every metric formula can be executed. Phase 0 does not invent that sample or its labels.

Gold labels may include:

- `relevant_buyer` for a registrable domain.
- A set of commercial roles.
- Cluster ids for duplicates.
- Claim-support judgments.
- Buying signals identified by type and evidence URL.

Labels live with the fixture. They are not derived from the system under test.

## Report row

Each row contains `metric`, `value`, `unit`, `dataset_id`, `pack_hash`, `live`, and `reason`. `value` is null when `reason` is set. The fixture report uses `live: false`.

## Metrics

### Precision at K

Among the top K qualified companies in rank order, the fraction whose domain is labeled `relevant_buyer`.

- Primary rows use K of 5 and K of 10.
- If fewer than K companies are qualified, `precision_at_5` or `precision_at_10` is null with reason `insufficient_k`.
- The report also includes precision over the available qualified list as a separate metric, with the available count in the row.
- If no company is qualified, the value is null with reason `no_qualified_companies`.

### Recall

On a fixture dataset only:

`labeled relevant domains returned / labeled relevant domains in the dataset`

Matching uses the registrable domain. Live runs report null with reason `open_world`.

### Buyer classification accuracy

For each labeled company, compare the set of verified predicted roles with the gold role set.

- The headline value is the fraction of companies with an exact set match.
- The report also includes per-role precision and recall for the roles present in the pack.
- Inferred roles are excluded from the predicted verified set.
- If the dataset has no role labels, the value is null with reason `labels_absent`.

### Evidence accuracy

Two different measurements:

- `evidence_integrity` is the fraction of citations whose URL was retrieved for the run and whose excerpt is contained in the stored document. This needs no human labels. The denominator is the number of citations. Zero citations yields null with reason `no_citations`.
- `claim_support` is the fraction of labeled claims that a human marked as supported by the cited excerpt. Without those labels the value is null with reason `labels_absent`.

Integrity can pass when a quote is real and still irrelevant. Support is the semantic measurement, and only when labels exist.

### Duplicate rate

On gold duplicate clusters:

`extra predicted companies beyond the gold cluster count / gold cluster count`

Zero means one predicted company per gold cluster and no clusters were merged incorrectly into fewer companies than gold. Incorrect merges are reported as `false_merge_count` beside the rate, because a single ratio would hide them. Without cluster labels the rate is null with reason `labels_absent`.

### Buying-signal precision

For each directness value, `true positives / signals emitted`.

A true positive matches the gold signal type and evidence URL. Direct, indirect, and inferred rows are separate. If the system emits no signals, precision is null with reason `no_predictions`. Silence is not scored as 1.

### Research completion latency

`finished_at - started_at` in milliseconds for each run, plus the median across the dataset. The row’s `live` flag distinguishes fixture timing from live timing. Phase 5 also has a test bound of under 5 seconds for the offline end-to-end fixture. That bound is a regression test. It is not a field latency claim, and this metric does not add another pass threshold. The golden fixture added in Phase 5 locks hand-authored qualification results. It does not publish precision, recall, or real-world buyer accuracy.

### Cost per qualified buyer

The run stores provider usage: search calls, page fetches, LLM calls, and input and output tokens when the provider returns token counts.

Dollar cost is the sum of usage units multiplied by a checked-in price table. If the price table is absent or incomplete, dollar cost is null with reason `price_table_absent`. Phase 0 does not include prices.

Cost per qualified buyer is `dollar_cost / qualified_count` when both are available. If no company is qualified, the value is null with reason `no_qualified_companies`. The usage counts are still reported so a later price table can be applied to the same run.

## How the harness applies these definitions

The formulas above are unchanged. The harness uses these counting rules so a missing denominator cannot become 1:

- Qualified companies are ranked with the product rank key. A company is qualified only when its qualification is `qualified` and both score fields are present. Unprocessed rows and null scores stay out of precision.
- If any company in the precision denominator has no gold buyer label, precision is null with reason `labels_absent`. An unlabeled domain is not treated as relevant and is not treated as irrelevant.
- Headline `precision_at_5`, `precision_at_10`, and `precision_available` rows use aggregation `pooled`. The harness ranks qualified companies from every case in one list. That is micro precision over the pooled list. It is not single-request Precision@K.
- Each case also has aggregation `per_case`. A case with fewer than K qualified companies keeps `insufficient_k`. A case with no qualified company keeps `no_qualified_companies`.
- Aggregation `macro` is the unweighted mean of the per-case values that have a denominator. Cases with a null reason stay out of that mean. The macro denominator is the number of cases included, not the number of companies.
- `recall` is candidate-discovery recall. Its denominator is the set of domains labeled `relevant_buyer`. A domain counts as returned when any persisted company row, including an unqualified or unprocessed row, carries that registrable domain. An empty relevant set is `labels_absent`.
- `qualified_buyer_recall` uses the same denominator and counts a domain only when a qualified company with both scores present carries it. The two rows stay separate.
- Live `recall` and live `qualified_buyer_recall` are null with reason `open_world` even when fixture labels are present.
- Buyer-role accuracy compares verified predicted roles with the gold set. Inferred roles are excluded. A labeled domain that was not returned is an empty prediction. Per-role precision is null with reason `no_predictions` when that role was not verified on a labeled company. Per-role recall is null with reason `labels_absent` when the gold count for that role is zero.
- Evidence integrity counts each claim citation. A snippet citation is not intact. A citation whose excerpt is missing from the retrieved document, or whose document domain is not the company domain, is not intact. Zero citations yield `no_citations`. If citations exist and the run did not retain page bodies, the value is null with reason `document_not_stored`.
- Claim support is the fraction of predicted claims whose human judgment says the excerpt supports the claim. A predicted claim with no judgment makes the metric null with reason `labels_absent`. No predicted claims yields `no_predictions`.
- Duplicate rate is `(predicted companies that intersect a gold cluster − gold cluster count) / gold cluster count`. The denominator is the number of labeled duplicate clusters. Companies outside every cluster do not enter it. A rate of 1 means the labeled clusters contain one extra predicted company per cluster on average. It is not the fraction of all companies that are duplicates. `false_merge_count` adds `clusters matched − 1` for each predicted company that intersects more than one gold cluster. No cluster labels yields `labels_absent`.
- A buying-signal true positive matches the gold signal type and evidence URL. Each directness row is separate. No emitted signals for that directness yields `no_predictions`.
- `per_run_latency_ms` is `finished_at - started_at` in milliseconds. The offline store stamps both fields from the fixture clock, so the stored interval is 0. That is the logical fixture interval. It is not measured execution time and it is not a field latency.
- `fixture_execution_ms` is a separate diagnostic. The runner records `time.perf_counter()` around the research call. It can vary between machines and runs. It has no pass threshold. A report without that measurement omits the row.
- Fixture `provider_usage` counts calls made to the fake providers. It is not billable usage and it is not an account charge. Dollar cost multiplies measured usage by a checked-in price table that has an effective date. No table is checked in. Dollar cost and cost per qualified buyer are null with reason `price_table_absent`. When a table exists and no company is qualified, cost per qualified buyer is null with reason `no_qualified_companies`. Token counts stay null with reason `tokens_not_returned` when the provider does not report them.

## Commands

From `backend/`:

```bash
uv run python -m app.evaluation --dataset home_appliances_v1 --output ../docs/evaluation/home_appliances_v1
```

That command reads `home_appliances_v1`, writes `live: false`, and does not call a provider. The report written by that command is [docs/evaluation/home_appliances_v1/report.json](evaluation/home_appliances_v1/report.json), with the Markdown summary beside it.

```bash
uv run python -m app.evaluation.live
```

The live command refuses to start when live mode is off. It also refuses unless `BUYERSCOUT_EVALUATION_LIVE_APPROVED=yes`. It uses the existing smoke budgets, does not load fixture provider responses or gold labels, and reports both recall rows as null with reason `open_world`. CI runs the fixture command and does not run the live command. Live evaluation was not executed.

## Publishing results

The README may quote the fixture report only by citing the dataset id, pack hash, command, and report path. It must repeat `live: false`. It must not translate a fixture result into a claim about production precision. Real-world buyer-discovery effectiveness remains unmeasured.
