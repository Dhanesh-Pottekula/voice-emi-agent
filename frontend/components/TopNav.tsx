"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BarChart3, Headphones } from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Live Voice Console", icon: Headphones },
  { href: "/evals", label: "Evaluation Insights", icon: BarChart3 },
];

export function TopNav() {
  const pathname = usePathname();

  return (
    <nav className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-xs font-bold text-white shadow-sm">
            LF
          </div>
          <span className="text-sm font-semibold text-slate-900">
            Lumen Finance AI
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {NAV_ITEMS.map((item) => {
            const active =
              item.href === "/"
                ? pathname === "/"
                : pathname.startsWith(item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? "bg-indigo-50 text-indigo-700"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </Link>
            );
          })}
        </div>
      </div>
    </nav>
  );
}
