import { expect, test, type Page, type Route } from "@playwright/test";
import { mkdir, readFile } from "node:fs/promises";
import path from "node:path";

const screenshots = path.join(__dirname, "../../docs/images/phase-07");

async function expectRunSettled(page: Page): Promise<void> {
  await expect(page.getByRole("link", { name: "Export CSV" })).toBeVisible();
}

test.beforeAll(async () => {
  await mkdir(screenshots, { recursive: true });
  await mkdir(path.join(__dirname, "../test-results"), { recursive: true });
});

test("reviews a fixture run and downloads the CSV", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Research a U.S. buyer shortlist" })).toBeVisible();
  await expect(page.getByText("Offline demonstration.")).toBeVisible();
  await expect(page.getByRole("banner").getByText("Offline demo", { exact: true })).toBeVisible();
  await expect(page.getByText("not real buyers")).toBeVisible();
  await expect(page.getByRole("heading", { name: /chat/i })).toHaveCount(0);
  await expect(page.getByPlaceholder(/ask|chat|message the agent/i)).toHaveCount(0);
  await expect(page.getByLabel("Market")).toHaveValue("United States");
  await page.screenshot({ path: path.join(screenshots, "01-create-run.png"), fullPage: true });

  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByRole("heading", { name: "Qualified shortlist" })).toBeVisible();
  await expect(
    page.getByText("These companies are checked-in fixtures and are not real buyers."),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "Harbor Appliance Imports" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Rheinwerk Kitchen Supply" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Overseas Appliance Trading" })).toBeVisible();
  await expect(page.getByText("verified U.S. market presence is required").first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Summit Appliance Manufacturing" })).toBeVisible();
  await expect(page.getByText("competitor-only")).toBeVisible();
  await expect(page.getByRole("link", { name: "Export CSV" })).toBeVisible();
  await page.screenshot({ path: path.join(screenshots, "02-ranked-results.png"), fullPage: true });

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export CSV" }).click();
  const download = await downloadPromise;
  const csvPath = path.join(__dirname, "../test-results/export-check.csv");
  await download.saveAs(csvPath);
  const csv = await readFile(csvPath, "utf8");
  expect(csv.split("\n")[0]).toContain("company_name,primary_domain,qualification");
  expect(csv).toContain("Harbor Appliance Imports");
  expect(csv).toContain("Overseas Appliance Trading");
  expect(csv).toContain("unqualified");

  await page.getByRole("link", { name: "Rheinwerk Kitchen Supply" }).click();
  await expect(page.getByRole("heading", { name: "Rheinwerk Kitchen Supply" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Score" })).toBeVisible();
  await expect(page.getByText("Geographic relevance")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Verified claims" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Evidence" })).toBeVisible();
  await expect(page.getByRole("link", { name: "https://rheinwerk.example/us" }).first()).toBeVisible();
  await expect(page.getByText("headquartered in Germany")).toBeVisible();
  await expect(page.getByText("Headquarters are outside the United States")).toHaveCount(0);
  await expect(page.getByRole("main").getByText("Verified", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Buying signals" })).toBeVisible();
  await page.screenshot({
    path: path.join(screenshots, "03-foreign-headquarters.png"),
    fullPage: true,
  });

  await page.getByRole("link", { name: "Back to the run" }).click();
  await page.getByRole("link", { name: "Overseas Appliance Trading" }).click();
  await expect(page.getByRole("heading", { name: "Overseas Appliance Trading" })).toBeVisible();
  await expect(
    page.locator("li").filter({ hasText: "verified U.S. market presence is required" }).first(),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Score" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Evidence" })).toBeVisible();
  await page.screenshot({
    path: path.join(screenshots, "04-missing-us-presence.png"),
    fullPage: true,
  });
});

test("completes two consecutive offline demonstration runs", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByRole("link", { name: "Harbor Appliance Imports" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Overseas Appliance Trading" })).toBeVisible();
  await expectRunSettled(page);
  const first = page.url();
  await page.goto("/");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByRole("link", { name: "Harbor Appliance Imports" })).toBeVisible();
  await expectRunSettled(page);
  await expect(page.getByText("This shortlist is the offline demonstration catalog")).toBeVisible();
  const second = page.url();
  expect(second).not.toBe(first);
  await expect(page.locator("p.font-mono")).toHaveText(runIdFrom(second));
  await page.goto(first);
  await expect(page.getByRole("link", { name: "Summit Appliance Manufacturing" })).toBeVisible();
  await expect(page.locator("p.font-mono")).toHaveText(runIdFrom(first));
  await expect(page.locator("p.font-mono")).not.toHaveText(runIdFrom(second));
});

