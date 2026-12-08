import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "BuyerScout",
  description: "Sourced U.S. buyer research for home appliances.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
