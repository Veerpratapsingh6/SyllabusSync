import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  CalendarDays,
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
import { ConfirmDialog } from '../components/ui/Modal.jsx';

function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

function plusDaysIso(days) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

const WEEKDAYS = [
  { d: 0, label: 'Mon' },
  { d: 1, label: 'Tue' },
  { d: 2, label: 'Wed' },
  { d: 3, label: 'Thu' },
  { d: 4, label: 'Fri' },
  { d: 5, label: 'Sat' },
  { d: 6, label: 'Sun' },
];

export function StudyPlannerPage() {
  const toast = useToast();
  const navigate = useNavigate();

  const [plans, setPlans] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  const [showCreate, setShowCreate] = useState(false);
  const [syllabusVersions, setSyllabusVersions] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [selectedSubjectIds, setSelectedSubjectIds] = useState([]);
  const [form, setForm] = useState({
    title: '',
    syllabus_version_id: '',
    subject_id: '',
    hours_mode: 'daily',
    daily_study_hours: '2.5',
    weekly_study_hours: '14',
    study_days_of_week: [0, 1, 2, 3, 4, 5, 6],
    start_date: todayIso(),
    target_completion_date: plusDaysIso(28),
    preferred_language: 'en',
    difficulty_preference: 'balanced',
    include_revision_and_buffer: true,
    exclude_completed_topics: true,
    use_ai_tips: true,
  });
  const [generating, setGenerating] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const loadPlans = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const list = await plannerApi.listPlans();
      setPlans(list || []);
    } catch (err) {
      setError(err.message || 'Could not load study plans.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPlans();
    academicApi
      .listSyllabusVersions({ page_size: 40 })
      .then((res) => setSyllabusVersions(res.items || res || []))
      .catch(() => {});
  }, [loadPlans]);

  useEffect(() => {
    if (!form.syllabus_version_id) {
      setSubjects([]);
      return;
    }
    let active = true;
    academicApi
      .listSemesters(form.syllabus_version_id)
      .then(async (sems) => {
        const list = sems.items || sems || [];
        const allSubjs = [];
        for (const sem of list) {
          try {
            const subRes = await academicApi.listSubjects(sem.id);
            allSubjs.push(...(subRes.items || subRes || []));
          } catch {
            // Skip inaccessible
          }
        }
        if (active) {
          setSubjects(allSubjs);
          setSelectedSubjectIds(allSubjs.map((s) => s.id));
        }
      })
      .catch(() => {
        if (active) setSubjects([]);
      });
    return () => {
      active = false;
    };
  }, [form.syllabus_version_id]);

  function toggleStudyDay(dayIdx) {
    setForm((prev) => {
      const has = prev.study_days_of_week.includes(dayIdx);
      if (has && prev.study_days_of_week.length === 1) return prev;
      const next = has
        ? prev.study_days_of_week.filter((d) => d !== dayIdx)
        : [...prev.study_days_of_week, dayIdx].sort((a, b) => a - b);
      return { ...prev, study_days_of_week: next };
    });
  }

  function toggleSubjectId(sid) {
    setSelectedSubjectIds((prev) =>
      prev.includes(sid) ? prev.filter((id) => id !== sid) : [...prev, sid]
    );
  }

  async function handleGenerate(e) {
    e.preventDefault();
    if (!form.syllabus_version_id) {
      toast.info('Select a syllabus version first.');
      return;
    }
    setGenerating(true);
    try {
      const created = await plannerApi.generatePlan({
        title: form.title.trim(),
        syllabus_version_id: form.syllabus_version_id,
        subject_id: selectedSubjectIds.length === 1 ? selectedSubjectIds[0] : null,
        subject_ids: selectedSubjectIds.length > 0 ? selectedSubjectIds : null,
        hours_mode: form.hours_mode,
        daily_study_hours: Number(form.daily_study_hours),
        weekly_study_hours:
          form.hours_mode === 'weekly' ? Number(form.weekly_study_hours) : null,
        study_days_of_week: form.study_days_of_week,
        start_date: form.start_date,
        target_completion_date: form.target_completion_date,
        preferred_language: form.preferred_language,
        difficulty_preference: form.difficulty_preference,
        include_revision_and_buffer: form.include_revision_and_buffer,
        exclude_completed_topics: form.exclude_completed_topics,
        use_ai_tips: form.use_ai_tips,
      });
      toast.success('Personalised study plan created!');
      navigate(`/planner/${created.id}`);
    } catch (err) {
      toast.error(err.message || 'Could not generate study plan.');
    } finally {
      setGenerating(false);
    }
  }

  async function handleDelete() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await plannerApi.deletePlan(deleteTarget.id);
      toast.success('Study plan deleted.');
      setPlans((prev) => prev.filter((p) => p.id !== deleteTarget.id));
      setDeleteTarget(null);
    } catch (err) {
      toast.error(err.message || 'Could not delete study plan.');
    } finally {
      setDeleting(false);
    }
  }

  const filtered = plans.filter((p) => statusFilter === 'all' || p.status === statusFilter);

  return (
    <PublicLayout>
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-[#444444]">
              Scheduling &amp; Pacing
            </p>
            <h1 className="mt-1 flex items-center gap-2.5 font-display text-2xl font-bold tracking-tight text-[#111111] sm:text-3xl">
              <CalendarDays className="h-6 w-6 shrink-0 text-[#111111]" aria-hidden="true" />
              Personalised Study Planner
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-muted">
              Generate actionable schedules directly from real syllabus topics and linked
              resources. Manually adjust tasks anytime — AI suggestions remain clearly labeled.
            </p>
          </div>
          <Button variant="primary" size="sm" onClick={() => setShowCreate((prev) => !prev)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {showCreate ? 'Close Generator' : 'New Study Plan'}
          </Button>
        </div>

        {/* Plan Generator Form */}
        {showCreate && (
          <Card className="border-line">
            <h2 className="flex items-center gap-2 font-display text-base font-bold text-[#111111]">
              <Sparkles className="h-4 w-4 text-[#444444]" aria-hidden="true" />
              Generate Syllabus-Backed Study Plan
            </h2>
            <form onSubmit={handleGenerate} className="mt-5 space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Input
                  id="sp-title"
                  label="Plan Title"
                  required
                  placeholder="e.g., Semester 4 Midterm Sprint"
                  value={form.title}
                  onChange={(e) => setForm({ ...form, title: e.target.value })}
                />
                <Select
                  id="sp-version"
                  label="Confirmed Syllabus Version"
                  required
                  value={form.syllabus_version_id}
                  onChange={(e) =>
                    setForm({ ...form, syllabus_version_id: e.target.value, subject_id: '' })
                  }
                >
                  <option value="">Choose syllabus version...</option>
                  {syllabusVersions.map((sv) => (
                    <option key={sv.id} value={sv.id}>
                      {sv.version_label} ({sv.visibility})
                    </option>
                  ))}
                </Select>
              </div>

              <div className="grid gap-4 sm:grid-cols-3">
                <Select
                  id="sp-mode"
                  label="Study Target Mode"
                  value={form.hours_mode}
                  onChange={(e) => setForm({ ...form, hours_mode: e.target.value })}
                >
                  <option value="daily">Daily hours target</option>
                  <option value="weekly">Weekly hours target</option>
                </Select>
                {form.hours_mode === 'weekly' ? (
                  <Input
                    id="sp-weekly-hours"
                    label="Weekly Study Hours"
                    type="number"
                    step="0.5"
                    min="1"
                    max="112"
                    required
                    value={form.weekly_study_hours}
                    onChange={(e) => setForm({ ...form, weekly_study_hours: e.target.value })}
                  />
                ) : (
                  <Input
                    id="sp-hours"
                    label="Daily Study Hours"
                    type="number"
                    step="0.5"
                    min="0.5"
                    max="16"
                    required
                    value={form.daily_study_hours}
                    onChange={(e) => setForm({ ...form, daily_study_hours: e.target.value })}
                  />
                )}
                <Select
                  id="sp-lang"
                  label="Resource Language"
                  value={form.preferred_language}
                  onChange={(e) => setForm({ ...form, preferred_language: e.target.value })}
                >
                  <option value="en">English</option>
                  <option value="hi">Hindi</option>
                  <option value="both">Both (English + Hindi)</option>
                </Select>
              </div>

              <div className="space-y-2">
                <p className="text-xs font-semibold text-[#555555]">Preferred Study Days</p>
                <div className="flex flex-wrap gap-2">
                  {WEEKDAYS.map((wd) => {
                    const active = form.study_days_of_week.includes(wd.d);
                    return (
                      <button
                        key={wd.d}
                        type="button"
                        aria-pressed={active}
                        onClick={() => toggleStudyDay(wd.d)}
                        className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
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

              {subjects.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[#555555]">
                      Subjects to Include ({selectedSubjectIds.length}/{subjects.length})
                    </span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => setSelectedSubjectIds(subjects.map((s) => s.id))}
                        className="text-[#444444] hover:underline"
                      >
                        All
                      </button>
                      <button
                        type="button"
                        onClick={() => setSelectedSubjectIds([])}
                        className="text-muted hover:underline"
                      >
                        Clear
                      </button>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {subjects.map((s) => {
                      const checked = selectedSubjectIds.includes(s.id);
                      return (
                        <button
                          key={s.id}
                          type="button"
                          aria-pressed={checked}
                          onClick={() => toggleSubjectId(s.id)}
                          className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                            checked
                              ? 'border-black/50 bg-[#F5F5F5] text-[#111111]'
                              : 'border-line-strong bg-surface text-muted hover:text-[#111111]'
                          }`}
                        >
                          {s.code}: {s.title}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="grid gap-4 sm:grid-cols-3">
                <Input
                  id="sp-start"
                  label="Start Date"
                  type="date"
                  required
                  value={form.start_date}
                  onChange={(e) => setForm({ ...form, start_date: e.target.value })}
                />
                <Input
                  id="sp-target"
                  label="Target Completion Date"
                  type="date"
                  required
                  value={form.target_completion_date}
                  onChange={(e) => setForm({ ...form, target_completion_date: e.target.value })}
                />
                <Select
                  id="sp-diff"
                  label="Pacing Preference"
                  value={form.difficulty_preference}
                  onChange={(e) => setForm({ ...form, difficulty_preference: e.target.value })}
                >
                  <option value="beginner">Beginner (extra buffer)</option>
                  <option value="balanced">Balanced</option>
                  <option value="intensive">Intensive (fast-paced)</option>
                </Select>
              </div>

              <div className="flex flex-wrap gap-6 pt-1 text-sm text-[#555555]">
                <label className="inline-flex cursor-pointer items-center gap-2.5">
                  <input
                    type="checkbox"
                    checked={form.include_revision_and_buffer}
                    onChange={(e) =>
                      setForm({ ...form, include_revision_and_buffer: e.target.checked })
                    }
                    className="h-4 w-4 rounded border-line-strong bg-surface accent-black"
                  />
                  Include spaced revision &amp; buffer slots
                </label>
                <label className="inline-flex cursor-pointer items-center gap-2.5">
                  <input
                    type="checkbox"
                    checked={form.exclude_completed_topics}
                    onChange={(e) =>
                      setForm({ ...form, exclude_completed_topics: e.target.checked })
                    }
                    className="h-4 w-4 rounded border-line-strong bg-surface accent-black"
                  />
                  Skip already-completed topics
                </label>
                <label className="inline-flex cursor-pointer items-center gap-2.5">
                  <input
                    type="checkbox"
                    checked={form.use_ai_tips}
                    onChange={(e) => setForm({ ...form, use_ai_tips: e.target.checked })}
                    className="h-4 w-4 rounded border-line-strong bg-surface accent-black"
                  />
                  Request optional Gemini pacing advice
                </label>
              </div>

              <div className="flex justify-end gap-2 border-t border-line pt-4">
                <Button variant="outline" onClick={() => setShowCreate(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="lime" loading={generating}>
                  Generate Plan
                </Button>
              </div>
            </form>
          </Card>
        )}

        {/* Filter bar */}
        <div className="flex flex-wrap gap-1.5">
          {['all', 'active', 'paused', 'completed', 'archived'].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`rounded-full border px-3.5 py-1 text-xs font-medium capitalize transition-colors ${
                statusFilter === st
                  ? 'border-black bg-[#EFEFEF] text-[#111111]'
                  : 'border-line-strong bg-surface text-muted hover:text-[#111111]'
              }`}
            >
              {st}
            </button>
          ))}
        </div>

        {loading && (
          <div className="grid gap-4 md:grid-cols-2">
            <Skeleton className="h-40" />
            <Skeleton className="h-40" />
          </div>
        )}
        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && !error && filtered.length === 0 && (
          <Card>
            <p className="text-sm text-muted">
              No study plans found. Click &ldquo;New Study Plan&rdquo; above to generate a
              schedule from your real syllabus topics.
            </p>
          </Card>
        )}

        {!loading && !error && filtered.length > 0 && (
          <div className="grid gap-4 md:grid-cols-2">
            {filtered.map((pl) => {
              const meta = pl.generation_meta_json || {};
              const edits = Number(meta.manual_edits_count || 0);
              return (
                <Card key={pl.id} interactive className="flex flex-col justify-between gap-4">
                  <div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Badge
                        variant={
                          pl.status === 'completed'
                            ? 'lime'
                            : pl.status === 'active'
                              ? 'violet'
                              : 'neutral'
                        }
                        className="capitalize"
                      >
                        {pl.status}
                      </Badge>
                      <Badge variant={edits > 0 ? 'ivory' : 'dashed'}>
                        {edits > 0 ? `Student Adjusted (${edits})` : 'AI Suggested'}
                      </Badge>
                    </div>
                    <h2 className="mt-3 text-base font-semibold text-[#111111]">{pl.title}</h2>
                    <p className="mt-1 text-xs text-muted">
                      {pl.start_date} → {pl.target_completion_date} • {pl.daily_study_hours}h/day •{' '}
                      <span className="capitalize">{pl.difficulty_preference}</span>
                    </p>

                    <div className="mt-4 h-2 w-full overflow-hidden rounded-full bg-[#E5E5E5]">
                      <div
                        className="h-full rounded-full bg-black transition-all"
                        style={{ width: `${pl.completion_percent}%` }}
                      />
                    </div>
                    <p className="mt-1.5 text-xs text-muted">
                      <span className="font-semibold text-[#111111]">{pl.completion_percent}%</span> •{' '}
                      {pl.completed_tasks}/{pl.total_tasks} tasks complete
                      {pl.remaining_estimated_minutes > 0
                        ? ` • ${Math.round(pl.remaining_estimated_minutes / 60 * 10) / 10}h remaining`
                        : ''}
                      {pl.overdue_tasks > 0 ? (
                        <span className="ml-2 font-semibold text-[#111111]">
                          • {pl.overdue_tasks} overdue
                        </span>
                      ) : null}
                    </p>
                    {pl.subject_codes?.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {pl.subject_codes.map((code) => (
                          <Badge key={code} variant="neutral">
                            {code}
                          </Badge>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="flex items-center justify-between border-t border-line pt-3.5">
                    <Link
                      to={`/planner/${pl.id}`}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#444444] hover:text-[#111111] hover:underline"
                    >
                      Open Schedule
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(pl)}
                      className="inline-flex items-center gap-1 text-xs text-muted transition-colors hover:text-[#111111]"
                      aria-label={`Delete ${pl.title}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      Delete
                    </button>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </div>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleDelete}
        title="Delete Study Plan?"
        description={`This permanently removes "${deleteTarget?.title || ''}" and all of its scheduled tasks. Your topic progress records remain intact.`}
        confirmLabel="Delete Plan"
        loading={deleting}
      />
    </PublicLayout>
  );
}
