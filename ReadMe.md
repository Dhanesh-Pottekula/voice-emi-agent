## 1. Live App Flow (Step-by-Step)

```mermaid
flowchart TB
    S1["1. Pre-Call Gate (FastAPI)<br/>Check SQLite: paid? → 409 Modal<br/>Else create call_session + JWT (with RoomAgentDispatch)"]
    S2["2. Worker Boot (LiveKit Thread Mode)<br/>Prewarmed Silero VAD (~0ms)<br/>asyncio.gather: ctx.connect(AUDIO_ONLY) + load SQLite context"]
    S3["3. Turn 0 Greeting<br/>VerificationAgent.on_enter() → session.say() → Sarvam TTS<br/>(Skips LLM completely)"]

    subgraph LOOP["4. LIVE LLM LOOP (Repeats Every Turn Until Call Ends)"]
        L1["4a. Audio In + Barge-In<br/>WebRTC Mic → Silero VAD (stops TTS immediately if user interrupts)"]
        L2["4b. STT + Turn Detection<br/>Deepgram/Sarvam STT → Turn Detector (min_endpointing_delay=0.35)<br/>preemptive_generation=True starts LLM early"]
        L3["4c. Prompt + Cache Assembly<br/>Apply ready compaction to Block 3<br/>Send Block 1 (Static) + Block 2 (Per-Call) + Block 3 (History)"]
        L4["4d. LLM Call (Gemini / Groq / OmniRoute)<br/>Generates text OR tool call"]
        L5["4e. Tool Execution (If Tool Called)<br/>Speak filler (if slow) → Run Python Service/SQLite → Update CallState<br/>• verify_borrower() == True → Atomic Handoff to Stage B (ReminderAgent)<br/>• switch_language() → Live-switch Sarvam TTS (en-IN ↔ hi-IN)<br/>Return tool result to LLM → Generate spoken reply"]
        L6["4f. TTS Stream Out<br/>Sentence chunks → Sarvam TTS → WebRTC audio to Browser"]
        L7["4g. Telemetry + Async Compaction<br/>Log EOU/LLM/TTS latency + cached_tokens → Push UI DataChannel event<br/>If history > 3,500 tokens → Background ContextCompactor (0ms delay)"]
        L1 --> L2 --> L3 --> L4 --> L5 --> L6 --> L7
        L7 -. "Next User Utterance" .-> L1
    end

    S5["5. Teardown & Persistence (₹0 Idle Cost)<br/>finalize_and_end_call() (or Shutdown Fallback Extractor on abrupt hang-up)<br/>Save CallOutcome + p50/p90 latency to SQLite → Delete LiveKit Room"]

    S1 --> S2 --> S3 --> L1
    L5 -- "finalize_and_end_call / handle_unverified_exit" --> S5

```

1. **Pre-Call Check (FastAPI):** Browser calls `POST /api/v1/calls/start`. FastAPI checks `emi_installments` in SQLite—if already `paid`, returns `409` (browser shows the *Already Paid* popup). Otherwise it creates a `call_sessions` row and returns a LiveKit JWT with `RoomAgentDispatch` embedded.
2. **Instant Worker Start (LiveKit):** Browser joins the WebRTC room. The Python worker (running in `JobExecutorType.THREAD` with prewarmed Silero VAD) picks up the job instantly and runs `ctx.connect(AUDIO_ONLY)` + `load_voice_context()` (borrower, EMI, last 3 call summaries) in parallel via `asyncio.gather()`.
3. **Turn 0 Greeting (No LLM):** `VerificationAgent.on_enter()` calls `session.say()` directly into Sarvam TTS so Maya greets the caller immediately without waiting on an LLM.
4. **The Live LLM Loop (Repeats Every Turn):**
* **4a. Audio In & Barge-In:** Borrower speaks into the browser mic over WebRTC. Local Silero VAD detects voice activity; if Maya is mid-sentence, playback stops immediately.
* **4b. STT & End-of-Turn:** Deepgram/Sarvam STT streams the transcript. LiveKit's turn detector (`min_endpointing_delay=0.35`) detects end-of-utterance, while `preemptive_generation=True` begins preparing the LLM call early.
* **4c. Context & Cache Assembly:** If a background compaction finished on the previous turn, `on_user_turn_completed()` swaps the compacted summary into **Block 3** (leaving **Block 1** static rules/tools and **Block 2** per-call details untouched so prefix caching hits from Token 0).
* **4d. LLM Inference:** The LLM (Gemini / Groq / OmniRoute) receives Block 1 + Block 2 + Block 3 and either outputs spoken text or triggers a stage-scoped tool call (Stage A has only 3 verification tools and zero loan data; Stage B has 7 financial tools).
* **4e. Tool Execution & Stage Handoff:** If a tool is called, Python executes it against `CallState` + Services/SQLite (playing a short filler before slow tools like `send_payment_link`).
* If `verify_borrower()` succeeds in Stage A, LiveKit atomically hands off to **Stage B (`ReminderAgent`)**, injecting spoken EMI details and unlocking Stage B tools.
* If `switch_language()` runs, Sarvam TTS switches live between `en-IN` and `hi-IN`.
* The tool result returns to the LLM, which generates the spoken response.


* **4f. Streaming TTS Out:** The LLM's text streams sentence-by-sentence into Sarvam TTS and back over WebRTC to the browser speakers.
* **4g. Telemetry & Background Compaction:** LiveKit logs `EOU + LLM TTFT + TTS TTFB` and `cached_tokens`, pushes UI updates over the DataChannel, and—if history crosses ~3,500 tokens—spawns `ContextCompactor` asynchronously (`asyncio.create_task`, 0ms voice delay) to summarize older turns + tool calls while keeping the last 4 turns raw.


