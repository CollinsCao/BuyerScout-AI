import Link from "next/link";

export function Shell({
  children,
  modeLabel = "Not live discovery",
}: {
  children: React.ReactNode;
  modeLabel?: string;
}) {
  return (
    <div className="min-h-screen bg-[#f3f5f7] text-[#16202a]">
      <header className="border-b border-[#d7dee6] bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-6 py-4">
          <Link href="/" className="flex items-baseline gap-3">
            <span className="font-serif text-[1.35rem] tracking-tight text-[#102018]">
              BuyerScout
            </span>
            <span className="text-sm text-[#5c6b78]">U.S. buyer research</span>
          </Link>
          <span className="rounded-full border border-[#d7c4a3] bg-[#fbf6ee] px-3 py-1 text-xs font-medium tracking-wide text-[#6b4e22]">
            {modeLabel}
          </span>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-8">{children}</main>
    </div>
  );
}

export function FixtureNotice({ text }: { text?: string }) {
  return (
    <p className="rounded-md border border-[#ead9b8] bg-[#fbf6ee] px-4 py-3 text-sm leading-6 text-[#5c4316]">
      {text ??
        "Offline demonstration. Companies on this screen come from checked-in fixtures and are not real buyers."}
    </p>
  );
}
