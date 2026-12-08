import { cn } from "@/lib/utils";
import { presenceLabel, qualificationLabel, statusLabel } from "@/lib/labels";

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === "completed"
      ? "bg-[#e7f4ef] text-[#0c6b58]"
      : status === "failed" || status === "cancelled"
        ? "bg-[#f8e8e8] text-[#8d2b2b]"
        : status === "completed_partial"
          ? "bg-[#f8efe4] text-[#8a4b12]"
          : "bg-[#e8eef5] text-[#1e3a5f]";
  return (
    <span className={cn("rounded-full px-2.5 py-1 text-xs font-medium", tone)}>
      {statusLabel(status)}
    </span>
  );
}

export function QualificationBadge({ value }: { value: string }) {
  const tone =
    value === "qualified"
      ? "bg-[#e7f4ef] text-[#0c6b58]"
      : value === "rejected"
        ? "bg-[#f8e8e8] text-[#8d2b2b]"
        : "bg-[#f3f0ea] text-[#5c5346]";
  return (
    <span className={cn("rounded-full px-2.5 py-1 text-xs font-medium", tone)}>
      {qualificationLabel(value)}
    </span>
  );
}

export function PresenceBadge({ value }: { value: string | null }) {
  const tone =
    value === "verified"
      ? "bg-[#e7f4ef] text-[#0c6b58]"
      : value === "contradicted"
        ? "bg-[#f8e8e8] text-[#8d2b2b]"
        : "bg-[#f3f0ea] text-[#5c5346]";
  return (
    <span className={cn("rounded-full px-2.5 py-1 text-xs font-medium", tone)}>
      {presenceLabel(value)}
    </span>
  );
}
