import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  ExternalLink,
  FileText,
  HelpCircle,
  History,
  Layers,
  Play,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { coverageApi } from '../api/coverageApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { useJobPolling } from '../hooks/useJobPolling.js';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Select } from '../components/ui/FormControls.jsx';
import { Modal } from '../components/ui/Modal.jsx';

const STATUS_META = {
  fully_covered: {
    label: 'Fully Covered',
    variant: 'lime',
    icon: CheckCircle2,
  },
  partially_covered: {
    label: 'Partially Covered',
    variant: 'violet',
    icon: AlertTriangle,
  },
  missing: {
    label: 'Missing',
    variant: 'danger',
    icon: XCircle,
  },
  unknown_not_verified: {
    label: 'Unknown / Not Verified',
    variant: 'dashed',
    icon: HelpCircle,
  },
};

const TIER_LABELS = {
  tier1_transcript_verified: 'Tier 1: Verified Transcript',
  tier1_transcript_unverified: 'Tier 1: Unverified Transcript',
  official_syllabus_toc: 'Official Syllabus / TOC',
  tier2_chapters_description: 'Tier 2: Description Chapters',
  tier3_title_metadata_only: 'Tier 3: Title / Metadata Only',
  none_insufficient: 'Insufficient Evidence',
};

const HUMAN_BADGE_VARIANT = {
  unverified: 'dashed',
  confirmed: 'lime',
  corrected: 'ivory',
  disputed: 'danger',
};

const DISCOVERY_LABELS = {
  verified: 'Discovery: Verified',
  candidate_found_unverified: 'Discovery: Candidate (Unverified)',
  no_reliable_resource_found: 'Discovery: None Found',
  not_searched: 'Discovery: Not Searched',
};

