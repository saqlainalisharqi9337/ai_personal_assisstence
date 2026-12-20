import { useEffect, useState } from "react";
import { Bell, Bot, Moon, Shield, Sun, User, Volume2 } from "lucide-react";
import AiSetupPanel from "../components/AiSetupPanel";
import { useAuth } from "../context/AuthContext";
import { useNotifications } from "../context/NotificationContext";
import { useTheme } from "../context/ThemeContext";
import { aiApi, authApi } from "../services/api";

export default function SettingsPage() {
  const { user, setUser } = useAuth();
  const { theme, toggleTheme, autoSpeak, setAutoSpeak } = useTheme();
  const { browserPermission, requestBrowserPermission, pushToast } = useNotifications();

  const [name, setName] = useState(user?.name || "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);
  const [aiStatus, setAiStatus] = useState(null);

  useEffect(() => {
    setName(user?.name || "");
  }, [user]);

  useEffect(() => {
    aiApi.status().then(setAiStatus).catch(() => {});
  }, []);

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      const payload = { name: name.trim() };
      if (newPassword) {
        payload.current_password = currentPassword;
        payload.new_password = newPassword;
      }
      const updated = await authApi.updateProfile(payload);
      setUser(updated);
      setCurrentPassword("");
      setNewPassword("");
      pushToast({ title: "Settings saved", message: "Your profile has been updated." });
    } catch (err) {
      pushToast({ type: "error", title: "Update failed", message: err.message });
    } finally {
      setSavingProfile(false);
    }
  };

  return (
    <div className="max-w-3xl space-y-6">
      {/* Profile & Security */}
      <form
        onSubmit={handleSaveProfile}
        className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm space-y-5"
      >
        <div className="flex items-center gap-2.5">
          <User className="w-5 h-5 text-blue-500" />
          <h2 className="text-base font-bold text-slate-900 dark:text-white">
            Profile & Account Security
          </h2>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1.5">
              Display Name
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              minLength={2}
              required
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1.5">
              Email Address
            </label>
            <input
              type="email"
              value={user?.email || ""}
              disabled
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-100 dark:bg-navy-950 border border-slate-200 dark:border-navy-800 text-sm text-slate-500 cursor-not-allowed"
            />
          </div>
        </div>

        <div className="pt-3 border-t border-slate-200 dark:border-navy-800 space-y-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-600 dark:text-slate-300">
            <Shield className="w-4 h-4 text-blue-500" />
            Change Password (Optional)
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <input
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              placeholder="Current password"
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="New password (min 6 chars)"
              minLength={6}
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={savingProfile}
            className="px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold disabled:opacity-50 transition-colors"
          >
            {savingProfile ? "Saving..." : "Save Changes"}
          </button>
        </div>
      </form>

      {/* Preferences */}
      <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm space-y-4">
        <h3 className="text-base font-bold text-slate-900 dark:text-white">Preferences</h3>

        <div className="flex items-center justify-between py-2">
          <div className="flex items-center gap-3">
            {theme === "dark" ? (
              <Moon className="w-5 h-5 text-blue-400" />
            ) : (
              <Sun className="w-5 h-5 text-amber-500" />
            )}
            <div>
              <p className="text-sm font-medium text-slate-900 dark:text-white">
                Appearance Theme
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Currently using {theme === "dark" ? "Dark Navy" : "Light"} theme
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={toggleTheme}
            className="px-4 py-2 rounded-xl bg-slate-100 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-xs font-semibold text-slate-700 dark:text-slate-200"
          >
            Switch to {theme === "dark" ? "Light" : "Dark"}
          </button>
        </div>

        <div className="flex items-center justify-between py-2 border-t border-slate-200 dark:border-navy-800">
          <div className="flex items-center gap-3">
            <Volume2 className="w-5 h-5 text-indigo-400" />
            <div>
              <p className="text-sm font-medium text-slate-900 dark:text-white">
                Auto-Speak AI Chat Responses
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Automatically read assistant replies aloud via Text-to-Speech
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setAutoSpeak(!autoSpeak)}
            className={`px-4 py-2 rounded-xl text-xs font-semibold transition-colors ${
              autoSpeak
                ? "bg-blue-600 text-white"
                : "bg-slate-100 dark:bg-navy-850 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-navy-700"
            }`}
          >
            {autoSpeak ? "Enabled" : "Disabled"}
          </button>
        </div>

        <div className="flex items-center justify-between py-2 border-t border-slate-200 dark:border-navy-800">
          <div className="flex items-center gap-3">
            <Bell className="w-5 h-5 text-emerald-500" />
            <div>
              <p className="text-sm font-medium text-slate-900 dark:text-white">
                Browser Reminder Notifications
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Permission status: <span className="capitalize">{browserPermission}</span>
              </p>
            </div>
          </div>
          {browserPermission !== "granted" && browserPermission !== "unsupported" && (
            <button
              type="button"
              onClick={requestBrowserPermission}
              className="px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold"
            >
              Allow Notifications
            </button>
          )}
        </div>
      </div>

      {/* AI Engine Status */}
      <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm space-y-3">
        <div className="flex items-center gap-2.5">
          <Bot className="w-5 h-5 text-blue-500" />
          <h3 className="text-base font-bold text-slate-900 dark:text-white">
            AI Engine Status
          </h3>
        </div>
        {aiStatus ? (
          <div className="text-xs space-y-1.5 text-slate-600 dark:text-slate-300">
            <p>
              Status:{" "}
              <span
                className={`font-semibold ${
                  aiStatus.configured ? "text-emerald-500" : "text-amber-500"
                }`}
              >
                {aiStatus.configured ? "Configured & Ready" : "Not Connected"}
              </span>
            </p>
            <p>
              Provider: <span className="font-semibold">{aiStatus.provider_label || aiStatus.provider}</span> • Model:{" "}
              <code className="text-blue-500">{aiStatus.model}</code>
            </p>
            <p className="text-slate-500 dark:text-slate-400">{aiStatus.message}</p>
            <div className="pt-2 border-t border-slate-200 dark:border-navy-800">
              <AiSetupPanel aiStatus={aiStatus} onConfigured={setAiStatus} />
            </div>
          </div>
        ) : (
          <p className="text-xs text-slate-400">Checking AI configuration...</p>
        )}
      </div>
    </div>
  );
}
