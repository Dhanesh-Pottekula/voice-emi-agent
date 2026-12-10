"use client";

import { useCallback, useEffect, useState } from "react";
import { BarChart3, RefreshCw, Save, Terminal } from "lucide-react";
import { EpisodeInspectorDrawer } from "@/components/evals/EpisodeInspectorDrawer";
import { EvalKpiCards } from "@/components/evals/EvalKpiCards";
import { ScenarioMatrixTable } from "@/components/evals/ScenarioMatrixTable";
import {
  fetchEvalComparison,
  fetchEvalEpisodes,
  fetchEvalRuns,
  fetchEvalRunSummary,
  updateEvalRunNote,
} from "@/lib/api";
import type {
  EvalComparisonResponse,
  EvalEpisodeResult,
  EvalRunListItem,
  EvalRunSummary,
} from "@/lib/types";

export default function EvalsPage() {
  const [runs, setRuns] = useState<EvalRunListItem[]>([]);
  const [selectedTag, setSelectedTag] = useState<string>("");
  const [compareTag, setCompareTag] = useState<string>("");
  const [summary, setSummary] = useState<EvalRunSummary | null>(null);
  const [comparison, setComparison] = useState<EvalComparisonResponse | null>(
    null
  );
  const [noteDraft, setNoteDraft] = useState<string>("");
  const [savingNote, setSavingNote] = useState<boolean>(false);
  const [noteSavedMsg, setNoteSavedMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const [inspectScenarioId, setInspectScenarioId] = useState<string | null>(
    null
  );
  const [episodes, setEpisodes] = useState<EvalEpisodeResult[]>([]);
  const [episodesLoading, setEpisodesLoading] = useState<boolean>(false);

  const loadRunsList = useCallback(async () => {
    try {
      setLoading(true);
      const list = await fetchEvalRuns();
      setRuns(list);
      if (list.length > 0 && !selectedTag) {
        setSelectedTag(list[0].run_tag);
        if (list[0].compared_against) {
          setCompareTag(list[0].compared_against);
        }
      }
      setErrorBanner(null);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to load evaluation runs."
      );
    } finally {
      setLoading(false);
    }
  }, [selectedTag]);

  useEffect(() => {
    void loadRunsList();
  }, [loadRunsList]);

  const loadSelectedRun = useCallback(async () => {
    if (!selectedTag) {
      setSummary(null);
      setComparison(null);
      return;
    }
    try {
      setLoading(true);
      const sum = await fetchEvalRunSummary(selectedTag);
      setSummary(sum);
      setNoteDraft(sum.change_note ?? "");

      if (compareTag && compareTag !== selectedTag) {
        const cmp = await fetchEvalComparison(compareTag, selectedTag);
        setComparison(cmp);
      } else {
        setComparison(null);
      }
      setErrorBanner(null);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to load run details."
      );
    } finally {
      setLoading(false);
    }
  }, [selectedTag, compareTag]);

  useEffect(() => {
    void loadSelectedRun();
  }, [loadSelectedRun]);

  const handleSaveNote = async () => {
    if (!selectedTag) return;
    try {
      setSavingNote(true);
      const updated = await updateEvalRunNote(selectedTag, noteDraft);
      setSummary(updated);
      setNoteSavedMsg("Saved");
      setTimeout(() => setNoteSavedMsg(null), 2000);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to save note."
      );
    } finally {
      setSavingNote(false);
    }
  };

  const handleInspectScenario = async (scenarioId: string) => {
    if (!selectedTag) return;
    setInspectScenarioId(scenarioId);
    setEpisodesLoading(true);
    try {
      const eps = await fetchEvalEpisodes(selectedTag, { scenarioId });
      setEpisodes(eps);
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Failed to load episode traces."
      );
      setEpisodes([]);
    } finally {
      setEpisodesLoading(false);
    }
  };

  const currentRunMeta = runs.find((r) => r.run_tag === selectedTag);

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <BarChart3 className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-slate-900">
              Evaluation Insights
            </h1>
            <p className="text-xs text-slate-500">
              Compare automated evaluation runs, track prompt/tool fixes, and inspect full episode traces.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 text-xs">
            <span className="font-medium text-slate-600">Run:</span>
            <select
              value={selectedTag}
              onChange={(e) => setSelectedTag(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:outline-none"
            >
              {runs.map((r) => (
                <option key={r.run_tag} value={r.run_tag}>
                  {r.run_tag} ({r.passed_episodes}/{r.total_episodes})
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2 text-xs">
            <span className="font-medium text-slate-600">Compare vs:</span>
            <select
              value={compareTag}
              onChange={(e) => setCompareTag(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:outline-none"
            >
              <option value="">None</option>
              {runs
                .filter((r) => r.run_tag !== selectedTag)
                .map((r) => (
                  <option key={r.run_tag} value={r.run_tag}>
                    {r.run_tag}
                  </option>
                ))}
            </select>
          </div>

          <button
            type="button"
            onClick={() => {
              void loadRunsList();
              void loadSelectedRun();
            }}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </header>

      {errorBanner && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {errorBanner}
        </div>
      )}

      {!loading && runs.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <Terminal className="mx-auto h-8 w-8 text-slate-400" />
          <h2 className="mt-3 text-base font-semibold text-slate-900">
            No Evaluation Runs Found
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Run the automated evaluation suite in <code className="font-mono">backend/</code> to generate results:
          </p>
          <pre className="mx-auto mt-4 max-w-xl overflow-x-auto rounded-lg bg-slate-900 p-3 text-left text-xs text-slate-100">
            uv run python -m evals.run_evals --quick --tag v0-smoke --note &quot;Initial baseline&quot;
          </pre>
        </div>
      )}

      {summary && (
        <>
          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="change-note"
                className="text-xs font-semibold uppercase tracking-wide text-slate-500"
              >
                What Changed in This Run ({summary.tag})
              </label>
              <div className="flex items-center gap-2">
                {noteSavedMsg && (
                  <span className="text-xs font-medium text-emerald-600">
                    {noteSavedMsg}
                  </span>
                )}
                <button
                  type="button"
                  onClick={handleSaveNote}
                  disabled={savingNote}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  <Save className="h-3.5 w-3.5" />
                  {savingNote ? "Saving..." : "Save Note"}
                </button>
              </div>
            </div>
            <textarea
              id="change-note"
              rows={2}
              value={noteDraft}
              onChange={(e) => setNoteDraft(e.target.value)}
              placeholder="Document prompt tweaks, tool fixes, or model changes for this run..."
              className="mt-2 w-full rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-800 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </section>

          <EvalKpiCards summary={summary} comparison={comparison} />

          <ScenarioMatrixTable
            scenarios={summary.scenarios}
            comparison={comparison}
            hasRawTraces={currentRunMeta?.has_raw_traces ?? true}
            onInspectScenario={handleInspectScenario}
          />
        </>
      )}

      <EpisodeInspectorDrawer
        scenarioId={inspectScenarioId}
        episodes={episodes}
        loading={episodesLoading}
        onClose={() => {
          setInspectScenarioId(null);
          setEpisodes([]);
        }}
      />
    </main>
  );
}
