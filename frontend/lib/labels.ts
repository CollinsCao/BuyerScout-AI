const ROLES: Record<string, string> = {
  importer: "Importer",
  distributor: "Distributor",
  wholesaler: "Wholesaler",
  retailer: "Retailer",
  private_label_brand: "Private-label brand",
  oem_odm_sourcing_buyer: "OEM/ODM sourcing buyer",
  foodservice_equipment_dealer: "Foodservice dealer",
  end_buyer: "End buyer",
  competitor: "Competitor",
  unknown: "Unknown",
};

const COMPONENTS: Record<string, { label: string; maximum: number }> = {
  product_relevance: { label: "Product relevance", maximum: 25 },
  buyer_role_compatibility: { label: "Buyer role", maximum: 20 },
  geographic_relevance: { label: "Geographic relevance", maximum: 15 },
  commercial_fit: { label: "Commercial fit", maximum: 15 },
  buying_signal_strength: { label: "Buying signals", maximum: 15 },
  evidence_quality: { label: "Evidence quality", maximum: 10 },
};

const COMPONENT_ORDER = [
  "product_relevance",
  "buyer_role_compatibility",
  "geographic_relevance",
  "commercial_fit",
  "buying_signal_strength",
  "evidence_quality",
];

export function roleLabel(role: string): string {
  return ROLES[role] ?? role;
}

export function presenceLabel(value: string | null): string {
  if (value === "verified") return "Verified";
  if (value === "not_found") return "Not found";
  if (value === "contradicted") return "Contradicted";
  return "Unknown";
}

export function qualificationLabel(value: string): string {
  if (value === "qualified") return "Qualified";
  if (value === "rejected") return "Rejected";
  if (value === "unqualified") return "Not qualified";
  if (value === "unprocessed") return "Not scored";
  return value;
}

export function statusLabel(value: string): string {
  if (value === "queued") return "Queued";
  if (value === "running") return "Researching";
  if (value === "completed") return "Completed";
  if (value === "completed_partial") return "Partial";
  if (value === "failed") return "Failed";
  if (value === "cancelled") return "Cancelled";
  return value;
}

export function stopReasonLabel(value: string | null): string {
  if (value === "target_met") return "Qualified target reached";
  if (value === "no_new_domains") return "No further new companies";
  if (value === "iterations_exhausted") return "Iteration limit reached";
  if (value === "budget_exhausted") return "Research budget exhausted";
  if (value === "provider_failure") return "A provider call failed";
  if (value === "cancelled") return "Cancelled by the operator";
  return value ?? "In progress";
}

export function stageLabel(value: string | null): string {
  if (!value) return "Waiting";
  return value.replaceAll("_", " ");
}

export function claimLabel(value: string): string {
  return value.replaceAll("_", " ");
}

export function componentRows(scores: Record<string, number>): Array<{
  key: string;
  label: string;
  points: number;
  maximum: number;
}> {
  return COMPONENT_ORDER.filter((key) => key in scores).map((key) => ({
    key,
    label: COMPONENTS[key]?.label ?? key,
    points: scores[key] ?? 0,
    maximum: COMPONENTS[key]?.maximum ?? Math.max(scores[key] ?? 0, 1),
  }));
}

export function formatWhen(value: string | null): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "UTC",
  }).format(parsed);
}
