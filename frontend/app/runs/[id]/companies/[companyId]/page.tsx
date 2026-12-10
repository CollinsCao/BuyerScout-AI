"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { PresenceBadge, QualificationBadge } from "@/components/badges";
import { FixtureNotice, Shell } from "@/components/shell";
import { getCompany } from "@/lib/api";
import { claimLabel, componentRows, formatWhen, roleLabel } from "@/lib/labels";
import { modeLabel, type Company } from "@/lib/types";
import { safeHttpUrl } from "@/lib/urls";

export default function CompanyRoute() {
  return (
    <Suspense
      fallback={<Shell><p className="text-sm text-[#5c6b78]">Loading the company record.</p></Shell>}
    >
      <CompanyPage />
    </Suspense>
  );
}

function CompanyPage() {
  const params = useParams<{ id: string; companyId: string }>();
  const [company, setCompany] = useState<Company | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getCompany(params.id, params.companyId)
      .then((loaded) => {
        if (!cancelled) setCompany(loaded);
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : "The company could not be loaded.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [params.companyId, params.id]);

  const verified = company?.claims.filter((claim) => claim.status === "verified") ?? [];
  const inferred = company?.claims.filter((claim) => claim.status === "inferred") ?? [];
  const other =
    company?.claims.filter((claim) => claim.status !== "verified" && claim.status !== "inferred") ??
    [];
  return (
    <Shell modeLabel={modeLabel(company?.provider_mode)}>
      <div className="space-y-6">
        <Link href={`/runs/${params.id}`} className="text-sm text-[#0c6b58] hover:underline">
          Back to the run
        </Link>
        {error ? (
          <p className="rounded-md border border-[#e7c1c1] bg-[#fdf6f6] px-4 py-3 text-sm text-[#8d2b2b]">
            {error}
          </p>
        ) : null}
        {!company ? (
          <p className="text-sm text-[#5c6b78]">Loading the company record.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h1 className="font-serif text-3xl tracking-tight text-[#102018]">
                  {company.canonical_name}
                </h1>
                <p className="mt-1 text-sm text-[#5c6b78]">
                  {company.canonical_domain ?? "No domain"} ·{" "}
                  {company.buyer_roles.map(roleLabel).join(", ") || "No verified role"}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <QualificationBadge value={company.qualification} />
                <PresenceBadge value={company.us_presence} />
              </div>
            </div>
            <FixtureNotice text={company.fixture_notice} />
            {company.content_quality || company.extraction_outcome ? (
              <p className="text-sm text-[#5c6b78]">
                Content {company.content_quality ?? "unassessed"} · extraction{" "}
                {company.extraction_outcome ?? "not recorded"}
              </p>
            ) : null}
            {company.identity_status === "provisional" ? (
              <p className="text-sm text-[#5c6b78]">
                Provisional identity. The name is not confirmed by a retrieved company page.
              </p>
            ) : null}
            {company.identity_status === "legacy_unknown" ? (
              <p className="text-sm text-[#5c6b78]">
                Historical identity. The stored name is not supported by a retrieved page.
              </p>
            ) : null}
            {(company.fetch_failures ?? []).length > 0 ? (
              <section className="rounded-lg border border-[#d7dee6] bg-white px-4 py-4">
                <h2 className="font-medium">Page retrieval</h2>
                <ul className="mt-2 space-y-2 text-sm text-[#31404d]">
                  {company.fetch_failures?.map((failure) => (
                    <li key={failure.url}>
                      {failure.error_category}
                      {failure.http_status ? ` HTTP ${failure.http_status}` : ""} · robots{" "}
                      {failure.robots_outcome} · redirect {failure.redirect_outcome} ·{" "}
                      {failure.attempt_count} attempt{failure.attempt_count === 1 ? "" : "s"} ·{" "}
                      {failure.elapsed_ms} ms
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
            {company.qualification_reasons.length > 0 ? (
              <section className="rounded-lg border border-[#ead9b8] bg-[#fbf6ee] px-4 py-4">
                <h2 className="text-sm font-medium text-[#6b4e22]">Qualification gates</h2>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-[#5c4316]">
                  {company.qualification_reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </section>
            ) : null}
            <section className="rounded-lg border border-[#d7dee6] bg-white p-5">
              <div className="flex items-end justify-between gap-4">
                <div>
                  <h2 className="font-medium">Score</h2>
                  <p className="text-sm text-[#5c6b78]">
                    {company.processing_status === "unprocessed" || company.score_earned == null
                      ? "Not scored"
                      : `${company.score_earned} of ${company.score_applicable} applicable points`}
                  </p>
                </div>
                <p className="font-serif text-4xl tabular-nums text-[#102018]">
                  {company.normalized_score}
                </p>
              </div>
              <div className="mt-5 space-y-3">
                {componentRows(company.score_breakdown).map((row) => (
                  <div key={row.key}>
                    <div className="flex justify-between text-sm">
                      <span>{row.label}</span>
                      <span className="tabular-nums text-[#5c6b78]">
                        {row.points}/{row.maximum}
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 rounded-full bg-[#e7edf2]">
                      <div
                        className="h-1.5 rounded-full bg-[#0c6b58]"
                        style={{ width: `${Math.min(100, (row.points / row.maximum) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </section>
            <div className="grid gap-6 lg:grid-cols-2">
              <ClaimGroup title="Verified claims" claims={verified} empty="No verified claims." />
              <ClaimGroup title="Inferred claims" claims={inferred} empty="No inferred claims." />
            </div>
            {other.length > 0 ? (
              <ClaimGroup title="Other claims" claims={other} empty="" />
            ) : null}
            <section className="rounded-lg border border-[#d7dee6] bg-white">
              <h2 className="border-b border-[#e1e7ed] px-5 py-4 font-medium">Evidence</h2>
              <ul className="divide-y divide-[#eef2f5]">
                {company.evidence.map((item) => (
                  <li key={`${item.url}-${item.retrieved_at}`} className="space-y-2 px-5 py-4">
                    <EvidenceLink url={item.url} />
                    <p className="text-xs tracking-wide text-[#5c6b78] uppercase">
                      {item.source_type.replaceAll("_", " ")} · {formatWhen(item.retrieved_at)}
                    </p>
                    <p className="text-sm leading-6 text-[#31404d]">{item.excerpt}</p>
                  </li>
                ))}
              </ul>
            </section>
            <section className="rounded-lg border border-[#d7dee6] bg-white">
              <h2 className="border-b border-[#e1e7ed] px-5 py-4 font-medium">Buying signals</h2>
              {company.buying_signals.length === 0 ? (
                <p className="px-5 py-4 text-sm text-[#5c6b78]">No buying signals were stored.</p>
              ) : (
                <ul className="divide-y divide-[#eef2f5]">
                  {company.buying_signals.map((signal) => (
                    <li key={`${signal.summary}-${signal.source_date}`} className="px-5 py-4">
                      <p className="text-sm">{signal.summary}</p>
                      <p className="mt-1 text-xs tracking-wide text-[#5c6b78] uppercase">
                        {signal.directness} · {signal.signal_type.replaceAll("_", " ")}
                        {signal.source_date ? ` · ${signal.source_date}` : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}
      </div>
    </Shell>
  );
}

function EvidenceLink({ url }: { url: string }) {
  const href = safeHttpUrl(url);
  if (!href) {
    return <p className="text-sm font-medium break-all text-[#31404d]">{url}</p>;
  }
  return (
    <a
      href={href}
      rel="noreferrer"
      className="text-sm font-medium break-all text-[#0c6b58] underline-offset-4 hover:underline"
    >
      {url}
    </a>
  );
}

function ClaimGroup({
  title,
  claims,
  empty,
}: {
  title: string;
  claims: Company["claims"];
  empty: string;
}) {
  return (
    <section className="rounded-lg border border-[#d7dee6] bg-white">
      <h2 className="border-b border-[#e1e7ed] px-5 py-4 font-medium">{title}</h2>
      {claims.length === 0 ? (
        <p className="px-5 py-4 text-sm text-[#5c6b78]">{empty}</p>
      ) : (
        <ul className="divide-y divide-[#eef2f5]">
          {claims.map((claim) => (
            <li key={`${claim.claim_type}-${claim.value}-${claim.status}`} className="px-5 py-3 text-sm">
              <span className="text-[#5c6b78]">{claimLabel(claim.claim_type)}</span>
              <span className="mx-2 text-[#c9d3dc]">/</span>
              <span>{claim.value}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
