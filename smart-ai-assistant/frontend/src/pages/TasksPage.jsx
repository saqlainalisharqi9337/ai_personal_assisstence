import { useCallback, useEffect, useState } from "react";
import {
  Calendar,
  CheckCircle2,
  Circle,
  Edit3,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import TaskModal from "../components/TaskModal";
import { useNotifications } from "../context/NotificationContext";
import { tasksApi } from "../services/api";
import { formatDisplayDateTime } from "../utils/dateUtils";

const PRIORITY_BADGES = {
  high: "bg-rose-500/15 text-rose-500 border-rose-500/30",
  medium: "bg-amber-500/15 text-amber-500 border-amber-500/30",
  low: "bg-emerald-500/15 text-emerald-500 border-emerald-500/30",
};

const STATUS_BADGES = {
  pending: "bg-slate-500/15 text-slate-500 dark:text-slate-300",
  in_progress: "bg-blue-500/15 text-blue-500",
  completed: "bg-emerald-500/15 text-emerald-500",
  overdue: "bg-rose-500/15 text-rose-500",
};

export default function TasksPage() {
  const { dataVersion, bumpDataVersion, pushToast } = useNotifications();
  const [tasks, setTasks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [priorityFilter, setPriorityFilter] = useState("all");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortDir, setSortDir] = useState("desc");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingTask, setEditingTask] = useState(null);

  const loadTasks = useCallback(async () => {
    try {
      const list = await tasksApi.list({
        status: statusFilter,
        priority: priorityFilter,
        search: search.trim() || undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      setTasks(list);
    } catch (err) {
      pushToast({ type: "error", title: "Failed to load tasks", message: err.message });
    } finally {
      setLoading(false);
    }
  }, [statusFilter, priorityFilter, search, sortBy, sortDir, pushToast]);

  useEffect(() => {
    const timer = setTimeout(loadTasks, 150);
    return () => clearTimeout(timer);
  }, [loadTasks, dataVersion]);

  const handleSaveTask = async (payload) => {
    if (editingTask) {
      await tasksApi.update(editingTask.id, payload);
      pushToast({ title: "Task updated", message: payload.title });
    } else {
      await tasksApi.create(payload);
      pushToast({ title: "Task created", message: payload.title });
    }
    bumpDataVersion();
  };

  const handleToggleComplete = async (task) => {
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

  const handleDelete = async (task) => {
    try {
      await tasksApi.remove(task.id);
      pushToast({ title: "Task deleted", message: task.title });
      bumpDataVersion();
    } catch (err) {
      pushToast({ type: "error", title: "Delete failed", message: err.message });
    }
  };

  const totalCount = tasks.length;
  const completedCount = tasks.filter((t) => t.status === "completed").length;
  const progressPct = totalCount ? Math.round((completedCount / totalCount) * 100) : 0;

  return (
    <div className="space-y-6">
      {/* Header & Progress */}
      <div className="rounded-2xl p-6 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="space-y-2 flex-1">
          <div className="flex items-center justify-between max-w-md">
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">
              Task Progress ({completedCount}/{totalCount})
            </h2>
            <span className="text-sm font-semibold text-blue-500">{progressPct}%</span>
          </div>
          <div className="w-full max-w-md h-2.5 rounded-full bg-slate-200 dark:bg-navy-800 overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-blue-500 to-emerald-500 rounded-full transition-all duration-500"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </div>

        <button
          type="button"
          onClick={() => {
            setEditingTask(null);
            setModalOpen(true);
          }}
          className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold shadow-sm transition-colors"
        >
          <Plus className="w-4 h-4" />
          Add New Task
        </button>
      </div>

      {/* Search, Filter, Sort toolbar */}
      <div className="rounded-2xl p-4 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 shadow-sm grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="relative lg:col-span-2">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search tasks by title or description..."
            className="w-full pl-10 pr-4 py-2 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white"
        >
          <option value="all">All Statuses</option>
          <option value="pending">Pending</option>
          <option value="in_progress">In Progress</option>
          <option value="completed">Completed</option>
          <option value="overdue">Overdue</option>
        </select>

        <select
          value={priorityFilter}
          onChange={(e) => setPriorityFilter(e.target.value)}
          className="px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white"
        >
          <option value="all">All Priorities</option>
          <option value="high">High Priority</option>
          <option value="medium">Medium Priority</option>
          <option value="low">Low Priority</option>
        </select>

        <div className="flex gap-2">
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="flex-1 px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-sm text-slate-900 dark:text-white"
          >
            <option value="created_at">Created Date</option>
            <option value="due_date">Due Date</option>
            <option value="priority">Priority</option>
            <option value="title">Title</option>
          </select>
          <button
            type="button"
            onClick={() => setSortDir((d) => (d === "asc" ? "desc" : "asc"))}
            className="px-3 py-2 rounded-xl bg-slate-50 dark:bg-navy-850 border border-slate-200 dark:border-navy-700 text-xs font-semibold text-slate-600 dark:text-slate-300"
            title="Toggle sort direction"
          >
            {sortDir === "asc" ? "ASC" : "DESC"}
          </button>
        </div>
      </div>

      {/* Task List */}
      <div className="space-y-3">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">Loading tasks...</div>
        ) : tasks.length === 0 ? (
          <div className="rounded-2xl p-12 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 text-center space-y-3">
            <p className="text-sm font-medium text-slate-500 dark:text-slate-400">
              No tasks match your current filters.
            </p>
            <button
              type="button"
              onClick={() => {
                setEditingTask(null);
                setModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-blue-500 hover:underline"
            >
              <Plus className="w-4 h-4" /> Create your first task
            </button>
          </div>
        ) : (
          tasks.map((task) => {
            const isDone = task.status === "completed";
            const isOverdue = !isDone && task.due_date && new Date(task.due_date) < new Date();
            const displayStatus = isOverdue ? "overdue" : task.status;
            return (
              <div
                key={task.id}
                className="rounded-2xl p-4 sm:p-5 bg-white dark:bg-navy-900 border border-slate-200 dark:border-navy-800 hover:border-blue-500/40 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4 transition-all"
              >
                <div className="flex items-start gap-3.5 min-w-0">
                  <button
                    type="button"
                    onClick={() => handleToggleComplete(task)}
                    className={`mt-0.5 shrink-0 transition-colors ${
                      isDone
                        ? "text-emerald-500"
                        : "text-slate-400 hover:text-blue-500"
                    }`}
                    aria-label={isDone ? "Mark task pending" : "Mark task complete"}
                  >
                    {isDone ? (
                      <CheckCircle2 className="w-5 h-5" />
                    ) : (
                      <Circle className="w-5 h-5" />
                    )}
                  </button>

                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h4
                        className={`text-sm sm:text-base font-semibold ${
                          isDone
                            ? "line-through text-slate-400"
                            : "text-slate-900 dark:text-white"
                        }`}
                      >
                        {task.title}
                      </h4>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-medium border capitalize ${
                          PRIORITY_BADGES[task.priority] || PRIORITY_BADGES.medium
                        }`}
                      >
                        {task.priority}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-medium capitalize ${
                          STATUS_BADGES[displayStatus] || STATUS_BADGES.pending
                        }`}
                      >
                        {displayStatus.replace("_", " ")}
                      </span>
                    </div>

                    {task.description && (
                      <p className="text-xs text-slate-500 dark:text-slate-400 line-clamp-2">
                        {task.description}
                      </p>
                    )}
                    {task.category && (
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        Category: {task.category}
                      </p>
                    )}

                    <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400 pt-0.5">
                      <span className="inline-flex items-center gap-1">
                        <Calendar className="w-3.5 h-3.5" />
                        {task.due_date ? formatDisplayDateTime(task.due_date) : "No due date"}
                      </span>
                      <span>ID #{task.id}</span>
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 self-end sm:self-center shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingTask(task);
                      setModalOpen(true);
                    }}
                    className="p-2 rounded-xl bg-slate-100 dark:bg-navy-850 text-slate-600 dark:text-slate-300 hover:text-blue-500 transition-colors"
                    aria-label="Edit task"
                  >
                    <Edit3 className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(task)}
                    className="p-2 rounded-xl bg-slate-100 dark:bg-navy-850 text-slate-600 dark:text-slate-300 hover:text-rose-500 transition-colors"
                    aria-label="Delete task"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <TaskModal
        open={modalOpen}
        task={editingTask}
        onClose={() => setModalOpen(false)}
        onSave={handleSaveTask}
      />
    </div>
  );
}
