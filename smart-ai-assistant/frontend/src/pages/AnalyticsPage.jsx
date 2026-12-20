import { useCallback, useEffect, useState } from "react";
import { Award, CheckCircle2, Clock, TrendingUp } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useNotifications } from "../context/NotificationContext";
import { analyticsApi } from "../services/api";
import { getTimezoneOffsetMinutes } from "../utils/dateUtils";

const PIE_COLORS = ["#f43f5e", "#f59e0b", "#10b981"];

export default function AnalyticsPage() {
  const { dataVersion, pushToast } = useNotifications();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadAnalytics = useCallback(async () => {
    try {
      const res = await analyticsApi.overview(getTimezoneOffsetMinutes());
      setData(res);
    } catch (err) {
      pushToast({ type: "error", title: "Failed to load analytics", message: err.message });
    } finally {
      setLoading(false);
    }
  }, [pushToast]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics, dataVersion]);

  if (loading && !data) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {[1, 2, 3, 4].map((i) => (
          <div
            key={i}
            className="h-72 rounded-2xl bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 animate-pulse"
          />
        ))}
      </div>
    );
  }

  const priorityData = [
    { name: "High", value: data?.priority_breakdown?.high ?? 0 },
    { name: "Medium", value: data?.priority_breakdown?.medium ?? 0 },
    { name: "Low", value: data?.priority_breakdown?.low ?? 0 },
  ];

  const hasPriorityData = priorityData.some((p) => p.value > 0);

  return (
    <div className="space-y-6">
      {/* KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
        <div className="rounded-2xl p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm flex items-center justify-between">
          <div>
            <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
              Completion Rate
            </p>
            <p className="text-3xl font-bold text-slate-900 dark:text-white mt-1">
              {data?.completion_percentage ?? 0}%
            </p>
          </div>
          <div className="p-3 rounded-xl bg-blue-500/15 text-blue-500">
            <Award className="w-6 h-6" />
          </div>
        </div>

        <div className="rounded-2xl p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm flex items-center justify-between">
          <div>
            <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
              Completed Tasks
            </p>
            <p className="text-3xl font-bold text-slate-900 dark:text-white mt-1">
              {data?.completed_tasks ?? 0}
            </p>
          </div>
          <div className="p-3 rounded-xl bg-emerald-500/15 text-emerald-500">
            <CheckCircle2 className="w-6 h-6" />
          </div>
        </div>

        <div className="rounded-2xl p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm flex items-center justify-between">
          <div>
            <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
              Pending & Active
            </p>
            <p className="text-3xl font-bold text-slate-900 dark:text-white mt-1">
              {(data?.pending_tasks ?? 0) + (data?.in_progress_tasks ?? 0)}
            </p>
          </div>
          <div className="p-3 rounded-xl bg-amber-500/15 text-amber-500">
            <Clock className="w-6 h-6" />
          </div>
        </div>
      </div>

      {/* Daily Completed Tasks + Priority Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
          <div className="flex items-center gap-2 mb-4">
            <TrendingUp className="w-5 h-5 text-blue-500" />
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Tasks Completed Per Day
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                14-day daily completion vs creation volume
              </p>
            </div>
          </div>

          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.daily_productivity || []}>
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
                <Legend wrapperStyle={{ fontSize: "12px" }} />
                <Bar dataKey="completed" name="Completed" fill="#3b82f6" radius={[6, 6, 0, 0]} />
                <Bar dataKey="created" name="Created" fill="#1e3a8a" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm flex flex-col">
          <h3 className="text-base font-semibold text-slate-900 dark:text-white mb-1">
            Priority Breakdown
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
            Distribution across all tasks
          </p>

          <div className="flex-1 min-h-[240px] flex items-center justify-center">
            {hasPriorityData ? (
              <ResponsiveContainer width="100%" height={240}>
                <PieChart>
                  <Pie
                    data={priorityData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={55}
                    outerRadius={85}
                    paddingAngle={4}
                  >
                    {priorityData.map((entry, index) => (
                      <Cell key={entry.name} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0a1628",
                      borderColor: "#1e3a6d",
                      borderRadius: "12px",
                      color: "#f8fafc",
                      fontSize: "12px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                </PieChart>
              </ResponsiveContainer>
            ) : (
              <p className="text-sm text-slate-400">Create tasks to view priority metrics.</p>
            )}
          </div>
        </div>
      </div>

      {/* Weekly & Monthly Productivity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
          <h3 className="text-base font-semibold text-slate-900 dark:text-white mb-1">
            Weekly Productivity
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
            Tasks completed across the past 6 weeks
          </p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.weekly_productivity || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                <XAxis dataKey="period" tick={{ fontSize: 11, fill: "#94a3b8" }} />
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
                <Bar
                  dataKey="completed"
                  name="Completed Tasks"
                  fill="#06b6d4"
                  radius={[6, 6, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm">
          <h3 className="text-base font-semibold text-slate-900 dark:text-white mb-1">
            Monthly Productivity Trend
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
            Completion rate (%) over the last 6 months
          </p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data?.monthly_productivity || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                <XAxis dataKey="period" tick={{ fontSize: 11, fill: "#94a3b8" }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#94a3b8" }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0a1628",
                    borderColor: "#1e3a6d",
                    borderRadius: "12px",
                    color: "#f8fafc",
                    fontSize: "12px",
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="completion_rate"
                  name="Completion Rate (%)"
                  stroke="#3b82f6"
                  strokeWidth={3}
                  dot={{ r: 4, fill: "#3b82f6" }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
