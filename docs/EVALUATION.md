# BuyerScout AI — Evaluation

Status: Phase 0 definitions only. No metric has been computed.
Last updated: 2026-12-01.

Feature-level checks start in the phase that introduces the behavior. A discovery change gets a discovery fixture. An evidence, classification, deduplication, or scoring change gets a fixture that locks that behavior. Those checks are regression guards. They are not the full benchmark.

Phase 9 remains the comprehensive benchmark and the only phase that publishes the metric report defined below. Until that harness has been run, the project has no precision, recall, accuracy, duplicate, latency, or cost result to publish. Phase 1 checks the API foundation only. It does not compute buyer-quality metrics.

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

## Commands

Phase 9 adds the exact commands. The intended split is:

- A fixture command that reads `home_appliances_v1` and writes a report with `live: false`.
- A live command that the operator runs outside CI and that refuses to start when live mode is off.

CI may run the fixture command after Phase 9. CI must not run the live command.

## Publishing results

A later README section may quote a report only by citing the dataset id, pack hash, command, and report path. It must repeat the `live` flag. It must not translate a fixture result into a claim about production precision.
