import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  ExternalLink,
  History,
  Info,
  Layers,
  ListVideo,
  PlayCircle,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
  Star,
  XCircle,
} from 'lucide-react';
import { plannerApi } from '../api/plannerApi.js';
import { smartLearningApi } from '../api/smartLearningApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Select } from '../components/ui/FormControls.jsx';

function formatTimestamp(sec) {
  if (sec === null || sec === undefined || sec < 0) return null;
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = Math.floor(sec % 60);
  if (h > 0) return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  return `${m}:${String(s).padStart(2, '0')}`;
}

function formatDuration(sec) {
  if (!sec || sec <= 0) return null;
  const m = Math.round(sec / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

function GroundingBadge({ mode }) {
  if (mode === 'transcript_grounded') {
    return (
      <Badge variant="lime">
        <ShieldCheck className="h-3 w-3" aria-hidden="true" />
        Transcript-Grounded
      </Badge>
    );
  }
  return (
    <Badge variant="dashed">
      <Info className="h-3 w-3" aria-hidden="true" />
      Syllabus-Only (Unverified Transcript)
    </Badge>
  );
}

function DiscoveryBadge({ status }) {
  if (status === 'verified') {
    return (
      <Badge variant="lime">
        <ShieldCheck className="h-3 w-3" aria-hidden="true" />
        Verified
      </Badge>
    );
  }
  if (status === 'candidate_found_unverified') {
    return (
      <Badge variant="violet" className="border-dashed">
        <AlertCircle className="h-3 w-3" aria-hidden="true" />
        Candidate (Unverified)
      </Badge>
    );
  }
  if (status === 'no_reliable_resource_found') {
    return <Badge variant="danger">No Reliable Resource</Badge>;
  }
  return <Badge variant="dashed">Not Searched</Badge>;
}

export function UnitTopicDetailsPage() {
  const { subjectId, topicId } = useParams();
  const { isAuthenticated, initializing } = useAuth();
  const toast = useToast();

  const [activeTab, setActiveTab] = useState('overview');
  const [workspace, setWorkspace] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [errorStatus, setErrorStatus] = useState(null);

  // Overview progress / confidence / notes state
  const [progStatus, setProgStatus] = useState('not_started');
  const [confidenceRating, setConfidenceRating] = useState(null);
  const [personalNotes, setPersonalNotes] = useState('');
  const [savingProg, setSavingProg] = useState(false);

  // G2: AI Assistant state
  const [studyAids, setStudyAids] = useState([]);
  const [selectedAidId, setSelectedAidId] = useState(null);
  const [aidType, setAidType] = useState('explain');
  const [aidDifficulty, setAidDifficulty] = useState('beginner');
  const [aidLanguage, setAidLanguage] = useState('en');
  const [generatingAid, setGeneratingAid] = useState(false);
  const [aidError, setAidError] = useState('');

  // G3: Practice state
  const [questions, setQuestions] = useState([]);
  const [attempts, setAttempts] = useState([]);
  const [practiceLoaded, setPracticeLoaded] = useState(false);
  const [practiceLoading, setPracticeLoading] = useState(false);
  const [practiceError, setPracticeError] = useState('');
  const [genCount, setGenCount] = useState(3);
  const [genDifficulty, setGenDifficulty] = useState('intermediate');
  const [genLanguage, setGenLanguage] = useState('en');
  const [generatingQuiz, setGeneratingQuiz] = useState(false);
  const [selectedAnswers, setSelectedAnswers] = useState({});
  const [submittingAttempt, setSubmittingAttempt] = useState(false);
  const [latestResult, setLatestResult] = useState(null);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError('');
    setErrorStatus(null);
    try {
      const data = await smartLearningApi.getTopicWorkspace(topicId);
      setWorkspace(data);
      const prog = data.student_progress || {};
      setProgStatus(prog.status || 'not_started');
      setConfidenceRating(prog.confidence_self_rating ?? null);
      setPersonalNotes(prog.personal_notes || '');
      const aids = data.study_aids || [];
      setStudyAids(aids);
      if (aids.length > 0) {
        setSelectedAidId((prev) => (prev && aids.some((a) => a.id === prev) ? prev : aids[0].id));
      }
    } catch (err) {
      setErrorStatus(err?.status ?? null);
      if (err?.status === 401) {
        setError('Please sign in to access this private syllabus topic workspace.');
      } else if (err?.status === 403) {
        setError('You do not have permission to view this topic workspace.');
      } else if (err?.status === 404) {
        setError('This topic could not be found or is unavailable.');
      } else {
        setError(err.message || 'Could not load topic workspace.');
      }
    } finally {
      setLoading(false);
    }
  }, [topicId]);

  useEffect(() => {
    if (initializing) {
      setLoading(true);
      return;
    }
    loadWorkspace();
  }, [initializing, isAuthenticated, loadWorkspace]);

  const loadPractice = useCallback(async () => {
    setPracticeLoading(true);
    setPracticeError('');
    try {
      const qs = await smartLearningApi.listPracticeQuestions(topicId);
      setQuestions(qs || []);
      if (isAuthenticated) {
        const atts = await smartLearningApi.listPracticeAttempts(topicId);
        setAttempts(atts || []);
      } else {
        setAttempts([]);
      }
      setPracticeLoaded(true);
    } catch (err) {
      setPracticeError(err.message || 'Could not load practice questions.');
    } finally {
      setPracticeLoading(false);
    }
  }, [topicId, isAuthenticated]);

  useEffect(() => {
    if (activeTab === 'practice' && !initializing && workspace && !practiceLoaded) {
      loadPractice();
    }
  }, [activeTab, initializing, workspace, practiceLoaded, loadPractice]);

  useEffect(() => {
    setPracticeLoaded(false);
    setPracticeError('');
    setQuestions([]);
    setAttempts([]);
    setLatestResult(null);
    setSelectedAnswers({});
    setStudyAids([]);
    setSelectedAidId(null);
    setAidError('');
    setActiveTab('overview');
  }, [topicId]);

  async function handleSaveProgress() {
    if (!workspace) return;
    setSavingProg(true);
    const pctMap = { not_started: 0, in_progress: 50, needs_revision: 75, completed: 100 };
    const existingProg = workspace.student_progress;
    const nextPct =
      existingProg && progStatus === existingProg.status
        ? (existingProg.completion_percent ?? pctMap[progStatus] ?? 0)
        : (pctMap[progStatus] ?? 0);
    try {
      const updated = await plannerApi.upsertProgress({
        syllabus_version_id: workspace.syllabus_version_id,
        topic_id: workspace.topic_id,
        status: progStatus,
        completion_percent: nextPct,
        confidence_self_rating: confidenceRating,
        personal_notes: personalNotes.trim() ? personalNotes.trim() : null,
      });
      setWorkspace((prev) => ({
        ...prev,
        student_progress: {
          status: updated.status,
          completion_percent: updated.completion_percent,
          confidence_self_rating: updated.confidence_self_rating,
          personal_notes: updated.personal_notes,
          last_studied_at: updated.last_studied_at,
          completed_at: updated.completed_at,
        },
      }));
      toast.success('Progress, confidence rating, and personal notes saved.');
    } catch (err) {
      toast.error(err.message || 'Could not update progress.');
    } finally {
      setSavingProg(false);
    }
  }

  async function handleGenerateAid(force = false) {
    if (!isAuthenticated) {
      toast.info('Please sign in to generate AI study aids.');
      return;
    }
    setGeneratingAid(true);
    setAidError('');
    try {
      const res = await smartLearningApi.generateStudyAid(topicId, {
        aid_type: aidType,
        difficulty: aidDifficulty,
        language: aidLanguage,
        force,
      });
      setStudyAids((prev) => {
        const filtered = prev.filter((item) => item.id !== res.id);
        return [res, ...filtered];
      });
      setSelectedAidId(res.id);
      toast.success(
        res.cached_from_db
          ? 'Loaded saved study aid from database (0 extra AI quota).'
          : 'Study aid generated and saved.'
      );
    } catch (err) {
      const msg = err.message || 'Could not generate study aid right now.';
      setAidError(msg);
      toast.error(msg);
    } finally {
      setGeneratingAid(false);
    }
  }

  async function handleGeneratePractice() {
    if (!isAuthenticated) {
      toast.info('Please sign in to generate practice MCQs.');
      return;
    }
    setGeneratingQuiz(true);
    setPracticeError('');
    try {
      const created = await smartLearningApi.generatePracticeQuestions(topicId, {
        count: Number(genCount),
        difficulty: genDifficulty,
        language: genLanguage,
      });
      const qs = await smartLearningApi.listPracticeQuestions(topicId);
      setQuestions(qs || created || []);
      setWorkspace((prev) =>
        prev ? { ...prev, practice_question_count: (qs || created || []).length } : prev
      );
      setLatestResult(null);
      toast.success(`Generated ${created.length} practice question${created.length === 1 ? '' : 's'}.`);
    } catch (err) {
      const msg = err.message || 'Could not generate practice questions.';
      setPracticeError(msg);
      toast.error(msg);
    } finally {
      setGeneratingQuiz(false);
    }
  }

  async function handleSubmitPractice() {
    if (!isAuthenticated) {
      toast.info('Please sign in to submit practice attempts.');
      return;
    }
    const answers = Object.entries(selectedAnswers).map(([question_id, selected_option_index]) => ({
      question_id,
      selected_option_index: Number(selected_option_index),
    }));
    if (answers.length === 0) {
      toast.info('Select an answer for at least one question before submitting.');
      return;
    }
    setSubmittingAttempt(true);
    setPracticeError('');
    try {
      const result = await smartLearningApi.submitPracticeAttempt(topicId, { answers });
      setLatestResult(result);
      setAttempts((prev) => [result, ...prev]);
      setWorkspace((prev) =>
        prev
          ? {
              ...prev,
              practice_attempts_count: (prev.practice_attempts_count || 0) + 1,
              latest_practice_accuracy: result.accuracy_percent,
            }
          : prev
      );
      toast.success(
        `Scored ${result.score}/${result.total_questions} (${result.accuracy_percent}%). Topic completion unchanged.`
      );
    } catch (err) {
      const msg = err.message || 'Could not submit practice attempt.';
      setPracticeError(msg);
      toast.error(msg);
    } finally {
      setSubmittingAttempt(false);
    }
  }

  const activeAid = useMemo(
    () => studyAids.find((a) => a.id === selectedAidId) || studyAids[0] || null,
    [studyAids, selectedAidId]
  );

  const selectedCount = Object.keys(selectedAnswers).length;

  const tabs = useMemo(
    () => [
      { id: 'overview', label: 'Overview & Resources', icon: ListVideo },
      {
        id: 'assistant',
        label: `AI Assistant${studyAids.length ? ` (${studyAids.length})` : ''}`,
        icon: Sparkles,
      },
      {
        id: 'practice',
        label: `Practice${workspace?.practice_question_count ? ` (${workspace.practice_question_count})` : ''}`,
        icon: ClipboardCheck,
      },
    ],
    [studyAids.length, workspace?.practice_question_count]
  );

  function handleTabKeyDown(e, currentIdx) {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    const delta = e.key === 'ArrowRight' ? 1 : -1;
    const nextIdx = (currentIdx + delta + tabs.length) % tabs.length;
    setActiveTab(tabs[nextIdx].id);
    const nextBtn = document.getElementById(`topic-tab-${tabs[nextIdx].id}`);
    if (nextBtn) nextBtn.focus();
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6 sm:py-10">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <Link
              to={`/learning-paths/subjects/${subjectId}`}
              className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-[#444444]"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              Back to Learning Path
            </Link>
            <Link
              to={`/subjects/${subjectId}`}
              className="text-xs text-muted underline-offset-2 hover:text-[#111111] hover:underline"
            >
              Subject Syllabus
            </Link>
          </div>
          {workspace && (
            <div className="flex flex-wrap items-center gap-2">
              <Link to={`/coverage/${subjectId}`}>
                <Button variant="outline" size="sm">
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  Coverage
                </Button>
              </Link>
              <Link to={`/books/${subjectId}`}>
                <Button variant="outline" size="sm">
                  <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                  Books
                </Button>
              </Link>
            </div>
          )}
        </div>

        {loading && (
          <div className="space-y-4">
            <Skeleton className="h-40" />
            <Skeleton className="h-12" />
            <Skeleton className="h-72" />
          </div>
        )}

        {!loading && error && (
          <Alert variant="error">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span>{error}</span>
              {errorStatus === 401 ? (
                <Link to="/login">
                  <Button variant="lime" size="sm">
                    Sign In
                  </Button>
                </Link>
              ) : (
                <Button variant="outline" size="sm" onClick={loadWorkspace}>
                  Retry
                </Button>
              )}
            </div>
          </Alert>
        )}

        {!loading && workspace && (
          <>
            {/* Topic Hub Header */}
            <Card className="border-line bg-card">
              <p className="break-words text-xs font-medium text-muted">
                <span className="font-mono text-[#444444]">{workspace.subject_code}</span> •{' '}
                {workspace.subject_title} • Unit {workspace.unit_number}: {workspace.unit_title}
              </p>
              <h1 className="mt-2 break-words font-display text-2xl font-bold tracking-tight text-[#111111] sm:text-3xl">
                {workspace.title}
              </h1>
              <div className="mt-3.5 flex flex-wrap items-center gap-2">
                {workspace.difficulty_level && (
                  <Badge variant="violet" className="capitalize">
                    <Layers className="h-3 w-3" aria-hidden="true" />
                    {workspace.difficulty_level}
                  </Badge>
                )}
                {workspace.estimated_minutes && (
                  <Badge variant="neutral">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    {workspace.estimated_minutes} min est.
                  </Badge>
                )}
                {workspace.student_progress && (
                  <Badge
                    variant={
                      workspace.student_progress.status === 'completed'
                        ? 'lime'
                        : workspace.student_progress.status === 'in_progress'
                          ? 'violet'
                          : workspace.student_progress.status === 'needs_revision'
                            ? 'danger'
                            : 'dashed'
                    }
                    className="capitalize"
                  >
                    {workspace.student_progress.status.replace('_', ' ')} (
                    {workspace.student_progress.completion_percent}%)
                  </Badge>
                )}
                {workspace.latest_practice_accuracy !== null &&
                  workspace.latest_practice_accuracy !== undefined && (
                    <Badge variant="ivory">
                      Quiz Accuracy: {workspace.latest_practice_accuracy}%
                    </Badge>
                  )}
              </div>

              {workspace.description && (
                <p className="mt-4 text-sm leading-relaxed text-muted">{workspace.description}</p>
              )}

              {workspace.keywords?.length > 0 && (
                <div className="mt-4 flex flex-wrap gap-1.5">
                  {workspace.keywords.map((kw) => (
                    <span
                      key={kw}
                      className="rounded-lg border border-line-strong bg-surface px-2.5 py-0.5 text-xs text-[#555555]"
                    >
                      {kw}
                    </span>
                  ))}
                </div>
              )}
            </Card>

            {/* 3-Tab Navigation */}
            <div
              role="tablist"
              aria-label="Topic Hub sections"
              className="flex flex-wrap gap-1.5 rounded-2xl border border-line bg-surface p-1.5"
            >
              {tabs.map((tab, idx) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    id={`topic-tab-${tab.id}`}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    aria-controls={`topic-panel-${tab.id}`}
                    tabIndex={active ? 0 : -1}
                    onClick={() => setActiveTab(tab.id)}
                    onKeyDown={(e) => handleTabKeyDown(e, idx)}
                    className={`inline-flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-xl px-3.5 py-2.5 text-xs font-semibold transition-all sm:flex-none sm:text-sm ${
                      active
                        ? 'bg-[#EFEFEF] text-[#111111] ring-1 ring-inset ring-[#111111]/20'
                        : 'text-muted hover:bg-elevated hover:text-[#111111]'
                    }`}
                  >
                    <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-[#111111]' : ''}`} aria-hidden="true" />
                    {tab.label}
                  </button>
                );
              })}
            </div>

            {/* TAB 1: OVERVIEW & RESOURCES */}
            {activeTab === 'overview' && (
              <div
                id="topic-panel-overview"
                role="tabpanel"
                aria-labelledby="topic-tab-overview"
                className="space-y-5"
              >
                {/* Honest Playback Notice */}
                <Alert variant="info">
                  <span className="text-xs leading-relaxed text-[#555555]">
                    {workspace.playback_tracking_note}
                  </span>
                </Alert>

                {/* Student Progress + Confidence + Personal Notes */}
                <Card className="space-y-4 border-line">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-bold uppercase tracking-wide text-[#111111]">
                        Your Learning Progress &amp; Notes
                      </h2>
                      <p className="mt-0.5 text-xs text-muted">
                        Manual student plane — never overwritten by AI coverage or quiz attempts.
                      </p>
                    </div>
                    {workspace.student_progress?.last_studied_at && (
                      <span className="text-[11px] text-muted">
                        Last studied:{' '}
                        {new Date(workspace.student_progress.last_studied_at).toLocaleDateString()}
                      </span>
                    )}
                  </div>

                  {isAuthenticated ? (
                    <div className="space-y-4">
                      <div className="grid gap-4 sm:grid-cols-2">
                        <Select
                          id="topic-prog-status"
                          label="Study Status"
                          value={progStatus}
                          onChange={(e) => setProgStatus(e.target.value)}
                        >
                          <option value="not_started">Not Started (0%)</option>
                          <option value="in_progress">In Progress (50%)</option>
                          <option value="needs_revision">Needs Revision (75%)</option>
                          <option value="completed">Completed (100%)</option>
                        </Select>

                        <div className="space-y-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <span
                              id="confidence-group-label"
                              className="block text-xs font-medium uppercase tracking-wide text-[#555555]"
                            >
                              Confidence Self-Rating (1–5)
                            </span>
                            <span className="text-[11px] text-muted">
                              {confidenceRating ? `${confidenceRating} / 5` : 'Not rated'}
                            </span>
                          </div>
                          <div
                            role="group"
                            aria-labelledby="confidence-group-label"
                            className="flex flex-wrap items-center gap-1.5"
                          >
                            {[1, 2, 3, 4, 5].map((num) => {
                              const active = confidenceRating === num;
                              return (
                                <button
                                  key={num}
                                  type="button"
                                  onClick={() =>
                                    setConfidenceRating((prev) => (prev === num ? null : num))
                                  }
                                  aria-label={`Confidence rating ${num} out of 5`}
                                  aria-pressed={active}
                                  className={`inline-flex h-10 w-10 items-center justify-center gap-0.5 rounded-xl border text-xs font-bold transition-colors ${
                                    active
                                      ? 'border-black bg-[#EFEFEF] text-[#111111]'
                                      : 'border-line-strong bg-surface text-muted hover:border-[#999999] hover:text-[#111111]'
                                  }`}
                                >
                                  <Star
                                    className={`h-3.5 w-3.5 ${active ? 'fill-black text-[#111111]' : ''}`}
                                    aria-hidden="true"
                                  />
                                  {num}
                                </button>
                              );
                            })}
                            {confidenceRating !== null && (
                              <button
                                type="button"
                                onClick={() => setConfidenceRating(null)}
                                className="rounded-lg px-2 py-1 text-[11px] text-muted transition-colors hover:text-[#111111]"
                              >
                                Clear
                              </button>
                            )}
                          </div>
                        </div>
                      </div>

                      <div className="space-y-1.5">
                        <label
                          htmlFor="topic-personal-notes"
                          className="block text-xs font-medium uppercase tracking-wide text-[#555555]"
                        >
                          Personal Study Notes
                        </label>
                        <textarea
                          id="topic-personal-notes"
                          rows={3}
                          value={personalNotes}
                          onChange={(e) => setPersonalNotes(e.target.value)}
                          placeholder="Write formulas, doubts, timestamp reminders, or exam takeaways..."
                          className="w-full rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 text-sm text-[#111111] placeholder:text-muted/60 focus:border-black focus:outline-none"
                        />
                      </div>

                      <div className="flex justify-end">
                        <Button
                          variant="lime"
                          size="sm"
                          loading={savingProg}
                          onClick={handleSaveProgress}
                        >
                          <Save className="h-3.5 w-3.5" aria-hidden="true" />
                          Save Progress &amp; Notes
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs text-muted">
                      <Link to="/login" className="font-semibold text-[#444444] hover:underline">
                        Sign in
                      </Link>{' '}
                      to track progress, rate confidence, and save personal notes.
                    </p>
                  )}
                </Card>

                {/* Coverage & Human Verification Planes */}
                <div className="grid gap-4 sm:grid-cols-2">
                  <Card className="border-line">
                    <h2 className="text-xs font-semibold uppercase tracking-wide text-[#444444]">
                      AI Syllabus Coverage Plane
                    </h2>
                    <p className="mt-1 text-xs text-muted">
                      Evidence-based evaluation across available resources.
                    </p>
                    <div className="mt-3.5 flex flex-wrap gap-2">
                      <Badge variant="lime">
                        Full: {workspace.coverage_summary?.fully_covered ?? 0}
                      </Badge>
                      <Badge variant="violet">
                        Partial: {workspace.coverage_summary?.partially_covered ?? 0}
                      </Badge>
                      <Badge variant="danger">
                        Missing: {workspace.coverage_summary?.missing ?? 0}
                      </Badge>
                      <Badge variant="dashed">
                        Unknown: {workspace.coverage_summary?.unknown_not_verified ?? 0}
                      </Badge>
                    </div>
                    <Link
                      to={`/coverage/${subjectId}`}
                      className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-[#444444] hover:underline"
                    >
                      Inspect Full Evidence →
                    </Link>
                  </Card>

                  <Card className="border-line">
                    <h2 className="text-xs font-semibold uppercase tracking-wide text-[#111111]">
                      Human Verification Plane
                    </h2>
                    <p className="mt-1 text-xs text-muted">
                      Independent reviewer confirmation status.
                    </p>
                    <div className="mt-3.5 flex flex-wrap gap-2">
                      <Badge variant="lime">
                        Confirmed: {workspace.human_verification_summary?.confirmed ?? 0}
                      </Badge>
                      <Badge variant="ivory">
                        Corrected: {workspace.human_verification_summary?.corrected ?? 0}
                      </Badge>
                      <Badge variant="danger">
                        Disputed: {workspace.human_verification_summary?.disputed ?? 0}
                      </Badge>
                      <Badge variant="dashed">
                        Unverified: {workspace.human_verification_summary?.unverified ?? 0}
                      </Badge>
                    </div>
                  </Card>
                </div>

                {/* Primary Playlist Videos */}
                <Card className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="flex items-center gap-2 font-display text-base font-bold text-[#111111]">
                      <PlayCircle className="h-4 w-4 text-[#111111]" aria-hidden="true" />
                      Primary Playlist Videos
                    </h2>
                    <Badge variant="lime">{workspace.primary_resources?.length || 0} mapped</Badge>
                  </div>
                  {!workspace.primary_resources?.length ? (
                    <p className="text-xs text-muted">
                      No primary playlist video is mapped to this topic yet. Visit your{' '}
                      <Link
                        to={`/learning-paths/subjects/${subjectId}`}
                        className="text-[#444444] hover:underline"
                      >
                        Subject Learning Path
                      </Link>{' '}
                      to check discovery status.
                    </p>
                  ) : (
                    <div className="space-y-2.5">
                      {workspace.primary_resources.map((res, idx) => {
                        const ts = formatTimestamp(res.timestamp_start_sec);
                        const dur = formatDuration(res.duration_seconds);
                        return (
                          <div
                            key={`${res.resource_id}-${res.video_resource_id || idx}`}
                            className="space-y-2.5 rounded-xl border border-line bg-surface p-3.5 text-xs"
                          >
                            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                              <div className="min-w-0 flex-1">
                                <p className="break-words text-sm font-semibold text-[#111111]">
                                  {res.title || 'Primary Video'}
                                </p>
                                <p className="mt-0.5 text-muted">
                                  {[
                                    res.provider ? res.provider.toUpperCase() : null,
                                    res.language ? `Lang: ${res.language.toUpperCase()}` : null,
                                    dur,
                                  ]
                                    .filter(Boolean)
                                    .join(' • ')}
                                </p>
                              </div>
                              <div className="flex flex-wrap items-center gap-1.5">
                                {ts && <Badge variant="ivory">@{ts}</Badge>}
                                <DiscoveryBadge status={res.discovery_status} />
                              </div>
                            </div>
                            {res.match_reason && <p className="text-muted">{res.match_reason}</p>}
                            <div className="flex flex-wrap items-center gap-2 pt-0.5">
                              {res.clickable_url ? (
                                <a
                                  href={res.clickable_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                >
                                  <Button variant="lime" size="sm">
                                    <PlayCircle className="h-3.5 w-3.5" aria-hidden="true" />
                                    Watch Video{ts ? ` @ ${ts}` : ''}
                                    <ExternalLink className="h-3 w-3" aria-hidden="true" />
                                  </Button>
                                </a>
                              ) : (
                                <Button variant="outline" size="sm" disabled>
                                  URL Unavailable
                                </Button>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </Card>

                {/* Supplementary Resources */}
                {workspace.supplementary_resources?.length > 0 && (
                  <Card className="space-y-3">
                    <h2 className="font-display text-base font-bold text-[#111111]">
                      Supplementary Resources
                    </h2>
                    <div className="space-y-2.5">
                      {workspace.supplementary_resources.map((res, idx) => {
                        const isVideo =
                          (res.provider || '').toLowerCase() === 'youtube' ||
                          (res.clickable_url || '').includes('youtube.com/watch') ||
                          (res.clickable_url || '').includes('youtu.be/');
                        return (
                          <div
                            key={`${res.resource_id}-${idx}`}
                            className="space-y-2.5 rounded-xl border border-dashed border-line bg-surface p-3.5 text-xs"
                          >
                            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                              <div className="min-w-0 flex-1">
                                <p className="break-words text-sm font-semibold text-[#111111]">
                                  {res.title || 'Resource'}
                                </p>
                                <p className="mt-0.5 text-muted">
                                  {res.provider || 'other'} • Lang: {res.language || 'en'}
                                </p>
                              </div>
                              <DiscoveryBadge status={res.discovery_status} />
                            </div>
                            {res.match_reason && <p className="text-muted">{res.match_reason}</p>}
                            <div className="flex flex-wrap items-center gap-2 pt-0.5">
                              {res.clickable_url ? (
                                <a
                                  href={res.clickable_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                >
                                  <Button variant="outline" size="sm">
                                    {isVideo ? (
                                      <PlayCircle className="h-3.5 w-3.5" aria-hidden="true" />
                                    ) : (
                                      <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                                    )}
                                    {isVideo ? 'Watch Supplementary' : 'Open Course'}
                                    <ExternalLink className="h-3 w-3" aria-hidden="true" />
                                  </Button>
                                </a>
                              ) : (
                                <Button variant="outline" size="sm" disabled>
                                  URL Unavailable
                                </Button>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </Card>
                )}

                {/* Subtopics */}
                <Card>
                  <h2 className="font-display text-base font-bold text-[#111111]">Subtopics</h2>
                  {workspace.subtopics?.length === 0 ? (
                    <p className="mt-2 text-xs text-muted">No subtopics listed under this topic.</p>
                  ) : (
                    <ul className="mt-3 space-y-2">
                      {workspace.subtopics.map((st) => (
                        <li
                          key={st.id}
                          className="rounded-xl border border-line bg-surface px-4 py-3 text-sm"
                        >
                          <p className="font-medium text-[#111111]">{st.title}</p>
                          {st.description && (
                            <p className="mt-1 text-xs text-muted">{st.description}</p>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>

                {/* Recommended Textbooks (Subject-level, read-only) */}
                <Card className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="flex items-center gap-2 font-display text-base font-bold text-[#111111]">
                      <BookOpen className="h-4 w-4 text-[#444444]" aria-hidden="true" />
                      Subject-Relevant Textbooks
                    </h2>
                    <Link
                      to={`/books/${subjectId}`}
                      className="text-xs font-semibold text-[#444444] hover:underline"
                    >
                      Open Book Finder →
                    </Link>
                  </div>
                  {!workspace.recommended_books?.length ? (
                    <p className="text-xs text-muted">
                      No textbooks saved for this subject yet. Use the Book Finder to discover
                      standard listings.
                    </p>
                  ) : (
                    <div className="grid gap-3 sm:grid-cols-2">
                      {workspace.recommended_books.map((b, idx) => (
                        <div
                          key={`${b.external_provider}-${b.external_id || b.isbn_13 || idx}`}
                          className="flex min-w-0 flex-col justify-between gap-2 rounded-xl border border-line bg-surface p-3.5 text-xs"
                        >
                          <div className="min-w-0 space-y-1.5">
                            <div className="flex flex-wrap gap-1">
                              <Badge variant={b.is_chapter_mapping_verified ? 'lime' : 'dashed'}>
                                {b.is_chapter_mapping_verified
                                  ? 'Chapters Verified'
                                  : 'Chapters Unverified'}
                              </Badge>
                            </div>
                            <p className="break-words text-sm font-semibold text-[#111111]">{b.title}</p>
                            <p className="text-muted">
                              {[b.author_or_instructor, b.publisher, b.publication_year]
                                .filter(Boolean)
                                .join(' • ') || 'Partial metadata'}
                            </p>
                          </div>
                          {(b.preview_url || b.url) && (
                            <div className="pt-1">
                              <a
                                href={b.preview_url || b.url}
                                target="_blank"
                                rel="noopener noreferrer"
                              >
                                <Button variant="outline" size="sm">
                                  {b.preview_url ? 'Legal Preview' : 'Open Listing'}
                                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                                </Button>
                              </a>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
              </div>
            )}

            {/* TAB 2: AI LEARNING ASSISTANT (G2) */}
            {activeTab === 'assistant' && (
              <div
                id="topic-panel-assistant"
                role="tabpanel"
                aria-labelledby="topic-tab-assistant"
                className="space-y-5"
              >
                <Card className="space-y-4 border-line">
                  <div>
                    <h2 className="flex items-center gap-2 font-display text-lg font-bold text-[#111111]">
                      <Sparkles className="h-5 w-5 text-[#444444]" aria-hidden="true" />
                      AI Study Assistant
                    </h2>
                    <p className="mt-1 text-xs text-muted">
                      Generate concise explanations, structured notes, or revision summaries on
                      demand. Opening this tab never calls Gemini automatically.
                    </p>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-3">
                    <Select
                      id="aid-type"
                      label="Study Aid Type"
                      value={aidType}
                      onChange={(e) => setAidType(e.target.value)}
                    >
                      <option value="explain">Explain Topic</option>
                      <option value="notes">Structured Study Notes</option>
                      <option value="summary">Quick Summary</option>
                    </Select>
                    <Select
                      id="aid-difficulty"
                      label="Difficulty Level"
                      value={aidDifficulty}
                      onChange={(e) => setAidDifficulty(e.target.value)}
                    >
                      <option value="beginner">Beginner</option>
                      <option value="intermediate">Intermediate</option>
                      <option value="exam_ready">Exam Ready</option>
                    </Select>
                    <Select
                      id="aid-language"
                      label="Language"
                      value={aidLanguage}
                      onChange={(e) => setAidLanguage(e.target.value)}
                    >
                      <option value="en">English</option>
                      <option value="hi">Hindi</option>
                      <option value="both">Both (English + Hindi)</option>
                    </Select>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                    <p className="text-[11px] text-muted">
                      Saved combinations load from PostgreSQL first with zero AI quota cost.
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        variant="primary"
                        size="sm"
                        loading={generatingAid}
                        disabled={!isAuthenticated}
                        onClick={() => handleGenerateAid(false)}
                      >
                        <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                        Generate / Load Aid
                      </Button>
                      {activeAid && isAuthenticated && (
                        <Button
                          variant="outline"
                          size="sm"
                          loading={generatingAid}
                          onClick={() => handleGenerateAid(true)}
                        >
                          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                          Regenerate
                        </Button>
                      )}
                    </div>
                  </div>

                  {!isAuthenticated && (
                    <Alert variant="info">
                      Please{' '}
                      <Link to="/login" className="font-semibold text-[#111111] hover:underline">
                        sign in
                      </Link>{' '}
                      to generate and save personal AI study aids.
                    </Alert>
                  )}

                  {aidError && (
                    <Alert variant="error">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span>{aidError}</span>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => handleGenerateAid(false)}
                        >
                          Retry
                        </Button>
                      </div>
                    </Alert>
                  )}
                </Card>

                {/* Saved Aids Switcher & Viewer */}
                {studyAids.length === 0 ? (
                  <Card className="border-dashed text-center">
                    <Sparkles className="mx-auto h-7 w-7 text-muted" aria-hidden="true" />
                    <p className="mt-2 text-sm font-semibold text-[#111111]">
                      No saved study aids for this topic yet
                    </p>
                    <p className="mt-1 text-xs text-muted">
                      Choose a format, difficulty, and language above, then click{' '}
                      <strong>Generate / Load Aid</strong>.
                    </p>
                  </Card>
                ) : (
                  <div className="space-y-4">
                    <div className="flex flex-wrap gap-2">
                      {studyAids.map((aid) => (
                        <button
                          key={aid.id}
                          type="button"
                          onClick={() => setSelectedAidId(aid.id)}
                          className={`rounded-xl border px-3 py-1.5 text-xs font-semibold capitalize transition-colors ${
                            activeAid?.id === aid.id
                              ? 'border-black bg-[#EFEFEF] text-[#111111]'
                              : 'border-line-strong bg-surface text-muted hover:text-[#111111]'
                          }`}
                        >
                          {aid.aid_type} • {aid.difficulty.replace('_', ' ')} •{' '}
                          {aid.language.toUpperCase()}
                        </button>
                      ))}
                    </div>

                    {activeAid && (
                      <Card className="space-y-5">
                        <div className="space-y-2 border-b border-line pb-4">
                          <div className="flex flex-wrap items-center gap-2">
                            <GroundingBadge mode={activeAid.grounding_mode} />
                            <Badge variant="violet">AI-Generated Study Aid</Badge>
                            <Badge variant="neutral">
                              {activeAid.cached_from_db ? 'Loaded from DB' : 'Saved'}
                            </Badge>
                          </div>
                          <h3 className="font-display text-xl font-bold text-[#111111]">
                            {activeAid.content_json?.title || workspace.title}
                          </h3>
                          <p className="text-[11px] text-muted">
                            Model: {activeAid.model_name} • Prompt: {activeAid.prompt_version} •{' '}
                            Generated study aids are separate from verified syllabus coverage.
                          </p>
                        </div>

                        <Alert variant="info">
                          <span className="text-xs text-[#555555]">
                            {activeAid.grounding_disclaimer}
                          </span>
                        </Alert>

                        {activeAid.content_json?.overview && (
                          <div className="space-y-1.5">
                            <h4 className="text-xs font-semibold uppercase tracking-wide text-[#444444]">
                              Overview
                            </h4>
                            <p className="whitespace-pre-line text-sm leading-relaxed text-[#555555]">
                              {activeAid.content_json.overview}
                            </p>
                          </div>
                        )}

                        {activeAid.content_json?.sections?.length > 0 && (
                          <div className="space-y-3">
                            {activeAid.content_json.sections.map((sec, idx) => (
                              <div
                                key={idx}
                                className="rounded-xl border border-line bg-surface p-4"
                              >
                                <h4 className="text-sm font-semibold text-[#111111]">{sec.heading}</h4>
                                <p className="mt-1.5 whitespace-pre-line text-sm leading-relaxed text-[#555555]">
                                  {sec.body}
                                </p>
                              </div>
                            ))}
                          </div>
                        )}

                        {activeAid.content_json?.worked_example && (
                          <div className="rounded-xl border border-line bg-surface p-4">
                            <h4 className="text-xs font-semibold uppercase tracking-wide text-[#111111]">
                              Worked Example
                            </h4>
                            <p className="mt-1.5 whitespace-pre-line text-sm leading-relaxed text-[#111111]">
                              {activeAid.content_json.worked_example}
                            </p>
                          </div>
                        )}

                        {activeAid.content_json?.key_takeaways?.length > 0 && (
                          <div className="space-y-2">
                            <h4 className="text-xs font-semibold uppercase tracking-wide text-[#111111]">
                              Key Takeaways
                            </h4>
                            <ul className="space-y-1.5">
                              {activeAid.content_json.key_takeaways.map((kt, idx) => (
                                <li
                                  key={idx}
                                  className="flex items-start gap-2 text-sm text-[#555555]"
                                >
                                  <CheckCircle2
                                    className="mt-0.5 h-4 w-4 shrink-0 text-[#111111]"
                                    aria-hidden="true"
                                  />
                                  <span>{kt}</span>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </Card>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* TAB 3: PRACTICE & ASSESSMENT (G3) */}
            {activeTab === 'practice' && (
              <div
                id="topic-panel-practice"
                role="tabpanel"
                aria-labelledby="topic-tab-practice"
                className="space-y-5"
              >
                <Alert variant="info">
                  <span className="text-xs text-[#555555]">
                    Practice quizzes are graded strictly server-side. Answer keys and explanations
                    are hidden until submission, and quiz attempts{' '}
                    <strong className="text-[#111111]">never automatically mark this topic as completed</strong>.
                  </span>
                </Alert>

                <Card className="space-y-4 border-line">
                  <div>
                    <h2 className="flex items-center gap-2 font-display text-lg font-bold text-[#111111]">
                      <ClipboardCheck className="h-5 w-5 text-[#111111]" aria-hidden="true" />
                      Generate Practice MCQs
                    </h2>
                    <p className="mt-1 text-xs text-muted">
                      Create fresh multiple-choice questions tailored to this syllabus topic.
                    </p>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <Select
                      id="practice-count"
                      label="Question Count"
                      value={genCount}
                      onChange={(e) => setGenCount(Number(e.target.value))}
                    >
                      {[1, 2, 3, 4, 5, 6, 8].map((n) => (
                        <option key={n} value={n}>
                          {n} {n === 1 ? 'Question' : 'Questions'}
                        </option>
                      ))}
                    </Select>
                    <Select
                      id="practice-difficulty"
                      label="Difficulty"
                      value={genDifficulty}
                      onChange={(e) => setGenDifficulty(e.target.value)}
                    >
                      <option value="beginner">Beginner</option>
                      <option value="intermediate">Intermediate</option>
                      <option value="exam_ready">Exam Ready</option>
                    </Select>
                    <Select
                      id="practice-language"
                      label="Language"
                      value={genLanguage}
                      onChange={(e) => setGenLanguage(e.target.value)}
                    >
                      <option value="en">English</option>
                      <option value="hi">Hindi</option>
                    </Select>
                  </div>
                  <div className="flex justify-end">
                    <Button
                      variant="primary"
                      size="sm"
                      loading={generatingQuiz}
                      disabled={!isAuthenticated}
                      onClick={handleGeneratePractice}
                    >
                      <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                      Generate MCQs
                    </Button>
                  </div>
                  {!isAuthenticated && (
                    <Alert variant="info">
                      Please{' '}
                      <Link to="/login" className="font-semibold text-[#111111] hover:underline">
                        sign in
                      </Link>{' '}
                      to generate MCQs and record practice attempts.
                    </Alert>
                  )}
                  {practiceError && (
                    <Alert variant="error">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span>{practiceError}</span>
                        <Button variant="outline" size="sm" onClick={loadPractice}>
                          Retry
                        </Button>
                      </div>
                    </Alert>
                  )}
                </Card>

                {/* Latest Graded Result */}
                {latestResult && (
                  <Card className="space-y-4 border-[#D4D4D4] bg-surface">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-xs font-semibold uppercase tracking-wide text-[#111111]">
                          Attempt Graded
                        </p>
                        <h3 className="mt-0.5 font-display text-2xl font-bold text-[#111111]">
                          {latestResult.score}/{latestResult.total_questions}{' '}
                          <span className="text-[#111111]">({latestResult.accuracy_percent}%)</span>
                        </h3>
                      </div>
                      <Badge variant="ivory">Topic Progress Unchanged</Badge>
                    </div>
                    <p className="text-xs text-[#555555]">{latestResult.progress_note}</p>

                    <div className="space-y-3">
                      {(latestResult.answers || []).map((ans, idx) => (
                        <div
                          key={ans.question_id}
                          className={`space-y-2 rounded-xl border p-4 text-xs ${
                            ans.is_correct
                              ? 'border-[#D4D4D4] bg-card'
                              : 'border-[#CCCCCC] bg-card'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <p className="text-sm font-semibold text-[#111111]">
                              {idx + 1}. {ans.stem}
                            </p>
                            {ans.is_correct ? (
                              <Badge variant="lime">
                                <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                                Correct
                              </Badge>
                            ) : (
                              <Badge variant="danger">
                                <XCircle className="h-3 w-3" aria-hidden="true" />
                                Incorrect
                              </Badge>
                            )}
                          </div>
                          <ul className="space-y-1">
                            {ans.options.map((opt, oi) => {
                              const isCorrectOpt = oi === ans.correct_option_index;
                              const isUserOpt = oi === ans.selected_option_index;
                              return (
                                <li
                                  key={oi}
                                  className={`rounded-lg border px-3 py-1.5 ${
                                    isCorrectOpt
                                      ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                                      : isUserOpt
                                        ? 'border-red-200 bg-elevated text-[#111111]'
                                        : 'border-line bg-surface text-muted'
                                  }`}
                                >
                                  <span className="font-semibold">
                                    {String.fromCharCode(65 + oi)}.
                                  </span>{' '}
                                  {opt}
                                  {isCorrectOpt && ' (Correct Answer)'}
                                  {!isCorrectOpt && isUserOpt && ' (Your Choice)'}
                                </li>
                              );
                            })}
                          </ul>
                          <p className="rounded-lg bg-surface p-2.5 text-[#555555]">
                            <strong className="text-[#111111]">Explanation:</strong> {ans.explanation}
                          </p>
                        </div>
                      ))}
                    </div>
                  </Card>
                )}

                {/* Active Pre-Submission Quiz Questions */}
                {practiceLoading ? (
                  <Skeleton className="h-48" />
                ) : questions.length === 0 ? (
                  <Card className="border-dashed text-center">
                    <ClipboardCheck className="mx-auto h-7 w-7 text-muted" aria-hidden="true" />
                    <p className="mt-2 text-sm font-semibold text-[#111111]">
                      No practice questions yet
                    </p>
                    <p className="mt-1 text-xs text-muted">
                      Generate MCQs above to test your understanding without modifying topic
                      completion status.
                    </p>
                  </Card>
                ) : (
                  <Card className="space-y-5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="font-display text-base font-bold text-[#111111]">
                        Practice Questions ({questions.length})
                      </h3>
                      <span className="text-xs text-muted">
                        Selected: {selectedCount}/{questions.length}
                      </span>
                    </div>

                    <div className="space-y-4">
                      {questions.map((q, idx) => (
                        <div
                          key={q.id}
                          className="space-y-3 rounded-xl border border-line bg-surface p-4"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap gap-1.5">
                              <Badge variant="violet" className="capitalize">
                                {q.difficulty.replace('_', ' ')}
                              </Badge>
                              <GroundingBadge mode={q.grounding_mode} />
                            </div>
                            <span className="text-[11px] uppercase text-muted">{q.language}</span>
                          </div>
                          <p className="text-sm font-semibold text-[#111111]">
                            {idx + 1}. {q.stem}
                          </p>
                          <div className="grid gap-2">
                            {q.options.map((opt, oi) => {
                              const checked = selectedAnswers[q.id] === oi;
                              return (
                                <label
                                  key={oi}
                                  className={`flex cursor-pointer items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm transition-colors ${
                                    checked
                                      ? 'border-black bg-[#F5F5F5] text-[#111111]'
                                      : 'border-line-strong bg-card text-[#555555] hover:border-line-strong hover:text-[#111111]'
                                  }`}
                                >
                                  <input
                                    type="radio"
                                    name={`question-${q.id}`}
                                    checked={checked}
                                    onChange={() =>
                                      setSelectedAnswers((prev) => ({ ...prev, [q.id]: oi }))
                                    }
                                    className="mt-1 accent-black"
                                  />
                                  <span className="min-w-0 break-words">
                                    <span className="mr-1.5 font-semibold text-[#444444]">
                                      {String.fromCharCode(65 + oi)}.
                                    </span>
                                    {opt}
                                  </span>
                                </label>
                              );
                            })}
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
                      <p className="text-xs text-muted">
                        Correct answers and explanations appear only after submission.
                      </p>
                      <div className="flex flex-wrap items-center gap-2">
                        {selectedCount > 0 && (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={submittingAttempt}
                            onClick={() => setSelectedAnswers({})}
                          >
                            Clear Selections
                          </Button>
                        )}
                        <Button
                          variant="lime"
                          size="sm"
                          loading={submittingAttempt}
                          disabled={!isAuthenticated || selectedCount === 0}
                          onClick={handleSubmitPractice}
                        >
                          Submit Answers ({selectedCount})
                        </Button>
                      </div>
                    </div>
                  </Card>
                )}

                {/* Previous Attempts History */}
                {isAuthenticated && attempts.length > 0 && (
                  <Card className="space-y-3">
                    <h3 className="flex items-center gap-2 font-display text-base font-bold text-[#111111]">
                      <History className="h-4 w-4 text-[#444444]" aria-hidden="true" />
                      Previous Attempts ({attempts.length})
                    </h3>
                    <div className="space-y-2">
                      {attempts.map((att) => (
                        <div
                          key={att.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface px-4 py-2.5 text-xs"
                        >
                          <div>
                            <span className="font-semibold text-[#111111]">
                              {att.score}/{att.total_questions} correct
                            </span>
                            <span className="ml-2 text-muted">
                              {new Date(att.submitted_at).toLocaleString()}
                            </span>
                          </div>
                          <Badge variant={att.accuracy_percent >= 70 ? 'lime' : 'violet'}>
                            {att.accuracy_percent}%
                          </Badge>
                        </div>
                      ))}
                    </div>
                  </Card>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </PublicLayout>
  );
}
