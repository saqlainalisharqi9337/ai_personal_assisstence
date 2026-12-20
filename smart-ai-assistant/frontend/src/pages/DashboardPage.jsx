import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Bell,
  CalendarClock,
  CheckCircle2,
  Clock,
  ListTodo,
  MessageSquareText,
  Plus,
  Sparkles,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "../context/AuthContext";
import { useNotifications } from "../context/NotificationContext";
import { analyticsApi, tasksApi } from "../services/api";
import {
  formatDisplayDateTime,
  formatDisplayTime,
  formatRelativeTime,
  getTimezoneOffsetMinutes,
} from "../utils/dateUtils";

export default function DashboardPage({ onNavigate }) {
  const { user } = useAuth();
  const { dataVersion, bumpDataVersion, pushToast } = useNotifications();
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [now, setNow] = useState(() => new Date());

  const loadOverview = useCallback(async () => {
    try {
      const data = await analyticsApi.overview(getTimezoneOffsetMinutes());
      setOverview(data);
    } catch (err) {
      pushToast({
        type: "error",
        title: "Failed to load dashboard",
        message: err.message,
      });
    } finally {
      setLoading(false);
    }
  }, [pushToast]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview, dataVersion]);

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const hour = now.getHours();
  const greeting =
    hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const todayTasks = overview?.today_tasks || [];
  const todayCompleted = todayTasks.filter((task) => task.status === "completed").length;
  const todayProgress = todayTasks.length
    ? Math.round((todayCompleted / todayTasks.length) * 100)
    : 0;

  const handleToggleComplete = async (task) => {
    try {
      if (task.status === "completed") {
        await tasksApi.update(task.id, { status: "pending" });
      } else {
        await tasksApi.complete(task.id);
      }
      bumpDataVersion();
    } catch (err) {
      pushToast({ type: "error", title: "Task update failed", message: err.message });
    }
  };

  if (loading && !overview) {
    return (
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5">
        {[1, 2, 3, 4].map((i) => (
          <div
            key={i}
            className="h-32 rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 animate-pulse"
          />
        ))}
      </div>
    );
  }

  const stats = [
    {
      label: "Total Tasks",
      value: overview?.total_tasks ?? 0,
      sub: `${overview?.completion_percentage ?? 0}% completion rate`,
      icon: ListTodo,
      accent: "bg-blue-500/15 text-blue-500",
    },
    {
      label: "Completed Tasks",
      value: overview?.completed_tasks ?? 0,
      sub: "Finished items",
      icon: CheckCircle2,
      accent: "bg-emerald-500/15 text-emerald-500",
    },
    {
      label: "Pending Tasks",
      value: (overview?.pending_tasks ?? 0) + (overview?.in_progress_tasks ?? 0),
      sub: `${overview?.overdue_tasks ?? 0} overdue`,
      icon: Clock,
      accent: "bg-amber-500/15 text-amber-500",
    },
    {
      label: "Upcoming Reminders",
      value: overview?.upcoming_reminders_count ?? 0,
      sub: `${overview?.delivered_reminders_count ?? 0} delivered`,
      icon: Bell,
      accent: "bg-indigo-500/15 text-indigo-400",
    },
  ];

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <section className="rounded-2xl p-6 bg-gradient-to-r from-navy-900 via-navy-850 to-blue-950 border border-navy-700/70 text-white shadow-lg flex flex-col md:flex-row md:items-center md:justify-between gap-5">
        <div className="space-y-1.5">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-500/20 border border-blue-400/30 text-blue-200 text-xs font-medium">
            <Sparkles className="w-3.5 h-3.5" />
            Smart AI Personal Workspace
          </div>
          <h2 className="text-2xl sm:text-3xl font-bold tracking-tight">
            {greeting}, {user?.name?.split(" ")[0] || "there"}
          </h2>
          <p className="text-sm text-slate-300">
            {now.toLocaleDateString([], {
              weekday: "long",
              year: "numeric",
              month: "long",
              day: "numeric",
            })}{" "}
            •{" "}
            <span className="font-mono text-blue-300">
              {now.toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
                second: "2-digit",
              })}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => onNavigate("chat")}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold shadow-glow transition-all"
          >
            <MessageSquareText className="w-4 h-4" />
            Ask AI Assistant
          </button>
          <button
            type="button"
            onClick={() => onNavigate("tasks")}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white/10 hover:bg-white/20 text-white text-sm font-medium border border-white/15 transition-all"
          >
            <Plus className="w-4 h-4" />
            Manage Tasks
          </button>
        </div>
      </section>

      {/* Statistics Cards */}
      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5">
        {stats.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="rounded-2xl p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm hover:border-blue-500/40 transition-all"
            >
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                    {card.label}
                  </p>
                  <p className="text-3xl font-bold mt-2 text-slate-900 dark:text-white">
                    {card.value}
                  </p>
                </div>
                <div className={`p-3 rounded-xl ${card.accent}`}>
                  <Icon className="w-5 h-5" />
                </div>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-3">{card.sub}</p>
            </div>
          );
        })}
      </section>

      <section className="rounded-2xl p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
        <div className="flex items-center justify-between gap-4 mb-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
              Today&apos;s Task Progress
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              {todayCompleted} of {todayTasks.length} scheduled tasks completed · {overview?.overdue_tasks ?? 0} overdue overall
            </p>
          </div>
          <span className="text-sm font-semibold text-blue-500">{todayProgress}%</span>
        </div>
        <div
          className="w-full h-2.5 rounded-full bg-slate-200 dark:bg-navy-800 overflow-hidden"
          role="progressbar"
          aria-valuenow={todayProgress}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Today's task completion"
        >
          <div
            className="h-full bg-gradient-to-r from-blue-500 to-emerald-500 rounded-full transition-all duration-500"
            style={{ width: `${todayProgress}%` }}
          />
        </div>
      </section>

      {/* Productivity Chart + Today's Schedule */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Productivity Trend (Last 14 Days)
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Tasks completed vs created per day
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("analytics")}
              className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
            >
              View Full Analytics
            </button>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={overview?.daily_productivity || []}>
                <defs>
                  <linearGradient id="completedGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.4} />
                    <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="createdGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.25} />
                    <stop offset="95%" stopColor="#06b6d4" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#94a3b8" }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#94a3b8" }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0a1628",
                    borderColor: "#1e3a6d",
                    borderRadius: "12px",
                    color: "#f8fafc",
                    fontSize: "12px",
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="completed"
                  name="Completed"
                  stroke="#3b82f6"
                  strokeWidth={2.5}
                  fill="url(#completedGrad)"
                />
                <Area
                  type="monotone"
                  dataKey="created"
                  name="Created"
                  stroke="#06b6d4"
                  strokeWidth={2}
                  fill="url(#createdGrad)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Today's Schedule */}
        <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <CalendarClock className="w-5 h-5 text-blue-500" />
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Today&apos;s Schedule
              </h3>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("calendar")}
              className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
            >
              Open Calendar
            </button>
          </div>

          <div className="flex-1 space-y-2.5 overflow-y-auto max-h-64">
            {overview?.today_tasks?.length ? (
              overview.today_tasks.map((task) => (
                <div
                  key={task.id}
                  className="flex items-start gap-3 p-3 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200/70 dark:border-navy-800"
                >
                  <button
                    type="button"
                    onClick={() => handleToggleComplete(task)}
                    className={`mt-0.5 w-4 h-4 rounded border flex items-center justify-center shrink-0 ${
                      task.status === "completed"
                        ? "bg-emerald-500 border-emerald-500 text-white"
                        : "border-slate-400 hover:border-blue-500"
                    }`}
                    aria-label="Toggle task completion"
                  >
                    {task.status === "completed" && <CheckCircle2 className="w-3 h-3" />}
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
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {formatDisplayTime(task.due_date)} • {task.priority}
                    </p>
                  </div>
                </div>
              ))
            ) : (
              <div className="h-full flex flex-col items-center justify-center text-center py-8 text-slate-400">
                <p className="text-sm">No tasks due today yet.</p>
                <button
                  type="button"
                  onClick={() => onNavigate("chat")}
                  className="mt-2 text-xs text-blue-500 hover:underline"
                >
                  Ask AI to plan your day
                </button>
              </div>
            )}
          </div>
        </div>
      </section>

      {/* Upcoming Reminders + Recent Activity */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Bell className="w-5 h-5 text-indigo-400" />
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Upcoming Reminders
              </h3>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("reminders")}
              className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
            >
              Manage All
            </button>
          </div>

          <div className="space-y-2.5">
            {overview?.upcoming_reminders?.length ? (
              overview.upcoming_reminders.map((rem) => (
                <div
                  key={rem.id}
                  className="flex items-center justify-between p-3 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200/70 dark:border-navy-800"
                >
                  <div className="min-w-0 pr-3">
                    <p className="text-sm font-medium text-slate-900 dark:text-white truncate">
                      {rem.title}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {formatDisplayDateTime(rem.remind_at)}
                    </p>
                  </div>
                  <span className="text-[11px] font-medium px-2.5 py-1 rounded-full bg-blue-500/15 text-blue-500 shrink-0">
                    {formatRelativeTime(rem.remind_at)}
                  </span>
                </div>
              ))
            ) : (
              <p className="text-sm text-slate-400 py-6 text-center">
                No upcoming reminders scheduled.
              </p>
            )}
          </div>
        </div>

        <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
          <div className="flex items-center gap-2 mb-4">
            <Activity className="w-5 h-5 text-emerald-500" />
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              Recent Activity
            </h3>
          </div>

          <div className="space-y-2.5">
            {overview?.recent_activity?.length ? (
              overview.recent_activity.map((item) => (
                <div
                  key={item.id}
                  className="flex items-center justify-between p-3 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200/70 dark:border-navy-800"
                >
                  <div className="min-w-0 pr-3">
                    <p className="text-sm font-medium text-slate-900 dark:text-white truncate">
                      {item.title}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {item.subtitle}
                    </p>
                  </div>
                  <span className="text-[11px] text-slate-400 shrink-0">
                    {formatRelativeTime(item.timestamp)}
                  </span>
                </div>
              ))
            ) : (
              <p className="text-sm text-slate-400 py-6 text-center">
                Activity will appear here as you create tasks, reminders, and AI chats.
              </p>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
