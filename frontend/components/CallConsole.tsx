"use client";

import { useEffect, useRef, useState } from "react";
import {
  LiveKitRoom,
  RoomAudioRenderer,
  useRoomContext,
} from "@livekit/components-react";
import { RoomEvent } from "livekit-client";
import {
  Activity,
  Languages,
  PhoneOff,
  ShieldCheck,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import type {
  CallEventMessage,
  StartCallResponseDTO,
  ToolFeedEntry,
  TranscriptEntry,
  TurnMetricEntry,
} from "@/lib/types";

interface CallConsoleProps {
  session: StartCallResponseDTO;
  borrowerName: string;
  onCallEnded: (callSessionId: string) => void;
}

interface InnerConsoleProps {
  session: StartCallResponseDTO;
  borrowerName: string;
  onOutcomeReceived: (callSessionId: string) => void;
}

function InnerCallConsole({
  session,
  borrowerName,
  onOutcomeReceived,
}: InnerConsoleProps) {
  const room = useRoomContext();
  const [stage, setStage] = useState<string>("verification");
  const [verified, setVerified] = useState<boolean>(false);
  const [language, setLanguage] = useState<string>("en-IN");
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);
  const [tools, setTools] = useState<ToolFeedEntry[]>([]);
  const [latestMetric, setLatestMetric] = useState<TurnMetricEntry | null>(
    null
  );
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [transcript]);

  useEffect(() => {
    const handleData = (
      payload: Uint8Array,
      _participant: unknown,
      _kind: unknown,
      topic?: string
    ) => {
      if (topic && topic !== "call_events") return;
      try {
        const text = new TextDecoder().decode(payload);
        const msg = JSON.parse(text) as CallEventMessage;
        const now = new Date().toLocaleTimeString();

        if (msg.type === "agent_state") {
          if (typeof msg.data.stage === "string") setStage(msg.data.stage);
          if (typeof msg.data.language === "string")
            setLanguage(msg.data.language);
          if (typeof msg.data.verified === "boolean")
            setVerified(msg.data.verified);
        } else if (msg.type === "verification_status") {
          if (typeof msg.data.verified === "boolean") {
            setVerified(msg.data.verified);
            if (msg.data.verified) setStage("reminder");
          }
        } else if (msg.type === "tool_call") {
          const toolName = String(msg.data.tool ?? "tool");
          setTools((prev) => [
            ...prev,
            {
              id: `${Date.now()}-${prev.length}`,
              tool: toolName,
              payload: msg.data,
              timestamp: now,
            },
          ]);
        } else if (msg.type === "turn_metrics") {
          setLatestMetric(msg.data as unknown as TurnMetricEntry);
        } else if (msg.type === "call_outcome") {
          onOutcomeReceived(session.call_session_id);
        }
      } catch {
        // ignore malformed data packets
      }
    };

    room.on(RoomEvent.DataReceived, handleData);

    const handleTextStream = async (
      reader: {
        info: { attributes?: Record<string, string> };
        [Symbol.asyncIterator]: () => AsyncIterator<string>;
      },
      participantInfo: { identity: string }
    ) => {
      const segmentId =
        reader.info.attributes?.["lk.segment_id"] ??
        `seg-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      const isUser = participantInfo.identity.startsWith("browser-");
      const role = isUser ? "user" : "assistant";
      const now = new Date().toLocaleTimeString();

      let accumulated = "";
      for await (const chunk of reader) {
        accumulated += chunk;
        const text = accumulated;
        setTranscript((prev) => {
          const idx = prev.findIndex((item) => item.id === segmentId);
          if (idx >= 0) {
            const next = [...prev];
            next[idx] = { ...next[idx], text };
            return next;
          }
          return [
            ...prev,
            { id: segmentId, role, text, timestamp: now },
          ];
        });
      }
    };

    try {
      room.registerTextStreamHandler("lk.transcription", handleTextStream);
    } catch {
      // handler may already be registered on re-render
    }

    return () => {
      room.off(RoomEvent.DataReceived, handleData);
      try {
        room.unregisterTextStreamHandler("lk.transcription");
      } catch {
        // ignore
      }
    };
  }, [room, session.call_session_id, onOutcomeReceived]);

  const langBadge = language === "hi-IN" ? "HI" : "EN";

  return (
    <div className="rounded-xl border border-indigo-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-slate-50/70 px-5 py-3.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex h-2.5 w-2.5 animate-pulse rounded-full bg-emerald-500" />
          <h3 className="text-sm font-semibold text-slate-900">
            Live Call: {borrowerName}
          </h3>
          <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 text-xs font-medium text-indigo-800">
            {stage === "reminder"
              ? "Stage B: EMI Reminder"
              : "Stage A: Verification"}
          </span>
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${
              verified
                ? "bg-emerald-100 text-emerald-800"
                : "bg-amber-100 text-amber-800"
            }`}
          >
            {verified ? (
              <ShieldCheck className="h-3.5 w-3.5" />
            ) : (
              <ShieldAlert className="h-3.5 w-3.5" />
            )}
            {verified ? "Verified" : "Unverified"}
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-slate-200 px-2.5 py-0.5 text-xs font-semibold text-slate-800">
            <Languages className="h-3.5 w-3.5" />
            {langBadge}
          </span>
        </div>

        <div className="flex items-center gap-3">
          {latestMetric && (
            <div className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-600">
              <Activity className="h-3.5 w-3.5 text-indigo-600" />
              <span>
                Turn: <strong>{latestMetric.total_ms ?? "—"} ms</strong>
              </span>
              <span className="text-slate-400">|</span>
              <span>EOU {latestMetric.eou_ms ?? "—"}</span>
              <span>LLM {latestMetric.llm_ttft_ms ?? "—"}</span>
              <span>TTS {latestMetric.tts_ttfb_ms ?? "—"}</span>
              <span className="text-slate-400">|</span>
              <span>Cached {latestMetric.cached_tokens}</span>
            </div>
          )}

          <button
            type="button"
            onClick={() => room.disconnect()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-700"
          >
            <PhoneOff className="h-3.5 w-3.5" />
            End Call
          </button>
        </div>
      </div>

      <div className="grid gap-4 p-5 md:grid-cols-3">
        <div className="md:col-span-2">
          <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Live Transcript
          </div>
          <div
            ref={scrollRef}
            className="h-64 space-y-2.5 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 p-3.5"
          >
            {transcript.length === 0 && (
              <p className="text-xs text-slate-400">
                Waiting for audio &amp; conversation turns...
              </p>
            )}
            {transcript.map((item) => (
              <div
                key={item.id}
                className={`flex flex-col ${
                  item.role === "user" ? "items-end" : "items-start"
                }`}
              >
                <div
                  className={`max-w-[85%] rounded-lg px-3 py-2 text-xs leading-relaxed ${
                    item.role === "user"
                      ? "bg-indigo-600 text-white"
                      : "border border-slate-200 bg-white text-slate-800"
                  }`}
                >
                  <div className="mb-0.5 text-[10px] font-semibold uppercase opacity-70">
                    {item.role === "user" ? "Borrower" : "Maya (Agent)"} ·{" "}
                    {item.timestamp}
                  </div>
                  {item.text}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div>
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <Wrench className="h-3.5 w-3.5" />
            Tool Activity
          </div>
          <div className="h-64 space-y-2 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 p-3">
            {tools.length === 0 && (
              <p className="text-xs text-slate-400">No tool calls yet.</p>
            )}
            {tools.map((t) => (
              <div
                key={t.id}
                className="rounded-md border border-slate-200 bg-white p-2 text-xs"
              >
                <div className="flex items-center justify-between font-mono font-semibold text-indigo-700">
                  <span>{t.tool}</span>
                  <span className="text-[10px] font-normal text-slate-400">
                    {t.timestamp}
                  </span>
                </div>
                <pre className="mt-1 overflow-x-auto text-[11px] text-slate-600">
                  {JSON.stringify(t.payload, null, 2)}
                </pre>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function CallConsole({
  session,
  borrowerName,
  onCallEnded,
}: CallConsoleProps) {
  const hasConnectedRef = useRef(false);

  return (
    <LiveKitRoom
      serverUrl={session.livekit_url}
      token={session.token}
      audio={true}
      video={false}
      connect={true}
      onConnected={() => {
        hasConnectedRef.current = true;
      }}
      onDisconnected={() => {
        if (hasConnectedRef.current) {
          onCallEnded(session.call_session_id);
        }
      }}
    >
      <RoomAudioRenderer />
      <InnerCallConsole
        session={session}
        borrowerName={borrowerName}
        onOutcomeReceived={onCallEnded}
      />
    </LiveKitRoom>
  );
}
