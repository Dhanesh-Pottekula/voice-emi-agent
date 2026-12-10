"use client";

import { CheckCircle2, RotateCcw, X } from "lucide-react";
import type { AlreadyPaidErrorDetails } from "@/lib/types";

interface AlreadyPaidModalProps {
  details: AlreadyPaidErrorDetails | null;
  busy: boolean;
  onClose: () => void;
  onResetAndRetest: (details: AlreadyPaidErrorDetails) => void;
}

export function AlreadyPaidModal({
  details,
  busy,
  onClose,
  onResetAndRetest,
}: AlreadyPaidModalProps) {
  if (!details) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-emerald-100 text-emerald-700">
              <CheckCircle2 className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                EMI Already Paid (409 Guard)
              </h3>
              <p className="text-xs text-slate-500">
                Pre-call guard blocked outbound call for {details.billing_month}.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-4 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
          <div className="flex justify-between">
            <span className="text-slate-500">Installment ID</span>
            <span className="font-mono font-medium text-slate-900">
              {details.installment_id}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">UTR / Payment Ref</span>
            <span className="font-mono font-medium text-emerald-700">
              {details.payment_ref ?? "N/A"}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-500">Paid At</span>
            <span className="font-medium text-slate-900">
              {details.paid_at
                ? new Date(details.paid_at).toLocaleString()
                : "Settled"}
            </span>
          </div>
        </div>

        <div className="mt-5 flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => onResetAndRetest(details)}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {busy ? "Resetting..." : "Reset to Pending & Retest"}
          </button>
        </div>
      </div>
    </div>
  );
}
