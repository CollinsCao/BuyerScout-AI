# BuyerScout evaluation report

This is an offline fixture benchmark. `live` is false. It is not a live research observation.
Real-world buyer-discovery effectiveness is unmeasured.

- Dataset: `home_appliances_v1` version 1
- Industry pack: `home_appliances` `abdd1721639011e95f07e00c34f80030b9eae53e26a247a3a75a7ecf7a83096a`
- Command: `uv run python -m app.evaluation --dataset home_appliances_v1 --output ../docs/evaluation/home_appliances_v1`
- Code revision: `0ce30a5fc17f33741135b4b490c850539d7357cb`
- Generated at: `2026-12-10T17:18:58.442338+00:00`
- Live: `false`

| Metric | Slice | Value | Unit | Reason |
| --- | --- | --- | --- | --- |
| precision_at_5 |  | 1.000000 | ratio |  |
| precision_at_10 |  | 1.000000 | ratio |  |
| precision_available | available=14 | 0.928571 | ratio |  |
| recall |  | 0.941176 | ratio |  |
| buyer_role_exact_set_accuracy |  | 0.761905 | ratio |  |
| per_role_precision_and_recall | importer, precision | 0.857143 | ratio |  |
| per_role_precision_and_recall | importer, recall | 0.750000 | ratio |  |
| per_role_precision_and_recall | distributor, precision | 1.000000 | ratio |  |
| per_role_precision_and_recall | distributor, recall | 0.750000 | ratio |  |
| per_role_precision_and_recall | wholesaler, precision | 1.000000 | ratio |  |
| per_role_precision_and_recall | wholesaler, recall | 0.666667 | ratio |  |
| per_role_precision_and_recall | retailer, precision | 1.000000 | ratio |  |
| per_role_precision_and_recall | retailer, recall | 1.000000 | ratio |  |
| per_role_precision_and_recall | private_label_brand, precision | 1.000000 | ratio |  |
| per_role_precision_and_recall | private_label_brand, recall | 1.000000 | ratio |  |
| per_role_precision_and_recall | oem_odm_sourcing_buyer, precision | 1.000000 | ratio |  |
| per_role_precision_and_recall | oem_odm_sourcing_buyer, recall | 1.000000 | ratio |  |
| per_role_precision_and_recall | foodservice_equipment_dealer, precision | 1.000000 | ratio |  |
| per_role_precision_and_recall | foodservice_equipment_dealer, recall | 1.000000 | ratio |  |
| per_role_precision_and_recall | end_buyer, precision | 1.000000 | ratio |  |
| per_role_precision_and_recall | end_buyer, recall | 1.000000 | ratio |  |
| per_role_precision_and_recall | competitor, precision | 1.000000 | ratio |  |
| per_role_precision_and_recall | competitor, recall | 0.500000 | ratio |  |
| per_role_precision_and_recall | unknown, precision | null | ratio | no_predictions |
| per_role_precision_and_recall | unknown, recall | null | ratio | labels_absent |
| evidence_integrity |  | 1.000000 | ratio |  |
| claim_support |  | 0.939394 | ratio |  |
| duplicate_rate |  | 1.000000 | ratio |  |
| false_merge_count |  | 0 | count |  |
| buying_signal_precision_by_directness | direct | 0.500000 | ratio |  |
| buying_signal_precision_by_directness | indirect | 1.000000 | ratio |  |
| buying_signal_precision_by_directness | inferred | 1.000000 | ratio |  |
| per_run_latency_ms | qualifying_buyers | 0.000000 | ms |  |
| per_run_latency_ms | missing_us_presence | 0.000000 | ms |  |
| per_run_latency_ms | contradicted_presence | 0.000000 | ms |  |
| per_run_latency_ms | competitor_only | 0.000000 | ms |  |
| per_run_latency_ms | foreign_headquarters_us_operations | 0.000000 | ms |  |
| per_run_latency_ms | duplicate_brands | 0.000000 | ms |  |
| per_run_latency_ms | irrelevant_publishers | 0.000000 | ms |  |
| per_run_latency_ms | unsupported_claim | 0.000000 | ms |  |
| per_run_latency_ms | snippet_only_evidence | 0.000000 | ms |  |
| per_run_latency_ms | unprocessed_candidate | 0.000000 | ms |  |
| per_run_latency_ms | unretrieved_relevant_buyer | 0.000000 | ms |  |
| median_latency_ms |  | 0.000000 | ms |  |
| provider_usage |  | {"input_tokens": null, "llm_calls": 82, "output_tokens": null, "page_fetches": 20, "procurement_calls": 0, "search_calls": 30, "token_reason": "tokens_not_returned"} | count |  |
| dollar_cost |  | null | usd | price_table_absent |
| cost_per_qualified_buyer |  | null | usd | price_table_absent |

Fixture precision is not production precision.
Dollar cost is null unless a checked-in price table with an effective date is present.
