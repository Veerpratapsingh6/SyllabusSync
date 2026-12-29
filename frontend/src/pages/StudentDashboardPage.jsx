import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  Bookmark,
  CalendarDays,
  CheckCircle2,
  GitCompare,
  GraduationCap,
  HelpCircle,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { plannerApi } from '../api/plannerApi.js';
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

export function StudentDashboardPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    plannerApi
      .getDashboard()
      .then((res) => setData(res))
      .catch((err) => setError(err.message || 'Could not load student dashboard.'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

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
            <Card className="relative border-electric/30 bg-gradient-to-br from-card via-surface to-card">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
                    Student Dashboard
                  </p>
                  <h1 className="mt-1.5 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
                    Welcome back, {data.user_name}
                  </h1>
                  <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-muted">
                    <GraduationCap className="h-4 w-4 shrink-0 text-lime" aria-hidden="true" />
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

            {/* Three Strictly Independent Planes + Planner Stats */}
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
              <Card className="space-y-3 border-lime/25">
                <p className="text-xs font-semibold uppercase tracking-wide text-lime">
                  Your Learning Progress
                </p>
                <p className="font-display text-3xl font-bold text-lime">{studentPct}%</p>
                <div className="h-2 w-full overflow-hidden rounded-full bg-surface">
                  <div
                    className="h-full rounded-full bg-lime transition-all"
                    style={{ width: `${studentPct}%` }}
                  />
                </div>
                <p className="text-[11px] text-muted">
                  Completed: {prog.completed || 0} • In Progress: {prog.in_progress || 0} •
                  Revision: {prog.needs_revision || 0}
                </p>
              </Card>

              <Card className="space-y-3 border-electric/25">
                <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-electric-soft">
                  <Sparkles className="h-3.5 w-3.5 text-electric-soft" aria-hidden="true" />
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

              <Card className="space-y-3 border-ivory/15">
                <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-ivory">
                  <ShieldCheck className="h-3.5 w-3.5 text-ivory" aria-hidden="true" />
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
                <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-ivory-dim">
                  <CalendarDays className="h-3.5 w-3.5 text-electric-soft" aria-hidden="true" />
                  Study Planner &amp; Saved
                </p>
                <p className="font-display text-3xl font-bold text-ivory">
                  {stats.completed_tasks || 0}
                  <span className="text-xl text-muted">/{stats.total_tasks || 0}</span>
                  <span className="ml-2 text-xs font-normal text-muted">tasks done</span>
                </p>
                <div className="flex flex-wrap gap-3 text-[11px] text-muted">
                  <span className="inline-flex items-center gap-1">
                    <Bookmark className="h-3 w-3 text-electric-soft" />
                    {stats.bookmarks_count || 0} bookmarks
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <GitCompare className="h-3 w-3 text-lime" />
                    {stats.saved_comparisons_count || 0} comparisons
                  </span>
                </div>
              </Card>
            </div>

            {/* Enrolled Subjects */}
            <section className="space-y-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-display text-lg font-bold text-ivory">Enrolled Subjects</h2>
                <Link
                  to="/universities"
                  className="text-xs font-semibold text-electric-soft hover:text-ivory hover:underline"
                >
                  Explore Universities &amp; Syllabi →
                </Link>
              </div>

              {data.enrolled_subjects.length === 0 ? (
                <Card>
                  <p className="text-sm leading-relaxed text-muted">
                    No subjects are linked to your current profile yet. Select your university,
                    programme, syllabus version, and semester in{' '}
                    <Link to="/universities" className="font-medium text-electric-soft hover:underline">
                      University Explorer
                    </Link>{' '}
                    or upload your syllabus PDF in{' '}
                    <Link to="/syllabi" className="font-medium text-lime hover:underline">
                      Syllabus Upload
                    </Link>
                    .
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
                        <h3 className="mt-2.5 text-base font-semibold text-ivory">{subj.title}</h3>

                        <div className="mt-3.5 space-y-1.5">
                          <div className="flex items-center justify-between text-xs text-muted">
                            <span>Your Progress</span>
                            <span className="font-semibold text-lime">
                              {subj.student_completion_percent}%
                            </span>
                          </div>
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface">
                            <div
                              className="h-full rounded-full bg-lime transition-all"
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
                          className="rounded-lg border border-line-strong bg-surface px-3 py-1.5 font-medium text-ivory transition-colors hover:border-electric/50"
                        >
                          Syllabus
                        </Link>
                        <Link
                          to={`/coverage/${subj.subject_id}`}
                          className="rounded-lg border border-electric/40 bg-electric/15 px-3 py-1.5 font-medium text-electric-soft transition-colors hover:bg-electric/25"
                        >
                          Coverage
                        </Link>
                        <Link
                          to={`/compare/${subj.subject_id}`}
                          className="rounded-lg border border-line-strong bg-surface px-3 py-1.5 font-medium text-ivory transition-colors hover:border-electric/50"
                        >
                          Compare
                        </Link>
                        <Link
                          to={`/books/${subj.subject_id}`}
                          className="rounded-lg border border-line-strong bg-surface px-3 py-1.5 font-medium text-ivory transition-colors hover:border-electric/50"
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
                  <h2 className="font-display text-base font-bold text-ivory">Active Study Plans</h2>
                  <Link
                    to="/planner"
                    className="inline-flex items-center gap-1 text-xs font-semibold text-electric-soft hover:text-ivory hover:underline"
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
                          className="block rounded-xl border border-line bg-surface p-3.5 transition-all hover:border-electric/50 hover:bg-elevated/60"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="text-sm font-semibold text-ivory">{pl.title}</p>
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
                              className="h-full rounded-full bg-lime"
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
                <h2 className="flex items-center gap-2 font-display text-base font-bold text-ivory">
                  <Activity className="h-4 w-4 text-lime" aria-hidden="true" />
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
                              className="font-medium text-ivory hover:text-electric-soft"
                            >
                              {item.title}
                            </Link>
                          ) : (
                            <p className="font-medium text-ivory">{item.title}</p>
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
