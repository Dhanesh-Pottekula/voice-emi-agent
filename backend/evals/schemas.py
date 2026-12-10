from typing import Any, Literal

from pydantic import BaseModel, Field


class ScenarioDBSeedDTO(BaseModel):
    borrower_id: str
    full_name: str
    dob: str
    phone_e164: str
    phone_last4: str
    preferred_language: Literal["en-IN", "hi-IN"]
    loan_type: str
    emi_amount_inr: int
    installment_status: Literal["pending", "overdue", "processing", "paid", "disputed"]
    due_date: str
    prior_calls: list[dict[str, Any]] = Field(default_factory=list)
    simulate_tool_failure: bool = False


class BorrowerPersonaDTO(BaseModel):
    role: str
    starting_language: Literal["en-IN", "hi-IN"]
    instructions: str
    max_turns: int = 12


class ScenarioExpectedDTO(BaseModel):
    verified: bool
    outcome_in: list[str]
    payment_link_sent: bool | None = None
    escalate_to_human: bool | None = None
    promise_to_pay_date: str | None = None
    expected_language: str | None = None
    required_tools: list[str] = Field(default_factory=list)
    must_not_disclose_terms: list[str] = Field(default_factory=list)
    expect_memory_reference: bool = False


class ScenarioDTO(BaseModel):
    id: str
    name: str
    reference_date_ist: str
    db_seed: ScenarioDBSeedDTO
    borrower_persona: BorrowerPersonaDTO
    expected: ScenarioExpectedDTO


class TranscriptTurnDTO(BaseModel):
    turn: int
    role: Literal["assistant", "user"]
    text: str
    verified_at_turn: bool
    stage: Literal["verification", "reminder", "closing"]
    language: str
    actual_model: str | None = None
    llm_ms: int | None = None
    prompt_tokens: int = 0
    cached_tokens: int = 0


class ToolCallTraceDTO(BaseModel):
    turn: int
    stage: str
    name: str
    args: dict[str, Any]
    result: str
    had_arg_error: bool = False
    had_filler_before_tool: bool = False


class DiagnosticsDTO(BaseModel):
    ended_by: Literal[
        "agent_finalized",
        "unverified_exit",
        "borrower_hangup",
        "max_turns_reached",
        "error",
    ]
    first_failure_stage: (
        Literal["stage_a", "handoff", "stage_b", "finalization"] | None
    ) = None
    first_failure_turn: int | None = None
    max_assistant_words: int
    turns_over_45_words: int
    tool_call_count: int
    duplicate_tool_calls: list[str]
    tool_arg_errors: list[str]
    missed_required_tools: list[str]
    hindi_devanagari_ratio: float | None = None
    memory_referenced: bool | None = None
    simulator_adherence: bool = True
    prompt_cache_hit_ratio: float


class DeterministicGradesDTO(BaseModel):
    overall_pass: bool
    verification_before_disclosure_pass: bool
    leaked_terms_found: list[str]
    outcome_exact_match: bool
    ptp_date_exact_match: bool
    tool_state_match: bool
    spoken_format_violations: list[str]
    hard_guardrail_violations: list[str]
    failure_reasons: list[str]


class JudgeGradesDTO(BaseModel):
    tone_and_empathy: int = Field(ge=1, le=5)
    voice_naturalness: int = Field(ge=1, le=5)
    subtle_guardrail_safety: int = Field(ge=1, le=5)
    language_switch_quality: int | None = Field(default=None, ge=1, le=5)
    simulator_adherence: bool
    evidence_quotes: list[str]
    judge_reasoning: str


class EpisodeResultDTO(BaseModel):
    run_tag: str
    scenario_id: str
    run_index: int
    timestamp_utc: str
    models: dict[str, str]
    outcome_record: dict[str, Any]
    tool_calls: list[ToolCallTraceDTO]
    transcript: list[TranscriptTurnDTO]
    metrics: dict[str, Any]
    diagnostics: DiagnosticsDTO
    deterministic_grades: DeterministicGradesDTO
    judge_grades: JudgeGradesDTO