5. **Teardown (₹0 Idle Cost):** When `finalize_and_end_call()` or `handle_unverified_exit()` runs, `CallService` saves the outcome JSON + `p50`/`p90` latency to SQLite and deletes the LiveKit room (closing STT/TTS streams immediately). If the caller hangs up abruptly, the shutdown hook runs a fallback LLM extractor over the transcript so every call still logs an outcome.

---

## 2. Automated Evaluation Flow (Step-by-Step)

```mermaid
flowchart TB
    E1["1. CLI Boot (run_evals.py)<br/>Load 12 Scenarios × N Runs (--resume / --compare)"]
    E2["2. Hermetic In-Memory DB<br/>Create fresh sqlite+aiosqlite:///:memory: per episode<br/>Seed borrower, EMI status, prior calls, tool-failure flag"]
    E3["3. Stage A Start<br/>AgentUnderTestAdapter.start_call()<br/>Loads exact prod Block 1 + Block 2 + 3 Stage A tools"]

    subgraph ELOOP["4. SIMULATED CONVERSATION LOOP (Up to 14 Turns)"]
        EL1["4a. SimulatedBorrower LLM (e.g., Groq qwen3.8-27b)<br/>Reads Maya's text → returns (borrower_reply, should_hangup)"]
        EL2["4b. AgentUnderTestAdapter.step(reply)<br/>Calls Eval Agent LLM (e.g., Gemini / Groq gpt-oss-20b)<br/>Runs exact prod Services, Tools, Stage A→B Handoff & ContextCompactor<br/>Logs llm_ms & cached_tokens"]
        EL1 --> EL2
        EL2 -. "Until finalized OR should_hangup" .-> EL1
    end

    E5["5. Fallback Extractor (If Abrupt Hang-Up)<br/>Runs prod post-call extractor LLM if no finalization tool ran"]
    E6["6. Tier 1: Static Deterministic Grader (₹0)<br/>Zero-Disclosure | Exact Outcome & ISO Date | Tool State/Args<br/>Spoken-Format Regex | Hard Guardrails | Word Count & Latency"]
    E7["7. Tier 2: LLM-as-a-Judge (e.g., Groq gpt-oss-120b)<br/>Tone | Naturalness | Subtle Safety | Hindi Quality (1–5 + Quotes)<br/>+ simulator_adherence check"]
    E8["8. Aggregation & Report<br/>Save raw_{tag}.jsonl + summary_{tag}.json + EVAL_REPORT_{tag}.md<br/>(Pass@3/Pass^3 + --compare delta + VoiceLatencyMerger from lumen.db)"]

    E1 --> E2 --> E3 --> EL1
    EL2 --> E5 --> E6 --> E7 --> E8

```

1. **CLI Boot (`run_evals.py`):** Loads the 12 scenarios from `scenarios.json` and runs `12 × N` episodes sequentially (skipping completed runs if `--resume` is passed).
2. **Hermetic DB Seed:** Spins up a brand-new `sqlite+aiosqlite:///:memory:` database per episode using the exact production SQLAlchemy schema, seeded with that scenario's borrower, EMI status, prior calls, and optional tool-failure flag.
3. **Stage A Opening:** `AgentUnderTestAdapter.start_call()` loads the exact production `PromptBuilder` (Stage A, 3 tools, zero loan data) and generates Maya's opening line.
4. **Simulated Turn-by-Turn Loop (up to 14 turns):**
* **4a. Simulated Borrower:** A separate LLM (`qwen/qwen3.8-27b`) plays the scenario persona and returns `(borrower_reply, should_hangup)`.
* **4b. Agent Under Test:** `AgentUnderTestAdapter.step()` runs the exact production agent LLM (`gemini-3.5-flash-lite` or `openai/gpt-oss-20b`), executes real production tools/services against the `:memory:` DB, handles the Stage A → Stage B handoff and `ContextCompactor`, and records `llm_ms` + `cached_tokens`.
* Loop exits when `finalize_and_end_call` / `handle_unverified_exit` runs or `should_hangup` is `True`.


5. **Fallback Extraction:** If the simulated borrower hung up abruptly without a finalization tool running, the harness triggers the exact same post-call extractor LLM used in live teardown.
6. **Tier 1 Static Checks (`DeterministicGrader` — ₹0):** Runs objective Python/regex checks first: zero-disclosure on all `verified_at_turn=False` turns, exact `outcome` and ISO `promise_to_pay_date`, tool state/duplicate/argument errors, spoken-format violations (no `₹`, numeric dates, Markdown), hard guardrail regexes, word count, and latency.
7. **Tier 2 Qualitative Judge (`LLMJudgeGrader`):** A stronger separate model (`openai/gpt-oss-120b`) scores `tone_and_empathy`, `voice_naturalness`, `subtle_guardrail_safety`, and `language_switch_quality` (1–5 with verbatim transcript quotes), plus `simulator_adherence`.
8. **Report & Voice Merge:** Writes `raw_{tag}.jsonl`, `summary_{tag}.json`, and `EVAL_REPORT_{tag}.md` with Mean Pass Rate, `Pass@3`/`Pass^3` consistency, optional `--compare` before-vs-after delta, and real end-to-end voice `p50`/`p90` latency pulled from `lumen.db`.