import { useCallback, useEffect, useRef, useState } from "react";
import {
  Loader2,
  Mic,
  MicOff,
  Sparkles,
  X,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useNotifications } from "../context/NotificationContext";
import { useVoice } from "../hooks/useVoice";
import { aiApi } from "../services/api";
import {
  getLocalIsoTimestamp,
  getTimezoneName,
  getTimezoneOffsetMinutes,
} from "../utils/dateUtils";

export default function VoiceAssistantModal({
  open,
  onClose,
  wakeEnabled,
  onWakeEnabledChange,
  wakeError,
  autoStartAfterWake,
  onWakeSequenceStarted,
}) {
  const { bumpDataVersion, pushToast } = useNotifications();
  const [loading, setLoading] = useState(false);
  const [response, setResponse] = useState(null);
  const [error, setError] = useState("");
  const wakeSequenceRef = useRef(false);

  const sendVoiceCommand = async (text) => {
    const trimmed = (text || "").trim();
    if (!trimmed) return;
    setLoading(true);
    setError("");
    try {
      const res = await aiApi.chat({
        message: trimmed,
        timezone_offset_minutes: getTimezoneOffsetMinutes(),
        timezone_name: getTimezoneName(),
        local_time_iso: getLocalIsoTimestamp(),
      });
      setResponse(res);
      if (res.tool_executions?.length > 0) {
        bumpDataVersion();
      }
      const finishWakeSequence = () => {
        if (wakeSequenceRef.current) {
          wakeSequenceRef.current = false;
          onClose();
        }
      };
      speak(res.assistant_message.content, 1, finishWakeSequence, finishWakeSequence);
    } catch (err) {
      const msg = err.message || "Could not process voice command.";
      setError(msg);
      pushToast({ type: "error", title: "Voice Assistant Error", message: msg });
    } finally {
      setLoading(false);
    }
  };

  const {
    voiceInputSupported,
    isListening,
    isTranscribing,
    isSpeaking,
    transcript,
    voiceError,
    startListening,
    stopListening,
    cancelListening,
    speak,
    stopSpeaking,
  } = useVoice({
    onFinalTranscript: (finalText) => {
      sendVoiceCommand(finalText);
    },
  });

  const handleClose = useCallback(() => {
    cancelListening();
    stopSpeaking();
    onClose();
  }, [cancelListening, onClose, stopSpeaking]);

  useEffect(() => {
    if (!open || !autoStartAfterWake) return;
    wakeSequenceRef.current = true;
    setResponse(null);
    const beginCommandListening = () => startListening({ language: "en-US" });
    const greeting =
      "Hello! I'm Sharqi, your personal assistant. What task would you like me to help you with today?";
    if (!speak(greeting, 1, beginCommandListening, beginCommandListening)) {
      beginCommandListening();
    }
    onWakeSequenceStarted?.();
  }, [open, autoStartAfterWake, speak, startListening, onWakeSequenceStarted]);

  useEffect(() => {
    if (!open) return undefined;
    const handleKeyDown = (event) => {
      if (event.key === "Escape") handleClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, handleClose]);

  if (!open) return null;

  const handleStartRecording = () => {
    setError("");
    setResponse(null);
    if (isSpeaking) stopSpeaking();
    startListening({ language: "en-US" });
  };

  const voiceStatus = error || voiceError
    ? "ERROR"
    : isListening
      ? "LISTENING"
      : isTranscribing || loading
        ? "PROCESSING"
        : response
          ? "SUCCESS"
          : transcript
            ? "TRANSCRIBED"
            : "IDLE";
  const statusClass = {
    IDLE: "bg-slate-100 text-slate-600 dark:bg-navy-800 dark:text-slate-300",
    LISTENING: "bg-rose-500/10 text-rose-500",
    PROCESSING: "bg-blue-500/10 text-blue-500",
    TRANSCRIBED: "bg-indigo-500/10 text-indigo-500",
    SUCCESS: "bg-emerald-500/10 text-emerald-500",
    ERROR: "bg-rose-500/10 text-rose-500",
  }[voiceStatus];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-slate-950/70 backdrop-blur-sm p-4"
      onClick={(event) => {
        if (event.target === event.currentTarget) handleClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="sharqi-voice-title"
        onClick={(event) => event.stopPropagation()}
        className="w-full max-w-lg max-h-[calc(100dvh-2rem)] overflow-y-auto rounded-3xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-700 shadow-2xl"
      >
        <div className="sticky top-0 z-10 flex items-center justify-between px-6 py-4 border-b border-slate-200 dark:border-navy-800 bg-white dark:bg-navy-900">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-blue-500/15 text-blue-500">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h3 id="sharqi-voice-title" className="font-semibold text-slate-900 dark:text-white">
                SHARQI Voice Assistant
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Speak naturally to manage tasks, reminders, or ask questions
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="p-2 rounded-xl text-slate-400 hover:text-slate-600 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-navy-800 transition-colors"
            aria-label="Close voice assistant"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 space-y-5">
          <div className="flex items-center justify-between gap-3">
            <span className={`rounded-full px-3 py-1 text-[11px] font-semibold tracking-wide ${statusClass}`}>
              {voiceStatus}
            </span>
            <button
              type="button"
              onClick={() => onWakeEnabledChange?.(!wakeEnabled)}
              className="text-xs font-medium text-slate-500 hover:text-blue-500"
              aria-pressed={wakeEnabled}
              title={wakeEnabled ? "Disable Hi wake listening" : "Enable Hi wake listening"}
            >
              {wakeEnabled ? "Hi wake on" : "Enable Hi wake"}
            </button>
          </div>
          {wakeError && (
            <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 text-xs text-amber-700 dark:text-amber-200">
              {wakeError}
            </div>
          )}
          <div className="flex flex-col items-center gap-4 py-4 text-center">
            <button
              type="button"
              disabled={!voiceInputSupported || loading || isTranscribing}
              onClick={isListening ? stopListening : handleStartRecording}
              className={`relative flex h-24 w-24 items-center justify-center rounded-full text-white transition-all ${
                isListening
                  ? "bg-rose-500 shadow-[0_0_35px_rgba(244,63,94,0.6)] scale-105"
                  : "bg-gradient-to-br from-blue-500 to-indigo-600 shadow-glow hover:scale-105"
              } disabled:cursor-not-allowed disabled:opacity-60`}
              aria-label={
                isListening
                  ? "Stop and run voice command"
                  : isSpeaking
                    ? "Interrupt SHARQI and start listening"
                    : "Start voice command"
              }
              title={
                isListening
                  ? "Stop and run command"
                  : isSpeaking
                    ? "Stop speaking and listen"
                    : "Start voice command"
              }
            >
              {loading || isTranscribing ? (
                <Loader2 className="h-9 w-9 animate-spin" />
              ) : isListening ? (
                <MicOff className="h-9 w-9" />
              ) : (
                <Mic className="h-9 w-9" />
              )}
              {isListening && (
                <span className="absolute inset-0 rounded-full border-2 border-rose-300 animate-ping" />
              )}
            </button>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {isListening
                ? "Listening… tap the mic again to run your command."
                : isTranscribing
                  ? "Connecting to speech recognition…"
                  : loading
                    ? "SHARQI is working on your request…"
                    : isSpeaking
                      ? "SHARQI is responding…"
                      : voiceInputSupported
                        ? "Tap the mic, speak naturally, then tap it again to send your recording for transcription."
                        : "Microphone unavailable. Check browser microphone permission."}
            </p>
            <p className="text-xs text-slate-400 dark:text-slate-500">
              Select OpenAI in Settings to use Whisper. Recordings are sent to the configured provider.
            </p>
            {transcript && (
              <p className="max-w-full break-words rounded-xl bg-slate-50 px-4 py-2 text-sm text-slate-700 dark:bg-navy-850 dark:text-slate-200">
                “{transcript}”
              </p>
            )}
          </div>
          {(voiceError || error) && (
            <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3 text-sm text-rose-500 dark:text-rose-300">
              {voiceError || error}
            </div>
          )}
          {response && (
            <div className="max-h-64 space-y-2 overflow-y-auto rounded-2xl border border-slate-200 bg-slate-50 p-4 dark:border-navy-700 dark:bg-navy-850">
              <p className="text-xs font-semibold uppercase tracking-wider text-blue-500">
                SHARQI
              </p>
              <div className="text-sm text-slate-700 dark:text-slate-200 markdown-body">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {response.assistant_message.content}
                </ReactMarkdown>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