function formatSeconds(sec) {
  if (sec === null || sec === undefined) return null;
  const total = Math.max(0, Number(sec));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = Math.floor(total % 60);
  const pad = (n) => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

function buildTimestampUrl(url, startSec) {
  if (!url || startSec === null || startSec === undefined) return url;
  if (url.includes('youtube.com/watch') || url.includes('youtu.be/')) {
    const sep = url.includes('?') ? '&' : '?';
    return `${url}${sep}t=${Math.floor(startSec)}`;
  }
  return url;
}

function CoverageStatusBadge({ status }) {
  const meta = STATUS_META[status] || STATUS_META.unknown_not_verified;
  const Icon = meta.icon;
  return (
    <Badge variant={meta.variant}>
      <Icon className="h-3 w-3" aria-hidden="true" />
      {meta.label}
    </Badge>
  );
}

export function CoverageIntelligencePage() {
  const { subjectId } = useParams();
  const { isAuthenticated, initializing, user } = useAuth();
  const { addToast } = useToast();
  const canReview = user?.role === 'contributor' || user?.role === 'admin';

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [openUnits, setOpenUnits] = useState({});
  const [statusFilter, setStatusFilter] = useState('all');

  const [activeJobId, setActiveJobId] = useState(null);
  const [runningSync, setRunningSync] = useState(false);

  const [reviewTarget, setReviewTarget] = useState(null);
  const [humanStatus, setHumanStatus] = useState('confirmed');
  const [correctedStatus, setCorrectedStatus] = useState('partially_covered');
  const [reviewNote, setReviewNote] = useState('');
  const [savingReview, setSavingReview] = useState(false);

  const [historyTopic, setHistoryTopic] = useState(null);
  const [historyRows, setHistoryRows] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const [txTargetResource, setTxTargetResource] = useState(null);
  const [txSourceType, setTxSourceType] = useState('user_provided');
  const [txFormat, setTxFormat] = useState('vtt');
  const [txLang, setTxLang] = useState('en');
  const [txLicenseNote, setTxLicenseNote] = useState('');
  const [txContent, setTxContent] = useState('');
  const [submittingTx, setSubmittingTx] = useState(false);

  const loadCoverage = useCallback(() => {
    setLoading(true);
    setError('');
    coverageApi
      .getSubjectCoverage(subjectId)
      .then((res) => {
        setData(res);
        setOpenUnits((prev) => {
          if (Object.keys(prev).length > 0) return prev;
          return res.units?.[0] ? { [res.units[0].unit_id]: true } : {};
        });
      })
      .catch((err) => {
        setError(err.message || 'Could not load coverage intelligence for this subject.');
      })
      .finally(() => {
        setLoading(false);
      });
  }, [subjectId]);

  useEffect(() => {
    if (initializing) return;
    loadCoverage();
  }, [initializing, loadCoverage]);

  const onJobComplete = useCallback(
    (job) => {
      setActiveJobId(null);
      if (job.status === 'succeeded') {
        addToast('Background job completed. Refreshing coverage data.', 'success');
        loadCoverage();
      } else {
        addToast(`Background job ended with status: ${job.status}.`, 'error');
      }
    },
    [addToast, loadCoverage],
  );
  const activeJob = useJobPolling(activeJobId, onJobComplete);

  async function handleRunAnalysisNow() {
    setRunningSync(true);
    try {
      const res = await coverageApi.runSubjectAnalysisNow(subjectId, false);
      addToast(
        `Analyzed ${res.pairs_analyzed} topic-resource pairs across ${res.topics_scanned} topics.`,
        'success',
      );
      loadCoverage();
    } catch (err) {
      addToast(err.message || 'Coverage analysis failed.', 'error');
    } finally {
      setRunningSync(false);
    }
  }

  async function handleEnqueueAnalysis() {
    try {
      const job = await coverageApi.enqueueAnalysis({ subject_id: subjectId, force: false });
      setActiveJobId(job.id);
      addToast('Coverage analysis job queued.', 'success');
    } catch (err) {
      addToast(err.message || 'Could not queue coverage analysis.', 'error');
    }
  }

  async function handleEnqueueEmbeddings() {
    try {
      const job = await coverageApi.enqueueSubjectEmbeddings(subjectId);
      setActiveJobId(job.id);
      addToast('Embedding generation job queued (gemini-embedding-001, 768d).', 'success');
    } catch (err) {
      addToast(err.message || 'Could not queue embedding generation.', 'error');
    }
  }

  function openReviewModal(ev) {
    setReviewTarget(ev);
    setHumanStatus('confirmed');
    setCorrectedStatus(
      ev.ai_coverage_status === 'partially_covered' ? 'fully_covered' : 'partially_covered',
    );
    setReviewNote(ev.human_correction_note || '');
  }

  async function handleSaveReview(e) {
    e.preventDefault();
    if (!reviewTarget) return;
    setSavingReview(true);
    try {
      const payload = {
        human_verification_status: humanStatus,
        human_corrected_status: humanStatus === 'corrected' ? correctedStatus : null,
        human_correction_note: reviewNote.trim() || null,
      };
      await coverageApi.verifyCoverage(reviewTarget.id, payload);
      addToast('Human verification recorded. AI verdict remains immutable.', 'success');
      setReviewTarget(null);
      loadCoverage();
    } catch (err) {
      addToast(err.message || 'Could not save verification.', 'error');
    } finally {
      setSavingReview(false);
    }
  }

  async function openHistory(topic) {
    setHistoryTopic(topic);
    setLoadingHistory(true);
    try {
      const res = await coverageApi.getTopicCoverage(topic.topic_id, true);
      setHistoryRows(res.history_evidence || []);
    } catch (err) {
      addToast(err.message || 'Could not load superseded history.', 'error');
      setHistoryRows([]);
    } finally {
      setLoadingHistory(false);
    }
  }

  async function handleExtractChapters(resourceId) {
    try {
      const tx = await coverageApi.extractDescriptionChapters(resourceId);
      addToast(`Extracted ${tx.segment_count} chapter markers (Tier 2).`, 'success');
      loadCoverage();
    } catch (err) {
      addToast(err.message || 'No chapters found in stored description.', 'error');
    }
  }

  async function handleSubmitTranscript(e) {
    e.preventDefault();
    if (!txTargetResource) return;
    setSubmittingTx(true);
    try {
      const targetResId = txTargetResource.video_resource_id || txTargetResource.resource_id;
      const tx = await coverageApi.submitTranscript(targetResId, {
        source_type: txSourceType,
        format: txFormat,
        language: txLang,
        content: txContent,
        license_note: txLicenseNote.trim() || null,
      });
      addToast(
        `Stored compliant transcript (${tx.segment_count} segments, ${tx.verification_status}).`,
        'success',
      );
      setTxTargetResource(null);
      setTxContent('');
      setTxLicenseNote('');
    } catch (err) {
      addToast(err.message || 'Transcript submission failed.', 'error');
    } finally {
      setSubmittingTx(false);
    }
  }

  const aiCounts = data?.ai_coverage_counts || {};
  const totalTopics = data?.total_topics || 0;
  const suppressPct = Boolean(data?.suppress_coverage_percentage);
  const pct = (val) => (totalTopics > 0 ? Math.round(((val || 0) / totalTopics) * 100) : 0);

  return (
    <PublicLayout>
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            to={`/subjects/${subjectId}`}
            className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-[#444444]"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            Back to Subject Details
          </Link>

          {isAuthenticated && data && (
            <div className="flex flex-wrap items-center gap-2">
              {canReview && (
                <>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={handleEnqueueEmbeddings}
                    disabled={Boolean(activeJobId)}
                  >
                    <Layers className="h-3.5 w-3.5" aria-hidden="true" />
                    Queue Embeddings
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={handleRunAnalysisNow}
                    loading={runningSync}
                  >
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    Analyze Now
                  </Button>
                </>
              )}
              <Button
                variant="primary"
                size="sm"
                onClick={handleEnqueueAnalysis}
                disabled={Boolean(activeJobId)}
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                Queue Coverage Run
              </Button>
            </div>
          )}
        </div>

        {activeJob && (
          <Alert variant="info">
            Background job <span className="font-mono text-xs">{activeJob.job_type}</span>:{' '}
            <strong className="capitalize">{activeJob.status}</strong> ({activeJob.progress_percent}
            %)
          </Alert>
        )}

        {loading && (
          <div className="space-y-4">
            <Skeleton className="h-36" />
            <Skeleton className="h-52" />
          </div>
        )}

        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && data && (
          <>
            <Card className="border-line bg-card">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="violet">{data.subject_code}</Badge>
                <Badge variant="neutral">{data.total_topics} syllabus topics</Badge>
                <Badge variant="neutral">
                  {data.evaluated_topics_count ?? 0}/{data.total_topics} evaluated
                </Badge>
                <Badge variant="dashed">Evidence-Based Coverage</Badge>
              </div>
              <h1 className="mt-3 break-words font-display text-2xl font-bold tracking-tight text-[#111111] sm:text-3xl">
                Coverage Intelligence — {data.subject_title}
              </h1>
              <p className="mt-1.5 max-w-3xl text-sm text-muted">
                AI coverage, human verification, and individual student progress are stored as
                three independent planes. Absence of transcript evidence is marked{' '}
                <strong className="text-[#111111]">Unknown / Not Verified</strong> — never Missing.
              </p>

              {suppressPct && (
                <div className="mt-4 rounded-xl border border-dashed border-line-strong bg-surface px-4 py-3 text-xs text-[#555555]">
                  <strong>Note on percentages:</strong> {data.unknown_share_percent}% of topics
                  remain Unknown / Not Verified. Headline coverage percentages are muted until
                  sufficient inspectable evidence is available.
                </div>
              )}

              {totalTopics > 0 && (
                <div className="mt-6">
                  <div
                    className="flex h-3.5 w-full overflow-hidden rounded-full border border-line-strong bg-surface"
                    aria-label="Topic coverage distribution"
                  >
                    <div
                      className="bg-white transition-all"
                      style={{ width: `${pct(aiCounts.fully_covered)}%` }}
                      title={`Fully Covered: ${aiCounts.fully_covered || 0}`}
                    />
                    <div
                      className="bg-amber-500 transition-all"
                      style={{ width: `${pct(aiCounts.partially_covered)}%` }}
                      title={`Partially Covered: ${aiCounts.partially_covered || 0}`}
                    />
                    <div
                      className="bg-red-500 transition-all"
                      style={{ width: `${pct(aiCounts.missing)}%` }}
                      title={`Missing (verified absent): ${aiCounts.missing || 0}`}
                    />
                    <div
                      className="bg-[#E5E5E5] transition-all"
                      style={{ width: `${pct(aiCounts.unknown_not_verified)}%` }}
                      title={`Unknown / Not Verified: ${aiCounts.unknown_not_verified || 0}`}
                    />
                  </div>

                  <div className="mt-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
                    <div className="rounded-xl border border-line-strong bg-[#F5F5F5] p-3.5">
                      <p className="text-xs font-medium text-[#111111]">Fully Covered</p>
                      <p className="mt-1 font-display text-2xl font-bold text-[#111111]">
                        {aiCounts.fully_covered || 0}
                        {!suppressPct && (
                          <span className="ml-1.5 text-xs font-normal text-[#555555]">
                            ({pct(aiCounts.fully_covered)}%)
                          </span>
                        )}
                      </p>
                    </div>
                    <div className="rounded-xl border border-line bg-surface p-3.5">
                      <p className="text-xs font-medium text-[#444444]">Partially Covered</p>
                      <p className="mt-1 font-display text-2xl font-bold text-[#111111]">
                        {aiCounts.partially_covered || 0}
                        {!suppressPct && (
                          <span className="ml-1.5 text-xs font-normal text-muted">
                            ({pct(aiCounts.partially_covered)}%)
                          </span>
                        )}
                      </p>
                    </div>
                    <div className="rounded-xl border border-[#D4D4D4] bg-elevated p-3.5">
                      <p className="text-xs font-medium text-[#111111]">Missing (Inspectable)</p>
                      <p className="mt-1 font-display text-2xl font-bold text-[#111111]">
                        {aiCounts.missing || 0}
                        {!suppressPct && (
                          <span className="ml-1.5 text-xs font-normal text-[#555555]">
                            ({pct(aiCounts.missing)}%)
                          </span>
                        )}
                      </p>
                    </div>
                    <div className="rounded-xl border border-dashed border-line-strong bg-surface p-3.5">
                      <p className="text-xs font-medium text-muted">Unknown / Not Verified</p>
                      <p className="mt-1 font-display text-2xl font-bold text-[#555555]">
                        {aiCounts.unknown_not_verified || 0}
                        <span className="ml-1.5 text-xs font-normal text-muted">
                          ({pct(aiCounts.unknown_not_verified)}%)
                        </span>
                      </p>
                    </div>
                  </div>
                </div>
              )}
            </Card>

            {/* Independent Planes Summary */}
            <div className="grid gap-4 md:grid-cols-2">
              <Card className="border-line">
                <h2 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-[#111111]">
                  <ShieldCheck className="h-4 w-4 text-[#111111]" aria-hidden="true" />
                  Human Verification Plane (Evidence Records)
                </h2>
                <p className="mt-1 text-xs text-muted">
                  Contributor/Admin reviews never overwrite original immutable AI verdicts.
                </p>
                <div className="mt-3.5 flex flex-wrap gap-2">
                  <Badge variant="dashed">
                    Unverified: {data.human_verification_counts?.unverified || 0}
                  </Badge>
                  <Badge variant="lime">
                    Confirmed: {data.human_verification_counts?.confirmed || 0}
                  </Badge>
                  <Badge variant="ivory">
                    Corrected: {data.human_verification_counts?.corrected || 0}
                  </Badge>
                  <Badge variant="danger">
                    Disputed: {data.human_verification_counts?.disputed || 0}
                  </Badge>
                </div>
              </Card>

              <Card className="border-line">
                <h2 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-[#111111]">
                  <Clock className="h-4 w-4 text-[#111111]" aria-hidden="true" />
                  Your Student Progress Plane
                </h2>
                <p className="mt-1 text-xs text-muted">
                  Personal completion tracking — completely isolated from AI coverage updates.
                </p>
                {data.student_progress_counts ? (
                  <div className="mt-3.5 flex flex-wrap gap-2">
                    <Badge variant="lime">
                      Completed: {data.student_progress_counts.completed || 0}
                    </Badge>
                    <Badge variant="violet">
                      In Progress: {data.student_progress_counts.in_progress || 0}
                    </Badge>
                    <Badge variant="dashed">
                      Needs Revision: {data.student_progress_counts.needs_revision || 0}
                    </Badge>
                    <Badge variant="neutral">
                      Not Started: {data.student_progress_counts.not_started || 0}
                    </Badge>
                  </div>
                ) : (
                  <p className="mt-3 text-xs text-muted">
                    <Link to="/login" className="font-semibold text-[#444444] hover:underline">
                      Sign in
                    </Link>{' '}
                    to view your independent topic completion status alongside coverage.
                  </p>
                )}
              </Card>
            </div>

            {(() => {
              // Suppress duplicate percentage-suppression line since hero banner displays it.
              const visibleNotices = (data.notices || []).filter(
                (n) => !suppressPct || !n.includes('withheld from headlines'),
              );
              return (
                visibleNotices.length > 0 && (
                  <div className="space-y-2">
                    {visibleNotices.map((n, idx) => (
                      <Alert key={idx} variant="info">
                        {n}
                      </Alert>
                    ))}
                  </div>
                )
              );
            })()}

            {/* Filter controls */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display text-lg font-bold text-[#111111]">
                Unit &amp; Topic Evidence
              </h2>
              <div className="flex flex-wrap gap-1.5">
                {[
                  ['all', 'All'],
                  ['fully_covered', 'Fully Covered'],
                  ['partially_covered', 'Partially Covered'],
                  ['missing', 'Missing'],
                  ['unknown_not_verified', 'Unknown'],
                ].map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setStatusFilter(key)}
                    className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                      statusFilter === key
                        ? 'border-black bg-[#EFEFEF] text-[#111111]'
                        : 'border-line-strong bg-surface text-muted hover:text-[#111111]'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {data.units.length === 0 ? (
              <Card>
                <p className="text-sm text-muted">
                  No syllabus units exist for this subject yet.
                </p>
              </Card>
            ) : (
              <div className="space-y-3">
                {data.units.map((unit) => {
                  const filteredTopics = unit.topics.filter(
                    (t) => statusFilter === 'all' || t.effective_status === statusFilter,
                  );
                  if (statusFilter !== 'all' && filteredTopics.length === 0) return null;
                  const isOpen = Boolean(openUnits[unit.unit_id]) || statusFilter !== 'all';
                  return (
                    <Card key={unit.unit_id} className="overflow-hidden p-0">
                      <button
                        type="button"
                        onClick={() =>
                          setOpenUnits((prev) => ({
                            ...prev,
                            [unit.unit_id]: !prev[unit.unit_id],
                          }))
                        }
                        className="flex w-full items-center justify-between gap-3 px-5 py-4 text-left transition-colors hover:bg-surface"
                        aria-expanded={isOpen}
                      >
                        <div className="flex items-center gap-3">
                          {isOpen ? (
                            <ChevronDown className="h-4 w-4 text-[#444444]" aria-hidden="true" />
                          ) : (
                            <ChevronRight className="h-4 w-4 text-muted" aria-hidden="true" />
                          )}
                          <div>
                            <p className="text-sm font-semibold text-[#111111]">
                              Unit {unit.unit_number}: {unit.unit_title}
                            </p>
                            <p className="mt-0.5 text-xs text-muted">
                              {filteredTopics.length} topic{filteredTopics.length === 1 ? '' : 's'}
                            </p>
                          </div>
                        </div>
                      </button>

                      {isOpen && (
                        <div className="divide-y divide-line border-t border-line">
                          {filteredTopics.map((topic) => (
                            <div key={topic.topic_id} className="space-y-3 px-5 py-4">
                              <div className="flex flex-wrap items-start justify-between gap-3">
                                <div>
                                  <Link
                                    to={`/subjects/${subjectId}/topics/${topic.topic_id}`}
                                    className="text-sm font-semibold text-[#111111] hover:text-[#444444]"
                                  >
                                    {topic.topic_title}
                                  </Link>
                                  <div className="mt-1.5 flex flex-wrap items-center gap-2">
                                    <CoverageStatusBadge status={topic.effective_status} />
                                    {topic.discovery_status && (
                                      <Badge variant="violet" className="border-dashed">
                                        {DISCOVERY_LABELS[topic.discovery_status] ||
                                          topic.discovery_status}
                                      </Badge>
                                    )}
                                    {topic.has_contradictory_evidence && (
                                      <Badge variant="danger">Contradictory / Disputed</Badge>
                                    )}
                                    {topic.student_progress && (
                                      <Badge variant="neutral" className="capitalize">
                                        Progress:{' '}
                                        {topic.student_progress.status.replace('_', ' ')} (
                                        {topic.student_progress.completion_percent}%)
                                      </Badge>
                                    )}
                                  </div>
                                </div>
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => openHistory(topic)}
                                >
                                  <History className="h-3.5 w-3.5" aria-hidden="true" />
                                  Audit History
                                </Button>
                              </div>

                              {topic.evidence_items.length === 0 ? (
                                <p className="rounded-xl border border-dashed border-line-strong bg-surface px-3.5 py-2.5 text-xs text-muted">
                                  No analyzed resource evidence linked yet. Discover resources or
                                  attach a compliant transcript, then run Coverage Analysis.
                                </p>
                              ) : (
                                <div className="space-y-2.5">
                                  {topic.evidence_items.map((ev) => (
                                    <div
                                      key={ev.id}
                                      className="rounded-xl border border-line bg-surface p-4 text-xs"
                                    >
                                      <div className="flex flex-wrap items-center justify-between gap-2">
                                        <div className="flex flex-wrap items-center gap-2">
                                          <span className="font-semibold text-[#111111]">
                                            {ev.resource_title || 'Linked Resource'}
                                          </span>
                                          {ev.resource_cost_type && (
                                            <Badge variant="neutral" className="capitalize">
                                              {ev.resource_cost_type.replace('_', ' ')}
                                            </Badge>
                                          )}
                                          <Badge variant="ivory">
                                            {TIER_LABELS[ev.evidence_tier] || ev.evidence_tier}
                                          </Badge>
                                        </div>
                                        <div className="flex flex-wrap items-center gap-2">
                                          <CoverageStatusBadge status={ev.ai_coverage_status} />
                                          <Badge
                                            variant={
                                              HUMAN_BADGE_VARIANT[ev.human_verification_status] ||
                                              'dashed'
                                            }
                                            className="capitalize"
                                          >
                                            Human: {ev.human_verification_status}
                                          </Badge>
                                        </div>
                                      </div>

                                      <p className="mt-2 leading-relaxed text-muted">
                                        {ev.explanation}
                                      </p>

                                      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted">
                                        <span>
                                          AI Confidence:{' '}
                                          <strong className="text-[#111111]">
                                            {Math.round(Number(ev.ai_confidence_score) * 100)}%
                                          </strong>
                                        </span>
                                        {ev.semantic_similarity_score !== null && (
                                          <span>
                                            Cosine Similarity:{' '}
                                            <strong className="font-mono text-[#111111]">
                                              {Number(ev.semantic_similarity_score).toFixed(3)}
                                            </strong>
                                          </span>
                                        )}
                                        <span>
                                          Reason:{' '}
                                          <code className="font-mono text-[#444444]">
                                            {ev.coverage_reason_code}
                                          </code>
                                        </span>
                                        <span>Model: {ev.analysis_model}</span>
                                        {ev.transcript_source_type && (
                                          <span>
                                            Source: {ev.transcript_source_type} (
                                            {ev.transcript_verification_status})
                                          </span>
                                        )}
                                        {ev.human_verified_at && (
                                          <span>
                                            Reviewed:{' '}
                                            {new Date(ev.human_verified_at).toLocaleDateString()}
                                          </span>
                                        )}
                                        {ev.pending_human_recheck && (
                                          <Badge variant="dashed">Pending Recheck</Badge>
                                        )}
                                      </div>
                                      {ev.video_title && (
                                        <p className="mt-1.5 text-[11px] text-[#555555]">
                                          Mapped video:{' '}
                                          <strong className="text-[#111111]">{ev.video_title}</strong>
                                        </p>
                                      )}

                                      {ev.transcript_excerpt && (
                                        <blockquote className="mt-3 rounded-lg border-l-2 border-black bg-card px-3.5 py-2.5 text-xs italic text-[#555555]">
                                          &ldquo;{ev.transcript_excerpt}&rdquo;
                                          {ev.timestamp_start_sec !== null && (
                                            <div className="mt-1 not-italic font-mono text-[11px] text-[#111111]">
                                              Timestamp: {formatSeconds(ev.timestamp_start_sec)}
                                              {ev.timestamp_end_sec !== null
                                                ? ` – ${formatSeconds(ev.timestamp_end_sec)}`
                                                : ''}
                                            </div>
                                          )}
                                        </blockquote>
                                      )}

                                      {ev.human_correction_note && (
                                        <p className="mt-2 text-[11px] text-[#555555]">
                                          <strong>Reviewer note:</strong>{' '}
                                          {ev.human_correction_note}
                                        </p>
                                      )}

                                      <div className="mt-3 flex flex-wrap items-center gap-2">
                                        {(ev.video_url || ev.resource_url) && (
                                          <a
                                            href={buildTimestampUrl(
                                              ev.video_url || ev.resource_url,
                                              ev.timestamp_start_sec,
                                            )}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            className="inline-flex items-center gap-1 rounded-lg border border-line-strong px-2.5 py-1.5 text-[11px] font-semibold text-[#444444] hover:bg-elevated"
                                          >
                                            <ExternalLink className="h-3 w-3" aria-hidden="true" />
                                            {ev.timestamp_start_sec !== null
                                              ? `Open at ${formatSeconds(ev.timestamp_start_sec)}`
                                              : ev.video_url
                                                ? 'Open Video'
                                                : 'Open Resource'}
                                          </a>
                                        )}
                                        {isAuthenticated && (
                                          <>
                                            <Button
                                              variant="outline"
                                              size="sm"
                                              onClick={() => handleExtractChapters(ev.resource_id)}
                                            >
                                              Parse Chapters
                                            </Button>
                                            <Button
                                              variant="outline"
                                              size="sm"
                                              onClick={() => {
                                                setTxTargetResource(ev);
                                                setTxSourceType(
                                                  canReview
                                                    ? 'open_licensed_transcript'
                                                    : 'user_provided',
                                                );
                                              }}
                                            >
                                              <FileText className="h-3 w-3" aria-hidden="true" />
                                              Add Transcript
                                            </Button>
                                          </>
                                        )}
                                        {canReview && (
                                          <Button
                                            variant="primary"
                                            size="sm"
                                            onClick={() => openReviewModal(ev)}
                                          >
                                            <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                                            Human Review
                                          </Button>
                                        )}
                                      </div>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </Card>
                  );
                })}
              </div>
            )}
          </>
        )}
      </div>

      {/* Human Verification Modal */}
      <Modal
        open={Boolean(reviewTarget)}
        onClose={() => setReviewTarget(null)}
        title="Human Verification Review"
      >
        {reviewTarget && (
          <form onSubmit={handleSaveReview} className="space-y-4">
            <div className="rounded-xl border border-line bg-surface p-3.5 text-xs text-muted">
              <p className="font-semibold text-[#111111]">{reviewTarget.resource_title}</p>
              <p className="mt-1">
                Original immutable AI verdict:{' '}
                <strong className="text-[#111111]">
                  {(STATUS_META[reviewTarget.ai_coverage_status] || {}).label ||
                    reviewTarget.ai_coverage_status}
                </strong>{' '}
                ({Math.round(Number(reviewTarget.ai_confidence_score) * 100)}% confidence)
              </p>
            </div>

            <Select
              id="human-status"
              label="Verification Decision"
              value={humanStatus}
              onChange={(e) => setHumanStatus(e.target.value)}
            >
              <option value="confirmed">Confirmed (agrees with AI verdict)</option>
              <option value="corrected">Corrected (override display verdict)</option>
              <option value="disputed">Disputed (flag for further evidence)</option>
            </Select>

            {humanStatus === 'corrected' && (
              <Select
                id="corrected-status"
                label="Corrected Coverage Status"
                value={correctedStatus}
                onChange={(e) => setCorrectedStatus(e.target.value)}
              >
                <option value="fully_covered">Fully Covered</option>
                <option value="partially_covered">Partially Covered</option>
                <option value="missing">Missing</option>
                <option value="unknown_not_verified">Unknown / Not Verified</option>
              </Select>
            )}

            <div className="space-y-1.5">
              <label htmlFor="review-note" className="block text-xs font-medium uppercase tracking-wide text-[#555555]">
                Review Note {humanStatus === 'disputed' ? '(required)' : '(optional)'}
              </label>
              <textarea
                id="review-note"
                rows={3}
                value={reviewNote}
                onChange={(e) => setReviewNote(e.target.value)}
                required={humanStatus === 'disputed'}
                className="w-full rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 text-sm text-[#111111] placeholder:text-muted/60 focus:border-black focus:outline-none"
                placeholder="Explain your verification decision or cite specific timestamps..."
              />
            </div>

            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setReviewTarget(null)}>
                Cancel
              </Button>
              <Button type="submit" variant="lime" loading={savingReview}>
                Save Review
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* Immutable Audit History Modal */}
      <Modal
        open={Boolean(historyTopic)}
        onClose={() => setHistoryTopic(null)}
        title={`Coverage Audit History — ${historyTopic?.topic_title || ''}`}
        maxWidth="max-w-2xl"
      >
        {loadingHistory ? (
          <Skeleton className="h-32" />
        ) : historyRows.length === 0 ? (
          <p className="text-sm text-muted">
            No superseded historical evidence rows exist for this topic yet.
          </p>
        ) : (
          <div className="max-h-96 space-y-3 overflow-y-auto pr-1">
            {historyRows.map((h) => (
              <div key={h.id} className="rounded-xl border border-line bg-surface p-3.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-[#111111]">
                    {h.video_title || h.resource_title}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {h.superseded_by_id && <Badge variant="neutral">Superseded</Badge>}
                    <CoverageStatusBadge status={h.ai_coverage_status} />
                  </div>
                </div>
                <p className="mt-1 text-muted">{h.explanation}</p>
                <p className="mt-1 text-[11px] text-muted">
                  Tier: {TIER_LABELS[h.evidence_tier] || h.evidence_tier} • Model:{' '}
                  {h.analysis_model} • Human: {h.human_verification_status}
                  {h.human_verified_at
                    ? ` (${new Date(h.human_verified_at).toLocaleDateString()})`
                    : ''}
                </p>
              </div>
            ))}
          </div>
        )}
      </Modal>

      {/* Compliant Transcript Submission Modal */}
      <Modal
        open={Boolean(txTargetResource)}
        onClose={() => setTxTargetResource(null)}
        title="Submit Compliant Transcript"
        maxWidth="max-w-xl"
      >
        {txTargetResource && (
          <form onSubmit={handleSubmitTranscript} className="space-y-4">
              <p className="font-semibold text-[#111111]">
                {txTargetResource.video_title || txTargetResource.resource_title}
              </p>
              <Alert variant="info">
                Submit only legally permitted transcripts (creator OAuth captions, open-licensed
                CC/OCW text, or user-provided transcripts). Scraping YouTube captions is prohibited.
              </Alert>

            <div className="grid gap-3 sm:grid-cols-3">
              <Select
                id="tx-source"
                label="Provenance"
                value={txSourceType}
                onChange={(e) => setTxSourceType(e.target.value)}
              >
                <option value="user_provided">User Provided</option>
                {canReview && (
                  <>
                    <option value="open_licensed_transcript">Open Licensed</option>
                    <option value="contributor_submitted">Contributor Submitted</option>
                    <option value="creator_oauth_caption">Creator OAuth Caption</option>
                  </>
                )}
              </Select>
              <Select
                id="tx-format"
                label="Format"
                value={txFormat}
                onChange={(e) => setTxFormat(e.target.value)}
              >
                <option value="vtt">WebVTT (.vtt)</option>
                <option value="srt">SRT (.srt)</option>
                <option value="plain">Plain Text</option>
                <option value="chapters">Chapter Timestamps</option>
              </Select>
              <Select
                id="tx-lang"
                label="Language"
                value={txLang}
                onChange={(e) => setTxLang(e.target.value)}
              >
                <option value="en">English</option>
                <option value="hi">Hindi</option>
                <option value="hinglish">Hinglish</option>
                <option value="other">Other</option>
              </Select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="tx-license" className="block text-xs font-medium uppercase tracking-wide text-[#555555]">
                License / Source Attribution{' '}
                {txSourceType === 'open_licensed_transcript' ? '(required)' : '(optional)'}
              </label>
              <input
                id="tx-license"
                type="text"
                value={txLicenseNote}
                onChange={(e) => setTxLicenseNote(e.target.value)}
                required={txSourceType === 'open_licensed_transcript'}
                className="w-full rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 text-sm text-[#111111] placeholder:text-muted/60 focus:border-black focus:outline-none"
                placeholder="e.g., CC BY-SA 4.0, MIT OCW lecture transcript"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="tx-content" className="block text-xs font-medium uppercase tracking-wide text-[#555555]">
                Transcript Content
              </label>
              <textarea
                id="tx-content"
                rows={7}
                required
                value={txContent}
                onChange={(e) => setTxContent(e.target.value)}
                className="w-full rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 font-mono text-xs text-[#111111] placeholder:text-muted/60 focus:border-black focus:outline-none"
                placeholder="WEBVTT&#10;&#10;00:00:00.000 --> 00:01:30.000&#10;Welcome to database normalization..."
              />
            </div>

            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setTxTargetResource(null)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" loading={submittingTx}>
                Save Transcript
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </PublicLayout>
  );
}
