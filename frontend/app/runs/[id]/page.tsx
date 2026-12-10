"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { StatusBadge } from "@/components/badges";
import { CompanyTable } from "@/components/company-table";
import { FixtureNotice, Shell } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { canExport, cancelRun, exportUrl, getRun, isTerminal, listCompanies } from "@/lib/api";
import { stageLabel, stopReasonLabel } from "@/lib/labels";
import { modeLabel, type Company, type ResearchRun } from "@/lib/types";

export default function RunRoute() {
  return (
    <Suspense fallback={<Shell><p className="text-sm text-[#5c6b78]">Loading the research run.</p></Shell>}>
      <RunPage />
    </Suspense>
  );
}

function pageContinues(received: number, limit: number, loaded: number, researched: number): boolean {
  return received === limit && loaded < researched;
}

function RunPage() {
  const params = useParams<{ id: string }>();
  const runId = params.id;
  const [run, setRun] = useState<ResearchRun | null>(null);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [companiesError, setCompaniesError] = useState<string | null>(null);
  const [loadingCompanies, setLoadingCompanies] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [loadedRunId, setLoadedRunId] = useState(runId);
  const generation = useRef(0);
  if (loadedRunId !== runId) {
    setLoadedRunId(runId);
    setRun(null);
    setCompanies([]);
    setError(null);
    setCompaniesError(null);
    setHasMore(false);
    setLoadingCompanies(false);
  }

  useEffect(() => {
    const current = generation.current + 1;
    generation.current = current;
    let timer = 0;
    let announced = false;

    async function load() {
      try {
        const next = await getRun(runId);
        if (generation.current !== current) return;
        setRun((previous) => {
          if (previous && isTerminal(previous.status) && !isTerminal(next.status)) return previous;
          return next;
        });
        setError(null);
        if (next.progress.companies_researched > 0 || isTerminal(next.status)) {
          if (!announced) setLoadingCompanies(true);
          try {
            const page = await listCompanies(runId, 0);
            if (generation.current !== current) return;
            setCompanies(page.companies);
            setHasMore(
              isTerminal(next.status) &&
                pageContinues(
                  page.companies.length,
                  page.limit,
                  page.companies.length,
                  next.progress.companies_researched,
                ),
            );
            setCompaniesError(null);
            announced = true;
          } catch (caught: unknown) {
            if (generation.current === current) {
              setCompaniesError(messageFrom(caught, "The company list could not be loaded."));
            }
          } finally {
            if (generation.current === current) setLoadingCompanies(false);
          }
        }
        if (generation.current === current && !isTerminal(next.status)) {
          timer = window.setTimeout(() => void load(), 1000);
        }
      } catch (caught: unknown) {
        if (generation.current === current) {
          setError(messageFrom(caught, "The research run could not be loaded."));
        }
      }
    }

    void load();
    return () => {
      generation.current += 1;
      window.clearTimeout(timer);
    };
  }, [runId]);

  async function onCancel() {
    setError(null);
    const current = generation.current;
    try {
      await cancelRun(runId);
      const next = await getRun(runId);
      if (generation.current === current) setRun(next);
    } catch (caught: unknown) {
      setError(messageFrom(caught, "The run could not be cancelled."));
    }
  }

  async function loadMore() {
    if (!run || loadingCompanies || !hasMore) return;
    const current = generation.current;
    const offset = companies.length;
    const researched = run.progress.companies_researched;
    setLoadingCompanies(true);
    setCompaniesError(null);
    try {
      const page = await listCompanies(runId, offset);
      if (generation.current !== current) return;
      setCompanies((existing) => {
        const seen = new Set(existing.map((company) => company.company_id));
        const added = page.companies.filter((company) => !seen.has(company.company_id));
        return [...existing, ...added];
      });
      setHasMore(pageContinues(page.companies.length, page.limit, offset + page.companies.length, researched));
    } catch (caught: unknown) {
      if (generation.current === current) {
        setCompaniesError(messageFrom(caught, "The company list could not be loaded."));
      }
    } finally {
      if (generation.current === current) setLoadingCompanies(false);
    }
  }

  async function retryCompanies() {
    const current = generation.current;
    setLoadingCompanies(true);
    setCompaniesError(null);
    try {
      const page = await listCompanies(runId, 0);
      if (generation.current !== current) return;
      setCompanies(page.companies);
      const researched = run?.progress.companies_researched ?? page.companies.length;
      setHasMore(
        Boolean(run && isTerminal(run.status)) &&
          pageContinues(page.companies.length, page.limit, page.companies.length, researched),
      );
    } catch (caught: unknown) {
      if (generation.current === current) {
        setCompaniesError(messageFrom(caught, "The company list could not be loaded."));
      }
    } finally {
      if (generation.current === current) setLoadingCompanies(false);
    }
  }

  const qualified = companies.filter((company) => company.qualification === "qualified");
  const unprocessed = companies.filter(
    (company) =>
      company.qualification === "unprocessed" || company.processing_status === "unprocessed",
  );
  const held = companies.filter(
    (company) => company.qualification !== "qualified" && !unprocessed.includes(company),
  );
  const progress = run?.progress;
  const researched = progress?.companies_researched ?? 0;
  const qualifiedTotal = progress?.qualified_companies ?? 0;
  const heldTotal = Math.max(researched - qualifiedTotal, 0);
  return (
    <Shell modeLabel={modeLabel(run?.provider_mode)}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <Link href="/" className="text-sm text-[#0c6b58] hover:underline">
              All runs
            </Link>
            <h1 className="mt-2 font-serif text-3xl tracking-tight text-[#102018]">
              Research run
            </h1>
            <p className="mt-1 font-mono text-xs text-[#5c6b78]">{runId}</p>
          </div>
          <div className="flex items-center gap-2">
            {run ? <StatusBadge status={run.status} /> : null}
            {run && !isTerminal(run.status) ? (
              <Button type="button" variant="secondary" onClick={() => void onCancel()}>
                Cancel run
              </Button>
            ) : null}
            {run && canExport(run.status) ? (
              <Button asChild>
                <a href={exportUrl(runId)}>Export CSV</a>
              </Button>
            ) : null}
          </div>
        </div>
        {run ? (
          <FixtureNotice text={run.fixture_notice} />
        ) : (
          <p className="text-sm text-[#5c6b78]">Loading the research run.</p>
        )}
        {error ? (
          <p className="rounded-md border border-[#e7c1c1] bg-[#fdf6f6] px-4 py-3 text-sm text-[#8d2b2b]">
            {error}
          </p>
        ) : null}
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Metric label="Stage" value={stageLabel(progress?.stage ?? null)} />
          <Metric label="Stop" value={run ? stopReasonLabel(run.stop_reason) : "Loading"} />
          <Metric label="Companies researched" value={String(researched)} />
          <Metric label="Qualified" value={String(qualifiedTotal)} />
        </section>
        {run?.error_code ? (
          <p className="text-sm text-[#8d2b2b]">Run error: {run.error_code}</p>
        ) : null}
        {progress ? (
          <p className="text-xs text-[#5c6b78]">
            Usage search {progress.provider_usage.search ?? 0}, fetch{" "}
            {progress.provider_usage.fetch ?? 0}, llm {progress.provider_usage.llm ?? 0}
            {progress.provider_usage.llm_input_tokens !== undefined
              ? `, input tokens ${progress.provider_usage.llm_input_tokens}`
              : ""}
            {progress.provider_usage.search_reported_credits !== undefined
              ? `, search credits ${progress.provider_usage.search_reported_credits}`
              : ""}
            {progress.provider_usage.fetch_failures !== undefined
              ? `, fetch failures ${progress.provider_usage.fetch_failures}`
              : ""}
            . Dollar cost is not estimated.
          </p>
        ) : null}
        {(run?.queries ?? []).length > 0 ? (
          <section className="overflow-hidden rounded-lg border border-[#d7dee6] bg-white">
            <div className="border-b border-[#e1e7ed] px-4 py-4">
              <h2 className="font-medium">Executed searches</h2>
              <p className="text-sm text-[#5c6b78]">Intent and rationale are stored with each query.</p>
            </div>
            <ul className="divide-y divide-[#eef2f5]">
              {run?.queries?.map((query) => (
                <li key={`${query.iteration}-${query.text}`} className="px-4 py-3 text-sm">
                  <p className="font-medium">
                    Iteration {query.iteration} · {query.intent}
                  </p>
                  <p className="text-[#31404d]">{query.text}</p>
                  {query.rationale ? <p className="text-[#5c6b78]">{query.rationale}</p> : null}
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        {run && isTerminal(run.status) && researched > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-[#5c6b78]">
              Showing {companies.length} of {researched} researched companies.
            </p>
            {hasMore ? (
              <Button type="button" variant="secondary" onClick={() => void loadMore()} disabled={loadingCompanies}>
                {loadingCompanies ? "Loading companies…" : "Load more companies"}
              </Button>
            ) : null}
          </div>
        ) : null}
        {loadingCompanies ? <p className="text-sm text-[#5c6b78]">Loading companies.</p> : null}
        {companiesError ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#e7c1c1] bg-[#fdf6f6] px-4 py-3">
            <p className="text-sm text-[#8d2b2b]" role="alert">
              {companiesError}
            </p>
            <Button type="button" variant="secondary" onClick={() => void retryCompanies()} disabled={loadingCompanies}>
              Retry company list
            </Button>
          </div>
        ) : null}
        <section className="overflow-hidden rounded-lg border border-[#d7dee6] bg-white">
          <div className="flex items-end justify-between gap-3 border-b border-[#e1e7ed] px-4 py-4">
            <div>
              <h2 className="font-medium">Qualified shortlist</h2>
              <p className="text-sm text-[#5c6b78]">
                Verified U.S. market presence is required. A foreign headquarters stays eligible when that presence is verified.
              </p>
            </div>
            <p className="text-sm tabular-nums text-[#5c6b78]" aria-label="Qualified count">
              {qualifiedTotal}
            </p>
          </div>
          {qualified.length === 0 ? (
            <p className="px-4 py-8 text-sm leading-6 text-[#5c6b78]">
              {qualifiedTotal > 0
                ? "Qualified companies are on another page of this run."
                : run && isTerminal(run.status)
                  ? "No company cleared every qualification gate. Researched companies stay below with their scores and the gates they failed."
                  : "Research is still running."}
            </p>
          ) : (
            <CompanyTable runId={runId} companies={qualified} showReasons={false} />
          )}
        </section>
        <section className="overflow-hidden rounded-lg border border-[#d7dee6] bg-white">
          <div className="flex items-end justify-between gap-3 border-b border-[#e1e7ed] px-4 py-4">
            <div>
              <h2 className="font-medium">Researched, not on the shortlist</h2>
              <p className="text-sm text-[#5c6b78]">
                Unknown, missing, or contradicted U.S. presence stays here, along with rejected competitors.
              </p>
            </div>
            <p className="text-sm tabular-nums text-[#5c6b78]" aria-label="Held count">
              {heldTotal}
            </p>
          </div>
          {held.length === 0 ? (
            <p className="px-4 py-8 text-sm text-[#5c6b78]">
              {heldTotal > 0 ? "These companies are on another page of this run." : "No companies in this group."}
            </p>
          ) : (
            <CompanyTable runId={runId} companies={held} showReasons />
          )}
        </section>
        {unprocessed.length > 0 ? (
          <section className="overflow-hidden rounded-lg border border-[#d7dee6] bg-white">
            <div className="border-b border-[#e1e7ed] px-4 py-4">
              <h2 className="font-medium">Discovered, not scored</h2>
              <p className="text-sm text-[#5c6b78]">
                These candidates were found before the run stopped. They have no score and no fabricated evidence.
              </p>
            </div>
            <CompanyTable runId={runId} companies={unprocessed} showReasons />
          </section>
        ) : null}
        {(run?.checkpoints ?? []).some((item) => item.state.feedback_observation) ? (
          <section className="overflow-hidden rounded-lg border border-[#d7dee6] bg-white">
            <div className="border-b border-[#e1e7ed] px-4 py-4">
              <h2 className="font-medium">Iteration notes</h2>
              <p className="text-sm text-[#5c6b78]">
                Search feedback and remaining budgets. Provider payloads are not stored here.
              </p>
            </div>
            <ul className="divide-y divide-[#eef2f5]">
              {run?.checkpoints
                ?.filter((item) => item.state.feedback_observation)
                .map((item) => (
                  <li key={item.sequence} className="px-4 py-3 text-sm">
                    <p className="font-medium">
                      {item.state.feedback_observation}
                      {item.state.feedback ? ` · next ${item.state.feedback}` : ""}
                    </p>
                    <p className="text-[#5c6b78]">
                      Search remaining {item.state.search_remaining ?? "0"}, fetch remaining{" "}
                      {item.state.fetch_remaining ?? "0"}, llm remaining {item.state.llm_remaining ?? "0"}
                    </p>
                  </li>
                ))}
            </ul>
          </section>
        ) : null}
        <section className="overflow-hidden rounded-lg border border-[#d7dee6] bg-white">
          <div className="border-b border-[#e1e7ed] px-4 py-4">
            <h2 className="font-medium">Discovery sources</h2>
            <p className="text-sm text-[#5c6b78]">
              Directories, trade-data pages, and reports stay here. They are not verified buyers.
            </p>
          </div>
          {(run?.discovery_records ?? []).length === 0 ? (
            <p className="px-4 py-8 text-sm text-[#5c6b78]">No discovery sources recorded.</p>
          ) : (
            <ul className="divide-y divide-[#eef2f5]">
              {run?.discovery_records?.map((record) => (
                <li key={`${record.source_url}-${record.lead_name ?? ""}`} className="px-4 py-3 text-sm">
                  <p className="font-medium">{record.title}</p>
                  <p className="text-[#5c6b78]">
                    {record.source_class} · {record.publisher_domain} · {record.outcome}
                    {record.lead_name ? ` · lead ${record.lead_name}` : ""}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Shell>
  );
}

function messageFrom(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-[#d7dee6] bg-white px-4 py-3">
      <p className="text-xs tracking-wide text-[#5c6b78] uppercase">{label}</p>
      <p className="mt-1 text-sm font-medium capitalize">{value}</p>
    </div>
  );
}
