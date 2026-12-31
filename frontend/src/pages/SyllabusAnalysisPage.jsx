import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Plus,
  RefreshCw,
  Save,
  Trash2,
} from 'lucide-react';
import { syllabusApi } from '../api/syllabusApi.js';
import { useJobPolling } from '../hooks/useJobPolling.js';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { MultiSubjectSelector } from '../components/syllabus/MultiSubjectSelector.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Input, Select } from '../components/ui/FormControls.jsx';

export function SyllabusAnalysisPage() {
  const { uploadId } = useParams();
  const toast = useToast();

  const [detail, setDetail] = useState(null);
  const [draft, setDraft] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [activeJobId, setActiveJobId] = useState(null);
  const [busy, setBusy] = useState(false);

  const [confirmForm, setConfirmForm] = useState({
    version_label: 'Custom v1.0',
    effective_year: String(new Date().getFullYear()),
    visibility: 'private_user',
  });
  const [confirmedResult, setConfirmedResult] = useState(null);

  const loadDetail = useCallback(async () => {
    try {
      const data = await syllabusApi.getUpload(uploadId);
      setDetail(data);
      const latestRun = data.runs?.[0];
      if (latestRun?.validated_json_output) {
        setDraft(structuredClone(latestRun.validated_json_output));
      }
      if (data.active_job && ['queued', 'running'].includes(data.active_job.status)) {
        setActiveJobId(data.active_job.id);
      } else {
        setActiveJobId(null);
      }
    } catch (err) {
      setError(err.message || 'Could not load syllabus analysis.');
    } finally {
      setLoading(false);
    }
  }, [uploadId]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  const handleJobFinished = useCallback(() => {
    loadDetail();
  }, [loadDetail]);

  const handleJobProgress = useCallback(() => {
    loadDetail();
  }, [loadDetail]);

  const job = useJobPolling(activeJobId, handleJobFinished, handleJobProgress);

  function getStageLabel(uploadStatus, currentJob) {
    if (uploadStatus === 'queued' || (currentJob?.status === 'queued' && uploadStatus !== 'extracting' && uploadStatus !== 'ocr_running' && uploadStatus !== 'analyzing')) {
      return 'Queued — starting worker...';
    }
    if (uploadStatus === 'extracting') return 'Extracting PDF...';
    if (uploadStatus === 'ocr_running') return 'Extracting PDF & running OCR (English + Hindi)...';
    if (uploadStatus === 'analyzing') return 'Analysing syllabus & identifying subjects...';
    if (uploadStatus === 'needs_review') return 'Completed — ready for review';
    if (uploadStatus === 'confirmed') return 'Completed';
    if (uploadStatus === 'failed') return 'Failed';
    return 'Processing syllabus...';
  }

  async function handleRetry() {
    setBusy(true);
    try {
      const res = await syllabusApi.analyzeUpload(uploadId);
      setActiveJobId(res.job_id);
      toast.info('Analysis job queued.');
      await loadDetail();
    } catch (err) {
      toast.error(err.message || 'Could not trigger analysis.');
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveDraft() {
    if (!draft) return;
    setBusy(true);
    try {
      await syllabusApi.saveDraft(uploadId, draft);
      toast.success('Draft edits saved.');
      await loadDetail();
    } catch (err) {
      toast.error(err.message || 'Could not save draft edits.');
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm() {
    if (!draft) return;
    setBusy(true);
    try {
      const res = await syllabusApi.confirmUpload(uploadId, {
        version_label: confirmForm.version_label,
        effective_year: Number(confirmForm.effective_year),
        visibility: confirmForm.visibility,
        confirmed_payload: draft,
      });
      setConfirmedResult(res);
      toast.success('Syllabus confirmed and saved!');
      await loadDetail();
    } catch (err) {
      toast.error(err.message || 'Could not confirm syllabus.');
    } finally {
      setBusy(false);
    }
  }

  function updateSubjectField(si, subi, field, value) {
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.semesters[si].subjects[subi][field] =
        field === 'credits' ? Number(value) || 0 : value;
      return next;
    });
  }

  function updateUnitTitle(si, subi, ui, value) {
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.semesters[si].subjects[subi].units[ui].title = value;
      return next;
    });
  }

  function updateTopicTitle(si, subi, ui, ti, value) {
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.semesters[si].subjects[subi].units[ui].topics[ti].title = value;
      return next;
    });
  }

  function removeTopic(si, subi, ui, ti) {
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.semesters[si].subjects[subi].units[ui].topics.splice(ti, 1);
      return next;
    });
  }

  function addTopic(si, subi, ui) {
    setDraft((prev) => {
      const next = structuredClone(prev);
      next.semesters[si].subjects[subi].units[ui].topics.push({
        title: 'New topic',
        difficulty_level: 'unspecified',
        keywords: [],
        subtopics: [],
        confidence: 1.0,
      });
      return next;
    });
  }

  const latestRun = detail?.runs?.[0];
  const runUsage = latestRun?.token_usage_json || {};
  const isPartialRun =
    latestRun?.status === 'partial' ||
    Boolean(runUsage.partial_extraction) ||
    (Array.isArray(runUsage.ocr_failed_pages) && runUsage.ocr_failed_pages.length > 0);
  const resolvedSyllabusVersionId =
    confirmedResult?.syllabus_version_id || detail?.target_syllabus_version_id || null;

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-10 sm:px-6">
        <Link
          to="/syllabi"
          className="inline-flex items-center gap-1.5 text-sm text-[#666666] transition-colors hover:text-[#111111]"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Syllabus
        </Link>

        {loading && <Skeleton className="h-48" />}
        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && detail && (
          <>
            <Card className="border-line">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <h1 className="break-words font-display text-xl font-bold text-[#111111] sm:text-2xl">
                    {detail.original_filename}
                  </h1>
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    <Badge
                      variant={
                        detail.status === 'failed'
                          ? 'danger'
                          : detail.status === 'confirmed'
                            ? 'lime'
                            : 'violet'
                      }
                    >
                      {detail.status.replace('_', ' ')}
                    </Badge>
                    {detail.page_count && (
                      <Badge variant="neutral">{detail.page_count} pages</Badge>
                    )}
                    <Badge variant="neutral">Lang: {detail.detected_language}</Badge>
                    <Badge variant="dashed">
                      {detail.used_ocr ? 'OCR Used (eng+hin)' : 'Digital Text'}
                    </Badge>
                  </div>
                </div>
                {detail.status !== 'confirmed' && (
                  <Button variant="outline" size="sm" loading={busy} onClick={handleRetry}>
                    <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    Re-run Analysis
                  </Button>
                )}
              </div>

              {(activeJobId || (job && ['queued', 'running'].includes(job.status))) && (
                <div className="mt-5 space-y-2 rounded-lg border border-[#E5E5E5] bg-[#F7F7F7] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#666666]">
                    <span className="font-medium text-[#111111]">
                      {getStageLabel(detail.status, job)}
                    </span>
                    {typeof job?.progress_percent === 'number' && job.progress_percent > 0 && (
                      <span className="font-semibold text-[#111111]">{job.progress_percent}%</span>
                    )}
                  </div>
                  <div
                    role="progressbar"
                    aria-label="Syllabus processing progress"
                    aria-valuenow={job?.progress_percent ?? 0}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    className="h-2 w-full overflow-hidden rounded-full bg-[#E5E5E5]"
                  >
                    <div
                      className={`h-full rounded-full bg-black transition-all duration-300 ${
                        (job?.progress_percent ?? 0) === 0 ? 'w-1/6 animate-pulse' : ''
                      }`}
                      style={
                        (job?.progress_percent ?? 0) > 0
                          ? { width: `${job.progress_percent}%` }
                          : undefined
                      }
                    />
                  </div>
                </div>
              )}

              {detail.status === 'failed' && detail.error_message && (
                <Alert variant="error" className="mt-4">
                  <strong>{detail.error_code}:</strong> {detail.error_message}
                </Alert>
              )}

              {confirmedResult && (
                <Alert variant="success" className="mt-4">
                  Syllabus version created ({confirmedResult.visibility} •{' '}
                  {confirmedResult.approval_status}). Counts:{' '}
                  {confirmedResult.counts.subjects} subjects, {confirmedResult.counts.topics}{' '}
                  topics.
                </Alert>
              )}
            </Card>

            {latestRun && (
              <div className="space-y-4">
                {isPartialRun && (
                  <Alert variant="error">
                    <strong>Incomplete extraction warning:</strong> Some pages or sections could
                    not be fully extracted
                    {runUsage.chunks_failed
                      ? ` (${runUsage.chunks_failed} of ${runUsage.chunks_total} chunk(s) failed)`
                      : ''}
                    {Array.isArray(runUsage.ocr_failed_pages) && runUsage.ocr_failed_pages.length
                      ? ` • OCR failed on page(s): ${runUsage.ocr_failed_pages.join(', ')}`
                      : ''}
                    . Please inspect the draft below and add any missing subjects or topics before
                    confirming.
                  </Alert>
                )}

                {runUsage.chunks_total && (
                  <div className="flex flex-wrap gap-2">
                    <Badge variant="neutral">
                      Chunks: {runUsage.chunks_succeeded ?? runUsage.chunks_total}/
                      {runUsage.chunks_total}
                    </Badge>
                    {Array.isArray(runUsage.pages_covered) && runUsage.pages_covered.length > 0 && (
                      <Badge variant="neutral">
                        Pages analyzed: {runUsage.pages_covered.length}
                      </Badge>
                    )}
                    {Array.isArray(runUsage.empty_pages) && runUsage.empty_pages.length > 0 && (
                      <Badge variant="dashed">
                        Empty page(s): {runUsage.empty_pages.length}
                      </Badge>
                    )}
                    {runUsage.truncated === false && (
                      <Badge variant="lime">No silent truncation</Badge>
                    )}
                  </div>
                )}

                <div className="grid gap-4 md:grid-cols-2">
                  <Card>
                    <div className="flex items-center gap-2">
                      <AlertTriangle className="h-4 w-4 text-[#444444]" aria-hidden="true" />
                      <h2 className="text-sm font-semibold text-[#111111]">
                        Validation &amp; Confidence Notices
                      </h2>
                    </div>
                    {(latestRun.validation_issues_json || []).length === 0 ? (
                      <p className="mt-2 text-xs text-muted">No structural warnings flagged.</p>
                    ) : (
                      <ul className="mt-3 space-y-1.5 text-xs text-muted">
                        {latestRun.validation_issues_json.slice(0, 12).map((iss, idx) => (
                          <li
                            key={idx}
                            className={
                              iss.severity === 'error'
                                ? 'text-[#111111]'
                                : iss.severity === 'warning'
                                  ? 'text-[#555555]'
                                  : ''
                            }
                          >
                            • {iss.message}
                          </li>
                        ))}
                      </ul>
                    )}
                  </Card>

                  <Card>
                    <h2 className="text-sm font-semibold text-[#111111]">Duplicate Warnings</h2>
                    {(latestRun.duplicate_warnings_json || []).length === 0 ? (
                      <p className="mt-2 text-xs text-muted">No duplicate topics detected.</p>
                    ) : (
                      <ul className="mt-3 space-y-1.5 text-xs text-muted">
                        {latestRun.duplicate_warnings_json.slice(0, 12).map((dup, idx) => (
                          <li key={idx}>
                            • {dup.kind}: {dup.topic_a || dup.code}
                            {dup.topic_b ? ` ↔ ${dup.topic_b}` : ''}
                          </li>
                        ))}
                      </ul>
                    )}
                  </Card>
                </div>
              </div>
            )}

            {draft && (
              <Card className="space-y-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="font-display text-lg font-bold text-[#111111]">
                      Review &amp; Edit Extracted Syllabus
                    </h2>
                    <p className="text-xs text-muted">
                      AI confidence is kept separate from your human confirmation. Verify all
                      topics before confirming.
                    </p>
                  </div>
                  {detail.status !== 'confirmed' && (
                    <Button variant="outline" size="sm" loading={busy} onClick={handleSaveDraft}>
                      <Save className="h-4 w-4" aria-hidden="true" />
                      Save Draft
                    </Button>
                  )}
                </div>

                {draft.semesters.map((sem, si) => (
                  <div key={si} className="space-y-4 rounded-2xl border border-line bg-surface p-4">
                    <h3 className="text-sm font-semibold text-[#111111]">{sem.label}</h3>
                    {sem.subjects.map((subj, subi) => (
                      <div
                        key={subi}
                        className="space-y-3 rounded-xl border border-line bg-card p-4"
                      >
                        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                          <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-[120px_1fr_90px]">
                            <input
                              type="text"
                              disabled={detail.status === 'confirmed'}
                              aria-label="Subject code"
                              value={subj.code}
                              onChange={(e) =>
                                updateSubjectField(si, subi, 'code', e.target.value)
                              }
                              className="rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 font-mono text-xs font-semibold text-[#444444] focus:border-black focus:outline-none disabled:opacity-60"
                            />
                            <input
                              type="text"
                              disabled={detail.status === 'confirmed'}
                              aria-label="Subject title"
                              value={subj.title}
                              onChange={(e) =>
                                updateSubjectField(si, subi, 'title', e.target.value)
                              }
                              className="min-w-0 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 text-sm font-semibold text-[#111111] focus:border-black focus:outline-none disabled:opacity-60"
                            />
                            <input
                              type="number"
                              min="0"
                              step="0.5"
                              disabled={detail.status === 'confirmed'}
                              aria-label="Subject credits"
                              value={subj.credits}
                              onChange={(e) =>
                                updateSubjectField(si, subi, 'credits', e.target.value)
                              }
                              className="rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 text-xs text-[#111111] focus:border-black focus:outline-none disabled:opacity-60"
                            />
                          </div>
                          <Badge variant="dashed" className="shrink-0 self-start sm:self-auto">
                            AI conf: {Math.round((subj.confidence ?? 0) * 100)}%
                          </Badge>
                        </div>

                        {subj.units.map((unit, ui) => (
                          <div key={ui} className="space-y-2 border-t border-line pt-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex min-w-0 flex-1 items-center gap-2">
                                <span className="shrink-0 text-xs font-semibold text-[#555555]">
                                  Unit {unit.unit_number}:
                                </span>
                                <input
                                  type="text"
                                  disabled={detail.status === 'confirmed'}
                                  aria-label={`Unit ${unit.unit_number} title`}
                                  value={unit.title}
                                  onChange={(e) =>
                                    updateUnitTitle(si, subi, ui, e.target.value)
                                  }
                                  className="min-w-0 flex-1 rounded-lg border border-line-strong bg-surface px-2.5 py-1 text-xs font-medium text-[#555555] focus:border-black focus:outline-none disabled:opacity-60"
                                />
                              </div>
                              {detail.status !== 'confirmed' && (
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => addTopic(si, subi, ui)}
                                >
                                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                                  Add topic
                                </Button>
                              )}
                            </div>
                            <div className="space-y-2">
                              {unit.topics.map((topic, ti) => (
                                <div key={ti} className="flex items-center gap-2">
                                  <input
                                    type="text"
                                    disabled={detail.status === 'confirmed'}
                                    value={topic.title}
                                    onChange={(e) =>
                                      updateTopicTitle(si, subi, ui, ti, e.target.value)
                                    }
                                    className="min-w-0 flex-1 rounded-lg border border-line-strong bg-surface px-3 py-1.5 text-xs text-[#111111] focus:border-black focus:outline-none disabled:opacity-60"
                                  />
                                  <Badge variant="neutral">
                                    {Math.round((topic.confidence ?? 0) * 100)}%
                                  </Badge>
                                  {detail.status !== 'confirmed' && (
                                    <button
                                      type="button"
                                      onClick={() => removeTopic(si, subi, ui, ti)}
                                      className="p-1 text-muted hover:text-[#111111]"
                                      aria-label="Remove topic"
                                    >
                                      <Trash2 className="h-3.5 w-3.5" />
                                    </button>
                                  )}
                                </div>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    ))}
                  </div>
                ))}

                {detail.status !== 'confirmed' && (
                  <div className="grid gap-4 rounded-2xl border border-line-strong bg-surface p-5 sm:grid-cols-3">
                    <Input
                      id="confirm-label"
                      label="Syllabus version label"
                      required
                      value={confirmForm.version_label}
                      onChange={(e) =>
                        setConfirmForm((p) => ({ ...p, version_label: e.target.value }))
                      }
                    />
                    <Input
                      id="confirm-year"
                      label="Effective year"
                      type="number"
                      value={confirmForm.effective_year}
                      onChange={(e) =>
                        setConfirmForm((p) => ({ ...p, effective_year: e.target.value }))
                      }
                    />
                    <Select
                      id="confirm-vis"
                      label="Visibility"
                      value={confirmForm.visibility}
                      onChange={(e) =>
                        setConfirmForm((p) => ({ ...p, visibility: e.target.value }))
                      }
                    >
                      <option value="private_user">Private (only me)</option>
                      <option value="community_pending">Submit for Admin Review</option>
                    </Select>
                    <div className="flex justify-end sm:col-span-3">
                      <Button variant="lime" onClick={handleConfirm} loading={busy}>
                        <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                        Confirm &amp; Finalize Syllabus
                      </Button>
                    </div>
                  </div>
                )}
              </Card>
            )}

            {detail.status === 'confirmed' && resolvedSyllabusVersionId && (
              <MultiSubjectSelector syllabusVersionId={resolvedSyllabusVersionId} />
            )}
          </>
        )}
      </div>
    </PublicLayout>
  );
}
