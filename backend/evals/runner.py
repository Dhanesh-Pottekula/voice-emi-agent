import asyncio
import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from google import genai
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db.models import Base, Borrower, CallSession, EmiInstallment, Loan
from app.domain.enums import CallOutcomeType, CallSessionStatus
from app.domain.time_utils import now_utc
from evals.adapter import AgentUnderTestAdapter
from evals.graders.deterministic_grader import DeterministicGrader
from evals.graders.judge_grader import LLMJudgeGrader
from evals.rate_limiter import AsyncRateLimiter
from evals.schemas import EpisodeResultDTO, ScenarioDTO
from evals.simulator import SimulatedBorrower

logger = logging.getLogger(__name__)

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _percentile(values: list[int], pct: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(float(s[idx]), 1)


async def _seed_memory_db(
    session: AsyncSession, scenario: ScenarioDTO
) -> tuple[str, str]:
    seed = scenario.db_seed
    utc_now = now_utc()
    ref_date = date.fromisoformat(scenario.reference_date_ist)

    borrower = Borrower(
        id=seed.borrower_id,
        full_name=seed.full_name,
        phone_e164=seed.phone_e164,
        dob=date.fromisoformat(seed.dob),
        preferred_language=seed.preferred_language,
    )
    session.add(borrower)

    loan_id = f"LOAN-{seed.borrower_id}"
    loan = Loan(
        id=loan_id,
        borrower_id=borrower.id,
        product_name=seed.loan_type,
        principal_inr=seed.emi_amount_inr * 20,
        emi_amount_inr=seed.emi_amount_inr,
        is_active=True,
    )
    session.add(loan)

    installment_id = f"INS-{seed.borrower_id}-2026-12"
    installment = EmiInstallment(
        id=installment_id,
        loan_id=loan.id,
        billing_month="2026-12",
        amount_inr=seed.emi_amount_inr,
        due_date=date.fromisoformat(seed.due_date),
        status=seed.installment_status,
        payment_ref=(
            "UPI-PROC-992104" if seed.installment_status == "processing" else None
        ),
    )
    session.add(installment)

    for idx, prior in enumerate(seed.prior_calls):
        hours_ago = int(prior.get("started_hours_ago", 48))
        started_at = utc_now - timedelta(hours=hours_ago)
        ptp_raw = prior.get("promise_to_pay_date")
        ptp_date = date.fromisoformat(ptp_raw) if ptp_raw else ref_date - timedelta(days=1)
        session.add(
            CallSession(
                id=prior.get("id", f"CALL-PRIOR-{idx}"),
                room_name=prior.get("room_name", f"prior-room-{idx}"),
                borrower_id=borrower.id,
                installment_id=installment_id,
                status=prior.get("status", CallSessionStatus.COMPLETED.value),
                outcome=prior.get("outcome", CallOutcomeType.PROMISE_TO_PAY.value),
                verified=bool(prior.get("verified", True)),
                language_used=prior.get("language_used", seed.preferred_language),
                payment_link_sent=bool(prior.get("payment_link_sent", False)),
                escalate_to_human=bool(prior.get("escalate_to_human", False)),
                promise_to_pay_date=ptp_date,
                short_summary=prior.get("short_summary", ""),
                started_at=started_at,
                ended_at=started_at + timedelta(minutes=2),
            )
        )

    call_session_id = f"CALL-EVAL-{uuid4().hex[:10].upper()}"
    session.add(
        CallSession(
            id=call_session_id,
            room_name=f"eval-{scenario.id.lower()}-{uuid4().hex[:6]}",
            borrower_id=borrower.id,
            installment_id=installment_id,
            status=CallSessionStatus.DISPATCHED.value,
            outcome=CallOutcomeType.INCOMPLETE.value,
        )
    )
    await session.commit()
    return call_session_id, installment_id


class EvalRunner:
    """Orchestrates scenarios × N runs over hermetic :memory: SQLite databases."""

    def __init__(
        self,
        genai_client: genai.Client | None,
        limiters: dict[str, AsyncRateLimiter],
    ) -> None:
        settings = get_settings()
        self._client = genai_client
        self._limiters = limiters
        self._det_grader = DeterministicGrader()
        judge_limiter = limiters.get(
            settings.eval_judge_model,
            next(iter(limiters.values())),
        )
        self._judge_grader = LLMJudgeGrader(limiter=judge_limiter)

    async def run_suite(
        self,
        scenarios: list[ScenarioDTO],
        runs_per_scenario: int,
        tag: str,
        resume: bool = False,
    ) -> list[EpisodeResultDTO]:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        jsonl_path = RESULTS_DIR / f"raw_{tag}.jsonl"

        results: list[EpisodeResultDTO] = []
        completed_keys: set[tuple[str, int]] = set()

        if resume and jsonl_path.exists():
            for line in jsonl_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                ep = EpisodeResultDTO.model_validate_json(line)
                results.append(ep)
                completed_keys.add((ep.scenario_id, ep.run_index))

        total = len(scenarios) * runs_per_scenario
        counter = 0

        mode = "a" if (resume and jsonl_path.exists()) else "w"
        with jsonl_path.open(mode, encoding="utf-8") as fh:
            for scenario in scenarios:
                for run_idx in range(1, runs_per_scenario + 1):
                    counter += 1
                    if (scenario.id, run_idx) in completed_keys:
                        print(
                            f"[{counter}/{total}] {scenario.id} Run {run_idx}/{runs_per_scenario}: SKIPPED (resumed)"
                        )
                        continue

                    episode = await self._run_single_episode(scenario, run_idx, tag)
                    results.append(episode)
                    fh.write(episode.model_dump_json() + "\n")
                    fh.flush()

                    status_str = (
                        "PASS" if episode.deterministic_grades.overall_pass else "FAIL"
                    )
                    p50 = episode.metrics.get("p50_llm_ms")
                    print(
                        f"[{counter}/{total}] {scenario.id} Run {run_idx}/{runs_per_scenario}: "
                        f"{status_str} ({len(episode.transcript)} turns, {p50}ms p50)"
                    )

                    if counter < total:
                        print("Waiting 60s before next scenario...")
                        await asyncio.sleep(60.0)

        return results

    async def _run_single_episode(
        self, scenario: ScenarioDTO, run_idx: int, tag: str
    ) -> EpisodeResultDTO:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        ended_by = "max_turns_reached"
        outcome_record: dict[str, Any] = {}

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as db:
                call_session_id, installment_id = await _seed_memory_db(db, scenario)

                adapter = AgentUnderTestAdapter(
                    scenario=scenario,
                    db_session=db,
                    limiters=self._limiters,
                    call_session_id=call_session_id,
                    installment_id=installment_id,
                )
                sim_limiter = self._limiters.get(
                    get_settings().eval_simulator_model,
                    next(iter(self._limiters.values())),
                )
                simulator = SimulatedBorrower(
                    persona=scenario.borrower_persona,
                    limiter=sim_limiter,
                )

                try:
                    agent_turn = await adapter.start_call()
                    max_turns = scenario.borrower_persona.max_turns

                    for _ in range(max_turns):
                        user_text, should_hangup = await simulator.respond(agent_turn.text)
                        agent_turn, call_ended = await adapter.step(user_text)

                        if call_ended:
                            ended_by = adapter.ended_by or "agent_finalized"
                            break
                        if should_hangup:
                            ended_by = "borrower_hangup"
                            break
                except Exception as exc:
                    logger.exception("Episode error in %s run %d", scenario.id, run_idx)
                    ended_by = "error"
                    outcome_record["error"] = str(exc)

                outcome_record = await adapter.finalize_if_open(ended_by)
                final_ended_by = adapter.ended_by or ended_by

                episode_data = {
                    "transcript": adapter.transcript,
                    "tool_calls": adapter.tool_calls,
                    "outcome_record": outcome_record,
                    "ended_by": final_ended_by,
                }

                det_grades, diagnostics = self._det_grader.grade_with_diagnostics(
                    scenario, episode_data
                )
                judge_grades = await self._judge_grader.grade(scenario, episode_data)
                diagnostics.simulator_adherence = judge_grades.simulator_adherence

                llm_latencies = [
                    t.llm_ms
                    for t in adapter.transcript
                    if t.role == "assistant" and t.llm_ms is not None
                ]
                metrics = {
                    "p50_llm_ms": _percentile(llm_latencies, 50),
                    "p90_llm_ms": _percentile(llm_latencies, 90),
                    "assistant_turns": len(llm_latencies),
                    "total_turns": len(adapter.transcript),
                }

                return EpisodeResultDTO(
                    run_tag=tag,
                    scenario_id=scenario.id,
                    run_index=run_idx,
                    timestamp_utc=datetime.utcnow().isoformat() + "Z",
                    models={
                        "voice_agent": adapter.voice_model,
                        "simulator": simulator.model_name,
                        "extractor": adapter.extractor_model,
                        "judge": self._judge_grader.model_name,
                    },
                    outcome_record=outcome_record,
                    tool_calls=adapter.tool_calls,
                    transcript=adapter.transcript,
                    metrics=metrics,
                    diagnostics=diagnostics,
                    deterministic_grades=det_grades,
                    judge_grades=judge_grades,
                )
        finally:
            await engine.dispose()
