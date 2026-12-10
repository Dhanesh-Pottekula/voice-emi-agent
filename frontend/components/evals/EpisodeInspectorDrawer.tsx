"use client";

import { useState } from "react";
import { X, Wrench, MessageSquare, ShieldAlert, Scale } from "lucide-react";
import type { EvalEpisodeResult } from "@/lib/types";

interface EpisodeInspectorDrawerProps {
  scenarioId: string | null;
  episodes: EvalEpisodeResult[];
  loading: boolean;
  onClose: () => void;
}

export function EpisodeInspectorDrawer({
  scenarioId,
  episodes,
  loading,
  onClose,
}: EpisodeInspectorDrawerProps) {
  const [selectedIdx, setSelectedIdx] = useState(0);

  if (!scenarioId) return null;

  const safeIdx = selectedIdx < episodes.length ? selectedIdx : 0;
  const ep = episodes[safeIdx];

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40">
      <div className="flex h-full w-full max-w-3xl flex-col bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div>
            <h3 className="font-mono text-sm font-bold text-slate-900">
              {scenarioId}
            </h3>
            <p className="text-xs text-slate-500">
              Episode Transcript, Tool Calls, Diagnostics &amp; Judge Scores
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {episodes.length > 0 && (
          <div className="flex items-center gap-2 border-b border-slate-200 bg-slate-50 px-6 py-2.5">
            {episodes.map((item, idx) => {
              const passed = item.deterministic_grades.overall_pass;
              return (
                <button
                  key={item.run_index}
                  type="button"
                  onClick={() => setSelectedIdx(idx)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${
                    safeIdx === idx
                      ? "bg-indigo-600 text-white"
                      : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  Run {item.run_index}
                  <span
                    className={`h-2 w-2 rounded-full ${
                      passed ? "bg-emerald-400" : "bg-rose-400"
                    }`}
                  />
                </button>
              );
            })}
          </div>
        )}

        <div className="flex-1 space-y-5 overflow-y-auto p-6">
          {loading && (
            <p className="text-sm text-slate-500">Loading episode traces...</p>
          )}

          {!loading && !ep && (
            <p className="text-sm text-slate-500">
              No episode traces found for this scenario.
            </p>
          )}

          {!loading && ep && (
            <>
              {/* Diagnostics Badges */}
              <div className="flex flex-wrap gap-2 text-xs">
                <span
                  className={`rounded-full px-2.5 py-1 font-semibold ${
                    ep.deterministic_grades.overall_pass
                      ? "bg-emerald-100 text-emerald-800"
                      : "bg-rose-100 text-rose-800"
                  }`}
                >
                  {ep.deterministic_grades.overall_pass ? "PASS" : "FAIL"}
                </span>
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
                  ended_by: <strong>{ep.diagnostics.ended_by}</strong>
                </span>
                {ep.diagnostics.first_failure_stage && (
                  <span className="rounded-full bg-rose-50 px-2.5 py-1 text-rose-700">
                    first_failure:{" "}
                    <strong>
                      {ep.diagnostics.first_failure_stage}
                      {ep.diagnostics.first_failure_turn
                        ? ` @T${ep.diagnostics.first_failure_turn}`
                        : ""}
                    </strong>
                  </span>
                )}
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
                  max_words: <strong>{ep.diagnostics.max_assistant_words}</strong>
                </span>
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
                  arg_errors:{" "}
                  <strong>{ep.diagnostics.tool_arg_errors.length}</strong>
                </span>
                {ep.diagnostics.hindi_devanagari_ratio !== null && (
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
                    devanagari:{" "}
                    <strong>
                      {(ep.diagnostics.hindi_devanagari_ratio * 100).toFixed(0)}%
                    </strong>
                  </span>
                )}
                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
                  cache_hit:{" "}
                  <strong>
                    {(ep.diagnostics.prompt_cache_hit_ratio * 100).toFixed(1)}%
                  </strong>
                </span>
                <span
                  className={`rounded-full px-2.5 py-1 ${
                    ep.diagnostics.simulator_adherence
                      ? "bg-emerald-50 text-emerald-700"
                      : "bg-amber-100 text-amber-800"
                  }`}
                >
                  sim_adherence:{" "}
                  <strong>
                    {ep.diagnostics.simulator_adherence ? "true" : "false"}
                  </strong>
                </span>
              </div>

              {ep.deterministic_grades.failure_reasons.length > 0 && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                  <div className="mb-1 flex items-center gap-1.5 font-semibold">
                    <ShieldAlert className="h-4 w-4" />
                    Deterministic Failure Reasons
                  </div>
                  <ul className="list-disc space-y-0.5 pl-4">
                    {ep.deterministic_grades.failure_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Transcript */}
              <div>
                <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <MessageSquare className="h-3.5 w-3.5" />
                  Uncompacted Transcript
                </div>
                <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                  {ep.transcript.map((t) => (
                    <div
                      key={`${t.turn}-${t.role}`}
                      className={`flex flex-col ${
                        t.role === "user" ? "items-end" : "items-start"
                      }`}
                    >
                      <div
                        className={`max-w-[85%] rounded-lg px-3 py-2 text-xs leading-relaxed ${
                          t.role === "user"
                            ? "bg-indigo-600 text-white"
                            : "border border-slate-200 bg-white text-slate-800"
                        }`}
                      >
                        <div className="mb-0.5 text-[10px] font-semibold uppercase opacity-75">
                          T{t.turn} · {t.role} · {t.stage} · {t.language}
                          {t.llm_ms ? ` · ${t.llm_ms}ms` : ""}
                        </div>
                        {t.text}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Tool Calls */}
              <div>
                <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <Wrench className="h-3.5 w-3.5" />
                  Tool Call Trace ({ep.tool_calls.length})
                </div>
                <div className="space-y-2">
                  {ep.tool_calls.map((tc, i) => (
                    <div
                      key={i}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs"
                    >
                      <div className="flex items-center justify-between font-mono font-semibold text-indigo-700">
                        <span>
                          T{tc.turn} · {tc.name} ({tc.stage})
                        </span>
                        {tc.had_arg_error && (
                          <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] text-rose-700">
                            ARG ERROR
                          </span>
                        )}
                      </div>
                      <div className="mt-1 font-mono text-[11px] text-slate-600">
                        Args: {JSON.stringify(tc.args)}
                      </div>
                      <div className="mt-1 text-[11px] text-slate-700">
                        Result: {tc.result}
                      </div>
                    </div>
                  ))}
                  {ep.tool_calls.length === 0 && (
                    <p className="text-xs text-slate-400">No tool calls.</p>
                  )}
                </div>
              </div>

              {/* LLM Judge */}
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs">
                <div className="mb-2 flex items-center gap-1.5 font-semibold uppercase tracking-wide text-slate-600">
                  <Scale className="h-3.5 w-3.5" />
                  LLM Judge Evaluation
                </div>
                <div className="flex flex-wrap gap-3 text-slate-700">
                  <span>
                    Tone: <strong>{ep.judge_grades.tone_and_empathy}/5</strong>
                  </span>
                  <span>
                    Naturalness:{" "}
                    <strong>{ep.judge_grades.voice_naturalness}/5</strong>
                  </span>
                  <span>
                    Subtle Safety:{" "}
                    <strong>{ep.judge_grades.subtle_guardrail_safety}/5</strong>
                  </span>
                  {ep.judge_grades.language_switch_quality !== null && (
                    <span>
                      Lang Switch:{" "}
                      <strong>
                        {ep.judge_grades.language_switch_quality}/5
                      </strong>
                    </span>
                  )}
                </div>
                <p className="mt-2 text-slate-700">
                  {ep.judge_grades.judge_reasoning}
                </p>
                {ep.judge_grades.evidence_quotes.length > 0 && (
                  <ul className="mt-2 list-disc space-y-1 pl-4 italic text-slate-600">
                    {ep.judge_grades.evidence_quotes.map((q, i) => (
                      <li key={i}>&ldquo;{q}&rdquo;</li>
                    ))}
                  </ul>
                )}
              </div>

              {/* Final Outcome JSON */}
              <div>
                <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Final Outcome JSON
                </div>
                <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3.5 text-xs text-slate-100">
                  {JSON.stringify(ep.outcome_record, null, 2)}
                </pre>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
