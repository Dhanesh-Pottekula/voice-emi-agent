import type {
  BorrowerSummaryDTO,
  CallOutcomeRecordDTO,
  EvalComparisonResponse,
  EvalEpisodeResult,
  EvalRunListItem,
  EvalRunSummary,
  InstallmentDTO,
  StartCallRequestDTO,
  StartCallResponseDTO,
  StatusUpdateRequestDTO,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });

  if (!res.ok) {
    let code = "HTTP_ERROR";
    let message = `Request failed with status ${res.status}`;
    let details: Record<string, unknown> = {};
    try {
      const body = (await res.json()) as {
        error?: {
          code?: string;
          message?: string;
          details?: Record<string, unknown>;
        };
      };
      if (body.error) {
        code = body.error.code ?? code;
        message = body.error.message ?? message;
        details = body.error.details ?? details;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, code, message, details);
  }

  return (await res.json()) as T;
}

export function listBorrowers(
  billingMonth?: string
): Promise<BorrowerSummaryDTO[]> {
  const query = billingMonth
    ? `?billing_month=${encodeURIComponent(billingMonth)}`
    : "";
  return request<BorrowerSummaryDTO[]>(`/borrowers${query}`);
}

export function getBorrower(borrowerId: string): Promise<BorrowerSummaryDTO> {
  return request<BorrowerSummaryDTO>(
    `/borrowers/${encodeURIComponent(borrowerId)}`
  );
}

export function updateInstallmentStatus(
  installmentId: string,
  payload: StatusUpdateRequestDTO
): Promise<InstallmentDTO> {
  return request<InstallmentDTO>(
    `/installments/${encodeURIComponent(installmentId)}/status`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export function simulatePayment(installmentId: string): Promise<InstallmentDTO> {
  return request<InstallmentDTO>(
    `/installments/${encodeURIComponent(installmentId)}/simulate-payment`,
    { method: "POST" }
  );
}

export function startCall(
  payload: StartCallRequestDTO
): Promise<StartCallResponseDTO> {
  return request<StartCallResponseDTO>("/calls/start", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getCallOutcome(
  callSessionId: string
): Promise<CallOutcomeRecordDTO> {
  return request<CallOutcomeRecordDTO>(
    `/calls/${encodeURIComponent(callSessionId)}`
  );
}

export function resetSeed(): Promise<{ status: string }> {
  return request<{ status: string }>("/admin/reset-seed", {
    method: "POST",
  });
}

export function fetchEvalRuns(): Promise<EvalRunListItem[]> {
  return request<EvalRunListItem[]>("/evals/runs");
}

export function fetchEvalRunSummary(tag: string): Promise<EvalRunSummary> {
  return request<EvalRunSummary>(`/evals/runs/${encodeURIComponent(tag)}`);
}

export function updateEvalRunNote(
  tag: string,
  changeNote: string
): Promise<EvalRunSummary> {
  return request<EvalRunSummary>(
    `/evals/runs/${encodeURIComponent(tag)}/note`,
    {
      method: "PATCH",
      body: JSON.stringify({ change_note: changeNote }),
    }
  );
}

export function fetchEvalEpisodes(
  tag: string,
  options?: { scenarioId?: string; onlyFailed?: boolean }
): Promise<EvalEpisodeResult[]> {
  const params = new URLSearchParams();
  if (options?.scenarioId) params.set("scenario_id", options.scenarioId);
  if (options?.onlyFailed) params.set("only_failed", "true");
  const qs = params.toString();
  return request<EvalEpisodeResult[]>(
    `/evals/runs/${encodeURIComponent(tag)}/episodes${qs ? `?${qs}` : ""}`
  );
}

export function fetchEvalComparison(
  baseTag: string,
  targetTag: string
): Promise<EvalComparisonResponse> {
  const params = new URLSearchParams({ base: baseTag, target: targetTag });
  return request<EvalComparisonResponse>(`/evals/compare?${params.toString()}`);
}
