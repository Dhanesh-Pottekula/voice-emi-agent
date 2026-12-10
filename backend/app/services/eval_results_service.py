import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.domain.exceptions import DomainError

_TAG_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
_DEFAULT_RESULTS_DIR = Path(__file__).resolve().parents[2] / "evals" / "results"


class EvalRunNotFoundError(DomainError):
    def __init__(self, tag: str) -> None:
        super().__init__(
            code="EVAL_RUN_NOT_FOUND",
            message=f"Evaluation run '{tag}' was not found.",
            status_code=404,
            details={"tag": tag},
        )


class InvalidEvalTagError(DomainError):
    def __init__(self, tag: str) -> None:
        super().__init__(
            code="INVALID_EVAL_TAG",
            message=f"Invalid evaluation tag '{tag}'.",
            status_code=400,
            details={"tag": tag},
        )


def _avg(vals: list[float]) -> float | None:
    return round(sum(vals) / len(vals), 2) if vals else None


def _delta(base: float | None, target: float | None) -> float | None:
    if base is None or target is None:
        return None
    return round(target - base, 3)


class EvalResultsService:
    """Read-only + note-editing service for automated evaluation results in backend/evals/results/."""

    def __init__(self, results_dir: Path | None = None) -> None:
        self._results_dir = results_dir or _DEFAULT_RESULTS_DIR

    def _validate_tag(self, tag: str) -> str:
        if not tag or not _TAG_PATTERN.match(tag):
            raise InvalidEvalTagError(tag)
        return tag

    def _summary_path(self, tag: str) -> Path:
        safe = self._validate_tag(tag)
        return self._results_dir / f"summary_{safe}.json"

    def _raw_path(self, tag: str) -> Path:
        safe = self._validate_tag(tag)
        return self._results_dir / f"raw_{safe}.jsonl"

    def _load_summary_json(self, tag: str) -> dict[str, Any]:
        path = self._summary_path(tag)
        if not path.exists():
            raise EvalRunNotFoundError(tag)
        return json.loads(path.read_text(encoding="utf-8"))

    def _enrich_metrics_from_raw(
        self, tag: str, summary: dict[str, Any]
    ) -> dict[str, Any]:
        """Fill any metrics absent from older summary_*.json files using raw_*.jsonl."""
        raw_path = self._raw_path(tag)
        enriched = dict(summary)
        if not raw_path.exists():
            return enriched

        episodes = self.get_episodes(tag)
        if not episodes:
            return enriched

        total = len(episodes)
        if "outcome_accuracy_rate" not in enriched:
            enriched["outcome_accuracy_rate"] = round(
                sum(1 for e in episodes if e["deterministic_grades"]["outcome_exact_match"])
                / total,
                3,
            )
        if "ptp_accuracy_rate" not in enriched:
            enriched["ptp_accuracy_rate"] = round(
                sum(1 for e in episodes if e["deterministic_grades"]["ptp_date_exact_match"])
                / total,
                3,
            )
        if "spoken_format_pass_rate" not in enriched:
            enriched["spoken_format_pass_rate"] = round(
                sum(
                    1
                    for e in episodes
                    if len(e["deterministic_grades"].get("spoken_format_violations", [])) == 0
                )
                / total,
                3,
            )
        if "avg_tone" not in enriched:
            enriched["avg_tone"] = _avg(
                [float(e["judge_grades"]["tone_and_empathy"]) for e in episodes]
            )
        if "avg_naturalness" not in enriched:
            enriched["avg_naturalness"] = _avg(
                [float(e["judge_grades"]["voice_naturalness"]) for e in episodes]
            )
        if "avg_text_llm_p90_ms" not in enriched:
            p90s = [
                float(e["metrics"]["p90_llm_ms"])
                for e in episodes
                if e.get("metrics", {}).get("p90_llm_ms") is not None
            ]
            enriched["avg_text_llm_p90_ms"] = _avg(p90s)
        return enriched

    def list_runs(self) -> list[dict[str, Any]]:
        """Scan summary_*.json files sorted newest first."""
        if not self._results_dir.exists():
            return []

        items: list[tuple[float, dict[str, Any]]] = []
        for path in self._results_dir.glob("summary_*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue

            tag = str(data.get("tag") or path.stem.removeprefix("summary_"))
            stat = path.stat()
            generated_at = data.get("generated_at_utc") or datetime.fromtimestamp(
                stat.st_mtime, tz=timezone.utc
            ).isoformat()
            total_ep = int(data.get("total_episodes", 0))
            passed_ep = int(data.get("passed_episodes", 0))

            items.append(
                (
                    stat.st_mtime,
                    {
                        "run_tag": tag,
                        "generated_at_utc": generated_at,
                        "change_note": str(data.get("change_note") or ""),
                        "compared_against": data.get("compared_against"),
                        "total_episodes": total_ep,
                        "passed_episodes": passed_ep,
                        "failed_episodes": max(0, total_ep - passed_ep),
                        "episode_pass_rate": float(data.get("overall_pass_rate", 0.0)),
                        "zero_disclosure_rate": float(
                            data.get("zero_disclosure_rate", 0.0)
                        ),
                        "scenario_count": int(
                            data.get("scenarios_total", len(data.get("scenarios", {})))
                        ),
                        "has_raw_traces": self._raw_path(tag).exists(),
                    },
                )
            )

        items.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in items]

    def get_run_summary(self, tag: str) -> dict[str, Any]:
        """Return full summary_{tag}.json enriched with derived rates if needed."""
        summary = self._load_summary_json(tag)
        summary.setdefault("change_note", "")
        summary.setdefault("compared_against", None)
        summary.setdefault(
            "generated_at_utc",
            datetime.fromtimestamp(
                self._summary_path(tag).stat().st_mtime, tz=timezone.utc
            ).isoformat(),
        )
        return self._enrich_metrics_from_raw(tag, summary)

    def update_change_note(self, tag: str, change_note: str) -> dict[str, Any]:
        """Update change_note inside summary_{tag}.json."""
        path = self._summary_path(tag)
        summary = self._load_summary_json(tag)
        summary["change_note"] = change_note
        path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return self.get_run_summary(tag)

    def get_episodes(
        self,
        tag: str,
        scenario_id: str | None = None,
        only_failed: bool = False,
    ) -> list[dict[str, Any]]:
        """Stream and filter raw_{tag}.jsonl."""
        raw_path = self._raw_path(tag)
        if not raw_path.exists():
            if not self._summary_path(tag).exists():
                raise EvalRunNotFoundError(tag)
            return []

        episodes: list[dict[str, Any]] = []
        with raw_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                ep = json.loads(line)
                if scenario_id and ep.get("scenario_id") != scenario_id:
                    continue
                if only_failed and ep.get("deterministic_grades", {}).get("overall_pass", False):
                    continue
                episodes.append(ep)
        return episodes

    def compare_runs(self, base_tag: str, target_tag: str) -> dict[str, Any]:
        """Compute overall_deltas and per-scenario scenario_deltas between base_tag and target_tag."""
        base = self.get_run_summary(base_tag)
        target = self.get_run_summary(target_tag)

        overall_deltas = {
            "overall_pass_rate": _delta(
                base.get("overall_pass_rate"), target.get("overall_pass_rate")
            ),
            "consistency_rate": _delta(
                base.get("consistency_rate"), target.get("consistency_rate")
            ),
            "zero_disclosure_rate": _delta(
                base.get("zero_disclosure_rate"), target.get("zero_disclosure_rate")
            ),
            "outcome_accuracy_rate": _delta(
                base.get("outcome_accuracy_rate"), target.get("outcome_accuracy_rate")
            ),
            "ptp_accuracy_rate": _delta(
                base.get("ptp_accuracy_rate"), target.get("ptp_accuracy_rate")
            ),
            "spoken_format_pass_rate": _delta(
                base.get("spoken_format_pass_rate"),
                target.get("spoken_format_pass_rate"),
            ),
            "avg_tone": _delta(base.get("avg_tone"), target.get("avg_tone")),
            "avg_naturalness": _delta(
                base.get("avg_naturalness"), target.get("avg_naturalness")
            ),
            "avg_text_llm_p50_ms": _delta(
                base.get("avg_text_llm_p50_ms"), target.get("avg_text_llm_p50_ms")
            ),
            "avg_text_llm_p90_ms": _delta(
                base.get("avg_text_llm_p90_ms"), target.get("avg_text_llm_p90_ms")
            ),
        }

        base_scenarios = base.get("scenarios", {})
        target_scenarios = target.get("scenarios", {})
        all_ids = sorted(set(base_scenarios.keys()) | set(target_scenarios.keys()))

        scenario_deltas: dict[str, dict[str, Any]] = {}
        for sc_id in all_ids:
            b_sc = base_scenarios.get(sc_id)
            t_sc = target_scenarios.get(sc_id)
            b_rate = b_sc.get("pass_rate") if b_sc else None
            t_rate = t_sc.get("pass_rate") if t_sc else None

            if b_rate is None or t_rate is None:
                status = "unchanged"
            elif t_rate > b_rate:
                status = "improved"
            elif t_rate < b_rate:
                status = "regressed"
            else:
                status = "unchanged"

            scenario_deltas[sc_id] = {
                "scenario_id": sc_id,
                "status": status,
                "base_passed": b_sc.get("passed", 0) if b_sc else None,
                "base_runs": b_sc.get("runs", 0) if b_sc else None,
                "target_passed": t_sc.get("passed", 0) if t_sc else None,
                "target_runs": t_sc.get("runs", 0) if t_sc else None,
                "pass_rate_delta": _delta(b_rate, t_rate),
                "target_failure_reasons": (
                    t_sc.get("failure_reasons", []) if t_sc else []
                ),
            }

        return {
            "base_tag": base_tag,
            "target_tag": target_tag,
            "overall_deltas": overall_deltas,
            "scenario_deltas": scenario_deltas,
        }
