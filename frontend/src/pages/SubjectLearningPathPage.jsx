import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  Layers,
  ListVideo,
  PlayCircle,
  RefreshCw,
  Save,
  SearchX,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { learningPathApi } from '../api/learningPathApi.js';
import { plannerApi } from '../api/plannerApi.js';
import { smartLearningApi } from '../api/smartLearningApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Modal } from '../components/ui/Modal.jsx';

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
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

function isSafeHttpUrl(raw) {
  if (!raw || typeof raw !== 'string') return false;
  return raw.startsWith('https://') || raw.startsWith('http://');
}

function deriveSubjectResourceStatus(totalTopics, matchedTopics) {
  if (totalTopics > 0 && matchedTopics >= totalTopics) return 'found';
  if (matchedTopics > 0) return 'partial_found';
  return 'not_found';
}

function SubjectResourceStatusTag({ status }) {
  if (status === 'found') {
    return (
      <Badge variant="lime">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        Found
      </Badge>
    );
  }
  if (status === 'partial_found') {
    return (
      <Badge variant="warning">
        <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
        Partial Found
      </Badge>
    );
  }
  return (
    <Badge variant="danger">
      <SearchX className="h-3.5 w-3.5" aria-hidden="true" />
      Not Found
    </Badge>
  );
}

function deriveTopicPresentationState(topic) {
  const hasPrim = (topic.primary_recommendations || []).some((r) => r.resource_id);
  const hasSupp = (topic.supplementary_recommendations || []).some((r) => r.resource_id);
  const hasPartial = [
    ...(topic.primary_recommendations || []),
    ...(topic.supplementary_recommendations || []),
  ].some((r) => r.ai_coverage_status === 'partially_covered');

  if (hasPartial) return 'partial_found';
  if (hasPrim || hasSupp) return 'found';
  return 'not_found';
}

function TopicStateBadge({ state }) {
  if (state === 'found') {
    return (
      <Badge variant="lime">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        Found
      </Badge>
    );
  }
  if (state === 'partial_found') {
    return (
      <Badge variant="warning">
        <AlertCircle className="h-3 w-3" aria-hidden="true" />
        Partial Found
      </Badge>
    );
  }
  return (
    <Badge variant="danger">
      <SearchX className="h-3 w-3" aria-hidden="true" />
      Not Found
    </Badge>
  );
}

function ExternalActionButton({ url, label, variant = 'primary', size = 'sm', icon: Icon = ExternalLink }) {
  if (!isSafeHttpUrl(url)) {
    return (
      <Button variant="outline" size={size} disabled>
        URL Unavailable
      </Button>
    );
  }
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex shrink-0">
      <Button variant={variant} size={size}>
        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
        {label}
      </Button>
    </a>
  );
}

function groupRecommendationsByResource(topics, role) {
  const groups = new Map();
  for (const topic of topics || []) {
    const recs =
      role === 'primary'
        ? topic.primary_recommendations || []
        : topic.supplementary_recommendations || [];
    for (const rec of recs) {
      if (!rec.resource_id) continue;
      const key = rec.video_resource_id || rec.resource_id;
      const existing = groups.get(key);
      const topicEntry = {
        topic_id: topic.topic_id,
        title: topic.title,
        timestamp_start_sec: rec.timestamp_start_sec,
        discovery_status: rec.discovery_status,
        match_reason: rec.match_reason,
      };
      if (existing) {
        if (!existing.topics.some((t) => t.topic_id === topic.topic_id)) {
          existing.topics.push(topicEntry);
        }
        if (rec.discovery_status === 'verified') {
          existing.is_verified = true;
        }
        if (
          existing.video_position === null &&
          rec.video_position !== null &&
          rec.video_position !== undefined
        ) {
          existing.video_position = rec.video_position;
        }
        if (!existing.clickable_url && rec.clickable_url) {
          existing.clickable_url = rec.clickable_url;
        }
      } else {
        groups.set(key, {
          key,
          title: rec.title || (role === 'primary' ? 'Matched Lecture' : 'Supplementary Resource'),
          channel_title: rec.channel_title || null,
          provider: rec.provider || 'youtube',
          resource_type: rec.resource_type || 'youtube_video',
          language: rec.language || 'en',
          duration_seconds: rec.duration_seconds || null,
          thumbnail_url: rec.thumbnail_url || null,
          clickable_url: rec.clickable_url || rec.url || null,
          video_position: rec.video_position ?? null,
          availability_status: rec.availability_status || null,
          is_verified: rec.discovery_status === 'verified',
          topics: [topicEntry],
        });
      }
    }
  }
  const arr = Array.from(groups.values());
  arr.sort((a, b) => {
    if (role === 'primary') {
      const pa = a.video_position ?? 999999;
      const pb = b.video_position ?? 999999;
      if (pa !== pb) return pa - pb;
    }
    if (a.is_verified !== b.is_verified) return a.is_verified ? -1 : 1;
    return b.topics.length - a.topics.length;
  });
  return arr;
}

