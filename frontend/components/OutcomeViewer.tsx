"use client";

import { FileCheck2, Gauge } from "lucide-react";
import type { CallOutcomeRecordDTO } from "@/lib/types";

interface OutcomeViewerProps {
  outcome: CallOutcomeRecordDTO | null;
}

export function OutcomeViewer({ outcome }: OutcomeViewerProps) {
  if (!outcome) return null;

  const lat = outcome.latency_summary;

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3.5">
        <div className="flex items-center gap-2">
          <FileCheck2 className="h-5 w-5 text-indigo-600" />
          <div>
            <h3 className="text-base font-semibold text-slate-900">
              Latest Call Outcome ({outcome.call_session_id})
            </h3>
            <p className="text-xs text-slate-500">
              Room: <span className="font-mono">{outcome.room_name}</span>
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="rounded-full bg-indigo-50 px-2.5 py-1 font-medium text-indigo-700">
            Outcome: {outcome.outcome}
          </span>
          <span className="rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
            Verified: {outcome.verified ? "Yes" : "No"}
          </span>
          <span className="rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
            Lang: {outcome.language_used}
          </span>
        </div>
      </div>

      {lat && (
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-6">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
            <div className="flex items-center gap-1 text-[11px] text-slate-500">
              <Gauge className="h-3 w-3" /> p50 Total
            </div>
            <div className="mt-0.5 text-sm font-semibold text-slate-900">
              {lat.p50_total_ms ?? "—"} ms
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
            <div className="text-[11px] text-slate-500">p90 Total</div>
            <div className="mt-0.5 text-sm font-semibold text-slate-900">
              {lat.p90_total_ms ?? "—"} ms
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
            <div className="text-[11px] text-slate-500">Avg EOU</div>
            <div className="mt-0.5 text-sm font-semibold text-slate-900">
              {lat.avg_eou_ms ?? "—"} ms
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
            <div className="text-[11px] text-slate-500">Avg LLM TTFT</div>
            <div className="mt-0.5 text-sm font-semibold text-slate-900">
              {lat.avg_llm_ttft_ms ?? "—"} ms
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
            <div className="text-[11px] text-slate-500">Avg TTS TTFB</div>
            <div className="mt-0.5 text-sm font-semibold text-slate-900">
              {lat.avg_tts_ttfb_ms ?? "—"} ms
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
            <div className="text-[11px] text-slate-500">Turns</div>
            <div className="mt-0.5 text-sm font-semibold text-slate-900">
              {lat.turn_count}
            </div>
          </div>
        </div>
      )}

      <div className="mt-4">
        <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Persisted Outcome JSON
        </div>
        <pre className="max-h-72 overflow-auto rounded-lg border border-slate-200 bg-slate-900 p-3.5 text-xs text-slate-100">
          {JSON.stringify(outcome, null, 2)}
        </pre>
      </div>
    </section>
  );
}
