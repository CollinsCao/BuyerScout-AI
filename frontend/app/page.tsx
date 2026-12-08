"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { StatusBadge } from "@/components/badges";
import { FixtureNotice, Shell } from "@/components/shell";
import { Button } from "@/components/ui/button";
import {
  SAMPLE_BRIEF,
  SAMPLE_ROLES,
  createRun,
  listIndustries,
  listRuns,
} from "@/lib/api";
import { requestIdentity, sameRequestAttempt, type IdempotencyAttempt } from "@/lib/idempotency";
import { formatWhen, roleLabel } from "@/lib/labels";
import { modeLabel, type Industry, type ProviderMode, type ResearchRun } from "@/lib/types";

export default function HomePage() {
  const router = useRouter();
  const [industry, setIndustry] = useState<Industry | null>(null);
  const [runs, setRuns] = useState<ResearchRun[]>([]);
  const [description, setDescription] = useState(SAMPLE_BRIEF);
  const [roles, setRoles] = useState<string[]>([...SAMPLE_ROLES]);
  const [processMode, setProcessMode] = useState<ProviderMode>("fake");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);
  const attemptRef = useRef<IdempotencyAttempt | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([listIndustries(), listRuns()])
      .then(([packs, recent]) => {
        if (cancelled) return;
        setIndustry(packs.industries[0] ?? null);
        setProcessMode(
          packs.provider_mode ?? (packs.demo_mode === true ? "demo" : "fake"),
        );
        setRuns(recent.runs);
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : "The research API is unavailable.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const availableRoles = industry?.buyer_roles ?? [...SAMPLE_ROLES];

  function toggleRole(role: string) {
    setRoles((current) =>
      current.includes(role) ? current.filter((item) => item !== role) : [...current, role],
    );
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submittingRef.current) return;
    const identity = requestIdentity(description, roles);
    const attempt = sameRequestAttempt(attemptRef.current, identity);
    attemptRef.current = attempt;
    submittingRef.current = true;
    setSubmitting(true);
    setError(null);
    try {
      const created = await createRun(
        {
          productDescription: description.trim(),
          buyerCategories: roles,
        },
        attempt.key,
      );
      attemptRef.current = null;
      router.push(`/runs/${created.id}`);
    } catch (caught: unknown) {
      setError(caught instanceof Error ? caught.message : "The research run could not be started.");
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  return (
    <Shell modeLabel={modeLabel(processMode)}>
      <div className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-medium tracking-[0.14em] text-[#5c6b78] uppercase">
              Home appliances
            </p>
            <h1 className="mt-1 font-serif text-3xl tracking-tight text-[#102018]">
              Research a U.S. buyer shortlist
            </h1>
          </div>
          <p className="max-w-sm text-sm leading-6 text-[#5c6b78]">
            {industry
              ? `${industry.display_name}. Pack version ${industry.version}.`
              : "Loading the industry pack."}
          </p>
        </div>
        <FixtureNotice
          text={
            processMode === "demo"
              ? "Offline demonstration. The sample brief loads the checked-in catalog. These companies are not real buyers."
              : processMode === "live"
                ? "Live discovery is on for new runs. Earlier runs keep the mode stored with them."
                : "Live discovery is off. The offline demonstration catalog is not loaded. Results are not live-discovered buyers."
          }
        />
        {error ? (
          <p className="rounded-md border border-[#e7c1c1] bg-[#fdf6f6] px-4 py-3 text-sm text-[#8d2b2b]">
            {error}
          </p>
        ) : null}
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(280px,0.9fr)]">
          <form
            onSubmit={onSubmit}
            className="space-y-5 rounded-lg border border-[#d7dee6] bg-white p-5"
          >
            <div>
              <label htmlFor="product-description" className="text-sm font-medium">
                Product description
              </label>
              <textarea
                id="product-description"
                name="product-description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                minLength={20}
                maxLength={5000}
                required
                rows={5}
                className="mt-2 w-full rounded-md border border-[#c9d3dc] px-3 py-2 text-sm leading-6 outline-none focus:border-[#0c6b58]"
              />
              <p className="mt-1 text-xs text-[#5c6b78]">
                20 to 5,000 characters.
                {processMode === "demo"
                  ? " The sample brief loads the offline catalog."
                  : " Demo mode is off, so this request does not load the offline catalog."}
              </p>
            </div>
            <div>
              <label htmlFor="country" className="text-sm font-medium">
                Market
              </label>
              <input
                id="country"
                name="country"
                value="United States"
                readOnly
                className="mt-2 w-full rounded-md border border-[#e1e7ed] bg-[#f7f9fb] px-3 py-2 text-sm text-[#31404d]"
              />
            </div>
            <fieldset>
              <legend className="text-sm font-medium">Buyer categories</legend>
              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                {availableRoles.map((role) => (
                  <label key={role} className="flex items-center gap-2 text-sm text-[#31404d]">
                    <input
                      type="checkbox"
                      name="buyer-category"
                      value={role}
                      checked={roles.includes(role)}
                      onChange={() => toggleRole(role)}
                      className="accent-[#0c6b58]"
                    />
                    {roleLabel(role)}
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="flex items-center justify-between gap-3">
              <Button type="submit" disabled={submitting || description.trim().length < 20}>
                {submitting ? "Starting research…" : "Start research"}
              </Button>
              <p className="text-xs text-[#5c6b78]">
                {processMode === "live"
                  ? "Live discovery uses server credentials. Dollar cost stays unknown."
                  : processMode === "demo"
                    ? "Checked-in fixtures only."
                    : "Live providers stay off."}
              </p>
            </div>
          </form>
          <section className="rounded-lg border border-[#d7dee6] bg-white">
            <div className="border-b border-[#e1e7ed] px-5 py-4">
              <h2 className="font-medium">Recent runs</h2>
            </div>
            {loading ? (
              <p className="px-5 py-6 text-sm text-[#5c6b78]">Loading recent runs.</p>
            ) : runs.length === 0 ? (
              <p className="px-5 py-6 text-sm leading-6 text-[#5c6b78]">
                No research runs yet. Start one from the sample brief.
              </p>
            ) : (
              <ul>
                {runs.map((run) => (
                  <li key={run.id} className="border-b border-[#eef2f5] last:border-0">
                    <Link
                      href={`/runs/${run.id}`}
                      className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-[#f7f9fb]"
                    >
                      <span>
                        <span className="block text-sm font-medium">
                          {run.progress.qualified_companies} qualified
                        </span>
                        <span className="text-xs text-[#5c6b78]">{formatWhen(run.created_at)}</span>
                      </span>
                      <span className="flex items-center gap-2">
                        <span className="text-xs text-[#5c6b78]">{modeLabel(run.provider_mode)}</span>
                        <StatusBadge status={run.status} />
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </Shell>
  );
}
