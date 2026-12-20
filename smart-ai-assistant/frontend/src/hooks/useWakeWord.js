import { useEffect, useRef } from "react";
import { useVoice } from "./useVoice";

const WAKE_WORD_KEY = "smart_ai_wake_word_enabled";
const WAKE_PHRASE_PATTERN = /\bhi\b/i;

export function getWakeWordPreference() {
  return localStorage.getItem(WAKE_WORD_KEY) === "true";
}

export function saveWakeWordPreference(enabled) {
  localStorage.setItem(WAKE_WORD_KEY, String(enabled));
}

export function useWakeWord({ enabled, onWake }) {
  const triggeredRef = useRef(false);
  const onWakeRef = useRef(onWake);
  onWakeRef.current = onWake;

  const {
    isListening,
    isTranscribing,
    transcript,
    voiceError,
    startListening,
    cancelListening,
  } = useVoice();

  useEffect(() => {
    if (!enabled) {
      triggeredRef.current = false;
      cancelListening();
      return undefined;
    }

    triggeredRef.current = false;
    startListening({ language: "en-US", mode: "wake" });
    return () => cancelListening();
  }, [enabled, startListening, cancelListening]);

  useEffect(() => {
    if (!enabled || triggeredRef.current || !WAKE_PHRASE_PATTERN.test(transcript)) return;
    triggeredRef.current = true;
    cancelListening();
    onWakeRef.current?.();
  }, [cancelListening, enabled, transcript]);

  useEffect(() => {
    if (!enabled || triggeredRef.current || !voiceError) return undefined;
    const shouldReconnect = voiceError.includes("10-minute session limit");
    if (!shouldReconnect) return undefined;
    const timer = window.setTimeout(
      () => startListening({ language: "en-US", mode: "wake" }),
      1200
    );
    return () => window.clearTimeout(timer);
  }, [enabled, startListening, voiceError]);

  return {
    isListening: enabled && isListening,
    isProcessing: enabled && isTranscribing,
    error: voiceError,
  };
}
