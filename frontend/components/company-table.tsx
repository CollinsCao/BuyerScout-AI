import Link from "next/link";

import { PresenceBadge, QualificationBadge } from "@/components/badges";
import { roleLabel } from "@/lib/labels";
import type { Company } from "@/lib/types";

export function CompanyTable({
  runId,
  companies,
  showReasons,
}: {
  runId: string;
  companies: Company[];
  showReasons: boolean;
}) {
  if (companies.length === 0) {
    return (
      <p className="px-4 py-8 text-sm text-[#5c6b78]">No companies in this group.</p>
    );
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] border-collapse text-left text-sm">
        <thead className="border-b border-[#e1e7ed] text-xs tracking-wide text-[#5c6b78] uppercase">
          <tr>
            <th className="px-4 py-3 font-medium">Company</th>
            <th className="px-4 py-3 font-medium">Roles</th>
            <th className="px-4 py-3 font-medium">U.S. presence</th>
            <th className="px-4 py-3 font-medium">Score</th>
            <th className="px-4 py-3 font-medium">{showReasons ? "Why it is held" : "Status"}</th>
          </tr>
        </thead>
        <tbody>
          {companies.map((company) => (
            <tr key={company.company_id} className="border-b border-[#eef2f5] last:border-0">
              <td className="px-4 py-3">
                <Link
                  href={`/runs/${runId}/companies/${company.company_id}`}
                  className="font-medium text-[#102018] underline-offset-4 hover:underline"
                >
                  {company.canonical_name}
                </Link>
                <div className="text-xs text-[#5c6b78]">
                  {company.canonical_domain ?? "No domain"}
                  {company.identity_status === "provisional" ? " · Provisional identity" : ""}
                  {company.identity_status === "legacy_unknown"
                    ? " · Historical identity not confirmed"
                    : ""}
                </div>
              </td>
              <td className="px-4 py-3 text-[#31404d]">
                {company.buyer_roles.length
                  ? company.buyer_roles.map(roleLabel).join(", ")
                  : "None verified"}
              </td>
              <td className="px-4 py-3">
                <PresenceBadge value={company.us_presence} />
              </td>
              <td className="px-4 py-3 tabular-nums">{company.normalized_score}</td>
              <td className="px-4 py-3">
                {showReasons ? (
                  <span className="text-[#31404d]">
                    {company.qualification_reasons.join("; ") || qualificationFallback(company.qualification)}
                  </span>
                ) : (
                  <QualificationBadge value={company.qualification} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function qualificationFallback(value: string): string {
  if (value === "rejected") return "Rejected";
  if (value === "unqualified") return "Did not clear every gate";
  return value;
}
