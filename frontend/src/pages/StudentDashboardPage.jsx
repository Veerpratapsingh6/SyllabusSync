import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  Bookmark,
  CalendarDays,
  CheckCircle2,
  Clock,
  ExternalLink,
  GraduationCap,
  HelpCircle,
  ListChecks,
  PlayCircle,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { plannerApi } from '../api/plannerApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';

function formatRelative(iso) {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return '';
  }
}

function setupStateBanner(state) {
  switch (state) {
    case 'no_syllabus_uploaded':
      return {
        variant: 'info',
        text: 'Upload your syllabus PDF once to extract subjects, generate playlists, and resume anytime.',
        ctaLabel: 'Upload Syllabus',
        ctaTo: '/syllabi',
      };
    case 'syllabus_uploaded_no_selection':
      return {
        variant: 'info',
        text: 'Your syllabus is saved. Select the subjects you want to focus on to unlock resource discovery.',
        ctaLabel: 'Select Subjects',
        ctaTo: '/syllabi',
      };
    case 'subjects_selected_no_resources':
      return {
        variant: 'info',
        text: 'Your subjects are saved. Generate playlists and topic-mapped resources once, then resume anytime.',
        ctaLabel: 'Generate Resources',
        ctaTo: '/syllabi',
      };
    case 'resource_generation_in_progress':
      return {
        variant: 'info',
        text: 'Resource discovery is currently running in the background for one or more saved subjects.',
        ctaLabel: 'View Progress',
        ctaTo: null,
      };
    case 'learning_path_partial':
      return {
        variant: 'info',
        text: 'Some saved subjects have partial or quota-limited learning paths. Existing results remain safe to study.',
        ctaLabel: 'Open Syllabus',
        ctaTo: '/syllabi',
      };
    case 'learning_path_unavailable':
      return {
        variant: 'error',
        text: 'Your latest resource generation run failed for your saved subjects. You can retry without re-uploading.',
        ctaLabel: 'Open Syllabus',
        ctaTo: '/syllabi',
      };
    default:
      return null;
  }
}

function lpStatusBadge(status) {
  if (status === 'ready') return { variant: 'lime', label: 'Ready to Resume' };
  if (status === 'partial') return { variant: 'violet', label: 'Partially Ready' };
  if (status === 'in_progress') return { variant: 'violet', label: 'Generating' };
  if (status === 'unavailable') return { variant: 'danger', label: 'Unavailable' };
  return { variant: 'dashed', label: 'Not Generated' };
}

