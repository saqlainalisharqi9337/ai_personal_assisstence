import { useCallback, useEffect, useState } from "react";
import { Bell, BellRing, Check, Edit3, Plus, Trash2 } from "lucide-react";
import ReminderModal from "../components/ReminderModal";
import { useNotifications } from "../context/NotificationContext";
import { remindersApi } from "../services/api";
import { formatDisplayDateTime, formatRelativeTime } from "../utils/dateUtils";

export default function RemindersPage() {
  const {
    dataVersion,
    bumpDataVersion,
    pushToast,
    browserPermission,
    requestBrowserPermission,
    soundEnabled,
    setSoundEnabled,
    playReminderSound,
    voiceAnnouncementsEnabled,
    setVoiceAnnouncementsEnabled,
  } = useNotifications();

  const [reminders, setReminders] = useState([]);
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingReminder, setEditingReminder] = useState(null);

  const loadReminders = useCallback(async () => {
    try {
      const list = await remindersApi.list(filter);
      setReminders(list);
    } catch (err) {
      pushToast({ type: "error", title: "Failed to load reminders", message: err.message });
    } finally {
      setLoading(false);
    }
  }, [filter, pushToast]);

  useEffect(() => {
    loadReminders();
  }, [loadReminders, dataVersion]);

  const handleSave = async (payload) => {
    if (editingReminder) {
      await remindersApi.update(editingReminder.id, payload);
      pushToast({ title: "Reminder updated", message: payload.title });
    } else {
      await remindersApi.create(payload);
      pushToast({ title: "Reminder scheduled", message: payload.title });
    }
    bumpDataVersion();
  };

  const handleMarkDelivered = async (rem) => {
    try {
      await remindersApi.deliver(rem.id);
      pushToast({ title: "Marked as delivered", message: rem.title });
      bumpDataVersion();
    } catch (err) {
      pushToast({ type: "error", title: "Update failed", message: err.message });
    }
  };

  const handleSnooze = async (rem) => {
    try {
      await remindersApi.snooze(rem.id, 10);
      pushToast({ title: "Reminder snoozed", message: `${rem.title} — 10 minutes` });
      bumpDataVersion();
    } catch (err) {
      pushToast({ type: "error", title: "Snooze failed", message: err.message });
    }
  };

  const handleComplete = async (rem) => {
    try {
      await remindersApi.complete(rem.id);
      pushToast({ title: "Reminder completed", message: rem.title });
      bumpDataVersion();
    } catch (err) {
      pushToast({ type: "error", title: "Update failed", message: err.message });
    }
  };

  const handleDelete = async (rem) => {
    try {
      await remindersApi.remove(rem.id);
      pushToast({ title: "Reminder deleted", message: rem.title });
      bumpDataVersion();
    } catch (err) {
      pushToast({ type: "error", title: "Delete failed", message: err.message });
    }
  };

  return (
    <div className="space-y-6">
      {/* Browser Notification Permission & Actions */}
      <div className="rounded-2xl p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="p-2.5 rounded-xl bg-blue-500/15 text-blue-500 shrink-0">
            <BellRing className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-white">
              Background Reminder Scheduler Active
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Reminders persist in SQLite and trigger real-time in-app & browser notifications
              when due.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {browserPermission !== "granted" && browserPermission !== "unsupported" && (
            <button
              type="button"
              onClick={requestBrowserPermission}
              className="px-3.5 py-2 rounded-xl bg-slate-100 dark:bg-navy-850 hover:bg-slate-200 dark:hover:bg-navy-800 border border-slate-200 dark:border-navy-700 text-xs font-semibold text-slate-700 dark:text-slate-200 transition-colors"
            >
              Enable Browser Alerts
            </button>
          )}
          <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <input
              type="checkbox"
              checked={soundEnabled}
              onChange={(e) => setSoundEnabled(e.target.checked)}
            />
            Sound
          </label>
          <button
            type="button"
            disabled={!soundEnabled}
            onClick={() => playReminderSound().catch(() => {})}
            className="px-3 py-1.5 rounded-lg bg-slate-100 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-xs font-semibold text-slate-700 dark:text-slate-200 disabled:opacity-50"
          >
            Test Alarm
          </button>
          <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <input
              type="checkbox"
              checked={voiceAnnouncementsEnabled}
              onChange={(e) => setVoiceAnnouncementsEnabled(e.target.checked)}
            />
            Voice
          </label>
          <button
            type="button"
            onClick={() => {
              setEditingReminder(null);
              setModalOpen(true);
            }}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold shadow-sm transition-colors"
          >
            <Plus className="w-4 h-4" />
            New Reminder
          </button>
        </div>
      </div>

      {/* Filter pills */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: "all", label: "All Reminders" },
          { id: "pending", label: "Upcoming" },
          { id: "delivered", label: "Delivered" },
          { id: "completed", label: "Completed" },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setFilter(tab.id)}
            className={`px-4 py-2 rounded-xl text-xs font-semibold transition-all ${
              filter === tab.id
                ? "bg-blue-600 text-white shadow-sm"
                : "bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 text-slate-600 dark:text-slate-300 hover:border-blue-500/40"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Reminders list */}
      <div className="space-y-3">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">Loading reminders...</div>
        ) : reminders.length === 0 ? (
          <div className="rounded-2xl p-12 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 text-center space-y-2">
            <Bell className="w-8 h-8 text-slate-400 mx-auto" />
            <p className="text-sm text-slate-500 dark:text-slate-400">No reminders found.</p>
          </div>
        ) : (
          reminders.map((rem) => {
            const delivered = rem.status === "delivered";
            const completed = rem.status === "completed";
            return (
              <div
                key={rem.id}
                className="rounded-2xl p-4 sm:p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 flex flex-col sm:flex-row sm:items-center justify-between gap-4 shadow-sm"
              >
                <div className="flex items-start gap-3.5 min-w-0">
                  <div
                    className={`p-2.5 rounded-xl shrink-0 ${
                      completed
                        ? "bg-emerald-500/15 text-emerald-500"
                        : delivered
                        ? "bg-emerald-500/15 text-emerald-500"
                        : "bg-blue-500/15 text-blue-500"
                    }`}
                  >
                    <Bell className="w-5 h-5" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h4 className="text-sm sm:text-base font-semibold text-slate-900 dark:text-white">
                        {rem.title}
                      </h4>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-medium capitalize ${
                          completed || delivered
                            ? "bg-emerald-500/15 text-emerald-500"
                            : "bg-blue-500/15 text-blue-500"
                        }`}
                      >
                        {rem.status}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                      Scheduled for {formatDisplayDateTime(rem.remind_at)} (
                      {formatRelativeTime(rem.remind_at)})
                    </p>
                    {rem.recurrence_rule !== "none" && (
                      <p className="text-xs text-indigo-500 dark:text-indigo-300 mt-1">
                        Repeats {rem.recurrence_rule === "custom"
                          ? `every ${rem.recurrence_interval_days} days`
                          : rem.recurrence_rule}
                        {" · "}{rem.timezone_name}
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2 self-end sm:self-center shrink-0">
                  {!delivered && !completed && (
                    <button
                      type="button"
                      onClick={() => handleMarkDelivered(rem)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 hover:bg-emerald-500/25 text-xs font-semibold transition-colors"
                    >
                      <Check className="w-3.5 h-3.5" />
                      Mark Delivered
                    </button>
                  )}
                  {delivered && (
                    <button
                      type="button"
                      onClick={() => handleSnooze(rem)}
                      className="px-3 py-1.5 rounded-xl bg-amber-500/15 text-amber-600 dark:text-amber-300 hover:bg-amber-500/25 text-xs font-semibold"
                    >
                      Snooze 10 min
                    </button>
                  )}
                  {!completed && (
                    <button
                      type="button"
                      onClick={() => handleComplete(rem)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 hover:bg-emerald-500/25 text-xs font-semibold"
                    >
                      <Check className="w-3.5 h-3.5" />
                      Complete
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setEditingReminder(rem);
                      setModalOpen(true);
                    }}
                    className="p-2 rounded-xl bg-slate-100 dark:bg-navy-850 text-slate-600 dark:text-slate-300 hover:text-blue-500"
                    aria-label="Edit reminder"
                  >
                    <Edit3 className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(rem)}
                    className="p-2 rounded-xl bg-slate-100 dark:bg-navy-850 text-slate-600 dark:text-slate-300 hover:text-rose-500"
                    aria-label="Delete reminder"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <ReminderModal
        open={modalOpen}
        reminder={editingReminder}
        onClose={() => setModalOpen(false)}
        onSave={handleSave}
      />
    </div>
  );
}
