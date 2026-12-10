"use client";

import { useState } from "react";
import { PhoneCall, RotateCcw, CreditCard, AlertTriangle } from "lucide-react";
import type { BorrowerSummaryDTO, InstallmentStatus } from "@/lib/types";

interface BorrowerTableProps {
  borrowers: BorrowerSummaryDTO[];
  loading: boolean;
  startingCallBorrowerId: string | null;
  activeCallBorrowerId: string | null;
  onStartCall: (borrower: BorrowerSummaryDTO) => void;
  onChangeStatus: (
    installmentId: string,
    status: InstallmentStatus,
    clearHistory: boolean
  ) => void;
  onSimulatePayment: (installmentId: string) => void;
  onResetSeed: () => void;
}

const STATUS_BADGE: Record<InstallmentStatus, string> = {
  pending: "bg-slate-100 text-slate-700 border-slate-200",
  overdue: "bg-rose-50 text-rose-700 border-rose-200",
  processing: "bg-sky-50 text-sky-700 border-sky-200",
  paid: "bg-emerald-50 text-emerald-700 border-emerald-200",
  disputed: "bg-amber-50 text-amber-800 border-amber-300",
};

const ALL_STATUSES: InstallmentStatus[] = [
  "pending",
  "overdue",
  "processing",
  "paid",
  "disputed",
];

export function BorrowerTable({
  borrowers,
  loading,
  startingCallBorrowerId,
  activeCallBorrowerId,
  onStartCall,
  onChangeStatus,
  onSimulatePayment,
  onResetSeed,
}: BorrowerTableProps) {
  const [clearHistory, setClearHistory] = useState(false);

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Borrowers &amp; Current EMI Installments
          </h2>
          <p className="text-xs text-slate-500">
            Select a borrower to launch a live LiveKit voice reminder or override status for QA retesting.
          </p>
        </div>

        <div className="flex items-center gap-4">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={clearHistory}
              onChange={(e) => setClearHistory(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            Clear call history on status change
          </label>

          <button
            type="button"
            onClick={onResetSeed}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Seed
          </button>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs font-medium uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Borrower</th>
              <th className="px-4 py-3">Loan &amp; EMI</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Calls</th>
              <th className="px-4 py-3">Status Retest</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {borrowers.map((b) => {
              const inst = b.installment;
              const isStarting = startingCallBorrowerId === b.borrower_id;
              const isCalling = activeCallBorrowerId === b.borrower_id;

              return (
                <tr key={b.borrower_id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">
                      {b.full_name}{" "}
                      <span className="ml-1 text-xs font-normal text-slate-400">
                        ({b.borrower_id})
                      </span>
                    </div>
                    <div className="text-xs text-slate-500">
                      {b.phone_e164} · DOB: <span className="font-mono">{b.dob}</span> ·{" "}
                      <span className="uppercase">{b.preferred_language}</span>
                    </div>
                  </td>

                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">
                      ₹{inst.amount_rupees.toLocaleString("en-IN")}
                    </div>
                    <div className="text-xs text-slate-500">
                      {b.loan_product} · Due {inst.due_date}
                    </div>
                  </td>

                  <td className="px-4 py-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${STATUS_BADGE[inst.status]}`}
                      >
                        {inst.status}
                      </span>
                      {inst.days_overdue > 0 && (
                        <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[11px] font-medium text-rose-700">
                          {inst.days_overdue}d overdue
                        </span>
                      )}
                      {inst.status === "disputed" && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                          <AlertTriangle className="h-3 w-3" />
                          Human Escalation Open
                        </span>
                      )}
                    </div>
                    {inst.payment_ref && (
                      <div className="mt-1 font-mono text-[11px] text-slate-500">
                        Ref: {inst.payment_ref}
                      </div>
                    )}
                  </td>

                  <td className="px-4 py-3 text-xs text-slate-600">
                    <div className="font-medium text-slate-900">
                      {b.call_stats.attempts_this_month} attempt
                      {b.call_stats.attempts_this_month === 1 ? "" : "s"}
                    </div>
                    {b.call_stats.last_call_outcome && (
                      <div className="text-slate-500">
                        Last: {b.call_stats.last_call_outcome}
                      </div>
                    )}
                  </td>

                  <td className="px-4 py-3">
                    <select
                      aria-label={`Change status for ${b.full_name}`}
                      value={inst.status}
                      disabled={loading}
                      onChange={(e) =>
                        onChangeStatus(
                          inst.id,
                          e.target.value as InstallmentStatus,
                          clearHistory
                        )
                      }
                      className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 focus:border-indigo-500 focus:outline-none"
                    >
                      {ALL_STATUSES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </td>

                  <td className="px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-2">
                      {inst.status !== "paid" && (
                        <button
                          type="button"
                          onClick={() => onSimulatePayment(inst.id)}
                          disabled={loading}
                          className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-100 disabled:opacity-50"
                        >
                          <CreditCard className="h-3.5 w-3.5" />
                          Simulate Payment
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => onStartCall(b)}
                        disabled={
                          loading ||
                          startingCallBorrowerId !== null ||
                          activeCallBorrowerId !== null
                        }
                        className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                      >
                        <PhoneCall
                          className={`h-3.5 w-3.5 ${isStarting ? "animate-spin" : ""}`}
                        />
                        {isStarting
                          ? "Starting..."
                          : isCalling
                          ? "In Call..."
                          : "Start Call"}
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
            {borrowers.length === 0 && (
              <tr>
                <td
                  colSpan={6}
                  className="px-4 py-8 text-center text-sm text-slate-500"
                >
                  {loading ? "Loading borrowers..." : "No borrowers found."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
