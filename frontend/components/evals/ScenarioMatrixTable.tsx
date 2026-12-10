"use client";

import { useState } from "react";
import { Eye } from "lucide-react";
import type {
  EvalComparisonResponse,
  EvalScenarioSummary,
} from "@/lib/types";

interface ScenarioMatrixTableProps {
  scenarios: Record<string, EvalScenarioSummary>;
  comparison: EvalComparisonResponse | null;
  hasRawTraces: boolean;
  onInspectScenario: (scenarioId: string) => void;
}

export function ScenarioMatrixTable({
  scenarios,
  comparison,
  hasRawTraces,
  onInspectScenario,
}: ScenarioMatrixTableProps) {
  const [failedOnly, setFailedOnly] = useState(false);

  const entries = Object.entries(scenarios).filter(([, sc]) =>
    failedOnly ? sc.passed < sc.runs : true
  );

  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Per-Scenario Matrix
          </h2>
          <p className="text-xs text-slate-500">
            Pass consistency, failure stage, diagnostics, and baseline comparison per scenario.
          </p>
        </div>

        <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={failedOnly}
            onChange={(e) => setFailedOnly(e.target.checked)}
            className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
          />
          Failed Only
        </label>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs font-medium uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Scenario</th>
              <th className="px-4 py-3">Passed</th>
              {comparison && <th className="px-4 py-3">Baseline → Current</th>}
              <th className="px-4 py-3">First Failure</th>
              <th className="px-4 py-3">Failure Reasons</th>
              <th className="px-4 py-3">Max Words / Arg Err</th>
              <th className="px-4 py-3 text-right">Inspect</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {entries.map(([scId, sc]) => {
              const allPassed = sc.passed === sc.runs;
              const delta = comparison?.scenario_deltas[scId];

              return (
                <tr key={scId} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3">
                    <div className="font-mono text-xs font-semibold text-slate-900">
                      {scId}
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-500">
                      Ended: {sc.ended_by_modes.join(", ")}
                    </div>
                  </td>

                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                        allPassed
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : sc.passed > 0
                          ? "border-amber-200 bg-amber-50 text-amber-800"
                          : "border-rose-200 bg-rose-50 text-rose-700"
                      }`}
                    >
                      {sc.passed}/{sc.runs}
                    </span>
                  </td>

                  {comparison && (
                    <td className="px-4 py-3 text-xs">
                      {delta ? (
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-slate-600">
                            {delta.base_passed !== null
                              ? `${delta.base_passed}/${delta.base_runs}`
                              : "—"}
                            {" → "}
                            {delta.target_passed !== null
                              ? `${delta.target_passed}/${delta.target_runs}`
                              : "—"}
                          </span>
                          {delta.status === "improved" && (
                            <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800">
                              improved
                            </span>
                          )}
                          {delta.status === "regressed" && (
                            <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-800">
                              regressed
                            </span>
                          )}
                        </div>
                      ) : (
                        "—"
                      )}
                    </td>
                  )}

                  <td className="px-4 py-3 font-mono text-xs text-slate-600">
                    {sc.first_failure_stage ?? "—"}
                  </td>

                  <td className="max-w-xs px-4 py-3 text-xs text-slate-600">
                    {sc.failure_reasons && sc.failure_reasons.length > 0 ? (
                      <ul className="list-disc space-y-0.5 pl-4 text-rose-700">
                        {sc.failure_reasons.slice(0, 2).map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    ) : (
                      <span className="text-slate-400">None</span>
                    )}
                  </td>

                  <td className="px-4 py-3 text-xs text-slate-600">
                    <span>{sc.max_assistant_words}w</span>
                    <span className="mx-1 text-slate-300">|</span>
                    <span
                      className={
                        sc.tool_arg_errors > 0
                          ? "font-semibold text-rose-600"
                          : ""
                      }
                    >
                      {sc.tool_arg_errors} err
                    </span>
                  </td>

                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      disabled={!hasRawTraces}
                      onClick={() => onInspectScenario(scId)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      Inspect
                    </button>
                  </td>
                </tr>
              );
            })}
            {entries.length === 0 && (
              <tr>
                <td
                  colSpan={comparison ? 7 : 6}
                  className="px-4 py-8 text-center text-xs text-slate-500"
                >
                  {failedOnly
                    ? "No failing scenarios in this run."
                    : "No scenario data available."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
