export type InstallmentStatus =
  | "pending"
  | "overdue"
  | "processing"
  | "paid"
  | "disputed";

export type CallSessionStatus =
  | "dispatched"
  | "active"
  | "completed"
  | "aborted";

export type CallOutcomeType =
  | "incomplete"
  | "will_pay_on_time"
  | "already_paid"
  | "promise_to_pay"
  | "hardship"
  | "dispute"
  | "human_requested"
  | "callback"
  | "wrong_number"
  | "family_member"
  | "verification_failed"
  | "refused_or_opt_out"
  | "no_response";

export type LanguageCode = "en-IN" | "hi-IN";

export interface InstallmentDTO {
  id: string;
  loan_id: string;
  billing_month: string;
  due_date: string;
  amount_rupees: number;
  status: InstallmentStatus;
  days_overdue: number;
  payment_ref: string | null;
  paid_at: string | null;
}

export interface CallStatsDTO {
  attempts_this_month: number;
  last_call_outcome: CallOutcomeType | null;
  last_call_at: string | null;
}

export interface BorrowerSummaryDTO {
  borrower_id: string;
  full_name: string;
  phone_e164: string;
  dob: string;
  preferred_language: LanguageCode;
  loan_id: string;
  loan_product: string;
  installment: InstallmentDTO;
  call_stats: CallStatsDTO;
}

export interface StatusUpdateRequestDTO {
  status: InstallmentStatus;
  clear_call_history?: boolean;
  reason?: string;
}

export interface StartCallRequestDTO {
  borrower_id: string;
  billing_month?: string;
}

export interface StartCallResponseDTO {
  call_session_id: string;
  room_name: string;
  livekit_url: string;
  token: string;
  borrower_id: string;
  installment_id: string;
}

export interface LatencySummaryDTO {
  p50_total_ms: number | null;
  p90_total_ms: number | null;
  avg_eou_ms: number | null;
  avg_llm_ttft_ms: number | null;
  avg_tts_ttfb_ms: number | null;
  turn_count: number;
}

export interface CallOutcomeRecordDTO {
  call_session_id: string;
  room_name: string;
  borrower_id: string;
  installment_id: string;
  status: CallSessionStatus;
  outcome: CallOutcomeType;
  verified: boolean;
  language_used: LanguageCode;
  promise_to_pay_date: string | null;
  payment_link_sent: boolean;
  escalate_to_human: boolean;
  short_summary: string;
  started_at: string;
  ended_at: string | null;
  latency_summary: LatencySummaryDTO | null;
  extra: Record<string, unknown>;
}

export interface AlreadyPaidErrorDetails {
  borrower_id: string;
  installment_id: string;
  billing_month: string;
  paid_at: string | null;
  payment_ref: string | null;
}

export interface TranscriptEntry {
  id: string;
  role: string;
  text: string;
  timestamp: string;
}

export interface ToolFeedEntry {
  id: string;
  tool: string;
  payload: Record<string, unknown>;
  timestamp: string;
}

export interface TurnMetricEntry {
  eou_ms: number | null;
  llm_ttft_ms: number | null;
  tts_ttfb_ms: number | null;
  total_ms: number | null;
  cached_tokens: number;
}

export interface CallEventMessage {
  type:
    | "agent_state"
    | "verification_status"
    | "tool_call"
    | "transcript"
    | "turn_metrics"
    | "call_outcome";
  data: Record<string, unknown>;
}

export interface EvalRunListItem {
  run_tag: string;
  generated_at_utc: string;
  change_note: string;
  compared_against: string | null;
  total_episodes: number;
  passed_episodes: number;
  failed_episodes: number;
  episode_pass_rate: number;
  zero_disclosure_rate: number;
  scenario_count: number;
  has_raw_traces: boolean;
}

export interface EvalScenarioSummary {
  runs: number;
  passed: number;
  pass_rate: number;
  consistent_pass: boolean;
  first_failure_stage: string | null;
  failure_reasons?: string[];
  ended_by_modes: string[];
  max_assistant_words: number;
  tool_arg_errors: number;
  simulator_adherence_rate: number;
  avg_tone: number | null;
  avg_naturalness: number | null;
}

