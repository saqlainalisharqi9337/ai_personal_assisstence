import { useCallback, useEffect, useRef, useState } from "react";
import { aiApi, getApiBase, getStoredToken } from "../services/api";

function stripMarkdownForSpeech(text) {
  return (text || "")
    .replace(/```[\s\S]*?```/g, "code block omitted.")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/[#*_~>\[\]]/g, "")
    .replace(/\((https?:\/\/[^\s)]+)\)/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function microphoneErrorMessage(error) {
  if (error.name === "NotAllowedError" || error.name === "SecurityError") {
    return "Microphone permission was denied. Allow microphone access in browser settings.";
  }
  if (error.name === "NotFoundError") {
    return "No microphone was found. Connect a microphone or type your command.";
  }
  if (error.name === "NotReadableError") {
    return "The microphone is busy or unavailable. Close other apps using it and try again.";
  }
  if (error.name === "OverconstrainedError") {
    return "The selected microphone is unavailable. Choose another device and try again.";
  }
  return error.message || "Could not start microphone recording.";
}

function createStreamUrl() {
  const url = new URL(`${getApiBase()}/api/ai/transcribe/stream`, window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

function convertToPcm16(samples, sampleRate, phaseRef) {
  const ratio = sampleRate / 16000;
  const output = [];
  let position = phaseRef.current;
  while (position < samples.length) {
    const leftIndex = Math.floor(position);
    const rightIndex = Math.min(leftIndex + 1, samples.length - 1);
    const fraction = position - leftIndex;
    const sample =
      samples[leftIndex] + (samples[rightIndex] - samples[leftIndex]) * fraction;
    const clamped = Math.max(-1, Math.min(1, sample));
    output.push(clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff);
    position += ratio;
  }
  phaseRef.current = position - samples.length;
  return new Int16Array(output);
}

async function createAudioCaptureNode(context, onSamples, onFlushed) {
  if (context.audioWorklet && typeof window.AudioWorkletNode === "function") {
    const source = `
      class SharqiPcmCapture extends AudioWorkletProcessor {
        constructor() {
          super();
          this.frame = new Float32Array(4096);
          this.offset = 0;
          this.port.onmessage = (event) => {
            if (event.data && event.data.type === "flush") {
              this.flush();
              this.port.postMessage({ type: "flushed" });
            }
          };
        }

        send(samples) {
          const packet = samples.slice();
          this.port.postMessage({ type: "audio", samples: packet }, [packet.buffer]);
        }

        flush() {
          if (this.offset > 0) this.send(this.frame.subarray(0, this.offset));
          this.offset = 0;
        }

        process(inputs) {
          const channel = inputs[0] && inputs[0][0];
          if (!channel) return true;
          let inputOffset = 0;
          while (inputOffset < channel.length) {
            const count = Math.min(this.frame.length - this.offset, channel.length - inputOffset);
            this.frame.set(channel.subarray(inputOffset, inputOffset + count), this.offset);
            this.offset += count;
            inputOffset += count;
            if (this.offset === this.frame.length) {
              this.send(this.frame);
              this.offset = 0;
            }
          }
          return true;
        }
      }
      registerProcessor("sharqi-pcm-capture", SharqiPcmCapture);
    `;
    const moduleUrl = URL.createObjectURL(
      new Blob([source], { type: "application/javascript" })
    );
    try {
      await context.audioWorklet.addModule(moduleUrl);
      const node = new window.AudioWorkletNode(context, "sharqi-pcm-capture", {
        numberOfInputs: 1,
        numberOfOutputs: 1,
        outputChannelCount: [1],
      });
      node.port.onmessage = (event) => {
        if (event.data?.type === "audio") onSamples(event.data.samples);
        if (event.data?.type === "flushed") onFlushed();
      };
      return node;
    } catch (error) {
      console.warn("AudioWorklet unavailable; using the browser audio fallback.", error);
    } finally {
      URL.revokeObjectURL(moduleUrl);
    }
  }

  const node = context.createScriptProcessor(4096, 1, 1);
  node.onaudioprocess = (event) => onSamples(event.inputBuffer.getChannelData(0));
  return node;
}

export function useVoice({ onFinalTranscript } = {}) {
  const audioContextSupported =
    typeof window !== "undefined" &&
    Boolean(window.AudioContext || window.webkitAudioContext);
  const microphoneSupported =
    typeof navigator !== "undefined" &&
    Boolean(navigator.mediaDevices?.getUserMedia);
  const voiceInputSupported =
    microphoneSupported && typeof MediaRecorder !== "undefined";
  const liveTranscriptionSupported =
    microphoneSupported && audioContextSupported && typeof WebSocket !== "undefined";
  const speechSynthesisSupported =
    typeof window !== "undefined" && "speechSynthesis" in window;

  const [isListening, setIsListening] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [voiceError, setVoiceError] = useState("");
  const [microphones, setMicrophones] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState("");

  const socketRef = useRef(null);
  const streamRef = useRef(null);
  const recorderRef = useRef(null);
  const recordingChunksRef = useRef([]);
  const audioContextRef = useRef(null);
  const sourceRef = useRef(null);
  const processorRef = useRef(null);
  const gainRef = useRef(null);
  const flushResolverRef = useRef(null);
  const activeRequestRef = useRef(0);
  const activeRef = useRef(false);
  const completedRef = useRef(false);
  const onFinalRef = useRef(onFinalTranscript);
  onFinalRef.current = onFinalTranscript;

  const releaseAudio = useCallback(() => {
    const recorder = recorderRef.current;
    recorderRef.current = null;
    recordingChunksRef.current = [];
    if (recorder) {
      recorder.ondataavailable = null;
      recorder.onerror = null;
      recorder.onstop = null;
      if (recorder.state !== "inactive") recorder.stop();
    }
    if (flushResolverRef.current) {
      flushResolverRef.current(false);
      flushResolverRef.current = null;
    }
    if (processorRef.current) {
      if ("onaudioprocess" in processorRef.current) {
        processorRef.current.onaudioprocess = null;
      }
      if (processorRef.current.port) {
        processorRef.current.port.onmessage = null;
        processorRef.current.port.close();
      }
      processorRef.current.disconnect();
      processorRef.current = null;
    }
    sourceRef.current?.disconnect();
    sourceRef.current = null;
    gainRef.current?.disconnect();
    gainRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    const context = audioContextRef.current;
    audioContextRef.current = null;
    if (context && context.state !== "closed") {
      context.close().catch((error) => {
        console.error("Could not close the microphone audio context.", error);
      });
    }
  }, []);

  const flushAudioWorklet = useCallback(() => {
    const processor = processorRef.current;
    if (!processor?.port) return Promise.resolve(true);
    return new Promise((resolve) => {
      const timeout = window.setTimeout(() => {
        flushResolverRef.current = null;
        resolve(false);
      }, 1000);
      flushResolverRef.current = (success) => {
        window.clearTimeout(timeout);
        resolve(success);
      };
      processor.port.postMessage({ type: "flush" });
    });
  }, []);

  const refreshMicrophones = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const inputs = (await navigator.mediaDevices.enumerateDevices())
        .filter((device) => device.kind === "audioinput")
        .map((device, index) => ({
          deviceId: device.deviceId,
          label: device.label || `Microphone ${index + 1}`,
        }));
      setMicrophones(inputs);
      if (selectedDeviceId && !inputs.some((input) => input.deviceId === selectedDeviceId)) {
        setSelectedDeviceId("");
      }
    } catch (error) {
      setVoiceError(error.message || "Could not list available microphones.");
    }
  }, [selectedDeviceId]);

  const finishWithError = useCallback(
    (requestId, message) => {
      if (requestId !== activeRequestRef.current) return;
      completedRef.current = true;
      activeRef.current = false;
      releaseAudio();
      setIsListening(false);
      setIsTranscribing(false);
      setVoiceError(message);
      const socket = socketRef.current;
      socketRef.current = null;
      if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
    },
    [releaseAudio]
  );

  const startListening = useCallback(
    async ({ language = "en-US", deviceId = selectedDeviceId, mode = "command" } = {}) => {
      if (activeRef.current) return;
      setVoiceError("");
      setTranscript("");
      if (mode === "wake" && !liveTranscriptionSupported) {
        setVoiceError(
          "Wake-word listening is unavailable in this browser. Check WebSocket and Web Audio support."
        );
        return;
      }
      if (mode !== "wake" && !voiceInputSupported) {
        setVoiceError(
          "Microphone recording is unavailable in this browser. Check microphone permission or type your command."
        );
        return;
      }

      const requestId = ++activeRequestRef.current;
      activeRef.current = true;
      completedRef.current = false;
      setIsListening(false);
      setIsTranscribing(true);
      let context;

      try {
        const audioConstraints = {
          channelCount: { ideal: 1 },
          sampleRate: { ideal: 16000 },
          ...(deviceId ? { deviceId: { exact: deviceId } } : {}),
        };
        const stream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints });
        if (requestId !== activeRequestRef.current) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        streamRef.current = stream;

        if (mode !== "wake") {
          const recorder = new MediaRecorder(stream);
          recorderRef.current = recorder;
          recordingChunksRef.current = [];
          recorder.ondataavailable = (event) => {
            if (event.data.size > 0) recordingChunksRef.current.push(event.data);
          };
          recorder.onerror = (event) => {
            finishWithError(
              requestId,
              event.error?.message || "Microphone recording failed. Please try again."
            );
          };
          recorder.onstop = async () => {
            const chunks = recordingChunksRef.current;
            recordingChunksRef.current = [];
            recorderRef.current = null;
            if (requestId !== activeRequestRef.current) return;

            try {
              const audio = new Blob(chunks, {
                type: recorder.mimeType || chunks[0]?.type || "audio/webm",
              });
              releaseAudio();
              if (!audio.size) {
                throw new Error("No audio was recorded. Check your microphone and try again.");
              }
              const result = await aiApi.transcribe(audio);
              if (requestId !== activeRequestRef.current) return;

              completedRef.current = true;
              activeRef.current = false;
              setIsListening(false);
              setIsTranscribing(false);
              const text = (result.text || "").trim();
              setTranscript(text);
              if (!text) {
                setVoiceError("No speech was recognized. Try speaking closer to the microphone.");
              } else {
                setVoiceError("");
                onFinalRef.current?.(text);
              }
            } catch (error) {
              finishWithError(
                requestId,
                error.message || "Could not transcribe the recording. Please try again."
              );
            }
          };
          recorder.start();
          setIsTranscribing(false);
          setIsListening(true);
          await refreshMicrophones();
          return;
        }

        const AudioContextConstructor = window.AudioContext || window.webkitAudioContext;
        try {
          context = new AudioContextConstructor({ sampleRate: 16000 });
        } catch {
          context = new AudioContextConstructor();
        }
        audioContextRef.current = context;
        await context.resume();

        const socket = new WebSocket(createStreamUrl());
        socket.binaryType = "arraybuffer";
        socketRef.current = socket;

        socket.onopen = () => {
          if (requestId !== activeRequestRef.current) return;
          socket.send(JSON.stringify({ token: getStoredToken() }));
          socket.send(JSON.stringify({ language, sample_rate: 16000, mode }));
        };

        socket.onmessage = async (event) => {
          if (requestId !== activeRequestRef.current) return;
          let message;
          try {
            message = JSON.parse(event.data);
          } catch {
            finishWithError(requestId, "The transcription server returned an invalid response.");
            return;
          }

          if (message.type === "ready") {
            try {
              const source = context.createMediaStreamSource(stream);
              const gain = context.createGain();
              const resamplePhase = { current: 0 };
              gain.gain.value = 0;
              const processor = await createAudioCaptureNode(
                context,
                (input) => {
                  if (!activeRef.current || socket.readyState !== WebSocket.OPEN) return;
                  const pcm = convertToPcm16(input, context.sampleRate, resamplePhase);
                  if (pcm.length) socket.send(pcm.buffer);
                },
                () => flushResolverRef.current?.(true)
              );
              source.connect(processor);
              processor.connect(gain);
              gain.connect(context.destination);
              sourceRef.current = source;
              processorRef.current = processor;
              gainRef.current = gain;
              setIsTranscribing(false);
              setIsListening(true);
              await refreshMicrophones();
            } catch (error) {
              finishWithError(requestId, error.message || "Could not initialize live audio capture.");
            }
            return;
          }

          if (message.type === "partial") {
            setTranscript(message.text || "");
            return;
          }

          if (message.type === "final") {
            completedRef.current = true;
            activeRef.current = false;
            releaseAudio();
            setIsListening(false);
            setIsTranscribing(false);
            const text = (message.text || "").trim();
            setTranscript(text);
            if (!text) {
              setVoiceError(message.message || "No speech was recognized. Try again in a quieter environment.");
            } else {
              setVoiceError("");
              onFinalRef.current?.(text);
            }
            socketRef.current = null;
            if (socket.readyState < WebSocket.CLOSING) socket.close();
            return;
          }

          if (message.type === "error") {
            finishWithError(requestId, message.message || "Local transcription failed.");
          }
        };

        socket.onerror = () => {
          finishWithError(
            requestId,
            "Could not connect to SHARQI's live transcription service. Check the backend connection and try again."
          );
        };
        socket.onclose = () => {
          if (!completedRef.current && requestId === activeRequestRef.current) {
            finishWithError(requestId, "The transcription connection closed before a result was received.");
          }
        };
      } catch (error) {
        finishWithError(requestId, microphoneErrorMessage(error));
      }
    },
    [
      finishWithError,
      refreshMicrophones,
      releaseAudio,
      selectedDeviceId,
      voiceInputSupported,
      liveTranscriptionSupported,
    ]
  );

  const stopListening = useCallback(async () => {
    if (!activeRef.current) return;
    setIsListening(false);
    setIsTranscribing(true);
    const recorder = recorderRef.current;
    if (recorder) {
      try {
        recorder.stop();
      } catch (error) {
        finishWithError(
          activeRequestRef.current,
          error.message || "Could not finish recording. Please try again."
        );
      }
      return;
    }
    const requestId = activeRequestRef.current;
    const flushed = await flushAudioWorklet();
    if (requestId !== activeRequestRef.current) return;
    if (!flushed) {
      finishWithError(requestId, "Could not finish processing the last microphone audio frame. Please try again.");
      return;
    }
    releaseAudio();
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      if (socket && socket.readyState === WebSocket.CONNECTING) {
        setVoiceError("Transcription is still connecting. Wait for Listening status before stopping.");
        setIsTranscribing(false);
      } else {
        finishWithError(activeRequestRef.current, "The transcription connection is unavailable.");
      }
      return;
    }
    socket.send(JSON.stringify({ type: "stop" }));
  }, [finishWithError, flushAudioWorklet, releaseAudio]);

  const cancelListening = useCallback(() => {
    activeRequestRef.current += 1;
    activeRef.current = false;
    completedRef.current = true;
    releaseAudio();
    const socket = socketRef.current;
    socketRef.current = null;
    if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
    setIsListening(false);
    setIsTranscribing(false);
    setTranscript("");
    setVoiceError("");
  }, [releaseAudio]);

  const clearTranscript = useCallback(() => {
    setTranscript("");
    setVoiceError("");
  }, []);

  const stopSpeaking = useCallback(() => {
    if (speechSynthesisSupported) window.speechSynthesis.cancel();
    setIsSpeaking(false);
  }, [speechSynthesisSupported]);

  const speak = useCallback(
    (text, rate = 1.0, onEnd, onError) => {
      if (!speechSynthesisSupported || !text) return false;
      const clean = stripMarkdownForSpeech(text);
      if (!clean) return false;

      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(clean);
      utterance.rate = rate;
      utterance.pitch = 1.0;
      utterance.onstart = () => setIsSpeaking(true);
      utterance.onend = () => {
        setIsSpeaking(false);
        onEnd?.();
      };
      utterance.onerror = () => {
        setIsSpeaking(false);
        onError?.();
      };
      window.speechSynthesis.speak(utterance);
      return true;
    },
    [speechSynthesisSupported]
  );

  useEffect(() => {
    const handleDeviceChange = () => refreshMicrophones();
    navigator.mediaDevices?.addEventListener?.("devicechange", handleDeviceChange);
    return () => {
      navigator.mediaDevices?.removeEventListener?.("devicechange", handleDeviceChange);
    };
  }, [refreshMicrophones]);

  useEffect(() => {
    return () => {
      activeRequestRef.current += 1;
      activeRef.current = false;
      releaseAudio();
      const socket = socketRef.current;
      socketRef.current = null;
      if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
      if (speechSynthesisSupported) window.speechSynthesis.cancel();
    };
  }, [releaseAudio, speechSynthesisSupported]);

  return {
    voiceInputSupported,
    recognitionSupported: voiceInputSupported,
    speechSynthesisSupported,
    isListening,
    isTranscribing,
    isSpeaking,
    transcript,
    voiceError,
    setVoiceError,
    microphones,
    selectedDeviceId,
    setSelectedDeviceId,
    refreshMicrophones,
    clearTranscript,
    startListening,
    stopListening,
    cancelListening,
    speak,
    stopSpeaking,
  };
}
