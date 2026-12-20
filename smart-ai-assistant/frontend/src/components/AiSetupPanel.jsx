import { useState } from "react";
import { CheckCircle2, ExternalLink, KeyRound, Loader2 } from "lucide-react";
import { aiApi } from "../services/api";

const PROVIDERS = [
  {
    id: "local",
    name: "Built-in Agent",
    badge: "No API Key",
    defaultModel: "smart-local-agent",
    requiresKey: false,
    hint: "Built-in personal assistant for tasks, reminders, and schedules. Works immediately with zero setup.",
  },
  {
    id: "gemini",
    name: "Google Gemini",
    badge: "Free Tier",
    defaultModel: "gemini-3.8-flash",
    requiresKey: true,
    keyPlaceholder: "AIza...",
    keyUrl: "https://aistudio.google.com/apikey",
    keyUrlLabel: "Get a free Gemini key",
    hint: "Free tier available at Google AI Studio (no credit card required).",
  },
  {
    id: "groq",
    name: "Groq",
    badge: "Free Tier",
    defaultModel: "llama-3.3-70b-versatile",
    requiresKey: true,
    keyPlaceholder: "gsk_...",
    keyUrl: "https://console.groq.com/keys",
    keyUrlLabel: "Get a free Groq key",
    hint: "Fast free-tier inference for Llama 3.3 70B with tool calling.",
  },
  {
    id: "ollama",
    name: "Ollama (Local)",
    badge: "No API Key",
    defaultModel: "llama3.2:3b",
    requiresKey: false,
    defaultBaseUrl: "http://127.0.0.1:11434/v1",
    hint: "Runs locally on your PC with zero API key. Install Ollama and run: ollama pull llama3.2:3b",
  },
  {
    id: "openai",
    name: "OpenAI",
    badge: "Paid API",
    defaultModel: "gpt-4o-mini",
    requiresKey: true,
    keyPlaceholder: "sk-proj-...",
    keyUrl: "https://platform.openai.com/api-keys",
    keyUrlLabel: "OpenAI API keys",
    hint: "Requires a funded OpenAI API account.",
  },
];

export default function AiSetupPanel({ aiStatus, onConfigured, compact = false }) {
  const initialProvider =
    PROVIDERS.find((p) => p.id === aiStatus?.provider)?.id || "local";
  const [provider, setProvider] = useState(initialProvider);
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:11434/v1");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState(null);

  const selected = PROVIDERS.find((p) => p.id === provider) || PROVIDERS[0];

  const handleSelectProvider = (nextId) => {
    setProvider(nextId);
    setApiKey("");
    setModel("");
    setFeedback(null);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    try {
      const payload = {
        provider,
        model: model.trim() || selected.defaultModel,
      };
      if (selected.requiresKey && apiKey.trim()) {
        payload.api_key = apiKey.trim();
      }
      if (provider === "ollama" && baseUrl.trim()) {
        payload.base_url = baseUrl.trim();
      }
      const nextStatus = await aiApi.configure(payload);
      setApiKey("");
      if (onConfigured) {
        onConfigured(nextStatus);
      }
      setFeedback({
        ok: nextStatus.configured,
        message: nextStatus.message,
      });
    } catch (err) {
      setFeedback({
        ok: false,
        message: err.message || "Failed to save AI configuration.",
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className={compact ? "space-y-3 mt-3" : "space-y-4 mt-4"}>
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
        {PROVIDERS.map((p) => {
          const active = p.id === provider;
          return (
            <button
              key={p.id}
              type="button"
              onClick={() => handleSelectProvider(p.id)}
              className={`text-left px-3 py-2 rounded-xl border text-xs transition-all ${
                active
                  ? "bg-blue-600/15 border-blue-500 text-blue-600 dark:text-blue-300 font-semibold"
                  : "bg-white/60 dark:bg-navy-900/70 border-slate-200 dark:border-navy-700 text-slate-700 dark:text-slate-300 hover:border-blue-500/40"
              }`}
            >
              <div className="truncate">{p.name}</div>
              <div className="text-[10px] opacity-75 font-normal">{p.badge}</div>
            </button>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600 dark:text-slate-300">
        <span>{selected.hint}</span>
        {selected.keyUrl && (
          <a
            href={selected.keyUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 font-semibold text-blue-600 dark:text-blue-400 hover:underline"
          >
            {selected.keyUrlLabel}
            <ExternalLink className="w-3 h-3" />
          </a>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        {selected.requiresKey ? (
          <div>
            <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-300 mb-1">
              {selected.name} API Key
            </label>
            <div className="relative">
              <KeyRound className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={selected.keyPlaceholder}
                className="w-full pl-8 pr-3 py-2 rounded-xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-700 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>
        ) : provider === "ollama" ? (
          <div>
            <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-300 mb-1">
              Ollama Endpoint URL
            </label>
            <input
              type="text"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder={selected.defaultBaseUrl}
              className="w-full px-3 py-2 rounded-xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-700 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        ) : null}

        {provider !== "local" && (
          <div>
            <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-300 mb-1">
              Model
            </label>
            <input
              type="text"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder={selected.defaultModel}
              className="w-full px-3 py-2 rounded-xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-700 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={saving || (selected.requiresKey && !apiKey.trim() && aiStatus?.provider !== provider)}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-xs font-semibold transition-colors"
        >
          {saving ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Verifying...
            </>
          ) : (
            <>
              <CheckCircle2 className="w-3.5 h-3.5" />
              Save &amp; Verify Connection
            </>
          )}
        </button>

        {feedback && (
          <span
            className={`text-xs ${
              feedback.ok
                ? "text-emerald-600 dark:text-emerald-400"
                : "text-rose-600 dark:text-rose-400"
            }`}
          >
            {feedback.message}
          </span>
        )}
      </div>
    </form>
  );
}
