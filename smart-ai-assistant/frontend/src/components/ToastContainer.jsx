import { AlertCircle, BellRing, CheckCircle2, X } from "lucide-react";
import { useNotifications } from "../context/NotificationContext";

export default function ToastContainer() {
  const { toasts, dismissToast, snoozeReminder, completeReminder, pushToast } = useNotifications();

  const runReminderAction = async (action, reminderId) => {
    try {
      await action(reminderId);
      pushToast({ title: "Reminder updated", message: "Your reminder change was saved." });
    } catch (error) {
      pushToast({
        type: "error",
        title: "Reminder update failed",
        message: error.message || "Could not update the reminder.",
      });
    }
  };

  if (!toasts.length) return null;

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col gap-3 w-full max-w-sm px-4 sm:px-0 pointer-events-none">
      {toasts.map((toast) => {
        const isReminder = toast.type === "reminder";
        const isError = toast.type === "error";

        return (
          <div
            key={toast.id}
            className={`pointer-events-auto flex items-start gap-3 p-4 rounded-2xl border shadow-2xl backdrop-blur-md transition-all duration-300 ${
              isReminder
                ? "bg-blue-950/95 border-blue-500/60 text-white shadow-glow"
                : isError
                ? "bg-rose-950/95 border-rose-500/50 text-rose-50"
                : "bg-white/95 dark:bg-navy-850/95 border-slate-200 dark:border-navy-700 text-slate-900 dark:text-slate-100"
            }`}
          >
            <div
              className={`p-2 rounded-xl shrink-0 ${
                isReminder
                  ? "bg-blue-500/20 text-blue-300"
                  : isError
                  ? "bg-rose-500/20 text-rose-300"
                  : "bg-emerald-500/20 text-emerald-500"
              }`}
            >
              {isReminder ? (
                <BellRing className="w-5 h-5 animate-bounce" />
              ) : isError ? (
                <AlertCircle className="w-5 h-5" />
              ) : (
                <CheckCircle2 className="w-5 h-5" />
              )}
            </div>

            <div className="flex-1 min-w-0">
              <p className="text-sm font-semibold leading-tight">{toast.title}</p>
              {toast.message && (
                <p className="text-xs mt-1 opacity-90 break-words">{toast.message}</p>
              )}
              {isReminder && toast.reminderId && (
                <div className="flex gap-2 mt-3">
                  <button
                    type="button"
                    onClick={() => runReminderAction(snoozeReminder, toast.reminderId)}
                    className="px-2.5 py-1 rounded-lg bg-white/10 hover:bg-white/20 text-[11px] font-medium"
                  >
                    Snooze 10 min
                  </button>
                  <button
                    type="button"
                    onClick={() => runReminderAction(completeReminder, toast.reminderId)}
                    className="px-2.5 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-[11px] font-medium"
                  >
                    Complete
                  </button>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => dismissToast(toast.id)}
              className="p-1 rounded-lg opacity-70 hover:opacity-100 transition-opacity"
              aria-label="Dismiss notification"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
