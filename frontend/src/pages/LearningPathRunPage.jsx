import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock,
  ExternalLink,
  Loader2,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { learningPathApi } from '../api/learningPathApi.js';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';

const STAGE_LABELS = {
  queued: 'Waiting in queue',
  discovering_playlists: 'Discovering YouTube playlists',
  syncing_videos: 'Syncing candidate playlist videos',
  mapping_topics: 'Mapping syllabus topics to videos',
  discovering_supplementary: 'Finding supplementary resources for gaps',
  checking_links: 'Verifying link availability',
  completed: 'Completed',
  interrupted: 'Interrupted',
};

function statusBadgeVariant(status) {
  if (status === 'completed') return 'lime';
  if (status === 'running' || status === 'queued') return 'violet';
  if (status === 'partial' || status === 'quota_limited') return 'dashed';
  return 'danger';
}

function formatLanguage(lang) {
  if (lang === 'hi') return 'Hindi';
  if (lang === 'both') return 'English & Hindi';
  return 'English';
}

export function LearningPathRunPage() {
  const { runId } = useParams();
  const toast = useToast();

  const [run, setRun] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retryingSubjectId, setRetryingSubjectId] = useState(null);
  const timerRef = useRef(null);

  const loadRun = useCallback(async () => {
    try {
      const data = await learningPathApi.getRun(runId);
      setRun(data);
      setError('');
      return data;
    } catch (err) {
      setError(err.message || 'Could not load resource generation run.');
      return null;
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    let active = true;
    loadRun().then((data) => {
      if (!active || !data) return;
      const hasActive = (data.items || []).some((i) =>
        ['queued', 'running'].includes(i.status)
      );
      if (hasActive) {
        timerRef.current = window.setInterval(async () => {
          const next = await loadRun();
          if (
            !next ||
            !(next.items || []).some((i) => ['queued', 'running'].includes(i.status))
          ) {
            window.clearInterval(timerRef.current);
            timerRef.current = null;
          }
        }, 3000);
      }
    });
    return () => {
      active = false;
      if (timerRef.current) {
        window.clearInterval(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [loadRun]);

  async function handleRetry(subjectId) {
    setRetryingSubjectId(subjectId);
    try {
      const updated = await learningPathApi.retrySubject(runId, subjectId);
      setRun(updated);
      toast.info('Subject re-queued for resource discovery.');
    } catch (err) {
      toast.error(err.message || 'Could not retry this subject.');
    } finally {
      setRetryingSubjectId(null);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-10 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            to="/syllabi"
            className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-[#444444]"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Back to Syllabus
          </Link>
          <Button variant="outline" size="sm" onClick={loadRun}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh Status
          </Button>
        </div>

        {loading && (
          <div className="space-y-4">
            <Skeleton className="h-32" />
            <Skeleton className="h-28" />
            <Skeleton className="h-28" />
          </div>
        )}

        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && run && (
          <>
            <Card className="space-y-4 border-line bg-card">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-widest text-[#111111]">
                    <Sparkles className="h-4 w-4" aria-hidden="true" />
                    <span>Automated Resource Discovery Run</span>
                  </div>
                  <h1 className="mt-1 font-display text-2xl font-bold text-[#111111]">
                    Multi-Subject Progress
                  </h1>
                  <p className="mt-1 text-xs text-muted">
                    Language preference:{' '}
                    <span className="font-semibold text-[#111111]">
                      {formatLanguage(run.preferred_language)}
                    </span>{' '}
                    • Each subject processes independently.
                  </p>
                </div>
                <Badge variant={statusBadgeVariant(run.status)} className="shrink-0 self-start">
                  {run.status.replace('_', ' ')}
                </Badge>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-xl border border-line bg-surface p-3">
                  <p className="text-xs text-muted">Subjects</p>
                  <p className="mt-1 text-lg font-bold text-[#111111]">{run.total_subjects}</p>
                </div>
                <div className="rounded-xl border border-line bg-surface p-3">
                  <p className="text-xs text-muted">Completed</p>
                  <p className="mt-1 text-lg font-bold text-[#111111]">{run.completed_subjects}</p>
                </div>
                <div className="rounded-xl border border-line bg-surface p-3">
                  <p className="text-xs text-muted">Failed / Quota-Limited</p>
                  <p className="mt-1 text-lg font-bold text-[#111111]">
                    {run.failed_subjects + run.quota_limited_subjects}
                  </p>
                </div>
                <div className="rounded-xl border border-line bg-surface p-3">
                  <p className="text-xs text-muted">YouTube Quota Used (Run)</p>
                  <p className="mt-1 text-lg font-bold text-[#444444]">
                    {run.youtube_units_used} units
                  </p>
                </div>
              </div>

              {run.error_summary && (
                <Alert variant="error">
                  <strong>Some subjects reported issues:</strong> {run.error_summary}
                </Alert>
              )}
            </Card>

            <div className="space-y-4">
              {(run.items || []).map((item) => {
                const isActive = ['queued', 'running'].includes(item.status);
                const canRetry = ['failed', 'quota_limited', 'partial'].includes(item.status);
                return (
                  <Card
                    key={item.id}
                    className={`space-y-3 ${
                      item.status === 'completed'
                        ? 'border-line-strong'
                        : item.status === 'failed'
                          ? 'border-[#D4D4D4]'
                          : 'border-line'
                    }`}
                  >
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-[#444444]">
                            {item.subject_code}
                          </span>
                          <h2 className="break-words text-base font-bold text-[#111111]">
                            {item.subject_title}
                          </h2>
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
                          {isActive ? (
                            <span className="inline-flex items-center gap-1.5 text-[#444444]">
                              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                              {STAGE_LABELS[item.stage] || item.stage}
                            </span>
                          ) : item.status === 'completed' ? (
                            <span className="inline-flex items-center gap-1.5 text-[#111111]">
                              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                              {STAGE_LABELS[item.stage] || item.stage}
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1.5 text-[#111111]">
                              <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                              {STAGE_LABELS[item.stage] || item.stage}
                            </span>
                          )}
                          <span>• {item.youtube_units_used} YouTube units</span>
                        </div>
                      </div>
                      <Badge
                        variant={statusBadgeVariant(item.status)}
                        className="shrink-0 self-start"
                      >
                        {item.status.replace('_', ' ')}
                      </Badge>
                    </div>

                    {item.primary_playlist_title && (
                      <div className="rounded-xl border border-line bg-surface px-3.5 py-2.5 text-xs">
                        <span className="text-muted">Primary playlist: </span>
                        {item.primary_playlist_url ? (
                          <a
                            href={item.primary_playlist_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 font-semibold text-[#111111] hover:text-[#111111]"
                          >
                            {item.primary_playlist_title}
                            <ExternalLink className="h-3 w-3" aria-hidden="true" />
                          </a>
                        ) : (
                          <span className="font-semibold text-[#111111]">
                            {item.primary_playlist_title}
                          </span>
                        )}
                      </div>
                    )}

                    {item.error_message && (
                      <Alert variant="error">
                        <strong>{item.error_code || 'ERROR'}:</strong> {item.error_message}
                      </Alert>
                    )}

                    {item.status === 'queued' && (
                      <p className="flex items-center gap-1.5 text-xs text-muted">
                        <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                        Awaiting background worker pickup. Status updates automatically.
                      </p>
                    )}

                    <div className="flex flex-wrap items-center gap-2.5 pt-1">
                      <Link
                        to={`/learning-paths/subjects/${item.subject_id}?lang=${run.preferred_language}`}
                        state={{ from: 'run' }}
                      >
                        <Button
                          variant={item.status === 'completed' ? 'lime' : 'outline'}
                          size="sm"
                        >
                          View Subject Resources
                          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                      </Link>
                      {canRetry && (
                        <Button
                          variant="outline"
                          size="sm"
                          loading={retryingSubjectId === item.subject_id}
                          onClick={() => handleRetry(item.subject_id)}
                        >
                          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                          Retry Subject
                        </Button>
                      )}
                    </div>
                  </Card>
                );
              })}
            </div>
          </>
        )}
      </div>
    </PublicLayout>
  );
}