export function SubjectLearningPathPage() {
  const { subjectId } = useParams();
  const location = useLocation();
  const { initializing, isAuthenticated } = useAuth();
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const langParam = searchParams.get('lang') || null;

  const [data, setData] = useState(null);
  const [nextRec, setNextRec] = useState(null);
  const [progressByTopic, setProgressByTopic] = useState({});
  const [progressLoaded, setProgressLoaded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [errorStatus, setErrorStatus] = useState(null);
  const [showAlternatives, setShowAlternatives] = useState(false);
  const [expandedUnits, setExpandedUnits] = useState({});
  const [savingTopicId, setSavingTopicId] = useState(null);
  const [noteDrafts, setNoteDrafts] = useState({});
  const [switchTarget, setSwitchTarget] = useState(null);
  const [switchingPrimary, setSwitchingPrimary] = useState(false);

  async function handleConfirmPrimarySwitch() {
    if (!switchTarget || !data) return;
    setSwitchingPrimary(true);
    try {
      const updated = await learningPathApi.selectPrimaryPlaylist(subjectId, {
        playlist_resource_id: switchTarget.playlist_resource_id,
        preferred_language: data.preferred_language,
        confirmed: true,
      });
      setData(updated);
      setSwitchTarget(null);
      toast.success('Primary playlist updated. Study progress and evidence remain intact.');
    } catch (err) {
      toast.error(err.message || 'Could not update primary playlist.');
    } finally {
      setSwitchingPrimary(false);
    }
  }

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    setErrorStatus(null);
    try {
      const [res, recs, progSettled] = await Promise.all([
        learningPathApi.getSubjectLearningPath(subjectId, langParam),
        smartLearningApi.getNextRecommendations(10).catch(() => []),
        plannerApi
          .listProgress({ subject_id: subjectId })
          .then((rows) => ({ ok: true, rows }))
          .catch(() => ({ ok: false, rows: [] })),
      ]);
      setData(res);
      const match = (recs || []).find((r) => r.subject_id === subjectId) || null;
      setNextRec(match);
      setProgressLoaded(progSettled.ok);
      if (progSettled.ok) {
        const progMap = {};
        for (const p of progSettled.rows || []) {
          if (!p.subtopic_id) progMap[p.topic_id] = p;
        }
        setProgressByTopic(progMap);
      }
      const nextNotes = {};
      const nextExpanded = {};
      for (const u of res.units || []) {
        nextExpanded[u.unit_id] = true;
        for (const t of u.topics || []) {
          nextNotes[t.topic_id] = t.personal_notes || '';
        }
      }
      setNoteDrafts(nextNotes);
      setExpandedUnits((prev) => (Object.keys(prev).length > 0 ? prev : nextExpanded));
    } catch (err) {
      setErrorStatus(err?.status ?? null);
      if (err?.status === 401) {
        setError('Please sign in to view this subject learning path.');
      } else if (err?.status === 403) {
        setError('You do not have permission to view this subject learning path.');
      } else {
        setError(err.message || 'Could not load subject learning path.');
      }
    } finally {
      setLoading(false);
    }
  }, [subjectId, langParam]);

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

  function switchLang(nextLang) {
    setSearchParams({ lang: nextLang });
  }

  function toggleUnit(unitId) {
    setExpandedUnits((prev) => ({ ...prev, [unitId]: !prev[unitId] }));
  }

  function jumpToUnit(unitId) {
    setExpandedUnits((prev) => ({ ...prev, [unitId]: true }));
    window.setTimeout(() => {
      const el = document.getElementById(`unit-${unitId}`);
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 50);
  }

  async function updateTopicProgress(topic, nextStatus, overrideNotes = undefined) {
    if (!data?.syllabus_version_id) return;
    if (!progressLoaded) {
      toast.error('Please click Refresh to load existing progress ratings before saving.');
      return;
    }
    setSavingTopicId(topic.topic_id);
    try {
      const existing = progressByTopic[topic.topic_id];
      const pctMap = { not_started: 0, in_progress: 50, needs_revision: 75, completed: 100 };
      const pct =
        existing && nextStatus === existing.status
          ? (existing.completion_percent ?? pctMap[nextStatus] ?? 0)
          : (pctMap[nextStatus] ?? 0);
      const notesVal =
        overrideNotes !== undefined
          ? overrideNotes
          : (noteDrafts[topic.topic_id] ?? topic.personal_notes ?? null);
      await plannerApi.upsertProgress({
        syllabus_version_id: data.syllabus_version_id,
        topic_id: topic.topic_id,
        status: nextStatus,
        completion_percent: pct,
        confidence_self_rating: existing?.confidence_self_rating ?? null,
        personal_notes: notesVal ? notesVal.trim() : null,
      });
      toast.success(
        nextStatus === 'completed'
          ? 'Topic marked completed.'
          : nextStatus === 'needs_revision'
            ? 'Topic flagged for revision.'
            : nextStatus === 'in_progress'
              ? 'Topic marked in progress.'
              : 'Progress updated.'
      );
      await load();
    } catch (err) {
      toast.error(err.message || 'Could not save topic progress.');
    } finally {
      setSavingTopicId(null);
    }
  }

  function handleContinueLearning() {
    const targetId = data?.progress_summary?.continue_topic_id;
    if (!targetId) return;
    const ownerUnit = (data?.units || []).find((u) =>
      (u.topics || []).some((t) => t.topic_id === targetId)
    );
    if (ownerUnit) {
      setExpandedUnits((prev) => ({ ...prev, [ownerUnit.unit_id]: true }));
    }
    window.setTimeout(() => {
      const el = document.getElementById(`topic-${targetId}`);
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 60);
  }

  const stateSummary = useMemo(() => {
    let total = 0;
    let matchedTopics = 0;
    let missingTopics = 0;
    let primaryTopics = 0;
    let supplementaryOnlyTopics = 0;
    let supplementaryRecCount = 0;
    for (const u of data?.units || []) {
      for (const t of u.topics || []) {
        total += 1;
        const hasPrim = (t.primary_recommendations || []).some((r) => r.resource_id);
        const suppRecs = (t.supplementary_recommendations || []).filter((r) => r.resource_id);
        supplementaryRecCount += suppRecs.length;
        if (hasPrim) {
          primaryTopics += 1;
          matchedTopics += 1;
        } else if (suppRecs.length > 0) {
          supplementaryOnlyTopics += 1;
          matchedTopics += 1;
        } else {
          missingTopics += 1;
        }
      }
    }
    const status = deriveSubjectResourceStatus(total, matchedTopics);
    return {
      status,
      total,
      matchedTopics,
      missingTopics,
      primaryTopics,
      supplementaryOnlyTopics,
      supplementaryRecCount,
    };
  }, [data]);

  const prog = data?.progress_summary || {};
  const primary = data?.primary_playlist;

  return (
    <PublicLayout>
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6 sm:py-10">
        {/* Top Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          {location.state?.from === 'run' && data?.latest_run_id ? (
            <Link
              to={`/learning-paths/${data.latest_run_id}`}
              className="inline-flex items-center gap-1.5 text-sm text-[#666666] transition-colors hover:text-[#111111]"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              Back to Multi-Progress
            </Link>
          ) : (
            <Link
              to={isAuthenticated ? '/dashboard' : '/syllabi'}
              className="inline-flex items-center gap-1.5 text-sm text-[#666666] transition-colors hover:text-[#111111]"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              {isAuthenticated ? 'Back to Dashboard' : 'Back to Syllabus'}
            </Link>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/books/${subjectId}`}>
              <Button variant="outline" size="sm">
                <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                Book Finder
              </Button>
            </Link>
            <Link to={`/coverage/${subjectId}`}>
              <Button variant="outline" size="sm">
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                Coverage Intelligence
              </Button>
            </Link>
            <Button variant="outline" size="sm" onClick={load}>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </Button>
          </div>
        </div>

        {loading && (
          <div className="space-y-4">
            <Skeleton className="h-36" />
            <Skeleton className="h-44" />
            <Skeleton className="h-56" />
          </div>
        )}

        {!loading && error && (
          <Alert variant="error">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>{error}</span>
              {errorStatus === 401 ? (
                <Link to="/login">
                  <Button variant="primary" size="sm">
                    Sign In
                  </Button>
                </Link>
              ) : (
                <Button variant="outline" size="sm" onClick={load}>
                  Retry
                </Button>
              )}
            </div>
          </Alert>
        )}

        {!loading && data && (
          <>
            {/* 1. Subject Header */}
            <Card className="space-y-5">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0">
                  <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#666666]">
                    {data.subject_code}
                  </p>
                  <h1 className="mt-1 break-words font-display text-2xl font-bold text-[#111111] sm:text-3xl">
                    {data.subject_title}
                  </h1>
                  <p className="mt-1 text-xs text-[#666666]">
                    Unit-wise topic-to-video learning map.
                  </p>
                </div>
                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Preferred language">
                  {[
                    { k: 'en', label: 'English' },
                    { k: 'hi', label: 'Hindi' },
                    { k: 'both', label: 'Both' },
                  ].map((opt) => (
                    <button
                      key={opt.k}
                      type="button"
                      onClick={() => switchLang(opt.k)}
                      className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                        data.preferred_language === opt.k
                          ? 'border-black bg-black text-white'
                          : 'border-[#E5E5E5] bg-white text-[#555555] hover:border-[#999999] hover:text-[#111111]'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Simplified 3-state subject resource status */}
              <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[#E5E5E5] bg-[#F7F7F7] px-4 py-3">
                <SubjectResourceStatusTag status={stateSummary.status} />
                <p className="text-xs text-[#444444]">
                  <span className="font-semibold text-[#111111]">
                    {stateSummary.matchedTopics}/{stateSummary.total}
                  </span>{' '}
                  topics matched
                  {stateSummary.primaryTopics > 0
                    ? ` • ${stateSummary.primaryTopics} primary`
                    : ''}
                  {stateSummary.supplementaryOnlyTopics > 0
                    ? ` • ${stateSummary.supplementaryOnlyTopics} supplementary`
                    : ''}
                  {stateSummary.missingTopics > 0
                    ? ` • ${stateSummary.missingTopics} missing`
                    : ''}
                </p>
              </div>

              {data.latest_item_error_message && (
                <Alert variant="warning">
                  <strong>{data.latest_item_error_code || 'Notice'}:</strong>{' '}
                  {data.latest_item_error_message}
                </Alert>
              )}
            </Card>

            {/* 2. Prominent Primary Playlist Card */}
            <Card className="space-y-4 border-[#D4D4D4]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ListVideo className="h-5 w-5 text-[#111111]" aria-hidden="true" />
                  <h2 className="font-display text-lg font-bold text-[#111111]">
                    Primary Playlist
                  </h2>
                </div>
                {primary && (
                  <Badge variant="neutral">Score {primary.coverage_score.toFixed(1)}/100</Badge>
                )}
              </div>

              {primary ? (
                <div className="flex flex-col gap-4 rounded-xl border border-[#E5E5E5] bg-[#F7F7F7] p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex min-w-0 flex-1 items-start gap-4">
                    {isSafeHttpUrl(primary.thumbnail_url) ? (
                      <img
                        src={primary.thumbnail_url}
                        alt={primary.title}
                        className="hidden h-20 w-32 shrink-0 rounded-lg border border-[#E5E5E5] object-cover sm:block"
                        loading="lazy"
                      />
                    ) : (
                      <div className="hidden h-20 w-32 shrink-0 items-center justify-center rounded-lg border border-[#E5E5E5] bg-white text-[#999999] sm:flex">
                        <ListVideo className="h-7 w-7" aria-hidden="true" />
                      </div>
                    )}
                    <div className="min-w-0 space-y-1.5">
                      <h3 className="break-words text-base font-bold text-[#111111]">
                        {primary.title}
                      </h3>
                      <p className="text-xs text-[#666666]">
                        {primary.channel_title || 'Channel unknown'} • Language:{' '}
                        {primary.language.toUpperCase()} • {primary.video_count} videos
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge variant={primary.language_match ? 'lime' : 'dashed'}>
                          {primary.language_match ? 'Language Match' : 'Cross-Language'}
                        </Badge>
                        <Badge variant="neutral">
                          {Math.min(
                            primary.total_topics,
                            (primary.verified_topic_count || 0) +
                              (primary.candidate_topic_count || 0)
                          )}
                          /{primary.total_topics} topics matched
                        </Badge>
                      </div>
                    </div>
                  </div>
                  <div className="shrink-0">
                    <ExternalActionButton
                      url={primary.url}
                      label="Open Playlist"
                      variant="primary"
                      size="md"
                      icon={ExternalLink}
                    />
                  </div>
                </div>
              ) : (
                <Alert variant="info">
                  No primary playlist has been assigned for this subject and language yet. Confirm
                  your subjects on the{' '}
                  <Link to="/syllabi" className="font-semibold text-[#111111] underline">
                    Syllabus
                  </Link>{' '}
                  page and click <strong>Generate Resources</strong>.
                </Alert>
              )}

              {(data.alternative_playlists || []).length > 0 && (
                <div className="space-y-2 border-t border-[#E5E5E5] pt-3">
                  <button
                    type="button"
                    onClick={() => setShowAlternatives((p) => !p)}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#444444] transition-colors hover:text-[#111111]"
                  >
                    {showAlternatives ? (
                      <ChevronDown className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <ChevronRight className="h-4 w-4" aria-hidden="true" />
                    )}
                    Alternative playlists ({data.alternative_playlists.length})
                  </button>
                  {showAlternatives && (
                    <div className="space-y-2 pt-1">
                      {data.alternative_playlists.map((alt) => (
                        <div
                          key={alt.id}
                          className="flex flex-col gap-3 rounded-lg border border-[#E5E5E5] bg-white p-3.5 text-xs sm:flex-row sm:items-center sm:justify-between"
                        >
                          <div className="min-w-0">
                            <p className="break-words text-sm font-semibold text-[#111111]">
                              {alt.title}
                            </p>
                            <p className="mt-0.5 text-[#666666]">
                              #{alt.rank_position} • {alt.coverage_score.toFixed(1)}/100 •{' '}
                              {alt.channel_title || 'Unknown'} • {alt.language.toUpperCase()} •{' '}
                              {alt.video_count} videos
                            </p>
                          </div>
                          <div className="flex shrink-0 flex-wrap gap-2">
                            <ExternalActionButton
                              url={alt.url}
                              label="Open Playlist"
                              variant="outline"
                              size="sm"
                            />
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => setSwitchTarget(alt)}
                            >
                              Set as Primary
                            </Button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </Card>

            {/* Next Recommended Topic */}
            {nextRec && (
              <Card className="flex flex-col gap-3 bg-[#F7F7F7] sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#666666]">
                    <Sparkles className="h-3.5 w-3.5 text-[#111111]" aria-hidden="true" />
                    Next Recommended Topic • Unit {nextRec.unit_number}
                  </p>
                  <p className="mt-0.5 break-words text-sm font-bold text-[#111111]">
                    {nextRec.topic_title}
                  </p>
                  <p className="text-xs text-[#666666]">{nextRec.rationale}</p>
                </div>
                <Link to={nextRec.action_url} className="shrink-0">
                  <Button variant="primary" size="sm">
                    Open Topic Hub
                  </Button>
                </Link>
              </Card>
            )}

            {/* Learning Progress Bar */}
            <Card className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-[#111111]">Your Study Progress</h2>
                  <p className="text-xs text-[#666666]">
                    Completed: {prog.completed_topics || 0} • Active:{' '}
                    {prog.in_progress_topics || 0} • Pending: {prog.pending_topics || 0} of{' '}
                    {prog.total_topics || 0} topics
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <span className="font-display text-xl font-bold text-[#111111]">
                    {prog.completion_percent || 0}%
                  </span>
                  {prog.continue_topic_id && (
                    <Button variant="primary" size="sm" onClick={handleContinueLearning}>
                      <PlayCircle className="h-3.5 w-3.5" aria-hidden="true" />
                      Continue Learning
                    </Button>
                  )}
                </div>
              </div>
              <div
                role="progressbar"
                aria-label={`${data.subject_code} study progress`}
                aria-valuenow={Math.round(prog.completion_percent || 0)}
                aria-valuemin={0}
                aria-valuemax={100}
                className="h-2 w-full overflow-hidden rounded-full bg-[#E5E5E5]"
              >
                <div
                  className="h-full rounded-full bg-black transition-all"
                  style={{ width: `${prog.completion_percent || 0}%` }}
                />
              </div>
              <p className="text-[11px] text-[#767676]">{data.playback_tracking_note}</p>
            </Card>

            {/* 3. Unit Navigation Pills */}
            {(data.units || []).length > 1 && (
              <div className="flex flex-wrap items-center gap-2" aria-label="Jump to unit">
                {(data.units || []).map((unit) => (
                  <button
                    key={unit.unit_id}
                    type="button"
                    onClick={() => jumpToUnit(unit.unit_id)}
                    className="rounded-lg border border-[#E5E5E5] bg-white px-3 py-1.5 text-xs font-medium text-[#111111] transition-colors hover:border-black hover:bg-[#F7F7F7]"
                  >
                    Unit {unit.unit_number} ({(unit.topics || []).length})
                  </button>
                ))}
              </div>
            )}

            {/* 4–7. Expandable Unit-Wise Video-Grouped Learning Map */}
            <div className="space-y-4">
              {(data.units || []).map((unit) => {
                const isOpen = expandedUnits[unit.unit_id] !== false;
                const unitTopics = unit.topics || [];
                const primaryGroups = groupRecommendationsByResource(unitTopics, 'primary');
                const suppGroups = groupRecommendationsByResource(unitTopics, 'supplementary');
                const unmappedTopics = unitTopics.filter(
                  (t) => deriveTopicPresentationState(t) === 'not_found'
                );

                return (
                  <Card key={unit.unit_id} id={`unit-${unit.unit_id}`} className="overflow-hidden p-0">
                    <button
                      type="button"
                      onClick={() => toggleUnit(unit.unit_id)}
                      aria-expanded={isOpen}
                      className="flex w-full items-center justify-between gap-4 border-b border-[#E5E5E5] bg-[#F7F7F7] px-5 py-4 text-left transition-colors hover:bg-[#F0F0F0]"
                    >
                      <div className="flex min-w-0 items-center gap-2.5">
                        {isOpen ? (
                          <ChevronDown className="h-4 w-4 shrink-0 text-[#111111]" aria-hidden="true" />
                        ) : (
                          <ChevronRight className="h-4 w-4 shrink-0 text-[#666666]" aria-hidden="true" />
                        )}
                        <Layers className="h-4 w-4 shrink-0 text-[#666666]" aria-hidden="true" />
                        <div className="min-w-0">
                          <h2 className="break-words font-display text-base font-bold text-[#111111]">
                            Unit {unit.unit_number}: {unit.title}
                          </h2>
                          <p className="text-xs text-[#666666]">
                            {unitTopics.length} topic{unitTopics.length === 1 ? '' : 's'} •{' '}
                            {primaryGroups.length} primary video
                            {primaryGroups.length === 1 ? '' : 's'} • {suppGroups.length}{' '}
                            supplementary • {unmappedTopics.length} without reliable resource
                          </p>
                        </div>
                      </div>
                    </button>

                    {isOpen && (
                      <div className="space-y-6 p-5">
                        {/* A. Primary Playlist Videos — Grouped Many-to-Many (NO duplicate cards!) */}
                        <section className="space-y-3">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h3 className="text-xs font-semibold uppercase tracking-wider text-[#111111]">
                              Primary Playlist Videos
                            </h3>
                            {primary && (
                              <ExternalActionButton
                                url={primary.url}
                                label="Open Playlist"
                                variant="outline"
                                size="sm"
                              />
                            )}
                          </div>

                          {primaryGroups.length === 0 ? (
                            <p className="rounded-lg border border-dashed border-[#CCCCCC] bg-[#F7F7F7] px-4 py-3 text-xs text-[#666666]">
                              No videos from the primary playlist matched this unit&apos;s topics.
                              Check supplementary resources below.
                            </p>
                          ) : (
                            <div className="space-y-3">
                              {primaryGroups.map((vid) => {
                                const dur = formatDuration(vid.duration_seconds);
                                const firstTs = vid.topics.find(
                                  (t) => t.timestamp_start_sec !== null && t.timestamp_start_sec > 0
                                )?.timestamp_start_sec;
                                return (
                                  <div
                                    key={vid.key}
                                    className="flex flex-col gap-3 rounded-xl border border-[#E5E5E5] bg-white p-4 sm:flex-row sm:items-start sm:justify-between"
                                  >
                                    <div className="min-w-0 flex-1 space-y-2">
                                      <div className="flex flex-wrap items-center gap-2">
                                        {vid.video_position !== null && (
                                          <Badge variant="violet">Video {vid.video_position}</Badge>
                                        )}
                                        {dur && <Badge variant="neutral">{dur}</Badge>}
                                        {firstTs && (
                                          <Badge variant="neutral">
                                            @{formatTimestamp(firstTs)}
                                          </Badge>
                                        )}
                                      </div>
                                      <p className="break-words text-sm font-semibold text-[#111111]">
                                        {vid.title}
                                      </p>
                                      {vid.channel_title && (
                                        <p className="text-xs text-[#666666]">{vid.channel_title}</p>
                                      )}
                                      <div>
                                        <p className="text-[11px] font-semibold uppercase tracking-wide text-[#666666]">
                                          Topics covered ({vid.topics.length}):
                                        </p>
                                        <ul className="mt-1 space-y-0.5 text-xs text-[#333333]">
                                          {vid.topics.map((t) => (
                                            <li key={t.topic_id} className="flex items-start gap-1.5">
                                              <span aria-hidden="true">•</span>
                                              <Link
                                                to={`/subjects/${data.subject_id}/topics/${t.topic_id}`}
                                                className="hover:underline"
                                              >
                                                {t.title}
                                                {t.timestamp_start_sec !== null &&
                                                  t.timestamp_start_sec > 0 && (
                                                    <span className="ml-1.5 font-mono text-[11px] text-[#666666]">
                                                      @{formatTimestamp(t.timestamp_start_sec)}
                                                    </span>
                                                  )}
                                              </Link>
                                            </li>
                                          ))}
                                        </ul>
                                      </div>
                                    </div>
                                    <div className="shrink-0">
                                      <ExternalActionButton
                                        url={vid.clickable_url}
                                        label="Watch Video"
                                        variant="primary"
                                        size="sm"
                                        icon={PlayCircle}
                                      />
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </section>

                        {/* B. Supplementary Resources */}
                        {suppGroups.length > 0 && (
                          <section className="space-y-3 border-t border-[#E5E5E5] pt-5">
                            <h3 className="text-xs font-semibold uppercase tracking-wider text-[#111111]">
                              Supplementary Resources
                            </h3>
                            <div className="space-y-3">
                              {suppGroups.map((res) => {
                                const isCourse =
                                  res.resource_type === 'nptel_course' ||
                                  res.resource_type === 'swayam_course' ||
                                  res.resource_type === 'youtube_playlist';
                                return (
                                  <div
                                    key={res.key}
                                    className="flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50/40 p-4 sm:flex-row sm:items-start sm:justify-between"
                                  >
                                    <div className="min-w-0 flex-1 space-y-2">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <Badge variant="warning">Supplementary</Badge>
                                        <Badge variant="neutral" className="uppercase">
                                          {res.provider}
                                        </Badge>
                                        <Badge variant="neutral" className="uppercase">
                                          {res.language}
                                        </Badge>
                                      </div>
                                      <p className="break-words text-sm font-semibold text-[#111111]">
                                        {res.title}
                                      </p>
                                      {res.channel_title && (
                                        <p className="text-xs text-[#666666]">{res.channel_title}</p>
                                      )}
                                      <div>
                                        <p className="text-[11px] font-semibold uppercase tracking-wide text-[#666666]">
                                          Topics covered ({res.topics.length}):
                                        </p>
                                        <ul className="mt-1 space-y-0.5 text-xs text-[#333333]">
                                          {res.topics.map((t) => (
                                            <li key={t.topic_id}>
                                              •{' '}
                                              <Link
                                                to={`/subjects/${data.subject_id}/topics/${t.topic_id}`}
                                                className="hover:underline"
                                              >
                                                {t.title}
                                              </Link>
                                            </li>
                                          ))}
                                        </ul>
                                      </div>
                                    </div>
                                    <div className="shrink-0">
                                      <ExternalActionButton
                                        url={res.clickable_url}
                                        label={isCourse ? 'Open Course' : 'Watch Supplementary'}
                                        variant="secondary"
                                        size="sm"
                                        icon={isCourse ? ExternalLink : PlayCircle}
                                      />
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          </section>
                        )}

                        {/* C. Topics Without Reliable Resources */}
                        {unmappedTopics.length > 0 && (
                          <section className="space-y-2.5 border-t border-[#E5E5E5] pt-5">
                            <h3 className="text-xs font-semibold uppercase tracking-wider text-red-700">
                              Topics Without Reliable Resources ({unmappedTopics.length})
                            </h3>
                            <div className="space-y-2">
                              {unmappedTopics.map((topic) => {
                                const st = deriveTopicPresentationState(topic);
                                const reason =
                                  (topic.supplementary_recommendations || [])[0]?.match_reason ||
                                  (st === 'not_found'
                                    ? 'Primary and supplementary searches completed with no reliable match.'
                                    : 'Discovery has not completed yet or was paused by provider/quota limits.');
                                return (
                                  <div
                                    key={topic.topic_id}
                                    className="flex flex-col gap-2 rounded-lg border border-red-200 bg-red-50/50 px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between"
                                  >
                                    <div className="min-w-0">
                                      <p className="font-semibold text-[#111111]">{topic.title}</p>
                                      <p className="mt-0.5 text-[#555555]">{reason}</p>
                                    </div>
                                    <TopicStateBadge state={st} />
                                  </div>
                                );
                              })}
                            </div>
                          </section>
                        )}

                        {/* D. Complete Unit Topic Checklist & Independent Study Progress */}
                        <section className="space-y-2.5 border-t border-[#E5E5E5] pt-5">
                          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#666666]">
                            All Unit Topics &amp; Progress ({unitTopics.length})
                          </h3>
                          {unitTopics.length === 0 ? (
                            <p className="text-xs text-[#666666]">
                              No topics were extracted under this unit. You can add missing topics
                              from the Syllabus page.
                            </p>
                          ) : (
                            <div className="space-y-3">
                              {unitTopics.map((topic) => {
                                const st = deriveTopicPresentationState(topic);
                                return (
                                  <div
                                    key={topic.topic_id}
                                    id={`topic-${topic.topic_id}`}
                                    className={`space-y-3 rounded-xl border p-4 ${
                                      topic.progress_status === 'completed'
                                        ? 'border-emerald-200 bg-emerald-50/40'
                                        : 'border-[#E5E5E5] bg-[#F7F7F7]'
                                    }`}
                                  >
                                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                                      <div className="min-w-0">
                                        <Link
                                          to={`/subjects/${data.subject_id}/topics/${topic.topic_id}`}
                                          className="break-words text-sm font-semibold text-[#111111] hover:underline"
                                        >
                                          {topic.title}
                                        </Link>
                                        <p className="mt-0.5 text-[11px] text-[#666666]">
                                          {topic.estimated_minutes
                                            ? `Est. ${topic.estimated_minutes}m`
                                            : 'Est. ~60m'}
                                          {topic.last_studied_at
                                            ? ` • Last studied ${new Date(topic.last_studied_at).toLocaleDateString()}`
                                            : ''}
                                        </p>
                                      </div>
                                      <div className="flex flex-wrap items-center gap-2">
                                        <TopicStateBadge state={st} />
                                        <Link
                                          to={`/subjects/${data.subject_id}/topics/${topic.topic_id}`}
                                        >
                                          <Button variant="outline" size="sm">
                                            Open Topic Hub
                                          </Button>
                                        </Link>
                                      </div>
                                    </div>

                                    <div className="flex flex-col gap-2 rounded-lg border border-[#E5E5E5] bg-white p-3">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <span className="mr-1 text-[11px] font-medium text-[#666666]">
                                          Study status:
                                        </span>
                                        {[
                                          { key: 'not_started', label: 'Pending' },
                                          { key: 'in_progress', label: 'In Progress' },
                                          { key: 'needs_revision', label: 'Needs Revision' },
                                          { key: 'completed', label: 'Completed' },
                                        ].map((opt) => {
                                          const active = topic.progress_status === opt.key;
                                          return (
                                            <button
                                              key={opt.key}
                                              type="button"
                                              aria-pressed={active}
                                              disabled={savingTopicId === topic.topic_id}
                                              onClick={() => updateTopicProgress(topic, opt.key)}
                                              className={`inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-medium transition-colors disabled:opacity-50 ${
                                                active
                                                  ? opt.key === 'completed'
                                                    ? 'border-emerald-300 bg-emerald-50 text-emerald-900'
                                                    : opt.key === 'needs_revision'
                                                      ? 'border-amber-300 bg-amber-50 text-amber-900'
                                                      : 'border-black bg-black text-white'
                                                  : 'border-[#E5E5E5] bg-white text-[#555555] hover:border-[#999999] hover:text-[#111111]'
                                              }`}
                                            >
                                              {opt.key === 'completed' && active && (
                                                <CheckCircle2
                                                  className="h-3 w-3"
                                                  aria-hidden="true"
                                                />
                                              )}
                                              {opt.label}
                                            </button>
                                          );
                                        })}
                                      </div>
                                      <div className="flex flex-col gap-2 sm:flex-row">
                                        <input
                                          type="text"
                                          value={noteDrafts[topic.topic_id] ?? ''}
                                          onChange={(e) =>
                                            setNoteDrafts((prev) => ({
                                              ...prev,
                                              [topic.topic_id]: e.target.value,
                                            }))
                                          }
                                          placeholder="Add personal study note (saved independently from AI coverage)..."
                                          aria-label={`Personal note for ${topic.title}`}
                                          className="min-w-0 flex-1 rounded-lg border border-[#E5E5E5] bg-white px-3 py-1.5 text-xs text-[#111111] placeholder:text-[#999999] focus:border-black focus:outline-none"
                                        />
                                        <Button
                                          variant="outline"
                                          size="sm"
                                          loading={savingTopicId === topic.topic_id}
                                          onClick={() =>
                                            updateTopicProgress(
                                              topic,
                                              topic.progress_status,
                                              noteDrafts[topic.topic_id] ?? ''
                                            )
                                          }
                                        >
                                          <Save className="h-3 w-3" aria-hidden="true" />
                                          Save Note
                                        </Button>
                                      </div>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          )}
                        </section>
                      </div>
                    )}
                  </Card>
                );
              })}
            </div>
          </>
        )}
      </div>

      {/* Explicit Primary Playlist Confirmation Modal */}
      <Modal
        open={Boolean(switchTarget)}
        onClose={() => setSwitchTarget(null)}
        title="Confirm Primary Playlist Change"
      >
        {switchTarget && (
          <div className="space-y-4">
            <p className="text-sm text-[#555555]">
              Promote <strong className="text-[#111111]">{switchTarget.title}</strong> to your
              primary playlist for <strong>{data?.subject_code}</strong> (
              {data?.preferred_language?.toUpperCase()})?
            </p>
            <Alert variant="info">
              Your previous primary playlist stays saved in Alternative Playlists. Historical
              coverage evidence, study plan tasks, and personal progress remain preserved with zero
              YouTube quota consumed.
            </Alert>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={() => setSwitchTarget(null)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                loading={switchingPrimary}
                onClick={handleConfirmPrimarySwitch}
              >
                Confirm Switch
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </PublicLayout>
  );
}
