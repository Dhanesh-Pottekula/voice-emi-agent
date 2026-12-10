import type { Metadata } from "next";
import { TopNav } from "@/components/TopNav";
import "@livekit/components-styles";
import "./globals.css";

export const metadata: Metadata = {
  title: "Lumen Finance — EMI Voice Agent Console",
  description: "Operator console and evaluation insights for Lumen Finance AI EMI reminder calls",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">
        <TopNav />
        {children}
      </body>
    </html>
  );
}
