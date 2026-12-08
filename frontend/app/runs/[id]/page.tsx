"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { StatusBadge } from "@/components/badges";
import { CompanyTable } from "@/components/company-table";
import { FixtureNotice, Shell } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { canExport, cancelRun, exportUrl, getRun, isTerminal, listCompanies } from "@/lib/api";
import { stageLabel, stopReasonLabel } from "@/lib/labels";
import type { Company, ResearchRun } from "@/lib/types";

export default function RunRoute() {
  return (
    <Suspense fallback={<Shell><p className="text-sm text-[#5c6b78]">Loading the research run.</p></Shell>}>
      <RunPage />
    </Suspense>
  );
}

function RunPage() {
  const params = useParams<{ id: string }>();
  const runId = params.id;
  const [run, setRun] = useState<ResearchRun | null>(null);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer = 0;

    async function load() {
      try {
        const next = await getRun(runId);
        if (cancelled) return;
        setRun(next);
        if (next.progress.companies_researched > 0 || isTerminal(next.status)) {
          const page = await listCompanies(runId);
          if (!cancelled) setCompanies(page.companies);
        }
        if (!isTerminal(next.status)) {
          timer = window.setTimeout(() => void load(), 1000);
        }
      } catch (caught: unknown) {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : "The research run could not be loaded.");
        }
      }
    }

    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [runId]);

  async function onCancel() {
    setError(null);
    try {
      await cancelRun(runId);
      const next = await getRun(runId);
      setRun(next);
    } catch (caught: unknown) {
      setError(caught instanceof Error ? caught.message : "The run could not be cancelled.");
    }
  }

  const qualified = companies.filter((company) => company.qualification === "qualified");
  const held = companies.filter((company) => company.qualification !== "qualified");
  const progress = run?.progress;

  return (
    <Shell>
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
        <FixtureNotice text={run?.fixture_notice} />
        {error ? (
          <p className="rounded-md border border-[#e7c1c1] bg-[#fdf6f6] px-4 py-3 text-sm text-[#8d2b2b]">
            {error}
          </p>
        ) : null}
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Metric label="Stage" value={stageLabel(progress?.stage ?? null)} />
          <Metric label="Stop" value={run ? stopReasonLabel(run.stop_reason) : "Loading"} />
          <Metric label="Companies researched" value={String(progress?.companies_researched ?? 0)} />
          <Metric label="Qualified" value={String(progress?.qualified_companies ?? 0)} />
        </section>
        <section className="overflow-hidden rounded-lg border border-[#d7dee6] bg-white">
          <div className="flex items-end justify-between gap-3 border-b border-[#e1e7ed] px-4 py-4">
            <div>
              <h2 className="font-medium">Qualified shortlist</h2>
              <p className="text-sm text-[#5c6b78]">
                Verified U.S. market presence is required. A foreign headquarters stays eligible when that presence is verified.
              </p>
            </div>
            <p className="text-sm tabular-nums text-[#5c6b78]">{qualified.length}</p>
          </div>
          {qualified.length === 0 ? (
            <p className="px-4 py-8 text-sm leading-6 text-[#5c6b78]">
              {run && isTerminal(run.status)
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
            <p className="text-sm tabular-nums text-[#5c6b78]">{held.length}</p>
          </div>
          <CompanyTable runId={runId} companies={held} showReasons />
        </section>
      </div>
    </Shell>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-[#d7dee6] bg-white px-4 py-3">
      <p className="text-xs tracking-wide text-[#5c6b78] uppercase">{label}</p>
      <p className="mt-1 text-sm font-medium capitalize">{value}</p>
    </div>
  );
}
