import json
import sqlite3
from pathlib import Path
from typing import Any


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 1)


class VoiceLatencyMerger:
    """Reads completed real browser call metrics from backend/data/lumen.db in read-only mode."""

    @staticmethod
    def load_live_voice_metrics(db_path: Path | None) -> dict[str, Any] | None:
        if db_path is None or not db_path.exists():
            return None

        conn = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
        try:
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(call_sessions)")
            cols = {row[1] for row in cur.fetchall()}
            if not cols or "turn_metrics_json" not in cols:
                return None

            select_cols = ["turn_metrics_json"]
            if "p50_latency_ms" in cols:
                select_cols.append("p50_latency_ms")
            if "p90_latency_ms" in cols:
                select_cols.append("p90_latency_ms")

            cur.execute(
                f"SELECT {', '.join(select_cols)} FROM call_sessions WHERE status = 'completed'"
            )
            rows = cur.fetchall()
        finally:
            conn.close()

        if not rows:
            return {
                "real_calls_sampled": 0,
                "eou_p50_ms": None,
                "llm_ttft_p50_ms": None,
                "tts_ttfb_p50_ms": None,
                "e2e_voice_p50_ms": None,
                "e2e_voice_p90_ms": None,
                "barge_in_events_observed": 0,
            }

        eou_vals: list[float] = []
        llm_vals: list[float] = []
        tts_vals: list[float] = []
        total_vals: list[float] = []
        barge_ins = 0

        for row in rows:
            raw_metrics = row[0] or "[]"
            try:
                turns = json.loads(raw_metrics)
            except json.JSONDecodeError:
                turns = []
            for t in turns:
                if t.get("eou_ms") is not None:
                    eou_vals.append(float(t["eou_ms"]))
                if t.get("llm_ttft_ms") is not None:
                    llm_vals.append(float(t["llm_ttft_ms"]))
                if t.get("tts_ttfb_ms") is not None:
                    tts_vals.append(float(t["tts_ttfb_ms"]))
                if t.get("total_ms") is not None:
                    total_vals.append(float(t["total_ms"]))
                if t.get("interrupted"):
                    barge_ins += 1

        return {
            "real_calls_sampled": len(rows),
            "eou_p50_ms": _percentile(eou_vals, 50),
            "llm_ttft_p50_ms": _percentile(llm_vals, 50),
            "tts_ttfb_p50_ms": _percentile(tts_vals, 50),
            "e2e_voice_p50_ms": _percentile(total_vals, 50),
            "e2e_voice_p90_ms": _percentile(total_vals, 90),
            "barge_in_events_observed": barge_ins,
        }
