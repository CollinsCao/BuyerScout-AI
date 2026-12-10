# BuyerScout evaluation report

This is an offline fixture benchmark. `live` is false. It is not a live research observation.
Real-world buyer-discovery effectiveness is unmeasured.

- Dataset: `home_appliances_v1` version 1
- Industry pack: `home_appliances` `abdd1721639011e95f07e00c34f80030b9eae53e26a247a3a75a7ecf7a83096a`
- Command: `uv run python -m app.evaluation --dataset home_appliances_v1 --output ../docs/evaluation/home_appliances_v1`
- Code revision: `80dc8dd560950fa18bf905d487752f91fdad5107`
- Generated at: `2026-12-10T18:17:17.221482+00:00`
- Live: `false`
- Provider mode: `fake`

| Metric | Aggregation | Slice | Numerator | Denominator | Value | Unit | Reason |
| --- | --- | --- | --- | --- | --- | --- | --- |
| precision_at_5 | pooled |  | 5 | 5 | 1.000000 | ratio |  |
| precision_at_10 | pooled |  | 10 | 10 | 1.000000 | ratio |  |
| precision_available | pooled | available=14 | 13 | 14 | 0.928571 | ratio |  |
| precision_at_5 | per_case | qualifying_buyers | 5 | 5 | 1.000000 | ratio |  |
| precision_at_10 | per_case | qualifying_buyers | 10 | 10 | 1.000000 | ratio |  |
| precision_available | per_case | qualifying_buyers, available=10 | 10 | 10 | 1.000000 | ratio |  |
| precision_at_5 | per_case | missing_us_presence |  |  | null | ratio | no_qualified_companies |
| precision_at_10 | per_case | missing_us_presence |  |  | null | ratio | no_qualified_companies |
| precision_available | per_case | missing_us_presence, available=0 |  |  | null | ratio | no_qualified_companies |
| precision_at_5 | per_case | contradicted_presence |  |  | null | ratio | no_qualified_companies |
| precision_at_10 | per_case | contradicted_presence |  |  | null | ratio | no_qualified_companies |
| precision_available | per_case | contradicted_presence, available=0 |  |  | null | ratio | no_qualified_companies |
| precision_at_5 | per_case | competitor_only |  |  | null | ratio | no_qualified_companies |
| precision_at_10 | per_case | competitor_only |  |  | null | ratio | no_qualified_companies |
| precision_available | per_case | competitor_only, available=0 |  |  | null | ratio | no_qualified_companies |
| precision_at_5 | per_case | foreign_headquarters_us_operations |  | 1 | null | ratio | insufficient_k |
| precision_at_10 | per_case | foreign_headquarters_us_operations |  | 1 | null | ratio | insufficient_k |
| precision_available | per_case | foreign_headquarters_us_operations, available=1 | 1 | 1 | 1.000000 | ratio |  |
| precision_at_5 | per_case | duplicate_brands |  | 2 | null | ratio | insufficient_k |
| precision_at_10 | per_case | duplicate_brands |  | 2 | null | ratio | insufficient_k |
| precision_available | per_case | duplicate_brands, available=2 | 2 | 2 | 1.000000 | ratio |  |
| precision_at_5 | per_case | irrelevant_publishers |  |  | null | ratio | no_qualified_companies |
| precision_at_10 | per_case | irrelevant_publishers |  |  | null | ratio | no_qualified_companies |
| precision_available | per_case | irrelevant_publishers, available=0 |  |  | null | ratio | no_qualified_companies |
| precision_at_5 | per_case | unsupported_claim |  | 1 | null | ratio | insufficient_k |
| precision_at_10 | per_case | unsupported_claim |  | 1 | null | ratio | insufficient_k |
| precision_available | per_case | unsupported_claim, available=1 | 0 | 1 | 0.000000 | ratio |  |
| precision_at_5 | per_case | snippet_only_evidence |  |  | null | ratio | no_qualified_companies |
| precision_at_10 | per_case | snippet_only_evidence |  |  | null | ratio | no_qualified_companies |
| precision_available | per_case | snippet_only_evidence, available=0 |  |  | null | ratio | no_qualified_companies |
| precision_at_5 | per_case | unprocessed_candidate |  |  | null | ratio | no_qualified_companies |
| precision_at_10 | per_case | unprocessed_candidate |  |  | null | ratio | no_qualified_companies |
| precision_available | per_case | unprocessed_candidate, available=0 |  |  | null | ratio | no_qualified_companies |
| precision_at_5 | per_case | unretrieved_relevant_buyer |  |  | null | ratio | no_qualified_companies |
| precision_at_10 | per_case | unretrieved_relevant_buyer |  |  | null | ratio | no_qualified_companies |
| precision_available | per_case | unretrieved_relevant_buyer, available=0 |  |  | null | ratio | no_qualified_companies |
| precision_at_5 | macro | available=1 |  | 1 | 1.000000 | ratio |  |
| precision_at_10 | macro | available=1 |  | 1 | 1.000000 | ratio |  |
| precision_available | macro | available=4 |  | 4 | 0.750000 | ratio |  |
| recall | pooled |  | 16 | 17 | 0.941176 | ratio |  |
| qualified_buyer_recall | pooled |  | 13 | 17 | 0.764706 | ratio |  |
| buyer_role_exact_set_accuracy | pooled |  | 16 | 21 | 0.761905 | ratio |  |
| per_role_precision_and_recall | pooled | importer, precision | 6 | 7 | 0.857143 | ratio |  |
| per_role_precision_and_recall | pooled | importer, recall | 6 | 8 | 0.750000 | ratio |  |
| per_role_precision_and_recall | pooled | distributor, precision | 3 | 3 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | distributor, recall | 3 | 4 | 0.750000 | ratio |  |
| per_role_precision_and_recall | pooled | wholesaler, precision | 2 | 2 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | wholesaler, recall | 2 | 3 | 0.666667 | ratio |  |
| per_role_precision_and_recall | pooled | retailer, precision | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | retailer, recall | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | private_label_brand, precision | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | private_label_brand, recall | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | oem_odm_sourcing_buyer, precision | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | oem_odm_sourcing_buyer, recall | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | foodservice_equipment_dealer, precision | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | foodservice_equipment_dealer, recall | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | end_buyer, precision | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | end_buyer, recall | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | competitor, precision | 1 | 1 | 1.000000 | ratio |  |
| per_role_precision_and_recall | pooled | competitor, recall | 1 | 2 | 0.500000 | ratio |  |
| per_role_precision_and_recall | pooled | unknown, precision |  |  | null | ratio | no_predictions |
| per_role_precision_and_recall | pooled | unknown, recall |  |  | null | ratio | labels_absent |
| evidence_integrity | pooled |  | 33 | 33 | 1.000000 | ratio |  |
| claim_support | pooled |  | 31 | 33 | 0.939394 | ratio |  |
| duplicate_rate | pooled |  | 1 | 1 | 1.000000 | ratio |  |
| false_merge_count | pooled |  | 0 | 1 | 0 | count |  |
| buying_signal_precision_by_directness | pooled | direct | 1 | 2 | 0.500000 | ratio |  |
| buying_signal_precision_by_directness | pooled | indirect | 1 | 1 | 1.000000 | ratio |  |
| buying_signal_precision_by_directness | pooled | inferred | 1 | 1 | 1.000000 | ratio |  |
| per_run_latency_ms | pooled | qualifying_buyers |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | missing_us_presence |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | contradicted_presence |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | competitor_only |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | foreign_headquarters_us_operations |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | duplicate_brands |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | irrelevant_publishers |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | unsupported_claim |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | snippet_only_evidence |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | unprocessed_candidate |  |  | 0.000000 | ms |  |
| per_run_latency_ms | pooled | unretrieved_relevant_buyer |  |  | 0.000000 | ms |  |
| median_latency_ms | pooled |  |  |  | 0.000000 | ms |  |
| fixture_execution_ms | diagnostic | qualifying_buyers |  |  | 25.263375 | ms |  |
| fixture_execution_ms | diagnostic | missing_us_presence |  |  | 11.622750 | ms |  |
| fixture_execution_ms | diagnostic | contradicted_presence |  |  | 11.830500 | ms |  |
| fixture_execution_ms | diagnostic | competitor_only |  |  | 11.694000 | ms |  |
| fixture_execution_ms | diagnostic | foreign_headquarters_us_operations |  |  | 11.560583 | ms |  |
| fixture_execution_ms | diagnostic | duplicate_brands |  |  | 11.812250 | ms |  |
| fixture_execution_ms | diagnostic | irrelevant_publishers |  |  | 11.170792 | ms |  |
| fixture_execution_ms | diagnostic | unsupported_claim |  |  | 11.418333 | ms |  |
| fixture_execution_ms | diagnostic | snippet_only_evidence |  |  | 11.047792 | ms |  |
| fixture_execution_ms | diagnostic | unprocessed_candidate |  |  | 7.626084 | ms |  |
| fixture_execution_ms | diagnostic | unretrieved_relevant_buyer |  |  | 10.638416 | ms |  |
| fixture_execution_ms | diagnostic |  |  |  | 11.560583 | ms |  |
| provider_usage | pooled |  |  |  | {"input_tokens": null, "llm_calls": 82, "output_tokens": null, "page_fetches": 20, "procurement_calls": 0, "search_calls": 30, "token_reason": "tokens_not_returned"} | count |  |
| dollar_cost | pooled |  |  |  | null | usd | price_table_absent |
| cost_per_qualified_buyer | pooled |  |  |  | null | usd | price_table_absent |

Fixture precision is not production precision.
Pooled precision ranks qualified companies from every case together. It is not single-request Precision@K.
Per-case precision keeps insufficient_k when that case has fewer than K qualified companies. Macro precision is the unweighted mean of the per-case values that have a denominator, and its denominator is the number of cases in that mean.
`recall` is candidate-discovery recall. A relevant domain counts when any persisted company row carries it. `qualified_buyer_recall` counts only qualified companies. Live runs leave both null with reason open_world.
`duplicate_rate` divides extra predicted companies by the number of gold duplicate clusters. It is not the fraction of all companies that are duplicates.
`per_run_latency_ms` is the stored fixture clock. `fixture_execution_ms` is a local monotonic diagnostic. It is not field latency and it is not a performance threshold.
Fixture provider usage counts fake provider calls. It is not billable usage. Dollar cost is null unless a checked-in price table with an effective date is present.
