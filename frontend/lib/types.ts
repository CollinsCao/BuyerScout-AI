export type ResearchProgress = {
  stage: string | null;
  queries_executed: number;
  search_budget_consumed: number;
  companies_discovered: number;
  unique_companies: number;
  companies_researched: number;
  qualified_companies: number;
  provider_usage: Record<string, number>;
};

export type ResearchRun = {
  id: string;
  status: string;
  stop_reason: string | null;
  error_code: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  industry_id: string;
  industry_pack_version: number;
  industry_pack_hash: string;
  provider_mode: ProviderMode;
  fixture_notice: string;
  progress: ResearchProgress;
  queries?: SearchQueryRecord[];
  discovery_records?: DiscoveryRecord[];
  checkpoints?: CheckpointRecord[];
};

export type CheckpointRecord = {
  node_name: string;
  sequence: number;
  state: Record<string, string>;
};

export type SearchQueryRecord = {
  iteration: number;
  text: string;
  intent: string;
  rationale: string;
};

export type DiscoveryRecord = {
  source_url: string;
  publisher_domain: string;
  source_class: string;
  title: string;
  lead_name: string | null;
  outcome: string;
  note: string;
};

export type FetchFailure = {
  url: string;
  error_category: string;
  http_status: number | null;
  robots_outcome: string;
  redirect_outcome: string;
  attempt_count: number;
  elapsed_ms: number;
  retryable: boolean;
};

export type Evidence = {
  url: string;
  source_type: string;
  excerpt: string;
  retrieved_at: string;
};

export type Claim = {
  claim_type: string;
  value: string;
  status: string;
};

export type BuyingSignal = {
  signal_type: string;
  directness: string;
  summary: string;
  source_date: string | null;
};

export type Company = {
  company_id: string;
  canonical_name: string;
  canonical_domain: string | null;
  us_presence: string | null;
  geographies: string[];
  buyer_roles: string[];
  qualification: string;
  score_earned: number | null;
  score_applicable: number | null;
  normalized_score: string;
  score_breakdown: Record<string, number>;
  qualification_reasons: string[];
  evidence: Evidence[];
  buying_signals: BuyingSignal[];
  claims: Claim[];
  provider_mode: ProviderMode;
  fixture_notice: string;
  identity_status?: "provisional" | "confirmed" | "legacy_unknown";
  fetch_failures?: FetchFailure[];
  processing_status?: "scored" | "unprocessed";
  content_quality?: string | null;
  extraction_outcome?: string | null;
};

export type ProviderMode = "fake" | "demo" | "live";

export function modeLabel(mode: ProviderMode | undefined): string {
  if (mode === "demo") return "Offline demo";
  if (mode === "live") return "Live discovery";
  return "Not live discovery";
}

export type Industry = {
  id: string;
  display_name: string;
  version: number;
  content_hash: string;
  buyer_roles: string[];
};
