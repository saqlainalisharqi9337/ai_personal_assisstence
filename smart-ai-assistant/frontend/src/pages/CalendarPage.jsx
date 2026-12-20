import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bell,
  CalendarDays,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Loader2,
  Sparkles,
} from "lucide-react";
import { useNotifications } from "../context/NotificationContext";
import { calendarApi, tasksApi } from "../services/api";
import {
  formatDisplayTime,
  getTimezoneName,
  getTimezoneOffsetMinutes,
  toLocalDateKey,
} from "../utils/dateUtils";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export default function CalendarPage() {
  const { dataVersion, bumpDataVersion, pushToast } = useNotifications();
  const today = useMemo(() => new Date(), []);

  const [viewYear, setViewYear] = useState(today.getFullYear());
  const [viewMonth, setViewMonth] = useState(today.getMonth() + 1); // 1-12
  const [selectedDate, setSelectedDate] = useState(() => toLocalDateKey(today));

  const [monthData, setMonthData] = useState({ tasks: [], reminders: [] });
  const [daySchedule, setDaySchedule] = useState(null);
  const [aiPlan, setAiPlan] = useState(null);
  const [planning, setPlanning] = useState(false);

  const tzOffset = getTimezoneOffsetMinutes();
  const timezoneName = getTimezoneName();

  const loadMonth = useCallback(async () => {
    try {
      const data = await calendarApi.getMonth(viewYear, viewMonth, tzOffset, timezoneName);
      setMonthData(data);
    } catch (err) {
      pushToast({ type: "error", title: "Calendar error", message: err.message });
    }
  }, [viewYear, viewMonth, tzOffset, timezoneName, pushToast]);

  const loadDay = useCallback(async () => {
    try {
      const data = await calendarApi.getDay(selectedDate, tzOffset, timezoneName);
      setDaySchedule(data);
    } catch (err) {
      pushToast({ type: "error", title: "Day schedule error", message: err.message });
    }
  }, [selectedDate, tzOffset, timezoneName, pushToast]);

  useEffect(() => {
    loadMonth();
  }, [loadMonth, dataVersion]);

  useEffect(() => {
    loadDay();
  }, [loadDay, dataVersion]);

  const monthCells = useMemo(() => {
    const firstDay = new Date(viewYear, viewMonth - 1, 1);
    const startWeekday = firstDay.getDay();
    const daysInMonth = new Date(viewYear, viewMonth, 0).getDate();

    const cells = [];
    for (let i = 0; i < startWeekday; i += 1) {
      cells.push(null);
    }
    for (let d = 1; d <= daysInMonth; d += 1) {
      const pad = (n) => String(n).padStart(2, "0");
      const key = `${viewYear}-${pad(viewMonth)}-${pad(d)}`;
      cells.push({ day: d, key });
    }
    return cells;
  }, [viewYear, viewMonth]);

  const countsByDay = useMemo(() => {
    const map = {};
    for (const t of monthData.tasks || []) {
      const key = toLocalDateKey(t.due_date);
      if (!key) continue;
      map[key] = map[key] || { tasks: 0, reminders: 0 };
      map[key].tasks += 1;
    }
    for (const r of monthData.reminders || []) {
      const key = toLocalDateKey(r.remind_at);
      if (!key) continue;
      map[key] = map[key] || { tasks: 0, reminders: 0 };
      map[key].reminders += 1;
    }
    return map;
  }, [monthData]);

  const handlePrevMonth = () => {
    if (viewMonth === 1) {
      setViewYear((y) => y - 1);
      setViewMonth(12);
    } else {
      setViewMonth((m) => m - 1);
    }
  };

  const handleNextMonth = () => {
    if (viewMonth === 12) {
      setViewYear((y) => y + 1);
      setViewMonth(1);
    } else {
      setViewMonth((m) => m + 1);
    }
  };

  const handleGenerateAiPlan = async () => {
    setPlanning(true);
    setAiPlan(null);
    try {
      const plan = await calendarApi.planDay(selectedDate, tzOffset, timezoneName);
      setAiPlan(plan);
    } catch (err) {
      pushToast({ type: "error", title: "AI Planner Unavailable", message: err.message });
    } finally {
      setPlanning(false);
    }
  };

  const handleCompleteTask = async (task) => {
    try {
      if (task.status === "completed") {
        await tasksApi.update(task.id, { status: "pending" });
      } else {
        await tasksApi.complete(task.id);
      }
      bumpDataVersion();
    } catch (err) {
      pushToast({ type: "error", title: "Update failed", message: err.message });
    }
  };

  const monthLabel = new Date(viewYear, viewMonth - 1, 1).toLocaleString([], {
    month: "long",
    year: "numeric",
  });
  const todayKey = toLocalDateKey(today);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
      {/* Monthly Calendar */}
      <div className="xl:col-span-2 rounded-2xl p-5 sm:p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
        <div className="flex items-center justify-between mb-5">
          <div className="flex items-center gap-2.5">
            <CalendarDays className="w-5 h-5 text-blue-500" />
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">{monthLabel}</h2>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setViewYear(today.getFullYear());
                setViewMonth(today.getMonth() + 1);
                setSelectedDate(todayKey);
              }}
              className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-slate-100 dark:bg-navy-850 text-slate-700 dark:text-slate-200 hover:bg-blue-500/15 hover:text-blue-500 transition-colors"
            >
              Today
            </button>
            <button
              type="button"
              onClick={handlePrevMonth}
              className="p-2 rounded-xl bg-slate-100 dark:bg-navy-850 text-slate-600 dark:text-slate-300 hover:text-blue-500"
              aria-label="Previous month"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={handleNextMonth}
              className="p-2 rounded-xl bg-slate-100 dark:bg-navy-850 text-slate-600 dark:text-slate-300 hover:text-blue-500"
              aria-label="Next month"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="grid grid-cols-7 gap-2 text-center text-xs font-semibold text-slate-400 mb-2">
          {WEEKDAYS.map((wd) => (
            <div key={wd} className="py-1">
              {wd}
            </div>
          ))}
        </div>

        <div className="grid grid-cols-7 gap-2">
          {monthCells.map((cell, idx) => {
            if (!cell) {
              return <div key={`empty-${idx}`} className="h-20 sm:h-24 rounded-xl" />;
            }
            const counts = countsByDay[cell.key];
            const isSelected = selectedDate === cell.key;
            const isToday = todayKey === cell.key;

            return (
              <button
                key={cell.key}
                type="button"
                onClick={() => {
                  setSelectedDate(cell.key);
                  setAiPlan(null);
                }}
                className={`h-20 sm:h-24 p-2 rounded-xl border text-left flex flex-col justify-between transition-all ${
                  isSelected
                    ? "bg-blue-600/15 border-blue-500 ring-2 ring-blue-500/30"
                    : "bg-slate-50/70 dark:bg-navy-850/70 border-slate-200 dark:border-navy-800 hover:border-blue-500/40"
                }`}
              >
                <span
                  className={`inline-flex items-center justify-center w-6 h-6 rounded-lg text-xs font-bold ${
                    isToday
                      ? "bg-blue-600 text-white"
                      : "text-slate-700 dark:text-slate-200"
                  }`}
                >
                  {cell.day}
                </span>

                {counts && (
                  <div className="space-y-1">
                    {counts.tasks > 0 && (
                      <div className="px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-600 dark:text-blue-300 text-[10px] font-medium truncate">
                        {counts.tasks} task{counts.tasks > 1 ? "s" : ""}
                      </div>
                    )}
                    {counts.reminders > 0 && (
                      <div className="px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-600 dark:text-indigo-300 text-[10px] font-medium truncate">
                        {counts.reminders} rem
                      </div>
                    )}
                  </div>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* Daily Schedule & AI Planner */}
      <div className="space-y-6">
        <div className="rounded-2xl p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-bold text-slate-900 dark:text-white">
                Schedule for {selectedDate}
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Tasks & reminders for selected day
              </p>
            </div>
            <button
              type="button"
              onClick={handleGenerateAiPlan}
              disabled={planning}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white text-xs font-semibold shadow-sm disabled:opacity-50"
            >
              {planning ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Sparkles className="w-3.5 h-3.5" />
              )}
              AI Plan Day
            </button>
          </div>

          {/* Tasks on date */}
          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Tasks ({daySchedule?.tasks?.length || 0})
            </p>
            {daySchedule?.tasks?.length ? (
              daySchedule.tasks.map((task) => (
                <div
                  key={task.id}
                  className="flex items-center gap-2.5 p-3 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200/70 dark:border-navy-800"
                >
                  <button
                    type="button"
                    onClick={() => handleCompleteTask(task)}
                    className={`shrink-0 ${
                      task.status === "completed" ? "text-emerald-500" : "text-slate-400"
                    }`}
                  >
                    <CheckCircle2 className="w-4 h-4" />
                  </button>
                  <div className="min-w-0 flex-1">
                    <p
                      className={`text-sm font-medium truncate ${
                        task.status === "completed"
                          ? "line-through text-slate-400"
                          : "text-slate-900 dark:text-white"
                      }`}
                    >
                      {task.title}
                    </p>
                    <p className="text-[11px] text-slate-500">
                      {formatDisplayTime(task.due_date)} • {task.priority}
                    </p>
                  </div>
                </div>
              ))
            ) : (
              <p className="text-xs text-slate-400 py-2">No tasks scheduled on this date.</p>
            )}
          </div>

          {/* Reminders on date */}
          <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-navy-800">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Reminders ({daySchedule?.reminders?.length || 0})
            </p>
            {daySchedule?.reminders?.length ? (
              daySchedule.reminders.map((rem) => (
                <div
                  key={rem.id}
                  className="flex items-center gap-2.5 p-3 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200/70 dark:border-navy-800"
                >
                  <Bell className="w-4 h-4 text-indigo-400 shrink-0" />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium text-slate-900 dark:text-white truncate">
                      {rem.title}
                    </p>
                    <p className="text-[11px] text-slate-500">
                      {formatDisplayTime(rem.remind_at)} • {rem.status}
                    </p>
                  </div>
                </div>
              ))
            ) : (
              <p className="text-xs text-slate-400 py-2">No reminders on this date.</p>
            )}
          </div>
        </div>

        {/* AI Suggested Daily Schedule */}
        {aiPlan && (
          <div className="rounded-2xl p-5 bg-gradient-to-br from-navy-900 to-navy-850 border border-blue-500/40 text-white shadow-lg space-y-3">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-blue-400" />
              <h4 className="text-sm font-bold">AI Suggested Schedule</h4>
            </div>
            <p className="text-xs text-slate-300">{aiPlan.summary}</p>
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {aiPlan.blocks.map((block, idx) => (
                <div
                  key={idx}
                  className="p-3 rounded-xl bg-navy-800/80 border border-navy-700/70 space-y-1"
                >
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="inline-flex items-center gap-1 font-mono text-blue-300">
                      <Clock className="w-3 h-3" /> {block.time}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-blue-500/20 text-blue-200 capitalize">
                      {block.category}
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-white">{block.title}</p>
                  {block.notes && <p className="text-[11px] text-slate-400">{block.notes}</p>}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
