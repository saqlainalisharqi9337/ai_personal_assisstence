import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { getApiBase, getStoredToken, remindersApi } from "../services/api";
import { useAuth } from "./AuthContext";

const NotificationContext = createContext(null);
const SOUND_KEY = "smart_ai_reminder_sound";
const VOICE_KEY = "smart_ai_reminder_voice";

export function NotificationProvider({ children }) {
  const { user } = useAuth();
  const [toasts, setToasts] = useState([]);
  const [dataVersion, setDataVersion] = useState(0);
  const [browserPermission, setBrowserPermission] = useState(() =>
    typeof Notification !== "undefined" ? Notification.permission : "unsupported"
  );
  const [soundEnabled, setSoundEnabled] = useState(() => {
    const saved = localStorage.getItem(SOUND_KEY);
    return saved === null ? true : saved === "true";
  });
  const [voiceAnnouncementsEnabled, setVoiceAnnouncementsEnabled] = useState(
    () => localStorage.getItem(VOICE_KEY) === "true"
  );
  const seenReminderIdsRef = useRef(new Set());
  const ringingReminderIdsRef = useRef(new Set());
  const reminderAudioRef = useRef(null);

  const stopReminderRinging = useCallback((reminderId) => {
    if (reminderId) ringingReminderIdsRef.current.delete(reminderId);
    if (ringingReminderIdsRef.current.size === 0 && reminderAudioRef.current) {
      reminderAudioRef.current.pause();
      reminderAudioRef.current.currentTime = 0;
    }
  }, []);

  useEffect(() => {
    localStorage.setItem(SOUND_KEY, String(soundEnabled));
  }, [soundEnabled]);

  useEffect(() => {
    localStorage.setItem(VOICE_KEY, String(voiceAnnouncementsEnabled));
  }, [voiceAnnouncementsEnabled]);

  const bumpDataVersion = useCallback(() => {
    setDataVersion((v) => v + 1);
  }, []);

  const dismissToast = useCallback((toastId) => {
    setToasts((prev) => {
      const dismissed = prev.find((toast) => toast.id === toastId);
      if (dismissed?.reminderId) stopReminderRinging(dismissed.reminderId);
      return prev.filter((toast) => toast.id !== toastId);
    });
  }, [stopReminderRinging]);

  const pushToast = useCallback((toast) => {
    const id = toast.id || `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => {
      if (prev.some((t) => t.id === id)) return prev;
      return [{ ...toast, id }, ...prev].slice(0, 5);
    });
    if (toast.autoClose !== false) {
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, toast.duration || 8000);
    }
  }, []);

  const requestBrowserPermission = useCallback(async () => {
    if (typeof Notification === "undefined") {
      setBrowserPermission("unsupported");
      return "unsupported";
    }
    const res = await Notification.requestPermission();
    setBrowserPermission(res);
    return res;
  }, []);

  const playReminderSound = useCallback(async () => {
    if (!soundEnabled) return;
    if (!reminderAudioRef.current) {
      reminderAudioRef.current = new Audio("/beep.wav");
      reminderAudioRef.current.preload = "auto";
    }
    const audio = reminderAudioRef.current;
    audio.loop = ringingReminderIdsRef.current.size > 0;
    if (audio.paused) await audio.play();
  }, [soundEnabled]);

  useEffect(() => {
    const unlockAudio = async () => {
      if (!soundEnabled || ringingReminderIdsRef.current.size === 0) return;
      try {
        await playReminderSound();
      } catch {
        pushToast({
          type: "error",
          title: "Reminder sound unavailable",
          message: "Your browser blocked audio playback. Try enabling sound again.",
        });
      }
    };
    window.addEventListener("pointerdown", unlockAudio, { once: true });
    window.addEventListener("keydown", unlockAudio, { once: true });
    return () => {
      window.removeEventListener("pointerdown", unlockAudio);
      window.removeEventListener("keydown", unlockAudio);
    };
  }, [soundEnabled, playReminderSound, pushToast]);

  const fireReminderNotification = useCallback(
    async (reminder) => {
      if (!reminder || seenReminderIdsRef.current.has(reminder.id)) return;
      seenReminderIdsRef.current.add(reminder.id);

      pushToast({
        id: `rem-${reminder.id}`,
        type: "reminder",
        title: "Reminder Due",
        message: reminder.title,
        reminderId: reminder.id,
        autoClose: false,
      });

      ringingReminderIdsRef.current.add(reminder.id);
      try {
        await playReminderSound();
      } catch (error) {
        pushToast({
          type: "error",
          title: "Reminder sound unavailable",
          message: error.message || "Your browser could not play the reminder sound.",
        });
      }
      if (voiceAnnouncementsEnabled && "speechSynthesis" in window) {
        const utterance = new SpeechSynthesisUtterance(`Reminder: ${reminder.title}`);
        window.speechSynthesis.speak(utterance);
      }

      if (typeof Notification !== "undefined" && Notification.permission === "granted") {
        try {
          new Notification("Smart AI Assistant — Reminder", {
            body: reminder.title,
            tag: `reminder-${reminder.id}`,
          });
        } catch (error) {
          pushToast({
            type: "error",
            title: "Browser notification unavailable",
            message: error.message || "The browser could not display this notification.",
          });
        }
      }

      try {
        await remindersApi.ackAlert(reminder.id);
      } catch (error) {
        pushToast({
          type: "error",
          title: "Could not acknowledge reminder",
          message: error.message || "The reminder alert remains unacknowledged on the server.",
        });
      }
      bumpDataVersion();
    },
    [pushToast, bumpDataVersion, playReminderSound, voiceAnnouncementsEnabled, soundEnabled]
  );

  const snoozeReminder = useCallback(
    async (reminderId, minutes = 10) => {
      const result = await remindersApi.snooze(reminderId, minutes);
      seenReminderIdsRef.current.delete(reminderId);
      stopReminderRinging(reminderId);
      dismissToast(`rem-${reminderId}`);
      bumpDataVersion();
      return result;
    },
    [dismissToast, bumpDataVersion, stopReminderRinging]
  );

  const completeReminder = useCallback(
    async (reminderId) => {
      const result = await remindersApi.complete(reminderId);
      seenReminderIdsRef.current.delete(reminderId);
      stopReminderRinging(reminderId);
      dismissToast(`rem-${reminderId}`);
      bumpDataVersion();
      return result;
    },
    [dismissToast, bumpDataVersion, stopReminderRinging]
  );

  useEffect(() => {
    if (!user) {
      seenReminderIdsRef.current.clear();
      return;
    }

    const token = getStoredToken();
    if (!token) return;

    // 1. Check any reminders delivered while user was offline
    remindersApi
      .getAlerts()
      .then((alerts) => {
        alerts.forEach((rem) => fireReminderNotification(rem));
      })
      .catch(() => {});

    // 2. Open real-time SSE stream for instant reminder delivery
    const base = getApiBase();
    const sseUrl = `${base}/api/reminders/stream?token=${encodeURIComponent(token)}`;
    const eventSource = new EventSource(sseUrl);

    eventSource.addEventListener("reminder", (event) => {
      try {
        const data = JSON.parse(event.data);
        fireReminderNotification(data);
      } catch {
        // Ignore malformed frame
      }
    });

    // Fallback periodic alert check every 30s if SSE reconnects slowly
    const interval = setInterval(() => {
      remindersApi
        .getAlerts()
        .then((alerts) => {
          alerts.forEach((rem) => fireReminderNotification(rem));
        })
        .catch(() => {});
    }, 30000);

    return () => {
      eventSource.close();
      clearInterval(interval);
    };
  }, [user, fireReminderNotification]);

  useEffect(() => {
    if (!soundEnabled) {
      if (reminderAudioRef.current) reminderAudioRef.current.pause();
    } else if (ringingReminderIdsRef.current.size > 0) {
      playReminderSound().catch((error) => {
        pushToast({
          type: "error",
          title: "Reminder sound unavailable",
          message: error.message || "Your browser could not play the reminder sound.",
        });
      });
    }
  }, [soundEnabled, playReminderSound, pushToast]);

  useEffect(() => {
    return () => {
      if (!reminderAudioRef.current) return;
      reminderAudioRef.current.pause();
      reminderAudioRef.current.src = "";
    };
  }, []);

  return (
    <NotificationContext.Provider
      value={{
        toasts,
        pushToast,
        dismissToast,
        browserPermission,
        requestBrowserPermission,
        soundEnabled,
        setSoundEnabled,
        playReminderSound,
        voiceAnnouncementsEnabled,
        setVoiceAnnouncementsEnabled,
        snoozeReminder,
        completeReminder,
        dataVersion,
        bumpDataVersion,
      }}
    >
      {children}
    </NotificationContext.Provider>
  );
}

export function useNotifications() {
  const ctx = useContext(NotificationContext);
  if (!ctx) throw new Error("useNotifications must be used inside NotificationProvider");
  return ctx;
}
