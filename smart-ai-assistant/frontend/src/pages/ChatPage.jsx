import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Eraser,
  History,
  Loader2,
  MessageSquarePlus,
  Mic,
  MicOff,
  Send,
  Sparkles,
  Trash2,
  User as UserIcon,
  Volume2,
  VolumeX,
  Wrench,
  X,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useNotifications } from "../context/NotificationContext";
import { useTheme } from "../context/ThemeContext";
import AiSetupPanel from "../components/AiSetupPanel";
import { useVoice } from "../hooks/useVoice";
import { aiApi } from "../services/api";
import {
  formatDisplayTime,
  getLocalIsoTimestamp,
  getTimezoneName,
  getTimezoneOffsetMinutes,
} from "../utils/dateUtils";

const SUGGESTED_PROMPTS = [
  "What can you help me with?",
  "Give me a productive schedule for today.",
  "What tasks do I have pending?",
  "Add a task to complete my AI assignment tomorrow.",
  "Remind me to study Python at 9 PM.",
  "Explain machine learning simply.",
];

export default function ChatPage() {
  const { bumpDataVersion, pushToast } = useNotifications();
  const { autoSpeak, setAutoSpeak } = useTheme();

  const [aiStatus, setAiStatus] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [loadingConv, setLoadingConv] = useState(false);
  const [error, setError] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);

  const bottomRef = useRef(null);

  const loadConversations = useCallback(async () => {
    try {
      const list = await aiApi.listConversations();
      setConversations(list);
      return list;
    } catch {
      return [];
    }
  }, []);

  const selectConversation = useCallback(async (convId) => {
    if (!convId) {
      setActiveConvId(null);
      setMessages([]);
      return;
    }
    setLoadingConv(true);
    setError("");
    try {
      const detail = await aiApi.getConversation(convId);
      setActiveConvId(detail.id);
      setMessages(detail.messages || []);
      setHistoryOpen(false);
    } catch (err) {
      setError(err.message || "Could not load conversation.");
    } finally {
      setLoadingConv(false);
    }
  }, []);

  useEffect(() => {
    aiApi.status().then(setAiStatus).catch(() => {});
    loadConversations().then((list) => {
      if (list.length > 0) {
        selectConversation(list[0].id);
      }
    });
  }, [loadConversations, selectConversation]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const sendMessage = async (textOverride) => {
    const content = (textOverride ?? input).trim();
    if (!content || sending) return;

    setError("");
    setSending(true);
    if (!textOverride) setInput("");

    // Optimistic preview bubble
    const tempId = `temp-${Date.now()}`;
    const optimisticUser = {
      id: tempId,
      role: "user",
      content,
      created_at: new Date().toISOString(),
      tool_executions: [],
    };
    setMessages((prev) => [...prev, optimisticUser]);

    try {
      const res = await aiApi.chat({
        message: content,
        conversation_id: activeConvId,
        timezone_offset_minutes: getTimezoneOffsetMinutes(),
        timezone_name: getTimezoneName(),
        local_time_iso: getLocalIsoTimestamp(),
      });

      setActiveConvId(res.conversation_id);
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== tempId),
        res.user_message,
        res.assistant_message,
      ]);

      await loadConversations();

      if (res.tool_executions?.length > 0) {
        bumpDataVersion();
      }
      if (autoSpeak) {
        speak(res.assistant_message.content);
      }
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempId));
      if (!textOverride) setInput(content);
      const msg = err.message || "Failed to send message.";
      setError(msg);
      pushToast({ type: "error", title: "AI Chat Error", message: msg });
    } finally {
      setSending(false);
    }
  };

  const {
    recognitionSupported,
    speechSynthesisSupported,
    isListening,
    isTranscribing,
    isSpeaking,
    voiceError,
    startListening,
    stopListening,
    speak,
    stopSpeaking,
  } = useVoice({
    onFinalTranscript: (finalText) => {
      sendMessage(finalText);
    },
  });

  const handleNewConversation = async () => {
    setError("");
    try {
      const created = await aiApi.createConversation();
      setConversations((prev) => [created, ...prev]);
      setActiveConvId(created.id);
      setMessages([]);
      setHistoryOpen(false);
    } catch (err) {
      pushToast({ type: "error", title: "Error", message: err.message });
    }
  };

  const handleClearConversation = async () => {
    if (!activeConvId) {
      setMessages([]);
      return;
    }
    try {
      await aiApi.clearConversation(activeConvId);
      setMessages([]);
      await loadConversations();
      pushToast({ title: "Conversation cleared", message: "Messages removed." });
    } catch (err) {
      pushToast({ type: "error", title: "Clear failed", message: err.message });
    }
  };

  const handleDeleteConversation = async (convId, e) => {
    e.stopPropagation();
    try {
      await aiApi.deleteConversation(convId);
      const next = conversations.filter((c) => c.id !== convId);
      setConversations(next);
      if (activeConvId === convId) {
        if (next.length > 0) {
          selectConversation(next[0].id);
        } else {
          setActiveConvId(null);
          setMessages([]);
        }
      }
    } catch (err) {
      pushToast({ type: "error", title: "Delete failed", message: err.message });
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  return (
    <div className="h-[calc(100vh-8.5rem)] flex rounded-2xl overflow-hidden bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm relative">
      {/* Conversations sidebar */}
      <aside
        className={`${
          historyOpen ? "flex absolute inset-y-0 left-0 z-20 w-72 shadow-2xl" : "hidden"
        } md:flex md:static md:w-72 flex-col bg-slate-50 dark:bg-navy-950/70 border-r border-slate-200 dark:border-navy-800 shrink-0`}
      >
        <div className="p-3.5 border-b border-slate-200 dark:border-navy-800 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={handleNewConversation}
            className="flex-1 inline-flex items-center justify-center gap-2 px-3.5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold shadow-sm transition-colors"
          >
            <MessageSquarePlus className="w-4 h-4" />
            New Chat
          </button>
          <button
            type="button"
            onClick={() => setHistoryOpen(false)}
            className="md:hidden p-2 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-white"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-2.5 space-y-1">
          {conversations.length === 0 ? (
            <p className="text-xs text-slate-400 text-center py-8 px-3">
              No saved conversations yet. Start chatting to create one.
            </p>
          ) : (
            conversations.map((conv) => (
              <div
                key={conv.id}
                onClick={() => selectConversation(conv.id)}
                className={`group flex items-center justify-between gap-2 px-3 py-2.5 rounded-xl cursor-pointer text-xs transition-colors ${
                  activeConvId === conv.id
                    ? "bg-blue-600/15 text-blue-600 dark:text-blue-300 font-semibold border border-blue-500/25"
                    : "text-slate-600 dark:text-slate-300 hover:bg-slate-200/60 dark:hover:bg-navy-850"
                }`}
              >
                <span className="truncate flex-1">{conv.title}</span>
                <button
                  type="button"
                  onClick={(e) => handleDeleteConversation(conv.id, e)}
                  className="opacity-0 group-hover:opacity-100 p-1 rounded text-slate-400 hover:text-rose-500 transition-opacity"
                  aria-label="Delete conversation"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </aside>

      {/* Main chat pane */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Chat header */}
        <div className="h-14 px-4 sm:px-5 border-b border-slate-200 dark:border-navy-800 flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setHistoryOpen(true)}
              className="md:hidden p-2 rounded-xl bg-slate-100 dark:bg-navy-850 text-slate-600 dark:text-slate-300"
              aria-label="Toggle chat history"
            >
              <History className="w-4 h-4" />
            </button>
            <div className="w-8 h-8 rounded-xl bg-blue-500/15 text-blue-500 flex items-center justify-center shrink-0">
              <Bot className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-semibold text-slate-900 dark:text-white truncate">
                Smart AI Assistant
              </p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                {aiStatus
                  ? `${aiStatus.configured ? "Ready" : "Setup Required"} • ${aiStatus.provider_label || "AI"} (${aiStatus.model})`
                  : "Checking AI status..."}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {speechSynthesisSupported && (
              <button
                type="button"
                onClick={() => {
                  if (isSpeaking) stopSpeaking();
                  setAutoSpeak(!autoSpeak);
                }}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl text-xs font-medium border transition-colors ${
                  autoSpeak
                    ? "bg-blue-500/15 border-blue-500/40 text-blue-500"
                    : "border-slate-200 dark:border-navy-700 text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
                title="Toggle spoken AI responses"
              >
                {autoSpeak ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
                <span className="hidden sm:inline">Voice Reply</span>
              </button>
            )}

            <button
              type="button"
              onClick={handleClearConversation}
              disabled={messages.length === 0}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl text-xs font-medium border border-slate-200 dark:border-navy-700 text-slate-500 dark:text-slate-400 hover:text-rose-500 disabled:opacity-40 transition-colors"
              title="Clear conversation messages"
            >
              <Eraser className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Clear</span>
            </button>
          </div>
        </div>

        {/* Unconfigured AI provider warning + quick setup */}
        {aiStatus && !aiStatus.configured && (
          <div className="mx-4 mt-3 p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-800 dark:text-amber-200">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-500" />
              <div className="min-w-0 flex-1">
                <p className="font-semibold">AI Provider Setup Required</p>
                <p className="opacity-90 mt-0.5">
                  {aiStatus.message}
                </p>
                <AiSetupPanel
                  aiStatus={aiStatus}
                  onConfigured={(nextStatus) => {
                    setAiStatus(nextStatus);
                    if (nextStatus.configured) {
                      setError("");
                    }
                  }}
                  compact
                />
              </div>
            </div>
          </div>
        )}

        {/* Messages area */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-5">
          {loadingConv ? (
            <div className="h-full flex items-center justify-center text-slate-400 gap-2 text-sm">
              <Loader2 className="w-5 h-5 animate-spin" /> Loading conversation...
            </div>
          ) : messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center max-w-xl mx-auto space-y-6 py-6">
              <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-blue-500 to-indigo-600 text-white flex items-center justify-center shadow-glow">
                <Sparkles className="w-7 h-7" />
              </div>
              <div className="space-y-1.5">
                <h3 className="text-xl font-bold text-slate-900 dark:text-white">
                  How can I help you today?
                </h3>
                <p className="text-sm text-slate-500 dark:text-slate-400">
                  Ask questions, manage tasks, schedule reminders, or plan your day using natural
                  language or voice commands.
                </p>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 w-full">
                {SUGGESTED_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => sendMessage(prompt)}
                    className="text-left p-3 rounded-xl bg-slate-50 dark:bg-navy-850 hover:bg-blue-500/10 border border-slate-200 dark:border-navy-700/80 hover:border-blue-500/40 text-xs font-medium text-slate-700 dark:text-slate-200 transition-all"
                  >
                    &ldquo;{prompt}&rdquo;
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => {
              const isUser = msg.role === "user";
              return (
                <div
                  key={msg.id}
                  className={`flex items-start gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                >
                  {!isUser && (
                    <div className="w-8 h-8 rounded-xl bg-blue-600/15 text-blue-500 flex items-center justify-center shrink-0 mt-1">
                      <Bot className="w-4 h-4" />
                    </div>
                  )}

                  <div
                    className={`max-w-[85%] sm:max-w-[75%] rounded-2xl px-4 py-3 text-sm shadow-sm ${
                      isUser
                        ? "bg-gradient-to-r from-blue-600 to-indigo-600 text-white rounded-tr-sm"
                        : "bg-slate-100 dark:bg-navy-850 text-slate-800 dark:text-slate-100 border border-slate-200 dark:border-navy-700/80 rounded-tl-sm"
                    }`}
                  >
                    {/* Verified backend tool executions */}
                    {!isUser && msg.tool_executions?.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 mb-2.5 pb-2 border-b border-slate-200/70 dark:border-navy-700">
                        {msg.tool_executions.map((tool, i) => (
                          <span
                            key={i}
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium ${
                              tool.success
                                ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                                : "bg-rose-500/15 text-rose-500"
                            }`}
                          >
                            {tool.success ? (
                              <CheckCircle2 className="w-3 h-3" />
                            ) : (
                              <Wrench className="w-3 h-3" />
                            )}
                            {tool.tool_name}
                          </span>
                        ))}
                      </div>
                    )}

                    {isUser ? (
                      <p className="whitespace-pre-wrap">{msg.content}</p>
                    ) : (
                      <div className="markdown-body">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                      </div>
                    )}

                    <div className="mt-1.5 flex items-center justify-between gap-3">
                      <span
                        className={`text-[10px] ${
                          isUser ? "text-blue-100" : "text-slate-400"
                        }`}
                      >
                        {formatDisplayTime(msg.created_at)}
                      </span>
                      {!isUser && speechSynthesisSupported && (
                        <button
                          type="button"
                          onClick={() => speak(msg.content)}
                          className="text-[11px] text-slate-400 hover:text-blue-500 inline-flex items-center gap-1"
                          title="Read aloud"
                        >
                          <Volume2 className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                  </div>

                  {isUser && (
                    <div className="w-8 h-8 rounded-xl bg-slate-200 dark:bg-navy-800 text-slate-600 dark:text-slate-300 flex items-center justify-center shrink-0 mt-1">
                      <UserIcon className="w-4 h-4" />
                    </div>
                  )}
                </div>
              );
            })
          )}

          {/* Typing indicator */}
          {sending && (
            <div className="flex items-start gap-3">
              <div className="w-8 h-8 rounded-xl bg-blue-600/15 text-blue-500 flex items-center justify-center shrink-0">
                <Bot className="w-4 h-4" />
              </div>
              <div className="px-4 py-3 rounded-2xl rounded-tl-sm bg-slate-100 dark:bg-navy-850 border border-slate-200 dark:border-navy-700/80 flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-blue-500 animate-bounce [animation-delay:-0.3s]" />
                <span className="w-2 h-2 rounded-full bg-blue-500 animate-bounce [animation-delay:-0.15s]" />
                <span className="w-2 h-2 rounded-full bg-blue-500 animate-bounce" />
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        {/* Error / voice status */}
        {(error || voiceError || isListening || isTranscribing) && (
          <div className="px-4 pb-1">
            {isListening ? (
              <p className="text-xs text-rose-500 font-medium">
                Listening... speak naturally, then tap the mic when you're finished.
              </p>
            ) : isTranscribing ? (
              <p className="text-xs text-blue-500 font-medium">
                Transcribing your recording...
              </p>
            ) : (
              <p className="text-xs text-rose-500">{voiceError || error}</p>
            )}
          </div>
        )}

        {/* Composer */}
        <div className="p-3 sm:p-4 border-t border-slate-200 dark:border-navy-800 bg-white dark:bg-navy-900">
          <div className="flex items-end gap-2">
            <button
              type="button"
              onClick={isListening ? stopListening : startListening}
              disabled={sending || isTranscribing}
              title={
                recognitionSupported
                  ? isListening
                    ? "Stop voice input"
                    : "Speak your message"
                  : "Speech recognition unavailable in this browser"
              }
              className={`p-3 rounded-xl border transition-all shrink-0 ${
                isListening
                  ? "bg-rose-500 border-rose-500 text-white animate-pulse"
                  : "bg-slate-50 dark:bg-navy-850 border-slate-200 dark:border-navy-700 text-slate-600 dark:text-slate-300 hover:text-blue-500"
              }`}
              aria-label="Voice input"
            >
              {isTranscribing ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : isListening ? (
                <MicOff className="w-4 h-4" />
              ) : (
                <Mic className="w-4 h-4" />
              )}
            </button>

            <textarea
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask anything or tell me to add tasks, reminders, or check your schedule..."
              className="flex-1 px-4 py-2.5 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 resize-none max-h-32"
            />

            <button
              type="button"
              onClick={() => sendMessage()}
              disabled={sending || !input.trim()}
              className="p-3 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white shadow-sm transition-colors shrink-0"
              aria-label="Send message"
            >
              {sending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
