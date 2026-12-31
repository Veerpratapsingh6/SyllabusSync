import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Circle,
  Clock,
  Edit3,
  ExternalLink,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { academicApi } from '../api/academicApi.js';
import { plannerApi } from '../api/plannerApi.js';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Input, Select } from '../components/ui/FormControls.jsx';
import { Modal } from '../components/ui/Modal.jsx';

const WEEKDAYS = [
  { d: 0, label: 'Mon' },
  { d: 1, label: 'Tue' },
  { d: 2, label: 'Wed' },
  { d: 3, label: 'Thu' },
  { d: 4, label: 'Fri' },
  { d: 5, label: 'Sat' },
  { d: 6, label: 'Sun' },
];

export function StudyPlanDetailPage() {
  const { planId } = useParams();
  const toast = useToast();

  const [plan, setPlan] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [scheduleView, setScheduleView] = useState('weekly');

  const [editOpen, setEditOpen] = useState(false);
  const [planForm, setPlanForm] = useState({});
  const [savingPlan, setSavingPlan] = useState(false);

  const [taskEdit, setTaskEdit] = useState(null);
  const [taskForm, setTaskForm] = useState({});
  const [savingTask, setSavingTask] = useState(false);

  const [addOpen, setAddOpen] = useState(false);
  const [availableTopics, setAvailableTopics] = useState([]);
  const [newTask, setNewTask] = useState({
    topic_id: '',
    task_type: 'practice',
    scheduled_date: '',
    estimated_minutes: '45',
    notes: '',
  });
  const [addingTask, setAddingTask] = useState(false);

  const loadPlan = useCallback(() => {
    setLoading(true);
    setError('');
    plannerApi
      .getPlan(planId)
      .then((res) => {
        setPlan(res);
        setPlanForm({
          title: res.title,
          hours_mode: res.hours_mode || 'daily',
          daily_study_hours: String(res.daily_study_hours),
          weekly_study_hours: res.weekly_study_hours ? String(res.weekly_study_hours) : '',
          study_days_of_week: res.study_days_of_week || [0, 1, 2, 3, 4, 5, 6],
          target_completion_date: res.target_completion_date,
          status: res.status,
          difficulty_preference: res.difficulty_preference,
        });
        setNewTask((prev) => ({
          ...prev,
          scheduled_date: prev.scheduled_date || res.start_date,
        }));
      })
      .catch((err) => setError(err.message || 'Could not load study plan.'))
      .finally(() => setLoading(false));
  }, [planId]);

  useEffect(() => {
    loadPlan();
  }, [loadPlan]);

  async function openAddTask() {
    setAddOpen(true);
    if (!plan || availableTopics.length > 0) return;
    try {
      const sems = await academicApi.listSemesters(plan.syllabus_version_id);
      const topics = [];
      for (const sem of sems.items || sems || []) {
        const subjs = await academicApi.listSubjects(sem.id);
        for (const s of subjs.items || subjs || []) {
          if (plan.subject_id && s.id !== plan.subject_id) continue;
          const detail = await academicApi.getSubject(s.id);
          for (const u of detail.units || []) {
            for (const t of u.topics || []) {
              topics.push({
                id: t.id,
                label: `${s.code} • U${u.unit_number}: ${t.title}`,
              });
            }
          }
        }
      }
      setAvailableTopics(topics);
      if (topics[0]) setNewTask((prev) => ({ ...prev, topic_id: topics[0].id }));
    } catch {
      toast.error('Could not load syllabus topics.');
    }
  }

  async function handleSetTaskStatus(task, nextStatus) {
    try {
      const updated = await plannerApi.updateTask(plan.id, task.id, {
        task_status: nextStatus,
        is_completed: nextStatus === 'completed',
        sync_topic_progress: true,
      });
      setPlan(updated);
      toast.success(
        nextStatus === 'completed'
          ? 'Task & topic marked complete.'
          : nextStatus === 'in_progress'
            ? 'Task marked in progress.'
            : 'Task moved to pending.'
      );
    } catch (err) {
      toast.error(err.message || 'Could not update task.');
    }
  }

  async function handleToggleComplete(task) {
    return handleSetTaskStatus(task, task.is_completed ? 'pending' : 'completed');
  }

  function toggleEditStudyDay(dayIndex) {
    setPlanForm((prev) => {
      const current = prev.study_days_of_week || [0, 1, 2, 3, 4, 5, 6];
      const exists = current.includes(dayIndex);
      if (exists && current.length <= 1) return prev;
      const next = exists
        ? current.filter((d) => d !== dayIndex)
        : [...current, dayIndex].sort((a, b) => a - b);
      return { ...prev, study_days_of_week: next };
    });
  }

  async function handleSavePlan(e) {
    e.preventDefault();
    setSavingPlan(true);
    try {
      const updated = await plannerApi.updatePlan(plan.id, {
        title: planForm.title,
        hours_mode: planForm.hours_mode,
        daily_study_hours: Number(planForm.daily_study_hours),
        weekly_study_hours:
          planForm.hours_mode === 'weekly' && planForm.weekly_study_hours
            ? Number(planForm.weekly_study_hours)
            : null,
        study_days_of_week: planForm.study_days_of_week,
        target_completion_date: planForm.target_completion_date,
        status: planForm.status,
        difficulty_preference: planForm.difficulty_preference,
      });
      setPlan(updated);
      setEditOpen(false);
      toast.success('Study plan updated.');
    } catch (err) {
      toast.error(err.message || 'Could not update plan.');
    } finally {
      setSavingPlan(false);
    }
  }

  async function handleSaveTask(e) {
    e.preventDefault();
    if (!taskEdit) return;
    setSavingTask(true);
    try {
      const updated = await plannerApi.updateTask(plan.id, taskEdit.id, {
        task_type: taskForm.task_type,
        scheduled_date: taskForm.scheduled_date,
        estimated_minutes: Number(taskForm.estimated_minutes),
        notes: taskForm.notes || null,
      });
      setPlan(updated);
      setTaskEdit(null);
      toast.success('Task rescheduled.');
    } catch (err) {
      toast.error(err.message || 'Could not reschedule task.');
    } finally {
      setSavingTask(false);
    }
  }

  async function handleAddTask(e) {
    e.preventDefault();
    if (!newTask.topic_id) return;
    setAddingTask(true);
    try {
      const updated = await plannerApi.createTask(plan.id, {
        topic_id: newTask.topic_id,
        task_type: newTask.task_type,
        scheduled_date: newTask.scheduled_date,
        estimated_minutes: Number(newTask.estimated_minutes),
        notes: newTask.notes.trim() || null,
      });
      setPlan(updated);
      setAddOpen(false);
      setNewTask((prev) => ({ ...prev, notes: '' }));
      toast.success('Manual task added.');
    } catch (err) {
      toast.error(err.message || 'Could not add task.');
    } finally {
      setAddingTask(false);
    }
  }

  async function handleDeleteTask(taskId) {
    try {
      await plannerApi.deleteTask(plan.id, taskId);
      toast.success('Task removed.');
      loadPlan();
    } catch (err) {
      toast.error(err.message || 'Could not remove task.');
    }
  }

  const todayIso = new Date().toISOString().slice(0, 10);
  const filteredTasks = (plan?.tasks || []).filter((tk) => {
    if (scheduleView === 'daily') return tk.scheduled_date === todayIso;
    if (scheduleView === 'overdue') return tk.is_overdue;
    return true;
  });

  const grouped = {};
  filteredTasks.forEach((tk) => {
    if (!grouped[tk.week_number]) grouped[tk.week_number] = [];
    grouped[tk.week_number].push(tk);
  });
  const weeks = Object.keys(grouped)
    .map(Number)
    .sort((a, b) => a - b);

  const meta = plan?.generation_meta_json || {};
  const aiTips = meta.ai_tips;

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-10 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            to="/planner"
            className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-[#444444]"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Back to Study Planner
          </Link>
          {plan && (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" onClick={() => setEditOpen(true)}>
                <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                Edit Settings
              </Button>
              <Button variant="primary" size="sm" onClick={openAddTask}>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Add Task
              </Button>
            </div>
          )}
        </div>

        {loading && <Skeleton className="h-64" />}
        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && plan && (
          <>
            <Card className="border-line bg-card">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={plan.status === 'completed' ? 'lime' : 'violet'} className="capitalize">
                  {plan.status}
                </Badge>
                <Badge variant="neutral">v{plan.version_number}</Badge>
                <Badge variant={meta.manual_edits_count > 0 ? 'ivory' : 'dashed'}>
                  {meta.manual_edits_count > 0
                    ? `Student Adjusted (${meta.manual_edits_count} edits)`
                    : 'AI Suggested Schedule'}
                </Badge>
              </div>
              <h1 className="mt-3 font-display text-2xl font-bold text-[#111111] sm:text-3xl">
                {plan.title}
              </h1>
              <p className="mt-1 text-xs text-muted">
                {plan.start_date} → {plan.target_completion_date} •{' '}
                {plan.hours_mode === 'weekly' && plan.weekly_study_hours
                  ? `${plan.weekly_study_hours}h/week`
                  : `${plan.daily_study_hours}h/day`}{' '}
                •{' '}
                {(plan.study_days_of_week || [0, 1, 2, 3, 4, 5, 6])
                  .map((d) => WEEKDAYS.find((w) => w.d === d)?.label)
                  .filter(Boolean)
                  .join('/')}{' '}
                • {plan.preferred_language.toUpperCase()} •{' '}
                <span className="capitalize">{plan.difficulty_preference}</span>
              </p>

              <div className="mt-5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                  <span>
                    {plan.completed_tasks} done • {plan.in_progress_tasks || 0} in progress •{' '}
                    {plan.pending_tasks || 0} pending
                    {plan.overdue_tasks > 0 ? (
                      <span className="ml-1.5 font-semibold text-[#111111]">
                        • {plan.overdue_tasks} overdue
                      </span>
                    ) : null}
                  </span>
                  <span className="font-semibold text-[#111111]">
                    {plan.completion_percent}% •{' '}
                    {Math.round(((plan.remaining_estimated_minutes || 0) / 60) * 10) / 10}h left
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#E5E5E5]">
                  <div
                    className="h-full rounded-full bg-black transition-all"
                    style={{ width: `${plan.completion_percent}%` }}
                  />
                </div>
              </div>
            </Card>

            {/* Schedule View Tabs */}
            <div className="flex flex-wrap gap-2">
              {[
                { key: 'weekly', label: `All / Weekly (${plan.total_tasks})` },
                { key: 'daily', label: 'Today (Daily)' },
                { key: 'overdue', label: `Overdue (${plan.overdue_tasks || 0})` },
              ].map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setScheduleView(tab.key)}
                  className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                    scheduleView === tab.key
                      ? 'border-black bg-[#EFEFEF] text-[#111111]'
                      : 'border-line-strong bg-surface text-muted hover:text-[#111111]'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {meta.warning_over_capacity && (
              <Alert variant="info">
                Estimated workload ({Math.round(meta.total_required_minutes / 60)}h) exceeds your
                target window capacity ({Math.round(meta.total_capacity_minutes / 60)}h). Consider
                extending the target date or increasing daily study hours.
              </Alert>
            )}

            {aiTips && (
              <Card className="border-line bg-[#F7F7F7]">
                <h2 className="flex items-center gap-2 font-display text-sm font-bold text-[#111111]">
                  <Sparkles className="h-4 w-4 text-[#444444]" aria-hidden="true" />
                  AI Pacing Advice ({aiTips.model || 'Gemini'})
                </h2>
                <p className="mt-2 text-xs leading-relaxed text-[#555555]">{aiTips.pacing_summary}</p>
                {aiTips.focus_tips?.length > 0 && (
                  <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-[#111111]">
                    {aiTips.focus_tips.map((tip, i) => (
                      <li key={i}>{tip}</li>
                    ))}
                  </ul>
                )}
                <p className="mt-2.5 text-xs italic text-muted">{aiTips.revision_advice}</p>
              </Card>
            )}

            {/* Week-grouped tasks */}
            {weeks.length === 0 ? (
              <Card>
                <p className="text-sm text-muted">
                  {scheduleView === 'daily'
                    ? 'No tasks scheduled for today.'
                    : scheduleView === 'overdue'
                      ? 'Great job — you have no overdue tasks!'
                      : 'No tasks scheduled yet. Click “Add Task” to schedule a topic.'}
                </p>
              </Card>
            ) : (
              weeks.map((wk) => (
                <Card key={wk} className="space-y-3.5">
                  <h2 className="flex items-center gap-2 font-display text-base font-bold text-[#111111]">
                    <Calendar className="h-4 w-4 text-[#444444]" aria-hidden="true" />
                    Week {wk}
                  </h2>
                  <div className="space-y-2.5">
                    {grouped[wk].map((tk) => (
                      <div
                        key={tk.id}
                        className={`flex flex-wrap items-start justify-between gap-3 rounded-xl border px-4 py-3.5 text-xs transition-colors ${
                          tk.is_completed
                            ? 'border-line-strong bg-surface'
                            : 'border-line bg-surface hover:border-line-strong'
                        }`}
                      >
                        <div className="flex min-w-0 items-start gap-3">
                          <button
                            type="button"
                            onClick={() => handleToggleComplete(tk)}
                            className="mt-0.5 shrink-0 transition-transform hover:scale-110"
                            aria-label={
                              tk.is_completed ? 'Mark incomplete' : 'Mark task complete'
                            }
                          >
                            {tk.is_completed ? (
                              <CheckCircle2 className="h-4 w-4 text-[#111111]" />
                            ) : (
                              <Circle className="h-4 w-4 text-muted hover:text-[#444444]" />
                            )}
                          </button>
                          <div className="min-w-0">
                            <p
                              className={`text-sm font-semibold ${
                                tk.is_completed ? 'text-muted line-through' : 'text-[#111111]'
                              }`}
                            >
                              {tk.topic_title}
                            </p>
                            <p className="mt-0.5 text-muted">
                              {tk.subject_code} • Unit {tk.unit_number} •{' '}
                              <span className="capitalize">{tk.task_type}</span> •{' '}
                              <Clock className="inline h-3 w-3" /> {tk.estimated_minutes}m •{' '}
                              {tk.scheduled_date}
                            </p>
                            {tk.notes && <p className="mt-1 text-[#555555]">{tk.notes}</p>}
                            <div className="mt-2 flex flex-wrap gap-1.5">
                              <Badge variant={tk.is_student_edited ? 'ivory' : 'dashed'}>
                                {tk.is_student_edited ? 'Student Edited' : 'AI Suggested'}
                              </Badge>
                              {tk.is_overdue && <Badge variant="danger">Overdue</Badge>}
                              <Badge
                                variant={
                                  tk.task_status === 'completed'
                                    ? 'lime'
                                    : tk.task_status === 'in_progress'
                                      ? 'violet'
                                      : 'neutral'
                                }
                              >
                                {(tk.task_status || 'pending').replace('_', ' ')}
                              </Badge>
                              {(tk.recommended_video_url || tk.recommended_resource_url) && (
                                <a
                                  href={tk.recommended_video_url || tk.recommended_resource_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 rounded-lg border border-line-strong bg-card px-2 py-0.5 text-[11px] font-medium text-[#444444] hover:underline"
                                >
                                  {tk.recommended_video_title ||
                                    tk.recommended_resource_title ||
                                    'Linked Resource'}
                                  <ExternalLink className="h-2.5 w-2.5" />
                                </a>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <select
                            aria-label={`Status for ${tk.topic_title}`}
                            value={tk.task_status || (tk.is_completed ? 'completed' : 'pending')}
                            onChange={(e) => handleSetTaskStatus(tk, e.target.value)}
                            className="rounded-lg border border-line-strong bg-card px-2 py-1 text-[11px] font-medium text-[#111111] focus:border-black focus:outline-none"
                          >
                            <option value="pending">Pending</option>
                            <option value="in_progress">In Progress</option>
                            <option value="completed">Completed</option>
                          </select>
                          <button
                            type="button"
                            onClick={() => {
                              setTaskEdit(tk);
                              setTaskForm({
                                task_type: tk.task_type,
                                scheduled_date: tk.scheduled_date,
                                estimated_minutes: String(tk.estimated_minutes),
                                notes: tk.notes || '',
                              });
                            }}
                            className="rounded-lg border border-line-strong bg-card px-2.5 py-1 text-[11px] font-medium text-[#555555] transition-colors hover:border-[#999999] hover:text-[#111111]"
                          >
                            Reschedule
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteTask(tk.id)}
                            className="rounded-lg p-1.5 text-muted transition-colors hover:bg-elevated hover:text-[#111111]"
                            aria-label="Delete task"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </Card>
              ))
            )}
          </>
        )}
      </div>

      {/* Edit Plan Settings Modal */}
      <Modal open={editOpen} onClose={() => setEditOpen(false)} title="Edit Study Plan Settings">
        <form onSubmit={handleSavePlan} className="space-y-4">
          <Input
            id="edit-plan-title"
            label="Plan Title"
            required
            value={planForm.title || ''}
            onChange={(e) => setPlanForm({ ...planForm, title: e.target.value })}
          />
          <div className="grid gap-3 sm:grid-cols-2">
            <Select
              id="edit-plan-mode"
              label="Study Target Mode"
              value={planForm.hours_mode || 'daily'}
              onChange={(e) => setPlanForm({ ...planForm, hours_mode: e.target.value })}
            >
              <option value="daily">Daily hours target</option>
              <option value="weekly">Weekly hours target</option>
            </Select>
            {planForm.hours_mode === 'weekly' ? (
              <Input
                id="edit-plan-weekly-hours"
                label="Weekly Hours"
                type="number"
                step="0.5"
                min="1"
                max="112"
                required
                value={planForm.weekly_study_hours || ''}
                onChange={(e) => setPlanForm({ ...planForm, weekly_study_hours: e.target.value })}
              />
            ) : (
              <Input
                id="edit-plan-hours"
                label="Daily Hours"
                type="number"
                step="0.5"
                min="0.5"
                max="16"
                required
                value={planForm.daily_study_hours || ''}
                onChange={(e) => setPlanForm({ ...planForm, daily_study_hours: e.target.value })}
              />
            )}
          </div>
          <div className="space-y-1.5">
            <p className="text-xs font-semibold text-[#555555]">Preferred Study Days</p>
            <div className="flex flex-wrap gap-1.5">
              {WEEKDAYS.map((wd) => {
                const active = (planForm.study_days_of_week || [0, 1, 2, 3, 4, 5, 6]).includes(
                  wd.d
                );
                return (
                  <button
                    key={wd.d}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggleEditStudyDay(wd.d)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition-colors ${
                      active
                        ? 'border-black bg-[#EFEFEF] text-[#111111]'
                        : 'border-line-strong bg-surface text-muted hover:text-[#111111]'
                    }`}
                  >
                    {wd.label}
                  </button>
                );
              })}
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Input
              id="edit-plan-target"
              label="Target Date"
              type="date"
              value={planForm.target_completion_date || ''}
              onChange={(e) =>
                setPlanForm({ ...planForm, target_completion_date: e.target.value })
              }
            />
            <Select
              id="edit-plan-status"
              label="Status"
              value={planForm.status || 'active'}
              onChange={(e) => setPlanForm({ ...planForm, status: e.target.value })}
            >
              <option value="active">Active</option>
              <option value="paused">Paused</option>
              <option value="completed">Completed</option>
              <option value="archived">Archived</option>
            </Select>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setEditOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="lime" loading={savingPlan}>
              Save Changes
            </Button>
          </div>
        </form>
      </Modal>

      {/* Reschedule Task Modal */}
      <Modal open={Boolean(taskEdit)} onClose={() => setTaskEdit(null)} title="Reschedule Task">
        <form onSubmit={handleSaveTask} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Input
              id="resched-date"
              label="Scheduled Date"
              type="date"
              required
              value={taskForm.scheduled_date || ''}
              onChange={(e) => setTaskForm({ ...taskForm, scheduled_date: e.target.value })}
            />
            <Input
              id="resched-min"
              label="Minutes"
              type="number"
              min="10"
              max="960"
              required
              value={taskForm.estimated_minutes || ''}
              onChange={(e) => setTaskForm({ ...taskForm, estimated_minutes: e.target.value })}
            />
          </div>
          <Select
            id="resched-type"
            label="Task Type"
            value={taskForm.task_type || 'learn'}
            onChange={(e) => setTaskForm({ ...taskForm, task_type: e.target.value })}
          >
            <option value="learn">Learn</option>
            <option value="practice">Practice</option>
            <option value="revision">Revision</option>
            <option value="buffer">Buffer</option>
          </Select>
          <Input
            id="resched-notes"
            label="Notes"
            value={taskForm.notes || ''}
            onChange={(e) => setTaskForm({ ...taskForm, notes: e.target.value })}
          />
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setTaskEdit(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={savingTask}>
              Save Task
            </Button>
          </div>
        </form>
      </Modal>

      {/* Add Manual Task Modal */}
      <Modal open={addOpen} onClose={() => setAddOpen(false)} title="Add Manual Study Task">
        <form onSubmit={handleAddTask} className="space-y-4">
          <Select
            id="add-task-topic"
            label="Syllabus Topic"
            required
            value={newTask.topic_id}
            onChange={(e) => setNewTask({ ...newTask, topic_id: e.target.value })}
          >
            <option value="">Select topic...</option>
            {availableTopics.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}
              </option>
            ))}
          </Select>
          <div className="grid gap-3 sm:grid-cols-3">
            <Select
              id="add-task-type"
              label="Type"
              value={newTask.task_type}
              onChange={(e) => setNewTask({ ...newTask, task_type: e.target.value })}
            >
              <option value="learn">Learn</option>
              <option value="practice">Practice</option>
              <option value="revision">Revision</option>
              <option value="buffer">Buffer</option>
            </Select>
            <Input
              id="add-task-date"
              label="Date"
              type="date"
              required
              value={newTask.scheduled_date}
              onChange={(e) => setNewTask({ ...newTask, scheduled_date: e.target.value })}
            />
            <Input
              id="add-task-min"
              label="Minutes"
              type="number"
              min="10"
              max="960"
              required
              value={newTask.estimated_minutes}
              onChange={(e) => setNewTask({ ...newTask, estimated_minutes: e.target.value })}
            />
          </div>
          <Input
            id="add-task-notes"
            label="Notes (optional)"
            value={newTask.notes}
            onChange={(e) => setNewTask({ ...newTask, notes: e.target.value })}
          />
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setAddOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={addingTask}>
              Add Task
            </Button>
          </div>
        </form>
      </Modal>
    </PublicLayout>
  );
}
