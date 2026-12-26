import React, { useEffect, useRef, useState } from "react";
import { askMatchAI } from "../api/client";
import { AskMessage } from "../types/krikbuzz";
import { formatTime } from "../utils/format";
import { IconAlert, IconMic, IconSend, IconSpark } from "./Icons";

interface AskMatchAIPanelProps {
  matchId: string;
  matchTitle?: string;
  tall?: boolean;
}

const SUGGESTED_QUESTIONS = [
  "Who is the top scorer so far?",
  "What is the current score?",
  "What is the current run rate?",
  "How many wickets have fallen?",
  "Summarize the current match situation",
];

interface SpeechRecognitionEventLike {
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>;
}

interface SpeechRecognitionErrorLike {
  error: string;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

interface SpeechRecognitionConstructor {
  new (): SpeechRecognitionLike;
}

type SpeechWindow = Window & {
  SpeechRecognition?: SpeechRecognitionConstructor;
  webkitSpeechRecognition?: SpeechRecognitionConstructor;
};

export const AskMatchAIPanel: React.FC<AskMatchAIPanelProps> = ({
  matchId,
  matchTitle,
  tall = false,
}) => {
  const [messages, setMessages] = useState<AskMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceMessage, setVoiceMessage] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const recognitionTimeoutRef = useRef<number | null>(null);

  // ---- clean-up on unmount / match change ----
  useEffect(() => {
    recognitionRef.current?.stop();
    recognitionRef.current = null;
    if (recognitionTimeoutRef.current !== null) {
      window.clearTimeout(recognitionTimeoutRef.current);
      recognitionTimeoutRef.current = null;
    }
    setListening(false);
    setVoiceMessage("");
    setQuestion("");
    setMessages([]);
  }, [matchId]);