test("reuses one idempotency key until the research request changes", async ({ page }) => {
  const keys: string[] = [];
  await page.route(
    (url) => url.pathname === "/api/v1/research-runs",
    async (route) => {
      if (route.request().method() !== "POST") {
        await route.continue();
        return;
      }
      keys.push(route.request().headers()["idempotency-key"] ?? "");
      if (keys.length === 1) {
        await fulfillJson(route, 500, { error: { message: "temporary failure" } });
        return;
      }
      await route.continue();
    },
  );

  await page.goto("/");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByText("temporary failure")).toBeVisible();
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByRole("heading", { name: "Qualified shortlist" })).toBeVisible();
  await expectRunSettled(page);
  const firstUrl = page.url();

  await page.goto("/");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByRole("heading", { name: "Qualified shortlist" })).toBeVisible();
  await expectRunSettled(page);
  expect(page.url()).not.toBe(firstUrl);
  expect(keys[0]).toMatch(/\S/);
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
  expect(new Set(keys).size).toBe(2);
});

test("a changed brief receives a new idempotency key", async ({ page }) => {
  const keys: string[] = [];
  await page.route(
    (url) => url.pathname === "/api/v1/research-runs",
    async (route) => {
      if (route.request().method() !== "POST") {
        await route.continue();
        return;
      }
      keys.push(route.request().headers()["idempotency-key"] ?? "");
      if (keys.length === 1) {
        await fulfillJson(route, 500, { error: { message: "temporary failure" } });
        return;
      }
      await route.continue();
    },
  );

  await page.goto("/");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByText("temporary failure")).toBeVisible();
  await page.getByLabel("Product description").fill(
    "Residential dishwashers for sale to United States importers, distributors, and wholesalers. Revised brief.",
  );
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByRole("heading", { name: "Qualified shortlist" })).toBeVisible();
  await expectRunSettled(page);
  expect(keys[0]).not.toBe(keys[1]);
});

test("a double-click submits one research request", async ({ page }) => {
  let posts = 0;
  let release: () => void = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    (url) => url.pathname === "/api/v1/research-runs",
    async (route) => {
      if (route.request().method() !== "POST") {
        await route.continue();
        return;
      }
      posts += 1;
      await gate;
      await route.continue();
    },
  );

  await page.goto("/");
  await expect(page.getByRole("button", { name: "Start research" })).toBeEnabled();
  await page.getByRole("button", { name: "Start research" }).dblclick();
  await expect.poll(() => posts).toBe(1);
  await page.waitForTimeout(300);
  expect(posts).toBe(1);
  release();
  await expect(page).toHaveURL(/\/runs\//, { timeout: 45_000 });
  await expect(page.getByRole("heading", { name: "Qualified shortlist" })).toBeVisible();
  await expectRunSettled(page);
});

