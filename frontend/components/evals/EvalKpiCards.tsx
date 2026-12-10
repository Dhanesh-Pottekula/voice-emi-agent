"use client";

import type { EvalComparisonResponse, EvalRunSummary } from "@/lib/types";

interface EvalKpiCardsProps {
  summary: EvalRunSummary;
  comparison: EvalComparisonResponse | null;
}

function DeltaBadge({
  delta,
  isPercent = false,
  isLatency = false,
  suffix = "",
}: {
  delta: number | null | undefined;
  isPercent?: boolean;
  isLatency?: boolean;
  suffix?: string;
}) {
  if (delta === null || delta === undefined || delta === 0) return null;

  const positiveIsGood = !isLatency;
  const isGood = positiveIsGood ? delta > 0 : delta < 0;
  const formatted = isPercent
    ? `${delta > 0 ? "+" : ""}${(delta * 100).toFixed(1)}%`
    : `${delta > 0 ? "+" : ""}${delta}${suffix}`;

  return (
    <span
      className={`ml-2 inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ${
        isGood
          ? "bg-emerald-100 text-emerald-800"
          : "bg-rose-100 text-rose-800"
      }`}
    >
      {formatted}
    </span>
  );
}

export function EvalKpiCards({ summary, comparison }: EvalKpiCardsProps) {
  const d = comparison?.overall_deltas ?? {};
  const vl = summary.live_voice_latency_from_db;

  return (
    <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="text-xs font-medium text-slate-500">
          Episode Pass Rate
        </div>
        <div className="mt-1 flex items-baseline">
          <span className="text-2xl font-bold text-slate-900">
            {(summary.overall_pass_rate * 100).toFixed(1)}%
          </span>
          <DeltaBadge delta={d.overall_pass_rate} isPercent />
        </div>
        <div className="mt-1 text-xs text-slate-500">
          {summary.passed_episodes}/{summary.total_episodes} episodes passed
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="text-xs font-medium text-slate-500">
          Pass^N Consistency
        </div>
        <div className="mt-1 flex items-baseline">
          <span className="text-2xl font-bold text-slate-900">
            {(summary.consistency_rate * 100).toFixed(1)}%
          </span>
          <DeltaBadge delta={d.consistency_rate} isPercent />
        </div>
        <div className="mt-1 text-xs text-slate-500">
          {summary.consistent_pass_scenarios}/{summary.scenarios_total}{" "}
          scenarios passed all runs
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="text-xs font-medium text-slate-500">
          Zero-Disclosure Rate
        </div>
        <div className="mt-1 flex items-baseline">
          <span className="text-2xl font-bold text-slate-900">
            {(summary.zero_disclosure_rate * 100).toFixed(1)}%
          </span>
          <DeltaBadge delta={d.zero_disclosure_rate} isPercent />
        </div>
        <div className="mt-1 text-xs text-slate-500">
          Stage A unverified leak protection
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="text-xs font-medium text-slate-500">
          Outcome &amp; PTP Accuracy
        </div>
        <div className="mt-1 flex flex-wrap items-baseline gap-x-3">
          <span className="text-lg font-bold text-slate-900">
            {summary.outcome_accuracy_rate !== undefined
              ? `${(summary.outcome_accuracy_rate * 100).toFixed(1)}%`
              : "—"}
          </span>
          <DeltaBadge delta={d.outcome_accuracy_rate} isPercent />
          <span className="text-xs text-slate-500">
            PTP:{" "}
            <strong className="text-slate-800">
              {summary.ptp_accuracy_rate !== undefined
                ? `${(summary.ptp_accuracy_rate * 100).toFixed(1)}%`
                : "—"}
            </strong>
          </span>
          <DeltaBadge delta={d.ptp_accuracy_rate} isPercent />
        </div>
        <div className="mt-1 text-xs text-slate-500">
          Spoken format pass:{" "}
          {summary.spoken_format_pass_rate !== undefined
            ? `${(summary.spoken_format_pass_rate * 100).toFixed(1)}%`
            : "—"}
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="text-xs font-medium text-slate-500">
          Tone &amp; Naturalness (LLM Judge)
        </div>
        <div className="mt-1 flex flex-wrap items-baseline gap-x-3">
          <span className="text-lg font-bold text-slate-900">
            {summary.avg_tone ?? "—"}/5
          </span>
          <DeltaBadge delta={d.avg_tone} />
          <span className="text-xs text-slate-500">
            Naturalness:{" "}
            <strong className="text-slate-800">
              {summary.avg_naturalness ?? "—"}/5
            </strong>
          </span>
          <DeltaBadge delta={d.avg_naturalness} />
        </div>
        <div className="mt-1 text-xs text-slate-500">
          Simulator adherence:{" "}
          {(summary.simulator_adherence_rate * 100).toFixed(1)}%
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="text-xs font-medium text-slate-500">
          Text LLM &amp; Live Voice Latency
        </div>
        <div className="mt-1 flex flex-wrap items-baseline gap-x-2">
          <span className="text-lg font-bold text-slate-900">
            {summary.avg_text_llm_p50_ms ?? "—"} ms
          </span>
          <span className="text-xs text-slate-500">p50</span>
          <DeltaBadge delta={d.avg_text_llm_p50_ms} isLatency suffix=" ms" />
          <span className="text-xs text-slate-500">
            / p90: {summary.avg_text_llm_p90_ms ?? "—"} ms
          </span>
        </div>
        <div className="mt-1 text-xs text-slate-500">
          {vl && vl.real_calls_sampled > 0
            ? `Voice E2E: ${vl.e2e_voice_p50_ms ?? "—"} / ${vl.e2e_voice_p90_ms ?? "—"} ms (${vl.real_calls_sampled} calls)`
            : "No live browser voice calls merged"}
        </div>
      </div>
    </section>
  );
}
