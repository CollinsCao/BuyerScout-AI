import type { Company, Industry, ResearchRun } from "@/lib/types";

export const API_ORIGIN =
  process.env.NEXT_PUBLIC_BUYERSCOUT_API_ORIGIN ?? "http://127.0.0.1:8000";

export const SAMPLE_BRIEF =
  "Residential dishwashers for sale to United States importers, distributors, and wholesalers.";

export const SAMPLE_ROLES = ["importer", "distributor", "wholesaler"] as const;

export const COMPANY_PAGE_SIZE = 50;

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

export function listIndustries(): Promise<{
  industries: Industry[];
  demo_mode: boolean;
  provider_mode?: "fake" | "demo" | "live";
}> {
  return request("/api/v1/industries");
}

export function listRuns(): Promise<{ runs: ResearchRun[] }> {
  return request("/api/v1/research-runs?limit=8");
}

export function getRun(runId: string): Promise<ResearchRun> {
  return request(`/api/v1/research-runs/${runId}`);
}

export function listCompanies(
  runId: string,
  offset = 0,
): Promise<{ companies: Company[]; limit: number; offset: number }> {
  const params = new URLSearchParams({
    limit: String(COMPANY_PAGE_SIZE),
    offset: String(offset),
  });
  return request(`/api/v1/research-runs/${runId}/companies?${params.toString()}`);
}

export function getCompany(runId: string, companyId: string): Promise<Company> {
  return request(`/api/v1/research-runs/${runId}/companies/${companyId}`);
}

export function createRun(
  input: {
    productDescription: string;
    buyerCategories: string[];
  },
  idempotencyKey: string,
): Promise<{ id: string; status: string }> {
  const init: RequestInit = {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({
      industry_id: "home_appliances",
      product_description: input.productDescription,
      target_geography: { country: "US" },
      buyer_categories: input.buyerCategories,
    }),
  };
  const send = () => request<{ id: string; status: string }>("/api/v1/research-runs", init);
  return send().catch((error: unknown): Promise<{ id: string; status: string }> => {
    if (error instanceof TypeError) return send();
    throw error;
  });
}

export function cancelRun(runId: string): Promise<{ id: string; status: string }> {
  return request(`/api/v1/research-runs/${runId}/cancel`, { method: "POST" });
}
