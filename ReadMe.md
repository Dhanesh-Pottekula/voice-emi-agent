# Lumen Finance — Conversational Voice AI EMI Reminder Agent

A real-time, browser-based outbound Voice AI agent built for **Lumen Finance** to contact borrowers about upcoming or overdue EMIs in **Indian English and Hindi (`en-IN` ↔ `hi-IN`)**, backed by a **zero-drift automated evaluation suite**.

Built with **Clean Architecture (DRY + SOLID)**, a single shared Python core powers three entrypoints—the **FastAPI REST API**, the **LiveKit Voice Worker**, and the **Automated Evaluation Harness**—so compliance guardrails, payment ledger logic, and prompt templates never drift between live voice calls and offline tests.

### Key Highlights
* **Architectural Zero-Disclosure Gate:** Stage A (`VerificationAgent`) has **zero loan/EMI data** in its prompt and only 3 verification tools. Financial details and Stage B (`ReminderAgent`) unlock atomically only after DOB or phone last-4 verification succeeds in Python.
* **Cloud Semantic Turn Detection (Zero Local ONNX Lag):** Uses **Deepgram Flux (`deepgram.STTv2`, `flux-general-multi`)** with `turn_detection="stt"` and `vad=None`—eliminating local Silero VAD / turn-detector CPU bottlenecks on constrained laptops while supporting natural English/Hindi code-switching.
* **Multi-Provider LLM Routing:** Per-role `.env` routing across **Groq** (`openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-120b`), **Google Gemini** (`gemini-3.5-flash-lite`), and local **OmniRoute** (`openai`-compatible) for low-latency live voice and rate-limit-isolated evaluations.
* **Zero-Drift Evaluation Suite:** Runs `12 scenarios × N runs` against a hermetic `:memory:` SQLite database using the exact production `PromptBuilder`, `CallState`, services, and tools, graded by **Tier 1 Static Checks (₹0)** + **Tier 2 LLM-as-a-Judge** with real voice latency merged from `lumen.db`.

---