test("shows a historical identity that a retrieved page does not support", async ({ page }) => {
  const company = {
    ...companyRecord(1, "unqualified"),
    canonical_name: "Trade Data Title",
    identity_status: "legacy_unknown",
  };
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}`,
    async (route) => {
      await fulfillJson(route, 200, researchRun(RUN_A, "completed_partial", 1, 0));
    },
  );
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}/companies`,
    async (route) => {
      await fulfillJson(route, 200, { companies: [company], limit: 50, offset: 0 });
    },
  );
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}/companies/${company.company_id}`,
    async (route) => {
      await fulfillJson(route, 200, company);
    },
  );

  await page.goto(`/runs/${RUN_A}`);
  await expect(page.getByText("Historical identity not confirmed")).toBeVisible();
  await page.getByRole("link", { name: "Trade Data Title" }).click();
  await expect(
    page.getByText("Historical identity. The stored name is not supported by a retrieved page."),
  ).toBeVisible();
});

test("shows an empty result instead of a live shortlist", async ({ page }) => {
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}`,
    async (route) => {
      await fulfillJson(route, 200, researchRun(RUN_A, "completed", 0, 0));
    },
  );
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}/companies`,
    async (route) => {
      await fulfillJson(route, 200, { companies: [], limit: 50, offset: 0 });
    },
  );

  await page.goto(`/runs/${RUN_A}`);
  await expect(page.getByText("No company cleared every qualification gate.")).toBeVisible();
  await expect(page.getByText("catalog is not loaded")).toBeVisible();
  await expect(page.getByText("not real buyers")).toBeVisible();
  await expect(page.getByRole("link", { name: "Harbor Appliance Imports" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Load more companies" })).toHaveCount(0);
  await expect(page.getByLabel("Qualified count")).toHaveText("0");
  await expect(page.getByLabel("Held count")).toHaveText("0");
});

test("cancels a running research run", async ({ page }) => {
  let cancelled = false;
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_B}/cancel`,
    async (route) => {
      expect(route.request().method()).toBe("POST");
      cancelled = true;
      await fulfillJson(route, 202, { id: RUN_B, status: "cancelled" });
    },
  );
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_B}`,
    async (route) => {
      await fulfillJson(route, 200, researchRun(RUN_B, cancelled ? "cancelled" : "running", 0, 0));
    },
  );
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_B}/companies`,
    async (route) => {
      await fulfillJson(route, 200, { companies: [], limit: 50, offset: 0 });
    },
  );

  await page.goto(`/runs/${RUN_B}`);
  await expect(page.getByRole("button", { name: "Cancel run" })).toBeVisible();
  await expect(page.getByText("Research is still running.")).toBeVisible();
  await page.getByRole("button", { name: "Cancel run" }).click();
  await expect(page.getByText("Cancelled", { exact: true })).toBeVisible();
  await expect(page.getByText("Cancelled by the operator")).toBeVisible();
  await expect(page.getByRole("button", { name: "Cancel run" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Export CSV" })).toHaveCount(0);
  expect(cancelled).toBe(true);
});

test("loads a second page when a run has more than 50 companies", async ({ page }) => {
  const rows = Array.from({ length: 51 }, (_, index) =>
    companyRecord(index + 1, index < 30 ? "qualified" : "unqualified"),
  );
  const requests: string[] = [];
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}`,
    async (route) => {
      await fulfillJson(route, 200, researchRun(RUN_A, "completed", 51, 30));
    },
  );
  await page.route(
    (url) => url.pathname.endsWith("/companies"),
    async (route) => {
      const url = new URL(route.request().url());
      requests.push(`${url.pathname}${url.search}`);
      expect(url.pathname).toContain(RUN_A);
      const offset = Number(url.searchParams.get("offset") ?? "0");
      const limit = Number(url.searchParams.get("limit") ?? "0");
      expect(limit).toBe(50);
      await fulfillJson(route, 200, {
        companies: rows.slice(offset, offset + limit),
        limit,
        offset,
      });
    },
  );

  await page.goto(`/runs/${RUN_A}`);
  await expect(page.getByText("Showing 50 of 51 researched companies.")).toBeVisible();
  await expect(page.getByLabel("Qualified count")).toHaveText("30");
  await expect(page.getByLabel("Held count")).toHaveText("21");
  await expect(page.getByRole("link", { name: "Rank 01" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Rank 50" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Rank 51" })).toHaveCount(0);
  await page.getByRole("button", { name: "Load more companies" }).click();
  await expect(page.getByRole("link", { name: "Rank 51" })).toBeVisible();
  await expect(page.getByText("Showing 51 of 51 researched companies.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Load more companies" })).toHaveCount(0);
  expect(requests.some((item) => item.includes("offset=0"))).toBe(true);
  expect(requests.some((item) => item.includes("offset=50"))).toBe(true);
  expect(requests.every((item) => item.includes(RUN_A))).toBe(true);
});

test("shows a company-list error and retries the same run", async ({ page }) => {
  let attempts = 0;
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}`,
    async (route) => {
      await fulfillJson(route, 200, researchRun(RUN_A, "completed", 1, 1));
    },
  );
  await page.route(
    (url) => url.pathname.endsWith("/companies"),
    async (route) => {
      const url = new URL(route.request().url());
      expect(url.pathname).toContain(RUN_A);
      attempts += 1;
      if (attempts === 1) {
        await fulfillJson(route, 500, { error: { message: "company list failed" } });
        return;
      }
      await fulfillJson(route, 200, {
        companies: [companyRecord(1, "qualified")],
        limit: 50,
        offset: 0,
      });
    },
  );

  await page.goto(`/runs/${RUN_A}`);
  await expect(page.getByRole("alert").filter({ hasText: "company list failed" })).toBeVisible();
  await page.getByRole("button", { name: "Retry company list" }).click();
  await expect(page.getByRole("link", { name: "Rank 01" })).toBeVisible();
  await expect(page.getByLabel("Qualified count")).toHaveText("1");
  expect(attempts).toBe(2);
});

test("shows a loading state while companies are requested", async ({ page }) => {
  let release: () => void = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}`,
    async (route) => {
      await fulfillJson(route, 200, researchRun(RUN_A, "completed", 1, 1));
    },
  );
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}/companies`,
    async (route) => {
      await gate;
      await fulfillJson(route, 200, {
        companies: [companyRecord(1, "qualified")],
        limit: 50,
        offset: 0,
      });
    },
  );

  await page.goto(`/runs/${RUN_A}`);
  await expect(page.getByText("Loading companies.")).toBeVisible();
  release();
  await expect(page.getByRole("link", { name: "Rank 01" })).toBeVisible();
});

