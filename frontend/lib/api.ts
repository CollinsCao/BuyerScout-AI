import type { Company, Industry, ResearchRun } from "@/lib/types";

export const API_ORIGIN =
  process.env.NEXT_PUBLIC_BUYERSCOUT_API_ORIGIN ?? "http://127.0.0.1:8000";

export const SAMPLE_BRIEF =
  "Residential dishwashers for sale to United States importers, distributors, and wholesalers.";

export const SAMPLE_ROLES = ["importer", "distributor", "wholesaler"] as const;

const TERMINAL = new Set(["completed", "completed_partial", "failed", "cancelled"]);

export function isTerminal(status: string): boolean {
  return TERMINAL.has(status);
}

export function canExport(status: string): boolean {
  return status === "completed" || status === "completed_partial";
}

export function exportUrl(runId: string): string {
  return `${API_ORIGIN}/api/v1/research-runs/${runId}/export.csv`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_ORIGIN}${path}`, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    let message = `The research API returned ${response.status}.`;
    try {
      const body = (await response.json()) as { error?: { message?: string } };
      if (body.error?.message) {
        message = body.error.message;
      }
    } catch {
      message = `The research API returned ${response.status}.`;
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export function listIndustries(): Promise<{ industries: Industry[] }> {
  return request("/api/v1/industries");
}

export function listRuns(): Promise<{ runs: ResearchRun[] }> {
  return request("/api/v1/research-runs?limit=8");
}

export function getRun(runId: string): Promise<ResearchRun> {
  return request(`/api/v1/research-runs/${runId}`);
}

export function listCompanies(runId: string): Promise<{ companies: Company[] }> {
  return request(`/api/v1/research-runs/${runId}/companies?limit=50`);
}

export function getCompany(runId: string, companyId: string): Promise<Company> {
  return request(`/api/v1/research-runs/${runId}/companies/${companyId}`);
}

export function createRun(input: {
  productDescription: string;
  buyerCategories: string[];
}): Promise<{ id: string; status: string }> {
  return request("/api/v1/research-runs", {
    method: "POST",
    body: JSON.stringify({
      industry_id: "home_appliances",
      product_description: input.productDescription,
      target_geography: { country: "US" },
      buyer_categories: input.buyerCategories,
    }),
  });
}

export function cancelRun(runId: string): Promise<{ id: string; status: string }> {
  return request(`/api/v1/research-runs/${runId}/cancel`, { method: "POST" });
}
