import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Clock, Layers } from 'lucide-react';
import { academicApi } from '../api/academicApi.js';
import { plannerApi } from '../api/plannerApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Select } from '../components/ui/FormControls.jsx';

export function UnitTopicDetailsPage() {
  const { subjectId, topicId } = useParams();
  const { isAuthenticated } = useAuth();
  const toast = useToast();
  const [topic, setTopic] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [progStatus, setProgStatus] = useState('not_started');
  const [savingProg, setSavingProg] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    academicApi
      .getTopic(topicId)
      .then((data) => {
        if (!active) return;
        setTopic(data);
        setProgStatus(data.student_progress?.status || 'not_started');
      })
      .catch((err) => {
        if (active) setError(err.message || 'Could not load topic details.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [topicId]);

  async function handleSaveProgress() {
    if (!topic) return;
    setSavingProg(true);
    const pctMap = { not_started: 0, in_progress: 50, needs_revision: 75, completed: 100 };
    try {
      const updated = await plannerApi.upsertProgress({
        syllabus_version_id: topic.syllabus_version_id,
        topic_id: topic.id,
        status: progStatus,
        completion_percent: pctMap[progStatus] ?? 0,
      });
      setTopic((prev) => ({ ...prev, student_progress: updated }));
      toast.success('Your personal progress has been updated.');
    } catch (err) {
      toast.error(err.message || 'Could not update progress.');
    } finally {
      setSavingProg(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-4xl space-y-6 px-4 py-10 sm:px-6">
        <Link
          to={`/subjects/${subjectId}`}
          className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-electric-soft"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Subject Details
        </Link>

        {loading && <Skeleton className="h-64" />}
        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && topic && (
          <>
            <Card className="border-electric/30">
              <p className="text-xs text-muted">
                {topic.subject_code} • {topic.subject_title} • Unit {topic.unit_number}:{' '}
                {topic.unit_title}
              </p>
              <h1 className="mt-2 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
                {topic.title}
              </h1>
              <div className="mt-3.5 flex flex-wrap items-center gap-2">
                <Badge variant="violet" className="capitalize">
                  <Layers className="h-3 w-3" aria-hidden="true" />
                  {topic.difficulty_level}
                </Badge>
                {topic.estimated_minutes && (
                  <Badge variant="neutral">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    {topic.estimated_minutes} min est.
                  </Badge>
                )}
                {topic.is_verified_structure ? (
                  <Badge variant="lime">
                    <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                    Verified Structure
                  </Badge>
                ) : (
                  <Badge variant="dashed">Structure Unverified</Badge>
                )}
              </div>

              {topic.description && (
                <p className="mt-4 text-sm leading-relaxed text-muted">{topic.description}</p>
              )}

              {topic.keywords_json?.length > 0 && (
                <div className="mt-4 flex flex-wrap gap-1.5">
                  {topic.keywords_json.map((kw) => (
                    <span
                      key={kw}
                      className="rounded-lg border border-line-strong bg-surface px-2.5 py-0.5 text-xs text-ivory-dim"
                    >
                      {kw}
                    </span>
                  ))}
                </div>
              )}
            </Card>

            <Card>
              <h2 className="font-display text-lg font-bold text-ivory">Subtopics</h2>
              {topic.subtopics.length === 0 ? (
                <p className="mt-2 text-sm text-muted">No subtopics listed under this topic.</p>
              ) : (
                <ul className="mt-4 space-y-2.5">
                  {topic.subtopics.map((st) => (
                    <li
                      key={st.id}
                      className="rounded-xl border border-line bg-surface px-4 py-3 text-sm"
                    >
                      <p className="font-medium text-ivory">{st.title}</p>
                      {st.description && (
                        <p className="mt-1 text-xs text-muted">{st.description}</p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            {/* Independent state planes clearly separated */}
            <div className="grid gap-4 sm:grid-cols-2">
              <Card className="border-electric/25">
                <h2 className="text-xs font-semibold uppercase tracking-wide text-electric-soft">
                  AI Coverage Summary
                </h2>
                <p className="mt-1 text-xs text-muted">
                  Separate from human verification and student completion.
                </p>
                <div className="mt-3.5 flex flex-wrap gap-2">
                  <Badge variant="lime">
                    Fully: {topic.coverage_summary?.fully_covered ?? 0}
                  </Badge>
                  <Badge variant="violet">
                    Partial: {topic.coverage_summary?.partially_covered ?? 0}
                  </Badge>
                  <Badge variant="danger">Missing: {topic.coverage_summary?.missing ?? 0}</Badge>
                  <Badge variant="dashed">
                    Unknown: {topic.coverage_summary?.unknown_not_verified ?? 0}
                  </Badge>
                </div>
                <Link
                  to={`/coverage/${subjectId}`}
                  className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-electric-soft hover:underline"
                >
                  Inspect Full Coverage Evidence →
                </Link>
              </Card>

              <Card className="border-lime/25">
                <h2 className="text-xs font-semibold uppercase tracking-wide text-lime">
                  Your Learning Progress
                </h2>
                <p className="mt-1 text-xs text-muted">
                  Manual student status — never modified by AI coverage runs.
                </p>
                <div className="mt-3.5 space-y-3">
                  <Badge variant="lime" className="capitalize">
                    {topic.student_progress
                      ? `${topic.student_progress.status.replace('_', ' ')} (${topic.student_progress.completion_percent}%)`
                      : 'Not Started (0%)'}
                  </Badge>
                  {isAuthenticated && (
                    <div className="flex flex-wrap items-end gap-2 pt-1">
                      <div className="min-w-[160px] flex-1">
                        <Select
                          id="topic-prog-status"
                          value={progStatus}
                          onChange={(e) => setProgStatus(e.target.value)}
                          aria-label="Update topic learning progress"
                        >
                          <option value="not_started">Not Started (0%)</option>
                          <option value="in_progress">In Progress (50%)</option>
                          <option value="needs_revision">Needs Revision (75%)</option>
                          <option value="completed">Completed (100%)</option>
                        </Select>
                      </div>
                      <Button variant="lime" size="sm" onClick={handleSaveProgress} loading={savingProg}>
                        Save
                      </Button>
                    </div>
                  )}
                </div>
              </Card>
            </div>
          </>
        )}
      </div>
    </PublicLayout>
  );
}
