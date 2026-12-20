import { Menu, Mic, Moon, Sun } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

const PAGE_TITLES = {
  dashboard: "Dashboard",
  chat: "AI Chat Assistant",
  tasks: "My Tasks",
  reminders: "Reminders",
  calendar: "Calendar & Daily Planner",
  analytics: "Productivity Analytics",
  settings: "Settings",
};

export default function Topbar({
  activePage,
  onOpenMobileMenu,
  onOpenVoice,
  wakeEnabled,
  wakeListening,
}) {
  const { user } = useAuth();
  const { theme, toggleTheme } = useTheme();

  const initials = (user?.name || "U")
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <header className="sticky top-0 z-30 h-16 bg-white/80 dark:bg-navy-900/80 backdrop-blur-xl border-b border-slate-200/80 dark:border-navy-800/80 shadow-sm shadow-slate-900/[0.03] dark:shadow-black/10 px-4 sm:px-6 flex items-center justify-between gap-4">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="lg:hidden p-2 rounded-xl text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-navy-800"
          aria-label="Open menu"
        >
          <Menu className="w-5 h-5" />
        </button>
        <h1 className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white truncate">
          {PAGE_TITLES[activePage] || "Smart AI Assistant"}
        </h1>
      </div>

      <div className="flex items-center gap-2.5">
        <button
          type="button"
          onClick={onOpenVoice}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white text-xs sm:text-sm font-medium shadow-md shadow-blue-500/20 transition-all"
          title="Open Voice Command Assistant"
        >
          <Mic className="w-4 h-4" />
          <span className="hidden sm:inline">Voice Command</span>
        </button>
        <span
          className={`hidden sm:inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium border ${
            wakeListening
              ? "text-emerald-600 dark:text-emerald-300 bg-emerald-500/10 border-emerald-500/20"
              : "text-slate-500 dark:text-slate-400 bg-slate-100/80 dark:bg-navy-800/70 border-slate-200 dark:border-navy-700"
          }`}
          title={wakeEnabled ? (wakeListening ? "Listening for Hi" : "Wake word enabled, microphone inactive") : "Wake word disabled"}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              wakeListening ? "bg-emerald-500 animate-pulse" : "bg-slate-400"
            }`}
          />
          {wakeEnabled ? "Wake on" : "Wake off"}
        </span>

        <button
          type="button"
          onClick={toggleTheme}
          className="p-2.5 rounded-xl bg-slate-100 dark:bg-navy-800 text-slate-600 dark:text-slate-300 hover:text-blue-600 dark:hover:text-blue-400 transition-colors"
          aria-label="Toggle light or dark theme"
          title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
        >
          {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </button>

        <div className="flex items-center gap-2.5 pl-2 border-l border-slate-200 dark:border-navy-800">
          <div className="w-9 h-9 rounded-xl bg-blue-600/15 text-blue-600 dark:text-blue-400 font-bold text-xs flex items-center justify-center border border-blue-500/25">
            {initials}
          </div>
          <div className="hidden md:block text-left leading-tight">
            <p className="text-xs font-semibold text-slate-900 dark:text-white truncate max-w-[120px]">
              {user?.name}
            </p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate max-w-[120px]">
              {user?.email}
            </p>
          </div>
        </div>
      </div>
    </header>
  );
}
