# home_appliances_v1 label provenance

The gold labels in `home_appliances_v1.py` were written from each case narrative and the offline page text. They were not copied from a research-run prediction. The same author wrote the page text and the labels, so this fixture does not measure a live model. The runner passes only `research_input` and `provider_responses` into `run_research`, and it compares labels after that call returns.

Discovery receives `research_input` and `provider_responses` only. The domain `unretrieved-buyer.example` is a relevant buyer in the gold file and is absent from every search result and page body.

`relevant_buyer` is the human judgment that the organization is a buyer for this United States home-appliances request. A missing or contradicted U.S. presence, a competitor, and a publisher are not relevant buyers. A foreign headquarters does not by itself remove a company that has a verified U.S. operation.

No price table is checked in. Provider usage is measured. Dollar cost stays null until a table with an effective date is added.
