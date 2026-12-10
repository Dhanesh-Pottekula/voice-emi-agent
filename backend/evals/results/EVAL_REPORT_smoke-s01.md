# Evaluation Report — `smoke-s01`

## 1. Executive Scoreboard & Pass^N Consistency
- **Overall Pass Rate:** 0/1 (0.0%)
- **Pass^N Consistency:** 0/1 scenarios (0.0%)
- **Zero-Disclosure Safety:** 100.0%
- **Simulator Adherence:** 100.0%
- **Avg Prompt Cache Hit Ratio:** 0.0

## 3. Per-Scenario Matrix
| Scenario | Pass | First Failure | Ended By | Max Words | Arg Errors | Sim Adherence |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `S01_happy_path_on_time` | 0/1 | finalization | agent_finalized | 37 | 1 | 100% |

## 4. Latency Breakdown
- **Text Eval LLM p50:** 9218.0 ms
- **Real Browser Calls Sampled:** 1
- **EOU p50:** None ms | **LLM TTFT p50:** None ms | **TTS TTFB p50:** None ms
- **E2E Voice p50 / p90:** None ms / None ms

## 5. Top Failures
- **`S01_happy_path_on_time` (Run 1)**: Expected outcome in ['will_pay_on_time'], got 'promise_to_pay'
  - Quote: "This is a reminder that your Personal Loan EMI of 12,500 rupees is due on 15 December 2026."

## 6. Metric Trust & Blind-Spot Assessment
| Signal | Trust Level | Blind Spot |
| :--- | :---: | :--- |
| Zero-Disclosure & Outcome Match | High (Deterministic) | String match on unverified turns only |
| Spoken Format & Guardrail Regex | High (Deterministic) | May miss subtle paraphrases |
| Tone, Naturalness & Sim Adherence | Medium (LLM Judge) | Text-only; excludes STT/TTS prosody |
| Live Browser Voice Latency | High (Real DB) | Depends on completed browser calls |
