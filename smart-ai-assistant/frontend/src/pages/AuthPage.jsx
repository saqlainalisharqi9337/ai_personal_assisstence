import { useState } from "react";
import { ArrowRight, Lock, Mail, Sparkles, User } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export default function AuthPage() {
  const { login, register } = useAuth();
  const [mode, setMode] = useState("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      if (mode === "login") {
        await login(email.trim(), password);
      } else {
        await register(name.trim(), email.trim(), password);
      }
    } catch (err) {
      setError(err.message || "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-navy-950 via-navy-900 to-slate-950 p-4 text-slate-100">
      <div className="w-full max-w-4xl grid md:grid-cols-2 rounded-3xl overflow-hidden bg-navy-900/90 border border-navy-700/60 shadow-2xl">
        {/* Left brand panel */}
        <div className="p-8 sm:p-10 bg-gradient-to-br from-blue-600/25 via-navy-850 to-navy-900 flex flex-col justify-between border-b md:border-b-0 md:border-r border-navy-700/50">
          <div className="space-y-4">
            <div className="inline-flex items-center gap-3">
              <div className="w-11 h-11 rounded-2xl bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center shadow-glow">
                <Sparkles className="w-6 h-6 text-white" />
              </div>
              <div>
                <h1 className="text-xl font-bold text-white">Smart AI Assistant</h1>
                <p className="text-xs text-blue-300">Intelligent Productivity Suite</p>
              </div>
            </div>

            <h2 className="text-2xl sm:text-3xl font-bold text-white leading-snug pt-4">
              Your AI-powered workspace for tasks, reminders, and focus.
            </h2>
            <p className="text-sm text-slate-300 leading-relaxed">
              Manage daily priorities through natural language, voice commands, automated
              reminders, and live productivity analytics.
            </p>
          </div>

          <div className="mt-8 grid grid-cols-2 gap-3 text-xs">
            <div className="p-3 rounded-xl bg-navy-800/70 border border-navy-700/50">
              <p className="font-semibold text-blue-300">AI Tool Calling</p>
              <p className="text-slate-400 mt-1">Create tasks & reminders directly via chat</p>
            </div>
            <div className="p-3 rounded-xl bg-navy-800/70 border border-navy-700/50">
              <p className="font-semibold text-blue-300">Smart Scheduler</p>
              <p className="text-slate-400 mt-1">Real-time notifications & AI daily plans</p>
            </div>
          </div>
        </div>

        {/* Right form panel */}
        <div className="p-8 sm:p-10 flex flex-col justify-center">
          <div className="flex rounded-xl bg-navy-950/80 p-1 border border-navy-800 mb-6">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError("");
              }}
              className={`flex-1 py-2 rounded-lg text-sm font-semibold transition-all ${
                mode === "login"
                  ? "bg-blue-600 text-white shadow"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError("");
              }}
              className={`flex-1 py-2 rounded-lg text-sm font-semibold transition-all ${
                mode === "register"
                  ? "bg-blue-600 text-white shadow"
                  : "text-slate-400 hover:text-white"
              }`}
            >
              Create Account
            </button>
          </div>

          <h3 className="text-xl font-bold text-white mb-1">
            {mode === "login" ? "Welcome back" : "Get started"}
          </h3>
          <p className="text-xs text-slate-400 mb-6">
            {mode === "login"
              ? "Sign in to access your personalized assistant dashboard."
              : "Create your secure workspace account in seconds."}
          </p>

          {error && (
            <div className="mb-4 p-3 rounded-xl bg-rose-500/15 border border-rose-500/40 text-xs text-rose-200">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">
                  Full Name
                </label>
                <div className="relative">
                  <User className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Alex Morgan"
                    required
                    minLength={2}
                    className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-navy-850 border border-navy-700 text-sm text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Email Address
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  required
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-navy-850 border border-navy-700 text-sm text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Password
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === "register" ? "At least 6 characters" : "Enter password"}
                  required
                  minLength={mode === "register" ? 6 : 1}
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-navy-850 border border-navy-700 text-sm text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 px-4 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white text-sm font-semibold flex items-center justify-center gap-2 shadow-glow disabled:opacity-50 transition-all"
            >
              <span>
                {loading
                  ? "Please wait..."
                  : mode === "login"
                  ? "Sign In"
                  : "Create Account"}
              </span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
