from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.services.eval_results_service import EvalResultsService

router = APIRouter(prefix="/evals", tags=["evals"])


class UpdateChangeNoteRequest(BaseModel):
    change_note: str


def get_eval_results_service() -> EvalResultsService:
    return EvalResultsService()


@router.get("/runs")
async def list_eval_runs(
    service: EvalResultsService = Depends(get_eval_results_service),
) -> list[dict[str, Any]]:
    return service.list_runs()


@router.get("/runs/{tag}")
async def get_eval_run_summary(
    tag: str,
    service: EvalResultsService = Depends(get_eval_results_service),
) -> dict[str, Any]:
    return service.get_run_summary(tag)


@router.patch("/runs/{tag}/note")
async def update_eval_run_note(
    tag: str,
    body: UpdateChangeNoteRequest,
    service: EvalResultsService = Depends(get_eval_results_service),
) -> dict[str, Any]:
    return service.update_change_note(tag, body.change_note)


@router.get("/runs/{tag}/episodes")
async def get_eval_run_episodes(
    tag: str,
    scenario_id: str | None = Query(default=None),
    only_failed: bool = Query(default=False),
    service: EvalResultsService = Depends(get_eval_results_service),
) -> list[dict[str, Any]]:
    return service.get_episodes(
        tag=tag, scenario_id=scenario_id, only_failed=only_failed
    )


@router.get("/compare")
async def compare_eval_runs(
    base: str = Query(...),
    target: str = Query(...),
    service: EvalResultsService = Depends(get_eval_results_service),
) -> dict[str, Any]:
    return service.compare_runs(base_tag=base, target_tag=target)