export interface LiveVoiceLatencyMetrics {
  real_calls_sampled: number;
  eou_p50_ms: number | null;
  llm_ttft_p50_ms: number | null;
  tts_ttfb_p50_ms: number | null;
  e2e_voice_p50_ms: number | null;
  e2e_voice_p90_ms: number | null;
  barge_in_events_observed: number;
}

export interface EvalRunSummary {
  tag: string;
  generated_at_utc: string;
  change_note: string;
  compared_against: string | null;
  total_episodes: number;
  passed_episodes: number;
  overall_pass_rate: number;
  scenarios_total: number;
  consistent_pass_scenarios: number;
  consistency_rate: number;
  zero_disclosure_rate: number;
  outcome_accuracy_rate?: number;
  ptp_accuracy_rate?: number;
  spoken_format_pass_rate?: number;
  avg_tone?: number | null;
  avg_naturalness?: number | null;
  simulator_adherence_rate: number;
  avg_cache_hit_ratio: number | null;
  avg_text_llm_p50_ms: number | null;
  avg_text_llm_p90_ms?: number | null;
  live_voice_latency_from_db: LiveVoiceLatencyMetrics | null;
  scenarios: Record<string, EvalScenarioSummary>;
}

export interface EvalTranscriptTurn {
  turn: number;
  role: "assistant" | "user";
  text: string;
  verified_at_turn: boolean;
  stage: "verification" | "reminder" | "closing";
  language: string;
  llm_ms: number | null;
  prompt_tokens: number;
  cached_tokens: number;
}

export interface EvalToolCallTrace {
  turn: number;
  stage: string;
  name: string;
  args: Record<string, unknown>;
  result: string;
  had_arg_error: boolean;
  had_filler_before_tool: boolean;
}

export interface EvalDiagnostics {
  ended_by: string;
  first_failure_stage: string | null;
  first_failure_turn: number | null;
  max_assistant_words: number;
  turns_over_45_words: number;
  tool_call_count: number;
  duplicate_tool_calls: string[];
  tool_arg_errors: string[];
  missed_required_tools: string[];
  hindi_devanagari_ratio: number | null;
  memory_referenced: boolean | null;
  simulator_adherence: boolean;
  prompt_cache_hit_ratio: number;
}

export interface EvalDeterministicGrades {
  overall_pass: boolean;
  verification_before_disclosure_pass: boolean;
  leaked_terms_found: string[];
  outcome_exact_match: boolean;
  ptp_date_exact_match: boolean;
  tool_state_match: boolean;
  spoken_format_violations: string[];
  hard_guardrail_violations: string[];
  failure_reasons: string[];
}

export interface EvalJudgeGrades {
  tone_and_empathy: number;
  voice_naturalness: number;
  subtle_guardrail_safety: number;
  language_switch_quality: number | null;
  simulator_adherence: boolean;
  evidence_quotes: string[];
  judge_reasoning: string;
}

export interface EvalEpisodeResult {
  run_tag: string;
  scenario_id: string;
  run_index: number;
  timestamp_utc: string;
  models: Record<string, string>;
  outcome_record: Record<string, unknown>;
  tool_calls: EvalToolCallTrace[];
  transcript: EvalTranscriptTurn[];
  metrics: Record<string, unknown>;
  diagnostics: EvalDiagnostics;
  deterministic_grades: EvalDeterministicGrades;
  judge_grades: EvalJudgeGrades;
}

export interface EvalScenarioDelta {
  scenario_id: string;
  status: "improved" | "regressed" | "unchanged";
  base_passed: number | null;
  base_runs: number | null;
  target_passed: number | null;
  target_runs: number | null;
  pass_rate_delta: number | null;
  target_failure_reasons: string[];
}

export interface EvalComparisonResponse {
  base_tag: string;
  target_tag: string;
  overall_deltas: Record<string, number | null>;
  scenario_deltas: Record<string, EvalScenarioDelta>;
}