test("does not keep companies from the previous run", async ({ page }) => {
  await page.route(
    (url) => /^\/api\/v1\/research-runs\/[^/]+$/.test(url.pathname),
    async (route) => {
      const id = new URL(route.request().url()).pathname.split("/").pop() ?? "";
      await fulfillJson(route, 200, researchRun(id, "completed", 1, 1));
    },
  );
  await page.route(
    (url) => url.pathname.endsWith("/companies"),
    async (route) => {
      const id = new URL(route.request().url()).pathname.split("/")[4] ?? "";
      const name = id === RUN_A ? "Only Run A" : "Only Run B";
      await fulfillJson(route, 200, {
        companies: [{ ...companyRecord(1, "qualified"), canonical_name: name, company_id: id }],
        limit: 50,
        offset: 0,
      });
    },
  );

  await page.goto(`/runs/${RUN_A}`);
  await expect(page.getByRole("link", { name: "Only Run A" })).toBeVisible();
  await page.goto(`/runs/${RUN_B}`);
  await expect(page.getByRole("link", { name: "Only Run B" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Only Run A" })).toHaveCount(0);
  await expect(page.locator("p.font-mono")).toHaveText(RUN_B);
});

const RUN_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1";
const RUN_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2";

function runIdFrom(url: string): string {
  return new URL(url).pathname.split("/").pop() ?? "";
}

async function fulfillJson(route: Route, status: number, body: unknown): Promise<void> {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

function researchRun(id: string, status: string, researched: number, qualified: number) {
  const terminal = status !== "running" && status !== "queued";
  return {
    id,
    status,
    stop_reason: status === "cancelled" ? "cancelled" : terminal ? "no_new_domains" : null,
    error_code: null,
    created_at: "2026-12-07T18:00:00.000Z",
    started_at: "2026-12-07T18:00:01.000Z",
    finished_at: terminal ? "2026-12-07T18:00:02.000Z" : null,
    industry_id: "home_appliances",
    industry_pack_version: 1,
    industry_pack_hash: "fixture",
    provider_mode: "fake" as const,
    fixture_notice:
      "provider_mode is fake. Live discovery is off and the offline demonstration catalog is not loaded. Companies in this response are not real buyers.",
    progress: {
      stage: status,
      queries_executed: 0,
      search_budget_consumed: 0,
      companies_discovered: researched,
      unique_companies: researched,
      companies_researched: researched,
      qualified_companies: qualified,
      provider_usage: { search: 0, fetch: 0, procurement: 0, llm: 0 },
    },
  };
}

function companyRecord(index: number, qualification: "qualified" | "unqualified") {
  const number = String(index).padStart(2, "0");
  return {
    company_id: `00000000-0000-4000-8000-${String(index).padStart(12, "0")}`,
    canonical_name: `Rank ${number}`,
    canonical_domain: `rank-${number}.example`,
    us_presence: qualification === "qualified" ? "verified" : null,
    geographies: [] as string[],
    buyer_roles: ["importer"],
    qualification,
    score_earned: 10,
    score_applicable: 20,
    normalized_score: "50.0",
    score_breakdown: { product_relevance: 10 },
    qualification_reasons:
      qualification === "qualified" ? [] : ["verified U.S. market presence is required"],
    evidence: [],
    buying_signals: [],
    claims: [],
    provider_mode: "fake" as const,
    fixture_notice: "provider_mode is fake. Companies in this response are not real buyers.",
  };
}

test("a loading live run does not show the offline fixture notice", async ({ page }) => {
  let release: () => void = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const live = {
    ...researchRun(RUN_A, "completed_partial", 0, 0),
    provider_mode: "live" as const,
    fixture_notice:
      "provider_mode is live. Companies and evidence in this run came from provider results. An empty qualified shortlist is a valid result.",
  };
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}`,
    async (route) => {
      await gate;
      await fulfillJson(route, 200, live);
    },
  );
  await page.route(
    (url) => url.pathname === `/api/v1/research-runs/${RUN_A}/companies`,
    async (route) => {
      await fulfillJson(route, 200, { companies: [], limit: 50, offset: 0 });
    },
  );

  await page.goto(`/runs/${RUN_A}`);
  await expect(page.getByText("Loading the research run.")).toBeVisible();
  await expect(
    page.getByText(
      "Offline demonstration. Companies on this screen come from checked-in fixtures and are not real buyers.",
    ),
  ).toHaveCount(0);
  release();
  await expect(page.getByText("provider_mode is live.")).toBeVisible();
  await expect(
    page.getByText(
      "Offline demonstration. Companies on this screen come from checked-in fixtures and are not real buyers.",
    ),
  ).toHaveCount(0);
});
