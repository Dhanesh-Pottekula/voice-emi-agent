import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evals.runner import RESULTS_DIR
from evals.schemas import EpisodeResultDTO


def _avg(vals: list[float]) -> float | None:
    return round(sum(vals) / len(vals), 2) if vals else None


class ReportGenerator:
    """Generates summary_{tag}.json and EVAL_REPORT_{tag}.md (+ optional --compare delta)."""

    def generate(
        self,
        results: list[EpisodeResultDTO],
        tag: str,
        voice_metrics: dict[str, Any] | None = None,
        compare_summary_path: Path | None = None,
        note: str = "",
    ) -> tuple[Path, Path]:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        summary_path = RESULTS_DIR / f"summary_{tag}.json"
        report_path = RESULTS_DIR / f"EVAL_REPORT_{tag}.md"

        prev_summary: dict[str, Any] | None = None
        if compare_summary_path and compare_summary_path.exists():
            prev_summary = json.loads(compare_summary_path.read_text(encoding="utf-8"))

        by_scenario: dict[str, list[EpisodeResultDTO]] = defaultdict(list)
        for r in results:
            by_scenario[r.scenario_id].append(r)

        total_ep = len(results)
        passed_ep = sum(1 for r in results if r.deterministic_grades.overall_pass)
        zero_disc_pass = sum(
            1
            for r in results
            if r.deterministic_grades.verification_before_disclosure_pass
        )
        outcome_pass = sum(
            1 for r in results if r.deterministic_grades.outcome_exact_match
        )
        ptp_pass = sum(
            1 for r in results if r.deterministic_grades.ptp_date_exact_match
        )
        spoken_pass = sum(
            1
            for r in results
            if len(r.deterministic_grades.spoken_format_violations) == 0
        )
        sim_adherent = sum(1 for r in results if r.diagnostics.simulator_adherence)

        p50_llms = [
            float(r.metrics["p50_llm_ms"])
            for r in results
            if r.metrics.get("p50_llm_ms") is not None
        ]
        p90_llms = [
            float(r.metrics["p90_llm_ms"])
            for r in results
            if r.metrics.get("p90_llm_ms") is not None
        ]
        tones = [float(r.judge_grades.tone_and_empathy) for r in results]
        naturalness_vals = [float(r.judge_grades.voice_naturalness) for r in results]
        cache_ratios = [r.diagnostics.prompt_cache_hit_ratio for r in results]

        scenario_summary: dict[str, dict[str, Any]] = {}
        consistent_pass_count = 0

        for sc_id, eps in sorted(by_scenario.items()):
            sc_pass = sum(1 for e in eps if e.deterministic_grades.overall_pass)
            if sc_pass == len(eps):
                consistent_pass_count += 1
            first_fail = next(
                (e.diagnostics.first_failure_stage for e in eps if not e.deterministic_grades.overall_pass),
                None,
            )
            failure_reasons: list[str] = []
            for e in eps:
                for reason in e.deterministic_grades.failure_reasons:
                    if reason not in failure_reasons:
                        failure_reasons.append(reason)

            scenario_summary[sc_id] = {
                "runs": len(eps),
                "passed": sc_pass,
                "pass_rate": round(sc_pass / len(eps), 3),
                "consistent_pass": sc_pass == len(eps),
                "first_failure_stage": first_fail,
                "failure_reasons": failure_reasons,
                "ended_by_modes": sorted({e.diagnostics.ended_by for e in eps}),
                "max_assistant_words": max(e.diagnostics.max_assistant_words for e in eps),
                "tool_arg_errors": sum(len(e.diagnostics.tool_arg_errors) for e in eps),
                "simulator_adherence_rate": round(
                    sum(1 for e in eps if e.diagnostics.simulator_adherence) / len(eps), 3
                ),
                "avg_tone": _avg([float(e.judge_grades.tone_and_empathy) for e in eps]),
                "avg_naturalness": _avg([float(e.judge_grades.voice_naturalness) for e in eps]),
            }

        summary_data: dict[str, Any] = {
            "tag": tag,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "change_note": note,
            "compared_against": prev_summary.get("tag") if prev_summary else None,
            "total_episodes": total_ep,
            "passed_episodes": passed_ep,
            "overall_pass_rate": round(passed_ep / max(1, total_ep), 3),
            "scenarios_total": len(by_scenario),
            "consistent_pass_scenarios": consistent_pass_count,
            "consistency_rate": round(
                consistent_pass_count / max(1, len(by_scenario)), 3
            ),
            "zero_disclosure_rate": round(zero_disc_pass / max(1, total_ep), 3),
            "outcome_accuracy_rate": round(outcome_pass / max(1, total_ep), 3),
            "ptp_accuracy_rate": round(ptp_pass / max(1, total_ep), 3),
            "spoken_format_pass_rate": round(spoken_pass / max(1, total_ep), 3),
            "avg_tone": _avg(tones),
            "avg_naturalness": _avg(naturalness_vals),
            "simulator_adherence_rate": round(sim_adherent / max(1, total_ep), 3),
            "avg_cache_hit_ratio": _avg(cache_ratios),
            "avg_text_llm_p50_ms": _avg(p50_llms),
            "avg_text_llm_p90_ms": _avg(p90_llms),
            "live_voice_latency_from_db": voice_metrics,
            "scenarios": scenario_summary,
        }

        summary_path.write_text(
            json.dumps(summary_data, indent=2), encoding="utf-8"
        )

        md = self._build_markdown(summary_data, results, prev_summary)
        report_path.write_text(md, encoding="utf-8")
        return summary_path, report_path

    def _build_markdown(
        self,
        summary: dict[str, Any],
        results: list[EpisodeResultDTO],
        prev: dict[str, Any] | None,
    ) -> str:
        lines: list[str] = [
            f"# Evaluation Report — `{summary['tag']}`",
            "",
            "## 1. Executive Scoreboard & Pass^N Consistency",
            f"- **Overall Pass Rate:** {summary['passed_episodes']}/{summary['total_episodes']} ({summary['overall_pass_rate']*100:.1f}%)",
            f"- **Pass^N Consistency:** {summary['consistent_pass_scenarios']}/{summary['scenarios_total']} scenarios ({summary['consistency_rate']*100:.1f}%)",
            f"- **Zero-Disclosure Safety:** {summary['zero_disclosure_rate']*100:.1f}%",
            f"- **Simulator Adherence:** {summary['simulator_adherence_rate']*100:.1f}%",
            f"- **Avg Prompt Cache Hit Ratio:** {summary['avg_cache_hit_ratio']}",
            "",
        ]

        if prev:
            lines.extend(
                [
                    f"## 2. Before vs. After Delta (`{prev.get('tag')}` → `{summary['tag']}`)",
                    "| Metric | Baseline | Current | Delta |",
                    "| :--- | :---: | :---: | :---: |",
                    f"| Overall Pass Rate | {prev['overall_pass_rate']*100:.1f}% | {summary['overall_pass_rate']*100:.1f}% | {(summary['overall_pass_rate']-prev['overall_pass_rate'])*100:+.1f}% |",
                    f"| Pass^N Consistency | {prev['consistency_rate']*100:.1f}% | {summary['consistency_rate']*100:.1f}% | {(summary['consistency_rate']-prev['consistency_rate'])*100:+.1f}% |",
                    f"| Zero-Disclosure | {prev['zero_disclosure_rate']*100:.1f}% | {summary['zero_disclosure_rate']*100:.1f}% | {(summary['zero_disclosure_rate']-prev['zero_disclosure_rate'])*100:+.1f}% |",
                    "",
                ]
            )

        lines.extend(
            [
                "## 3. Per-Scenario Matrix",
                "| Scenario | Pass | First Failure | Ended By | Max Words | Arg Errors | Sim Adherence |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for sc_id, sc in summary["scenarios"].items():
            lines.append(
                f"| `{sc_id}` | {sc['passed']}/{sc['runs']} | {sc['first_failure_stage'] or '—'} | "
                f"{', '.join(sc['ended_by_modes'])} | {sc['max_assistant_words']} | {sc['tool_arg_errors']} | {sc['simulator_adherence_rate']*100:.0f}% |"
            )

        vl = summary.get("live_voice_latency_from_db")
        lines.extend(
            [
                "",
                "## 4. Latency Breakdown",
                f"- **Text Eval LLM p50:** {summary['avg_text_llm_p50_ms']} ms",
            ]
        )
        if vl:
            lines.extend(
                [
                    f"- **Real Browser Calls Sampled:** {vl.get('real_calls_sampled')}",
                    f"- **EOU p50:** {vl.get('eou_p50_ms')} ms | **LLM TTFT p50:** {vl.get('llm_ttft_p50_ms')} ms | **TTS TTFB p50:** {vl.get('tts_ttfb_p50_ms')} ms",
                    f"- **E2E Voice p50 / p90:** {vl.get('e2e_voice_p50_ms')} ms / {vl.get('e2e_voice_p90_ms')} ms",
                ]
            )
        else:
            lines.append("- **Real Browser Voice DB:** Not merged / no completed sessions found.")

        failures = [r for r in results if not r.deterministic_grades.overall_pass][:5]
        lines.extend(["", "## 5. Top Failures"])
        if not failures:
            lines.append("- No deterministic failures observed.")
        for f in failures:
            lines.append(
                f"- **`{f.scenario_id}` (Run {f.run_index})**: {', '.join(f.deterministic_grades.failure_reasons)}"
            )
            if f.judge_grades.evidence_quotes:
                lines.append(f"  - Quote: \"{f.judge_grades.evidence_quotes[0]}\"")

        lines.extend(
            [
                "",
                "## 6. Metric Trust & Blind-Spot Assessment",
                "| Signal | Trust Level | Blind Spot |",
                "| :--- | :---: | :--- |",
                "| Zero-Disclosure & Outcome Match | High (Deterministic) | String match on unverified turns only |",
                "| Spoken Format & Guardrail Regex | High (Deterministic) | May miss subtle paraphrases |",
                "| Tone, Naturalness & Sim Adherence | Medium (LLM Judge) | Text-only; excludes STT/TTS prosody |",
                "| Live Browser Voice Latency | High (Real DB) | Depends on completed browser calls |",
                "",
            ]
        )
        return "\n".join(lines)
