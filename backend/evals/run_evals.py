import argparse
import asyncio
import json
from pathlib import Path

from google import genai

from app.config import get_settings
from evals.rate_limiter import build_model_limiters
from evals.report_generator import ReportGenerator
from evals.runner import EvalRunner
from evals.schemas import ScenarioDTO
from evals.voice_latency import VoiceLatencyMerger

SCENARIOS_PATH = Path(__file__).resolve().parent / "scenarios" / "scenarios.json"


def _load_scenarios(filter_arg: str) -> list[ScenarioDTO]:
    raw = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
    all_scenarios = [ScenarioDTO.model_validate(item) for item in raw]
    if filter_arg.strip().lower() == "all":
        return all_scenarios

    wanted = {s.strip() for s in filter_arg.split(",") if s.strip()}
    return [
        s
        for s in all_scenarios
        if s.id in wanted or any(s.id.startswith(w) for w in wanted)
    ]


async def _async_main(args: argparse.Namespace) -> None:
    settings = get_settings()
    genai_client = genai.Client(api_key=settings.gemini_api_key)
    limiters = build_model_limiters()

    scenarios = _load_scenarios(args.scenarios)
    runs = 1 if args.quick else args.runs

    runner = EvalRunner(genai_client=genai_client, limiters=limiters)
    results = await runner.run_suite(
        scenarios=scenarios,
        runs_per_scenario=runs,
        tag=args.tag,
        resume=args.resume,
    )

    voice_db_path = Path(args.merge_voice_db) if args.merge_voice_db else None
    voice_metrics = VoiceLatencyMerger.load_live_voice_metrics(voice_db_path)

    compare_path = Path(args.compare) if args.compare else None
    summary_path, report_path = ReportGenerator().generate(
        results=results,
        tag=args.tag,
        voice_metrics=voice_metrics,
        compare_summary_path=compare_path,
        note=args.note,
    )
    print(f"Summary JSON: {summary_path}")
    print(f"Eval Report:  {report_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Lumen Finance EMI Voice Agent Automated Evaluation Suite"
    )
    parser.add_argument("--tag", required=True, help="Run tag (e.g. v1-baseline)")
    parser.add_argument("--runs", type=int, default=3, help="Runs per scenario")
    parser.add_argument(
        "--scenarios",
        default="all",
        help="Comma-separated scenario IDs/prefixes or 'all'",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Shortcut for --runs 1",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume an interrupted raw_{tag}.jsonl run",
    )
    parser.add_argument(
        "--merge-voice-db",
        default="data/lumen.db",
        help="Path to SQLite DB for live voice latency merging",
    )
    parser.add_argument(
        "--compare",
        default=None,
        help="Path to previous summary_{prev_tag}.json for Before/After delta",
    )
    parser.add_argument(
        "--note",
        default="",
        help="Optional iteration note describing what changed in this eval run",
    )
    args = parser.parse_args()
    asyncio.run(_async_main(args))


if __name__ == "__main__":
    main()