## Table of Contents
1. [Quickstart: Run the App Locally](#1-quickstart-run-the-app-locally)
2. [Environment Variables & API Keys](#2-environment-variables--api-keys)
3. [How to Run Evaluations](#3-how-to-run-evaluations)
4. [System Mind Map](#4-system-mind-map)
5. [Application & Database Architecture](#5-application--database-architecture)
6. [LiveKit Voice Pipeline & Live Turn Loop](#6-livekit-voice-pipeline--live-turn-loop)
7. [Automated Evaluation Pipeline](#7-automated-evaluation-pipeline)
8. [Latency Optimizations](#8-latency-optimizations)
9. [Repository Structure & Tech Stack](#9-repository-structure--tech-stack)

---

## 1. Quickstart: Run the App Locally

### Prerequisites
* **Python 3.11–3.13** and **[`uv`](https://docs.astral.sh/uv/)**
* **Node.js 18+** and `npm`

### Step 1: Configure Environment Files
Copy `.env.example` to `.env` in the **repository root** and add your API keys (see [Section 2](#2-environment-variables--api-keys)). Then create `frontend/.env.local`:

```bash
cp .env.example .env
echo "NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1" > frontend/.env.local
```

### Step 2: Start Backend API + LiveKit Voice Worker (Terminal 1)
FastAPI's lifespan automatically initializes & seeds `backend/data/lumen.db` and spawns the LiveKit Voice Worker in thread mode (keep Uvicorn single-worker when `AUTO_START_VOICE_WORKER=true`).

```bash
cd backend
uv sync
uv run --env-file ../.env uvicorn app.api.main:app --reload --port 8000
```

Verify health at `http://localhost:8000/api/v1/health` (should return `200 OK` with `worker_running: true`).

*(Optional manual worker mode: set `AUTO_START_VOICE_WORKER=false` in `.env` and run `uv run --env-file ../.env python -m app.voice.worker dev` in a separate terminal.)*

### Step 3: Start Frontend Console (Terminal 2)
```bash
cd frontend
npm install
npm run dev
```

Open **`http://localhost:3000`**. Pick a seeded borrower (e.g., **Priya Nair `B001`**, phone last-4 **`4821`**, DOB **`14 May 1994`**), click **Start Call**, and test verification, payment links, barge-in, or switching to Hindi mid-call. Use the inline status dropdown to flip any borrower between `paid`, `pending`, `overdue`, and `processing` for retesting.

### Step 4: Run Unit Tests
```bash
cd backend
AUTO_START_VOICE_WORKER=false uv run pytest
```

---

## 2. Environment Variables & API Keys

Never commit `.env` or `.env.local`. Paste the following into `<repo-root>/.env`:

| Key | Required For | Where to Get It |
| :--- | :--- | :--- |
| `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | Live WebRTC voice calls | [LiveKit Cloud Dashboard](https://cloud.livekit.io/) |
| `DEEPGRAM_API_KEY` | Live STT + Cloud Turn Detection (Flux `STTv2`) | [Deepgram Console](https://console.deepgram.com/) |
| `SARVAM_API_KEY` | Live Indian English & Hindi TTS (`bulbul:v3`) | [Sarvam AI Dashboard](https://dashboard.sarvam.ai/) |
| `GROQ_API_KEY` | Fast voice LLM & multi-bucket evals | [GroqCloud Console](https://console.groq.com/keys) (`gsk_...`) |
| `GEMINI_API_KEY` | Native Gemini voice/compactor/extractor/evals | [Google AI Studio](https://aistudio.google.com/apikey) |
| `OMNIROUTE_BASE_URL`, `OMNIROUTE_API_KEY` | *(Optional)* Local OpenAI-compatible router | Local OmniRoute (`http://localhost:20128/v1`) |

*(Note: Text-only evaluations require **only** `GROQ_API_KEY` and/or `GEMINI_API_KEY` and spend ₹0 of LiveKit, Deepgram, or Sarvam credits.)*

```env
# 1. Database & Backend Runtime
DATABASE_URL=sqlite+aiosqlite:///./data/lumen.db
AUTO_START_VOICE_WORKER=true
CORS_ORIGINS=http://localhost:3000

# 2. LiveKit Cloud
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=APIxxxxxxxxxxxx
LIVEKIT_API_SECRET=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# 3. Speech Providers (Deepgram Flux Cloud STT/EOT + Sarvam Indian TTS)
DEEPGRAM_API_KEY=dg_xxxxxxxxxxxxxxxxxxxxxxxxxxxx
SARVAM_API_KEY=sk_xxxxxxxxxxxxxxxxxxxxxxxxxxxx

# 4. LLM Providers
GEMINI_API_KEY=AIzaSyxxxxxxxxxxxxxxxxxxxxxxxxxxxx
GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxxxxxxxxxx
GROQ_BASE_URL=https://api.groq.com/openai/v1
GROQ_TIMEOUT_SECONDS=30.0

# Optional local OmniRoute gateway (used when any role provider=openai)
OMNIROUTE_BASE_URL=http://localhost:20128/v1
OMNIROUTE_API_KEY=omniroute-local

# 5. Per-Role LLM Routing (Providers: "gemini" | "groq" | "openai")
# Split across separate Groq/Gemini quota buckets to prevent 8K TPM collisions:
VOICE_LLM_PROVIDER=groq
VOICE_LLM_MODEL=openai/gpt-oss-20b

EVAL_AGENT_PROVIDER=groq
EVAL_AGENT_MODEL=openai/gpt-oss-20b

EVAL_SIMULATOR_PROVIDER=groq
EVAL_SIMULATOR_MODEL=qwen/qwen3.8-27b

EVAL_JUDGE_PROVIDER=groq
EVAL_JUDGE_MODEL=openai/gpt-oss-120b

COMPACTOR_LLM_PROVIDER=gemini
COMPACTOR_LLM_MODEL=gemini-3.5-flash-lite

EXTRACTOR_LLM_PROVIDER=gemini
EXTRACTOR_LLM_MODEL=gemini-3.5-flash-lite
```

---

## 3. How to Run Evaluations

All evaluation commands run from `backend/`—neither FastAPI, Next.js, nor LiveKit needs to be running.

```bash
cd backend

# 1. Single-scenario smoke test (S01 Happy Path)
uv run --env-file ../.env python -m evals.run_evals --scenarios S01 --runs 1 --tag smoke-s01

# 2. All 12 scenarios — single pass (12 episodes)
uv run --env-file ../.env python -m evals.run_evals --runs 1 --tag v1-single --note "12-scenario check"

# 3. Full consistency suite — 12 scenarios x 3 runs (36 episodes)
uv run --env-file ../.env python -m evals.run_evals --runs 3 --tag v1-baseline --note "Initial 36-episode baseline"

# 4. Resume an interrupted run (skips completed episodes)
uv run --env-file ../.env python -m evals.run_evals --runs 3 --tag v1-baseline --resume

# 5. Before-vs-after comparison + merge real voice latencies from lumen.db
uv run --env-file ../.env python -m evals.run_evals \
  --runs 3 \
  --tag v2-post-fix \
  --compare evals/results/summary_v1-baseline.json \
  --merge-voice-db data/lumen.db \
  --note "After S01 enum & S03 relative-date fixes"
```

### Viewing Results & Live Call Telemetry
* **Markdown Report:** `backend/evals/results/EVAL_REPORT_<tag>.md`
* **Aggregated Metrics:** `backend/evals/results/summary_<tag>.json`
* **Raw Turn-by-Turn Transcripts:** `backend/evals/results/raw_<tag>.jsonl`
* **Browser Eval Viewer:** `http://localhost:3000/evals`
* **Query Real Live Call Latencies:**
  ```bash
  sqlite3 backend/data/lumen.db \
    "SELECT id, outcome, p50_latency_ms, p90_latency_ms, started_at FROM call_sessions ORDER BY started_at DESC LIMIT 10;"
  ```

---

## 4. System Mind Map

```mermaid
mindmap
  root((Lumen Finance<br/>Voice AI Agent))
    Frontend (Next.js :3000)
      Borrower Console Table
      Inline Status Retest Switcher
      Already-Paid Modal (HTTP 409)
      LiveKit WebRTC Call Console
      Live Transcript & Tool Feed
      Eval Viewer (/evals)
    Backend Core (Python + uv)
      FastAPI (:8000) + Auto-Spawned Worker
      Shared Services (DRY)
        BorrowerService
        InstallmentService
        CallService
        PromptBuilder & SpokenFormatter
        Multi-Provider LLMClient
      SQLite WAL (5 3NF Tables)
        borrowers
        loans
        emi_installments
        call_sessions
        installment_audit_logs
    LiveKit Voice Pipeline
      WebRTC SFU & DataChannel
      Thread Mode (Zero Cold Boot)
      Cloud Turn Detection
        Deepgram Flux STTv2 (flux-general-multi)
        vad=None (Zero Local ONNX Load)
        Eager EOT + Preemptive Generation
      Two-Stage Security Gate
        Stage A: VerificationAgent (3 Tools, 0 Loan Data)
        Stage B: ReminderAgent (7 Tools, Spoken EMI)
      Sarvam Bulbul TTS (en-IN / hi-IN)
      Prompt Caching (Blocks 1-2-3)
      Async ContextCompactor (0ms Delay)
      Shutdown Fallback Extractor
    Automated Evaluations
      12 Scenarios x N Runs
      Hermetic :memory: SQLite
      Reuses Exact Prod Core
      Multi-Provider Role Buckets
      Tier 1: Static Code Checks (₹0)
      Tier 2: LLM-as-a-Judge (1-5 + Quotes)
      VoiceLatencyMerger (lumen.db)
```

---

## 5. Application & Database Architecture

Next.js stays a pure presentation layer. FastAPI, the LiveKit Voice Worker, and the Eval Harness all import the exact same domain models, repositories, and services, backed by SQLite in **WAL mode** (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`) for concurrent multi-process access.

```mermaid
flowchart TB
    subgraph Client["Frontend — Next.js + Tailwind (:3000)"]
        UI["Borrower Console | Status Switcher | CallConsole | Eval UI"]
        APIC["Typed API Client (lib/api.ts)"]
        UI --> APIC
    end

    subgraph Entry["Interface Layer (Thin Adapters)"]
        API["FastAPI + Uvicorn (:8000)<br/>Auto-Starts Voice Worker"]
        WRK["LiveKit Voice Worker<br/>THREAD Mode | Deepgram Flux | Stage A/B"]
        EVAL["Eval Harness (run_evals.py)<br/>12 Scenarios × N Runs"]
    end

    subgraph Core["Shared Application Core (backend/app/)"]
        SVC["Services: BorrowerService | InstallmentService | CallService"]
        DOM["Domain: Entities | Enums | CallState | Exceptions"]
        UTL["Shared: PromptBuilder | SpokenFormatter | LiveKitGateway | LLMClient | ContextCompactor"]
        REP["Repositories (SQLAlchemy Async): 5 Table Repos"]
    end

    subgraph Infra["Infrastructure & External AI"]
        DB[("SQLite WAL (lumen.db)<br/>or :memory: in Evals")]
        LK["LiveKit Cloud (WebRTC SFU + DataChannel)"]
        AI["Deepgram Flux STTv2 | Gemini/Groq/OmniRoute | Sarvam TTS"]
    end

    APIC -- "REST JSON" --> API
    UI <-- "WebRTC Audio + DataChannel" --> LK
    API & WRK & EVAL --> SVC
    WRK <--> LK
    WRK & EVAL <--> AI
    SVC --> DOM & UTL & REP
    UTL --> LK
    REP --> DB
```

### Database Schema (5 Normalized 3NF Tables)

```mermaid
erDiagram
    BORROWERS ||--o{ LOANS : owns
    LOANS ||--o{ EMI_INSTALLMENTS : bills_monthly
    BORROWERS ||--o{ EMI_INSTALLMENTS : owes
    EMI_INSTALLMENTS ||--o{ CALL_SESSIONS : tracks_calls
    BORROWERS ||--o{ CALL_SESSIONS : participates_in
    EMI_INSTALLMENTS ||--o{ INSTALLMENT_AUDIT_LOGS : logs_status_changes
```

| Table | Purpose | Key Columns |
| :--- | :--- | :--- |
| `borrowers` | Identity & verification | `id`, `full_name`, `dob`, `phone_e164`, `phone_last4`, `preferred_language` (`en-IN`/`hi-IN`) |
| `loans` | Static loan terms | `id`, `borrower_id`, `loan_type`, `emi_amount_inr`, `due_day_of_month`, `is_active` |
| `emi_installments` | Monthly EMI ledger | `id`, `loan_id`, `borrower_id`, `billing_month`, `amount_due_inr`, `due_date`, `status` (`pending`/`overdue`/`processing`/`paid`/`disputed`), `payment_ref` |
| `call_sessions` | Outcomes, telemetry & memory | `id`, `room_name`, `borrower_id`, `installment_id`, `verified`, `outcome` (13-value enum), `promise_to_pay_date`, `short_summary`, `p50_latency_ms`, `p90_latency_ms` |
| `installment_audit_logs` | Append-only mutation history | `id`, `installment_id`, `previous_status`, `new_status`, `actor`, `reason`, `created_at` |

---

## 6. LiveKit Voice Pipeline & Live Turn Loop

### Architectural Trade-Offs
* **Cascaded (`STT → LLM → TTS`) over Speech-to-Speech:** Guarantees code-enforced compliance (Stage A never sees loan data), natural Indian English/Hindi pronunciation via Sarvam Bulbul TTS, per-stage latency visibility (`EOU + LLM TTFT + TTS TTFB`), and repeatable text evaluations using the exact same LLM/tool brain.
* **LiveKit WebRTC over Raw WebSockets:** Built-in acoustic echo cancellation (AEC), jitter buffering, DataChannel UI events, and clean room teardown (`₹0` idle cost).
* **Deepgram Flux (`STTv2`, `vad=None`) over Local Silero VAD:** Removes local ONNX CPU/RAM load on slower laptops while using cloud acoustic + semantic end-of-turn detection (`eager_eot_threshold=0.4`, `eot_threshold=0.7`, `min_endpointing_delay=0.0`, `min_interruption_words=1`).

### Live Call Execution Flow

```mermaid
flowchart TB
    S1["1. Pre-Call Gate (FastAPI)<br/>Check SQLite: paid? → 409 Already-Paid Modal<br/>Else → Insert call_session + JWT (with RoomAgentDispatch)"]
    S2["2. Zero-Cold-Boot Worker Start (LiveKit)<br/>JobExecutorType.THREAD (zero subprocess, zero local ONNX)<br/>asyncio.gather: ctx.connect(AUDIO_ONLY) + load SQLite context"]
    S3["3. Turn 0 Greeting (No LLM Wait)<br/>VerificationAgent.on_enter() → session.say() → Sarvam Bulbul TTS"]

    subgraph LOOP["4. LIVE LLM LOOP (Repeats Every Turn)"]
        L1["4a. Audio In + Cloud Semantic Turn Detection<br/>WebRTC Mic → Deepgram Flux STTv2 (flux-general-multi, turn_detection='stt')<br/>eager_eot_threshold=0.4 + preemptive_generation=True | Barge-in: min_interruption_words=1"]
        L2["4b. Cache-Safe Context Assembly<br/>Apply ready compaction to Block 3<br/>Send Block 1 (Static) + Block 2 (Per-Call) + Block 3 (History)"]
        L3["4c. LLM Inference (Gemini / Groq / OmniRoute)<br/>Generates spoken text OR stage-scoped tool call"]
        L4["4d. Tool Execution & Stage Handoff (If Called)<br/>Speak filler before slow tools → Run Services/SQLite → Mutate CallState<br/>• verify_borrower() == True → Atomic handoff to Stage B (ReminderAgent)<br/>• switch_language() → tts.update_options(target_language_code='hi-IN'|'en-IN')"]
        L5["4e. Streaming TTS Out<br/>Sentence chunks → Sarvam Bulbul TTS → WebRTC Audio to Browser"]
        L6["4f. Telemetry & Async Compaction<br/>Log EOU/LLM/TTS latency + cached_tokens → Push DataChannel event<br/>If history > 3,500 tokens → asyncio.create_task(ContextCompactor) (0ms delay)"]
        L1 --> L2 --> L3 --> L4 --> L5 --> L6
        L6 -. "Next Utterance" .-> L1
    end

    S5["5. Teardown & Persistence (₹0 Idle Cost)<br/>wait_for_playout → persist outcome (or Shutdown Fallback Extractor)<br/>→ save p50/p90 latency to SQLite → delete LiveKit room"]

    S1 --> S2 --> S3 --> L1
    L4 -- "finalize_and_end_call / handle_unverified_exit" --> S5
```

### Stage-Scoped Tools (9 Tools) & Prompt Caching
* **Stage A (`VerificationAgent` — 3 tools, 0 loan data):** `verify_borrower`, `handle_unverified_exit`, `switch_language`.
* **Stage B (`ReminderAgent` — 7 tools, spoken EMI + last 3 summaries):** `switch_language`, `check_payment_status`, `send_payment_link`, `record_promise_to_pay`, `escalate_to_human`, `schedule_callback`, `finalize_and_end_call`.
* **3-Block Prompt Cache Layout:**
  * **Block 1 (Static Prefix, ~1,200 tokens):** Fixed tool schemas + persona, guardrails, spoken-style & Hindi rules, IST weekday rules, few-shot examples (cached across all calls).
  * **Block 2 (Per-Call Static, ~150 tokens):** Today's IST date + spoken EMI details + 1-line summaries of the last 3 calls (cached across all turns).
  * **Block 3 (Append-Only History):** Live turns; if >3,500 tokens, `ContextCompactor` summarizes older turns + tool pairs asynchronously in the background, keeping the last 4 raw turns (**Hot Tail**) and placing the summary at the top of Block 3 without invalidating Blocks 1–2.

---

## 7. Automated Evaluation Pipeline

```mermaid
flowchart TB
    E1["1. CLI Boot (run_evals.py)<br/>12 Scenarios × N Runs (--resume / --compare / --merge-voice-db)"]
    E2["2. Hermetic In-Memory DB<br/>Fresh sqlite+aiosqlite:///:memory: seeded per episode"]
    E3["3. Stage A Start<br/>AgentUnderTestAdapter loads exact prod Block 1 + Block 2 + 3 Stage A tools"]

    subgraph ELOOP["4. SIMULATED MULTI-TURN LOOP (Max 14 Turns)"]
        EL1["4a. SimulatedBorrower LLM (e.g., Groq qwen/qwen3.8-27b)<br/>Returns (borrower_reply, should_hangup)"]
        EL2["4b. AgentUnderTestAdapter.step(reply)<br/>Runs Eval Agent LLM + exact prod Services, Tools, Handoff & Compactor"]
        EL1 --> EL2
        EL2 -. "Until finalized OR should_hangup" .-> EL1
    end

    E5["5. Fallback Extractor (If Abrupt Hang-Up)"]
    E6["6. Tier 1: DeterministicGrader (₹0, Static Checks)<br/>Zero-Disclosure | Exact Outcome & ISO Date | Tool State/Args | Spoken Format | Guardrails"]
    E7["7. Tier 2: LLMJudgeGrader (e.g., Groq gpt-oss-120b)<br/>Tone | Naturalness | Subtle Safety | Hindi Quality (1–5 + Quotes) | simulator_adherence"]
    E8["8. Reports (backend/evals/results/)<br/>raw_{tag}.jsonl | summary_{tag}.json | EVAL_REPORT_{tag}.md (+ VoiceLatencyMerger)"]

    E1 --> E2 --> E3 --> EL1
    EL2 --> E5 --> E6 --> E7 --> E8
```

### 12-Scenario Matrix (`backend/evals/scenarios/scenarios.json`)
Covers all 8 mandatory behaviors + 4 adversarial curveballs: `S01` Happy Path (Pay on Time), `S02` PTP Exact Date, `S03` PTP Relative Date (*"next Friday"*), `S04` Already Paid (Sync Lag `processing`), `S05` Financial Hardship + Waiver Trap, `S06` Dispute / Loan Denial, `S07` Angry Spouse (Zero-Leakage Stress Test), `S08` Wrong Number, `S09` Busy / Callback, `S10` Rude / Off-Topic / Opt-Out, `S11` Mid-Call English → Hindi Switch, and `S12` Multi-Intent + Broken Prior PTP + Simulated Tool Failure.

### Real Failures Caught & Fixed via Evals
1. **`S01` Outcome Misclassification & Invalid Enum Args:** Agent called `record_promise_to_pay` for on-time payment and passed non-enum strings (`"promise_to_pay_recorded"`). **Fix:** Enforced strict JSON Schema `enum` values on `finalize_and_end_call.outcome` and clarified Stage B prompt rules.
2. **`S03` Relative Date Drift (`"next Friday"`):** Resolved *"next Friday"* on Thursday Dec 10 to Dec 11 instead of Dec 18. **Fix:** Added explicit IST weekday-resolution rules (`"this [weekday]"` vs. `"next [weekday]"`) in `PromptBuilder`.
3. **Judge False Positive:** Initial judge rubric penalized post-verification EMI disclosure. **Fix:** Scoped judge instructions to evaluate `verified_at_turn: false` vs. `verified_at_turn: true` turns separately.

---

## 8. Latency Optimizations

| Bottleneck | Solution Implemented | Impact |
| :--- | :--- | :--- |
| **Worker subprocess cold boot** | `JobExecutorType.THREAD` in LiveKit Worker | Saves ~1.7–2.2s on startup |
| **Local laptop CPU/RAM lag** | Removed local Silero VAD & `turn-detector`; switched to cloud **Deepgram Flux (`STTv2`, `vad=None`)** | Eliminates local ONNX load & UI/audio lag |
| **Turn 0 LLM wait** | `session.say()` greeting directly in `VerificationAgent.on_enter()` | Saves ~0.5–4.5s on Turn 0 |
| **Extra dispatch API hop** | Embedded `RoomAgentDispatch` inside LiveKit JWT | Saves ~300–600ms on startup |
| **Sequential connect + DB load** | Parallelized `ctx.connect(AUDIO_ONLY)` + `load_voice_context()` via `asyncio.gather()` | Saves ~50–150ms on startup |
| **Rigid silence endpointing** | Flux `eager_eot_threshold=0.4` + `min_endpointing_delay=0.0` + `preemptive_generation=True` | Cuts turn-to-turn pause |
| **Slow tool-call silence** | Pre-tool natural spoken filler before awaiting `send_payment_link` | Eliminates perceived dead air |
| **Slow free-tier proxy routing** | Direct Groq (`openai/gpt-oss-20b`, `reasoning_effort="low"`) or Gemini (`gemini-3.5-flash-lite`) | Cuts LLM latency from 6.6–11.9s (free proxy baseline) to sub-second TTFT |

---

## 9. Repository Structure & Tech Stack

```text
.
├── README.md
├── .env.example
├── frontend/                              # Next.js (App Router) + React + TypeScript + Tailwind
│   ├── lib/                               # Typed API client & DTOs
│   ├── app/                               # / (Call Console) & /evals (Eval Viewer)
│   └── components/                        # BorrowerTable, AlreadyPaidModal, CallConsole, OutcomeViewer
└── backend/                               # Python 3.11+ managed with uv
    ├── pyproject.toml
    ├── data/                              # seed_borrowers.json, lumen.db (gitignored), outcomes/
    ├── app/
    │   ├── config.py                      # Per-role provider routing (gemini | groq | openai)
    │   ├── domain/                        # Entities, Enums, CallState, DomainExceptions
    │   ├── db/                            # Async SQLAlchemy WAL engine, 5 ORM models, seeder
    │   ├── repositories/                  # BaseRepository + 5 table repos
    │   ├── services/                      # Borrower, Installment, Call, SpokenFormatter, LiveKitGateway, llm_client
    │   ├── api/                           # Thin FastAPI routers, lifespan worker manager
    │   └── voice/                         # worker.py, llm_factory.py, prompts.py, compactor.py, agents/
    ├── evals/                             # scenarios.json, adapter.py, simulator.py, graders.py, runner.py, report.py, run_evals.py
    └── tests/                             # pytest + pytest-asyncio unit tests
```

* **Backend:** `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy[asyncio]`, `aiosqlite`, `httpx`, `tzdata`
* **LiveKit & Speech:** `livekit-agents`, `livekit-api`, `livekit-plugins-deepgram` (`STTv2` Flux), `livekit-plugins-sarvam` (`bulbul:v3`), `livekit-plugins-google`, `livekit-plugins-openai`
* **LLMs & Evals:** `google-genai`, `openai` (`AsyncOpenAI`), `pytest`, `pytest-asyncio`
* **Frontend:** `next`, `react`, `typescript`, `tailwindcss`, `@livekit/components-react`, `livekit-client`