  useEffect(() => () => recognitionRef.current?.stop(), []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, loading]);

  // ---- helper: send a question to the AI backend ----
  const sendQuestion = async (rawQ: string) => {
    const q = rawQ.trim();
    if (!q || loading || !matchId) return;

    const userMsg: AskMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: q,
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setQuestion("");
    setLoading(true);

    try {
      const res = await askMatchAI(matchId, q);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: res.answer,
          timestamp: new Date().toISOString(),
          refused: res.refused,
          sources: res.sources,
          mode: res.mode,
          answerSource: res.answerSource,
          isLLM: res.isLLM,
          notice: res.notice,
          fallbackReason: res.fallbackReason,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          content:
            err instanceof Error ? err.message : "Could not reach Ask Match AI.",
          timestamp: new Date().toISOString(),
          error: true,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  // ---- voice recognition flow ----
  const startVoiceQuestion = () => {
    // if already listening, stop first
    if (recognitionRef.current) {
      recognitionRef.current.stop();
      recognitionRef.current = null;
      if (recognitionTimeoutRef.current) {
        clearTimeout(recognitionTimeoutRef.current);
        recognitionTimeoutRef.current = null;
      }
      setListening(false);
      return;
    }

    const speechWindow = window as SpeechWindow;
    const Recognition =
      speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition;
    if (!Recognition) {
      setVoiceMessage(
        "Voice input is not supported by this browser. Type your question instead."
      );
      return;
    }

    // optional: ask for microphone permission via the browser prompt
    // (the SpeechRecognition start() will prompt if needed)

    const recognition = new Recognition();
    recognition.lang = navigator.language || "en-US";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    // ---- result handling ----
    recognition.onresult = (event) => {
      const result = Array.from(event.results).find((item) => item.isFinal);
      const transcript = result?.[0]?.transcript?.trim();
      // clear any timeout
      if (recognitionTimeoutRef.current) {
        clearTimeout(recognitionTimeoutRef.current);
        recognitionTimeoutRef.current = null;
      }
      if (transcript) {
        setQuestion(transcript);
        // send to AI; if sendQuestion fails, the error UI will show
        void sendQuestion(transcript);
      }
      // after a final result we stop recognition – the user can click the button again
      recognition.stop();
      recognitionRef.current = null;
      setListening(false);
    };

    // ---- error handling ----
    recognition.onerror = (event) => {
      // clear timeout
      if (recognitionTimeoutRef.current) {
        clearTimeout(recognitionTimeoutRef.current);
        recognitionTimeoutRef.current = null;
      }
      const error = event.error;
      let detail = "";
      switch (error) {
        case "network":
          detail =
            "Voice recognition failed (network). Check your internet connection and try again.";
          break;
        case "not-allowed":
        case "denied":
          detail =
            "Microphone permission was denied. Allow microphone access to use voice input.";
          break;
        case "audio-capture":
          detail = "Could not access the microphone. Please check permissions.";
          break;
        case "service-not-allowed":
          detail = "Voice service is not allowed in this context.";
          break;
        case "bad-grammar":
        case "language-not-supported":
          detail = "The language selected is not supported by the speech service.";
          break;
        case "aborted":
          detail = "Recognition was aborted. Try again.";
          break;
        default:
          detail = `Voice recognition failed (${error}). Try again or type your question.`;
      }
      setVoiceMessage(detail);
      setListening(false);
      recognitionRef.current = null;
    };

    // ---- end handling ----
    recognition.onend = () => {
      if (recognitionTimeoutRef.current) {
        clearTimeout(recognitionTimeoutRef.current);
        recognitionTimeoutRef.current = null;
      }
      setListening(false);
      recognitionRef.current = null;
    };

    // ---- timeout (10 seconds) so a stuck recognition does not block UI ----
    recognitionTimeoutRef.current = window.setTimeout(() => {
      if (recognitionRef.current) {
        recognitionRef.current.stop();
        recognitionRef.current = null;
      }
      setVoiceMessage(
        "Listening timed out. No speech detected. Try again or type your question."
      );
      setListening(false);
      recognitionRef.current = null;
    }, 10000);

    // connect handlers to the ref that the cleanup effect uses
    recognitionRef.current = recognition;

    // start listening
    try {
      recognition.start();
      setListening(true);
    } catch {
      setListening(false);
      setVoiceMessage("Could not start microphone input. Check browser permissions and try again.");
      recognitionRef.current = null;
    }
  };

  // ---- cleanup on unmount / match change already done above ----

  // ---- UI rendering ----
  return (
    <div className={`stream-panel${tall ? " rail-height" : ""}`} style={{ height: tall ? 560 : 480 }}>
      <div className="panel-header">
        <span className="panel-title">
          <IconSpark size={14} className="text-green" />
          Ask Match AI
          {matchTitle && <span className="text-muted" style={{ fontWeight: 400 }}>· {matchTitle}</span>}
        </span>
        {messages.length > 0 && (
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setMessages([])}
            disabled={loading || listening}
          >
            Clear
          </button>
        )}
      </div>

      <div className="stream-messages" aria-live="polite">
        {messages.length === 0 ? (
          <div className="state-box" style={{ flex: 1 }}>
            <div className="state-icon">
              <IconSpark size={16} />
            </div>
            <h3 className="state-title">Match stats & situation assistant</h3>
            <p className="state-desc">
              Ask grounded questions about this match. Unsupported or out-of-scope questions are clearly declined.
            </p>
            <div className="ai-prompts" style={{ justifyContent: "center", marginTop: 6 }}>
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="prompt-chip"
                  disabled={loading || listening}
                  onClick={() => sendQuestion(q)}
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div
              key={m.id}
              className={`ai-bubble ${m.role}${m.refused ? " refused" : ""}${m.error ? " error" : ""}`}
            >
              {(m.refused || m.error) && (
                <div className="row-wrap text-xs" style={{ marginBottom: 4, gap: 5, fontWeight: 600 }}>
                  <IconAlert size={13} />
                  <span>{m.error ? "Request failed" : "Out of scope / unable to verify"}</span>
                </div>
              )}
              {!m.error && m.mode === "deterministic_fact" && (
                <div className="row-wrap text-xs" style={{ marginBottom: 4, gap: 6 }}>
                  <span className="badge badge-green">Verified from match data</span>
                  <span className="text-muted">Deterministic factual answer, not AI analysis</span>
                </div>
              )}
              {!m.error && m.mode === "llm_analysis" && (
                <div className="row-wrap text-xs" style={{ marginBottom: 4, gap: 6 }}>
                  <span className="badge">AI analysis</span>
                  <span className="text-muted">Generated from stored match facts</span>
                </div>
              )}
              {!m.error && m.mode === "deterministic_refusal" && (
                <div className="row-wrap text-xs" style={{ marginBottom: 4, gap: 6 }}>
                  <span className="badge">AI unavailable</span>
                  <span className="text-muted">Deterministic refusal, no analysis fabricated</span>
                </div>
              )}
              <div>{m.content}</div>
              {m.notice && !m.refused && (
                <div className="text-xs text-muted" style={{ marginTop: 6 }}>
                  {m.notice}
                </div>
              )}
              {m.sources && m.sources.length > 0 && (
                <div className="text-xs text-muted" style={{ marginTop: 6 }}>
                  Sources: {m.sources.join(" · ")}
                </div>
              )}
              <div className="mono text-muted" style={{ fontSize: 10, marginTop: 5 }}>
                {formatTime(m.timestamp)}
              </div>
            </div>
          ))
        )}
        {loading && (
          <div className="ai-bubble assistant row-wrap" style={{ gap: 8 }}>
            <span className="spinner" style={{ width: 14, height: 14 }} />
            <span className="text-secondary text-xs">Analyzing match data…</span>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="stream-composer">
        {voiceMessage && <div className="text-xs text-muted" role="status">{voiceMessage}</div>}
        {messages.length > 0 && (
          <div className="ai-prompts">
            {SUGGESTED_QUESTIONS.map((q) => (
              <button
                key={q}
                type="button"
                className="prompt-chip"
                disabled={loading || listening}
                onClick={() => sendQuestion(q)}
              >
                {q}
              </button>
            ))}
          </div>
        )}
        <form
          className="composer-row"
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(question);
          }}
        >
          <label htmlFor={`ask-input-${matchId}`} className="sr-only">
            Ask a match question
          </label>
          <input
            id={`ask-input-${matchId}`}
            className="input"
            placeholder="Ask about top scorer, run rate, wickets, target…"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={loading}
          />
          <button
            type="button"
            className={`btn${listening ? " btn-primary" : ""}`}
            onClick={listening ? () => recognitionRef.current?.stop() : startVoiceQuestion}
            disabled={loading}
            aria-label={listening ? "Stop voice question" : "Ask by voice"}
            aria-pressed={listening}
            title={listening ? "Stop listening" : "Ask by voice"}
          >
            <IconMic size={15} />
          </button>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={!question.trim() || loading || listening}
            aria-label="Ask Match AI"
          >
            <IconSend size={15} />
          </button>
        </form>
      </div>
    </div>
  );
};