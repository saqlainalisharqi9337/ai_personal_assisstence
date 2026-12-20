import { useEffect, useState } from "react";
import { X } from "lucide-react";
import {
  fromDateTimeLocalInput,
  getTimezoneName,
  toDateTimeLocalInput,
} from "../utils/dateUtils";

export default function ReminderModal({ open, reminder, onClose, onSave }) {
  const [title, setTitle] = useState("");
  const [remindAtLocal, setRemindAtLocal] = useState("");
  const [recurrenceRule, setRecurrenceRule] = useState("none");
  const [recurrenceIntervalDays, setRecurrenceIntervalDays] = useState(2);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) {
      setTitle(reminder?.title || "");
      setRecurrenceRule(reminder?.recurrence_rule || "none");
      setRecurrenceIntervalDays(reminder?.recurrence_interval_days || 2);
      if (reminder?.remind_at) {
        setRemindAtLocal(toDateTimeLocalInput(reminder.remind_at));
      } else {
        const defaultDate = new Date(Date.now() + 15 * 60 * 1000);
        setRemindAtLocal(toDateTimeLocalInput(defaultDate.toISOString()));
      }
      setError("");
    }
  }, [open, reminder]);

  if (!open) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!title.trim()) {
      setError("Reminder title is required.");
      return;
    }
    const iso = fromDateTimeLocalInput(remindAtLocal);
    if (!iso) {
      setError("Please select a valid date and time.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await onSave({
        title: title.trim(),
        remind_at: iso,
        recurrence_rule: recurrenceRule,
        recurrence_interval_days:
          recurrenceRule === "custom" ? Number(recurrenceIntervalDays) : 1,
        timezone_name: reminder?.timezone_name || getTimezoneName(),
      });
      onClose();
    } catch (err) {
      setError(err.message || "Could not save reminder.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 backdrop-blur-sm p-4">
      <div className="w-full max-w-md rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-700 shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 dark:border-navy-800">
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            {reminder ? "Edit Reminder" : "New Reminder"}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-white"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-500">
              {error}
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1.5">
              Reminder Message *
            </label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Study Python"
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1.5">
              Date & Time *
            </label>
            <input
              type="datetime-local"
              value={remindAtLocal}
              onChange={(e) => setRemindAtLocal(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1.5">
                Repeat
              </label>
              <select
                value={recurrenceRule}
                onChange={(e) => setRecurrenceRule(e.target.value)}
                className="w-full px-3 py-2.5 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white"
              >
                <option value="none">Does not repeat</option>
                <option value="daily">Every day</option>
                <option value="weekly">Every week</option>
                <option value="custom">Every N days</option>
              </select>
            </div>
            {recurrenceRule === "custom" && (
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1.5">
                  Interval (days)
                </label>
                <input
                  type="number"
                  min="1"
                  max="365"
                  value={recurrenceIntervalDays}
                  onChange={(e) => setRecurrenceIntervalDays(e.target.value)}
                  className="w-full px-3 py-2.5 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white"
                />
              </div>
            )}
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Scheduled in your local timezone ({reminder?.timezone_name || getTimezoneName()}).
          </p>

          <div className="flex items-center justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl text-sm font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-navy-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-xl text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white disabled:opacity-50 transition-colors"
            >
              {saving ? "Saving..." : reminder ? "Update Reminder" : "Schedule Reminder"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