export function StudentDashboardPage() {
  const { initializing, isAuthenticated } = useAuth();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    plannerApi
      .getDashboard()
      .then((dash) => setData(dash))
      .catch((err) => setError(err?.message || 'Could not load student dashboard.'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (initializing) {
      setLoading(true);
      return;
    }
    if (!isAuthenticated) {
      setLoading(false);
      return;
    }
    load();
  }, [initializing, isAuthenticated, load]);

  const ctx = data?.academic_context || {};
  const prog = data?.student_progress_counts || {};
  const ai = data?.ai_coverage_counts || {};
  const hum = data?.human_verification_counts || {};
  const stats = data?.study_stats || {};
  const totalTopics = data?.total_topics || 0;
  const studentPct =
    totalTopics > 0 ? Math.round(((prog.completed || 0) / totalTopics) * 100) : 0;

  return (
    <PublicLayout>
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
        {loading && (
          <div className="space-y-4">
            <Skeleton className="h-32" />
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
              <Skeleton className="h-36" />
              <Skeleton className="h-36" />
              <Skeleton className="h-36" />
              <Skeleton className="h-36" />
            </div>
            <Skeleton className="h-60" />
          </div>
        )}

        {!loading && error && (
          <Alert variant="error">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>{error}</span>
              <Button variant="outline" size="sm" onClick={load}>
                Retry
              </Button>
            </div>
          </Alert>
        )}

        {!loading && data && (
          <>
            {/* Academic Context Header */}
            <Card className="relative border-line bg-card">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <p className="text-xs font-semibold uppercase tracking-widest text-[#444444]">
                    Student Dashboard
                  </p>
                  <h1 className="mt-1.5 font-display text-2xl font-bold tracking-tight text-[#111111] sm:text-3xl">
                    Welcome back, {data.user_name}
                  </h1>
                  <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-muted">
                    <GraduationCap className="h-4 w-4 shrink-0 text-[#111111]" aria-hidden="true" />
                    {ctx.university_name || ctx.custom_university_name ? (
                      <span className="break-words">
                        {[
                          ctx.university_name || ctx.custom_university_name,
                          ctx.programme_name,
                          ctx.department_name,
                          ctx.current_semester_label,
                          ctx.syllabus_version_label
                            ? `Syllabus ${ctx.syllabus_version_label}`
                            : null,
                        ]
                          .filter(Boolean)
                          .join(' • ')}
                      </span>
                    ) : (
                      <span>No academic profile configured yet.</span>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap gap-2.5">
                  <Link to="/profile">
                    <Button variant="outline" size="sm">
                      Update Profile
                    </Button>
                  </Link>
                  <Link to="/planner">
                    <Button variant="primary" size="sm">
                      <CalendarDays className="h-3.5 w-3.5" aria-hidden="true" />
                      Study Planner
                    </Button>
                  </Link>
                </div>
              </div>
            </Card>

            {data.notices?.length > 0 && (
              <div className="space-y-2">
                {data.notices.map((n, idx) => (
                  <Alert key={idx} variant="info">
                    {n}
                  </Alert>
                ))}
              </div>
            )}

            {/* One-Time Syllabus Setup & Persistent Resume Learning */}
            {(() => {
              const banner = setupStateBanner(data.setup_state);
              const savedSubjects = data.saved_subjects || [];
              const savedSyllabi = data.saved_syllabi || [];
              const lastSubj = data.last_studied_subject;
              const upcoming = data.upcoming_tasks || [];
              const overdue = data.overdue_tasks || [];
              const ctaTo =
                banner?.ctaTo || data.last_accessed_learning_path?.url || '/syllabi';

              return (
                <section className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="font-display text-lg font-bold text-[#111111]">
                        Saved Subjects &amp; Resume Learning
                      </h2>
                      <p className="text-xs text-muted">
                        Opening a saved learning path reads persisted records only — zero
                        re-upload, zero automatic regeneration, zero YouTube quota used.
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      {data.last_accessed_learning_path?.url && (
                        <Link to={data.last_accessed_learning_path.url}>
                          <Button variant="outline" size="sm">
                            <ListChecks className="h-3.5 w-3.5" aria-hidden="true" />
                            Multi-Progress
                          </Button>
                        </Link>
                      )}
                      {savedSyllabi.length > 0 && (
                        <Link
                          to="/syllabi"
                          className="text-xs font-semibold text-[#111111] hover:underline"
                        >
                          Manage Saved Syllabus ({savedSyllabi.length}) →
                        </Link>
                      )}
                    </div>
                  </div>

                  {banner && (
                    <Alert variant={banner.variant}>
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <span>{banner.text}</span>
                        <Link to={ctaTo}>
                          <Button variant="lime" size="sm">
                            {banner.ctaLabel}
                          </Button>
                        </Link>
                      </div>
                    </Alert>
                  )}

                  {lastSubj && (
                    <Card className="flex flex-col gap-3 border-line-strong bg-surface sm:flex-row sm:items-center sm:justify-between">
                      <div className="min-w-0">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-[#111111]">
                          Last Studied Subject
                        </p>
                        <p className="mt-0.5 truncate text-sm font-bold text-[#111111]">
                          {lastSubj.code}: {lastSubj.title}
                        </p>
                        <p className="text-xs text-muted">
                          {lastSubj.completed_topics}/{lastSubj.total_topics} topics completed •{' '}
                          {lastSubj.completion_percent}% • Last studied{' '}
                          {formatRelative(lastSubj.last_studied_at)}
                        </p>
                      </div>
                      <Link to={lastSubj.resume_url} state={{ from: 'dashboard' }}>
                        <Button variant="lime" size="sm">
                          <PlayCircle className="h-4 w-4" aria-hidden="true" />
                          Continue Learning
                        </Button>
                      </Link>
                    </Card>
                  )}

                  {savedSubjects.length > 0 && (
                    <div className="grid gap-4 md:grid-cols-2">
                      {savedSubjects.map((ss) => {
                        const badge = lpStatusBadge(ss.learning_path_status);
                        return (
                          <Card
                            key={`${ss.syllabus_version_id}-${ss.subject_id}`}
                            className="flex flex-col justify-between gap-3 border-line"
                          >
                            <div className="space-y-2.5">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-mono text-xs font-semibold text-[#444444]">
                                  {ss.code}
                                </span>
                                <Badge variant={badge.variant}>{badge.label}</Badge>
                              </div>
                              <div>
                                <h3 className="text-base font-semibold text-[#111111]">{ss.title}</h3>
                                {ss.syllabus_version_label && (
                                  <p className="text-[11px] text-muted">
                                    Syllabus: {ss.syllabus_version_label} • Lang:{' '}
                                    {ss.preferred_language.toUpperCase()}
                                  </p>
                                )}
                              </div>
                              {ss.primary_playlist_title ? (
                                <p className="flex items-center gap-1.5 text-xs text-[#555555]">
                                  <PlayCircle className="h-3.5 w-3.5 shrink-0 text-[#111111]" />
                                  <span className="truncate">{ss.primary_playlist_title}</span>
                                </p>
                              ) : (
                                <p className="text-xs italic text-muted">
                                  No primary playlist saved yet.
                                </p>
                              )}
                              <div className="space-y-1">
                                <div className="flex justify-between text-xs text-muted">
                                  <span>
                                    Done: {ss.completed_topics} • Active: {ss.in_progress_topics}
                                    {ss.needs_revision_topics > 0
                                      ? ` • Revision: ${ss.needs_revision_topics}`
                                      : ''}{' '}
                                    • Pending: {ss.pending_topics}
                                  </span>
                                  <span className="font-semibold text-[#111111]">
                                    {ss.completion_percent}%
                                  </span>
                                </div>
                                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#E5E5E5]">
                                  <div
                                    className="h-full rounded-full bg-black transition-all"
                                    style={{ width: `${ss.completion_percent}%` }}
                                  />
                                </div>
                              </div>
                            </div>
                            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
                              <Link to={ss.resume_url} state={{ from: 'dashboard' }}>
                                <Button variant="lime" size="sm">
                                  {ss.learning_path_status === 'ready' ||
                                  ss.learning_path_status === 'partial'
                                    ? 'Resume Learning Path'
                                    : 'Open Subject'}
                                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                                </Button>
                              </Link>
                              {ss.primary_playlist_url && (
                                <a
                                  href={ss.primary_playlist_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 text-xs text-[#444444] hover:underline"
                                >
                                  Playlist
                                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                                </a>
                              )}
                            </div>
                          </Card>
                        );
                      })}
                    </div>
                  )}

                  {(overdue.length > 0 || upcoming.length > 0) && (
                    <div className="grid gap-4 md:grid-cols-2">
                      <Card className="space-y-3 border-line-strong">
                        <h3 className="flex items-center gap-2 text-sm font-bold text-[#111111]">
                          <Clock className="h-4 w-4" aria-hidden="true" />
                          Overdue Tasks ({overdue.length})
                        </h3>
                        {overdue.length === 0 ? (
                          <p className="text-xs text-muted">No overdue tasks — nicely on track!</p>
                        ) : (
                          <ul className="space-y-2 text-xs">
                            {overdue.slice(0, 5).map((tk) => (
                              <li
                                key={tk.id}
                                className="flex items-center justify-between gap-2 rounded-lg border border-line-strong bg-surface px-3 py-2"
                              >
                                <Link
                                  to={`/planner/${tk.study_plan_id}`}
                                  className="min-w-0 truncate font-medium text-[#111111] hover:text-[#111111]"
                                >
                                  {tk.subject_code}: {tk.topic_title}
                                </Link>
                                <span className="shrink-0 text-[#111111]">{tk.scheduled_date}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </Card>

                      <Card className="space-y-3">
                        <h3 className="flex items-center gap-2 text-sm font-bold text-[#111111]">
                          <CalendarDays className="h-4 w-4 text-[#444444]" aria-hidden="true" />
                          Upcoming 7 Days ({upcoming.length})
                        </h3>
                        {upcoming.length === 0 ? (
                          <p className="text-xs text-muted">No tasks due in the next 7 days.</p>
                        ) : (
                          <ul className="space-y-2 text-xs">
                            {upcoming.slice(0, 5).map((tk) => (
                              <li
                                key={tk.id}
                                className="flex items-center justify-between gap-2 rounded-lg border border-line bg-surface px-3 py-2"
                              >
                                <Link
                                  to={`/planner/${tk.study_plan_id}`}
                                  className="min-w-0 truncate font-medium text-[#111111] hover:text-[#444444]"
                                >
                                  {tk.subject_code}: {tk.topic_title}
                                </Link>
                                <span className="shrink-0 text-muted">{tk.scheduled_date}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </Card>
                    </div>
                  )}
                </section>
              );
            })()}

            {/* Three Strictly Independent Planes + Planner Stats */}
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
              <Card className="space-y-3 border-line">
                <p className="text-xs font-semibold uppercase tracking-wide text-[#111111]">
                  Your Learning Progress
                </p>
                <p className="font-display text-3xl font-bold text-[#111111]">{studentPct}%</p>
                <div
                  role="progressbar"
                  aria-label="Overall student learning progress"
                  aria-valuenow={studentPct}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="h-2 w-full overflow-hidden rounded-full bg-[#E5E5E5]"
                >
                  <div
                    className="h-full rounded-full bg-black transition-all"
                    style={{ width: `${studentPct}%` }}
                  />
                </div>
                <p className="text-[11px] text-muted">
                  Completed: {prog.completed || 0} • In Progress: {prog.in_progress || 0} •
                  Revision: {prog.needs_revision || 0}
                </p>
              </Card>

              <Card className="space-y-3 border-line">
                <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-[#444444]">
                  <Sparkles className="h-3.5 w-3.5 text-[#444444]" aria-hidden="true" />
                  AI Syllabus Coverage
                </p>
                <div className="flex flex-wrap gap-1.5">
                  <Badge variant="lime">
                    <CheckCircle2 className="h-3 w-3" />
                    Full: {ai.fully_covered || 0}
                  </Badge>
                  <Badge variant="violet">Partial: {ai.partially_covered || 0}</Badge>
                  <Badge variant="danger">
                    <XCircle className="h-3 w-3" />
                    Missing: {ai.missing || 0}
                  </Badge>
                  <Badge variant="dashed">
                    <HelpCircle className="h-3 w-3" />
                    Unknown: {ai.unknown_not_verified || 0}
                  </Badge>
                </div>
                <p className="text-[11px] text-muted">
                  Independent of your personal completion progress.
                </p>
              </Card>

              <Card className="space-y-3 border-line">
                <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-[#111111]">
                  <ShieldCheck className="h-3.5 w-3.5 text-[#111111]" aria-hidden="true" />
                  Human Verification Plane
                </p>
                <div className="flex flex-wrap gap-1.5">
                  <Badge variant="lime">Confirmed: {hum.confirmed || 0}</Badge>
                  <Badge variant="ivory">Corrected: {hum.corrected || 0}</Badge>
                  <Badge variant="danger">Disputed: {hum.disputed || 0}</Badge>
                  <Badge variant="dashed">Unverified: {hum.unverified || 0}</Badge>
                </div>
                <p className="text-[11px] text-muted">
                  Reviewer decisions never overwrite AI verdicts.
                </p>
              </Card>

              <Card className="space-y-3">
                <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-[#555555]">
                  <CalendarDays className="h-3.5 w-3.5 text-[#444444]" aria-hidden="true" />
                  Study Planner &amp; Saved
                </p>
                <p className="font-display text-3xl font-bold text-[#111111]">
                  {stats.completed_tasks || 0}
                  <span className="text-xl text-muted">/{stats.total_tasks || 0}</span>
                  <span className="ml-2 text-xs font-normal text-muted">tasks done</span>
                </p>
                <div className="flex flex-wrap gap-3 text-[11px] text-muted">
                  <span className="inline-flex items-center gap-1">
                    <Bookmark className="h-3 w-3 text-[#444444]" />
                    {stats.bookmarks_count || 0} bookmarks
                  </span>
                </div>
              </Card>
            </div>

            {/* Enrolled Subjects */}
            <section className="space-y-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-display text-lg font-bold text-[#111111]">Enrolled Subjects</h2>
                <Link
                  to="/syllabi"
                  className="text-xs font-semibold text-[#111111] hover:underline"
                >
                  Upload Syllabus →
                </Link>
              </div>

              {data.enrolled_subjects.length === 0 ? (
                <Card>
                  <p className="text-sm leading-relaxed text-[#666666]">
                    No subjects are linked to your current profile yet. Upload your syllabus PDF in{' '}
                    <Link to="/syllabi" className="font-medium text-[#111111] underline">
                      Syllabus Upload
                    </Link>{' '}
                    to extract subjects and build your learning path.
                  </p>
                </Card>
              ) : (
                <div className="grid gap-4 md:grid-cols-2">
                  {data.enrolled_subjects.map((subj) => (
                    <Card
                      key={subj.subject_id}
                      interactive
                      className="flex flex-col justify-between gap-4"
                    >
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Badge variant="violet">{subj.code}</Badge>
                          <span className="text-xs text-muted">
                            {subj.total_topics} topics • {subj.credits} credits
                          </span>
                        </div>
                        <h3 className="mt-2.5 text-base font-semibold text-[#111111]">{subj.title}</h3>

                        <div className="mt-3.5 space-y-1.5">
                          <div className="flex items-center justify-between text-xs text-muted">
                            <span>Your Progress</span>
                            <span className="font-semibold text-[#111111]">
                              {subj.student_completion_percent}%
                            </span>
                          </div>
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#E5E5E5]">
                            <div
                              className="h-full rounded-full bg-black transition-all"
                              style={{ width: `${subj.student_completion_percent}%` }}
                            />
                          </div>
                        </div>

                        <div className="mt-3.5 flex flex-wrap gap-1.5">
                          <Badge variant="lime">
                            Full: {subj.ai_coverage_counts.fully_covered || 0}
                          </Badge>
                          <Badge variant="violet">
                            Partial: {subj.ai_coverage_counts.partially_covered || 0}
                          </Badge>
                          <Badge variant="danger">
                            Missing: {subj.ai_coverage_counts.missing || 0}
                          </Badge>
                          <Badge variant="dashed">
                            Unknown: {subj.ai_coverage_counts.unknown_not_verified || 0}
                          </Badge>
                        </div>
                      </div>

                      <div className="flex flex-wrap gap-2 border-t border-line pt-3.5 text-xs">
                        <Link
                          to={`/subjects/${subj.subject_id}`}
                          className="rounded-lg border border-line-strong bg-surface px-3 py-1.5 font-medium text-[#111111] transition-colors hover:border-[#999999]"
                        >
                          Syllabus
                        </Link>
                        <Link
                          to={`/coverage/${subj.subject_id}`}
                          className="rounded-lg border border-line-strong bg-[#F5F5F5] px-3 py-1.5 font-medium text-[#111111] transition-colors hover:bg-[#E5E5E5]"
                        >
                          Coverage
                        </Link>
                        <Link
                          to={`/books/${subj.subject_id}`}
                          className="rounded-lg border border-line-strong bg-surface px-3 py-1.5 font-medium text-[#111111] transition-colors hover:border-[#999999]"
                        >
                          Books
                        </Link>
                      </div>
                    </Card>
                  ))}
                </div>
              )}
            </section>

            {/* Active Study Plans & Recent Activity */}
            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-display text-base font-bold text-[#111111]">Active Study Plans</h2>
                  <Link
                    to="/planner"
                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#444444] hover:text-[#111111] hover:underline"
                  >
                    Manage Plans
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                </div>
                {data.active_plans.length === 0 ? (
                  <p className="mt-3 text-sm text-muted">
                    No active study plans yet. Generate a syllabus-backed plan in the Study
                    Planner.
                  </p>
                ) : (
                  <ul className="mt-4 space-y-3">
                    {data.active_plans.map((pl) => (
                      <li key={pl.id}>
                        <Link
                          to={`/planner/${pl.id}`}
                          className="block rounded-xl border border-line bg-surface p-3.5 transition-all hover:border-[#999999] hover:bg-[#F5F5F5]"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="text-sm font-semibold text-[#111111]">{pl.title}</p>
                            <Badge variant={pl.origin === 'ai_suggested' ? 'violet' : 'ivory'}>
                              {pl.origin === 'ai_suggested'
                                ? 'AI Suggested'
                                : pl.origin === 'student_modified'
                                  ? 'Student Adjusted'
                                  : 'Manual'}
                            </Badge>
                          </div>
                          <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-card">
                            <div
                              className="h-full rounded-full bg-black"
                              style={{ width: `${pl.completion_percent}%` }}
                            />
                          </div>
                          <p className="mt-1.5 text-xs text-muted">
                            {pl.completed_tasks}/{pl.total_tasks} tasks ({pl.completion_percent}%) •
                            Target: {pl.target_completion_date}
                          </p>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card>
                <h2 className="flex items-center gap-2 font-display text-base font-bold text-[#111111]">
                  <Activity className="h-4 w-4 text-[#111111]" aria-hidden="true" />
                  Recent Activity
                </h2>
                {data.recent_activity.length === 0 ? (
                  <p className="mt-3 text-sm text-muted">
                    Your study activity (progress updates, completed tasks, bookmarks, and saved
                    comparisons) will appear here.
                  </p>
                ) : (
                  <ul className="mt-4 space-y-2.5">
                    {data.recent_activity.map((item, idx) => (
                      <li
                        key={idx}
                        className="flex items-start justify-between gap-3 rounded-xl border border-line bg-surface px-3.5 py-2.5 text-xs"
                      >
                        <div className="min-w-0">
                          {item.link ? (
                            <Link
                              to={item.link}
                              className="font-medium text-[#111111] hover:text-[#444444]"
                            >
                              {item.title}
                            </Link>
                          ) : (
                            <p className="font-medium text-[#111111]">{item.title}</p>
                          )}
                          {item.subtitle && (
                            <p className="mt-0.5 text-muted">{item.subtitle}</p>
                          )}
                        </div>
                        <span className="shrink-0 text-[11px] text-muted">
                          {formatRelative(item.timestamp)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>
          </>
        )}
      </div>
    </PublicLayout>
  );
}
