import { expect, test } from "@playwright/test";
import { mkdir, readFile } from "node:fs/promises";
import path from "node:path";

const screenshots = path.join(__dirname, "../../docs/images/phase-07");

test.beforeAll(async () => {
  await mkdir(screenshots, { recursive: true });
  await mkdir(path.join(__dirname, "../test-results"), { recursive: true });
});

test("reviews a fixture run and downloads the CSV", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Research a U.S. buyer shortlist" })).toBeVisible();
  await expect(page.getByText("Offline demonstration.")).toBeVisible();
  await expect(page.getByRole("heading", { name: /chat/i })).toHaveCount(0);
  await expect(page.getByPlaceholder(/ask|chat|message the agent/i)).toHaveCount(0);
  await expect(page.getByLabel("Market")).toHaveValue("United States");
  await page.screenshot({ path: path.join(screenshots, "01-create-run.png"), fullPage: true });

  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByRole("heading", { name: "Qualified shortlist" })).toBeVisible();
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
  await expect(
    page.getByText("Verified U.S. commercial activity keeps this company eligible."),
  ).toBeVisible();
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
