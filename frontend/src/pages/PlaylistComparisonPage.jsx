import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  BookmarkPlus,
  CheckCircle2,
  Clock,
  ExternalLink,
  GitCompare,
  HelpCircle,
  Layers,
  ListVideo,
  RefreshCw,
  ShieldCheck,
  Trash2,
  XCircle,
} from 'lucide-react';
import { academicApi } from '../api/academicApi.js';
import { playlistApi } from '../api/playlistApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { useJobPolling } from '../hooks/useJobPolling.js';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Input, Select } from '../components/ui/FormControls.jsx';
import { Modal } from '../components/ui/Modal.jsx';

const STATUS_META = {
  fully_covered: { label: 'Fully Covered', variant: 'lime', icon: CheckCircle2 },
  partially_covered: { label: 'Partially Covered', variant: 'violet', icon: AlertTriangle },
  missing: { label: 'Missing', variant: 'danger', icon: XCircle },
  unknown_not_verified: { label: 'Unknown / Not Verified', variant: 'dashed', icon: HelpCircle },
};

const TIER_SHORT = {
  tier1_transcript_verified: 'T1 Verified',
  tier1_transcript_unverified: 'T1 Unverified',
  official_syllabus_toc: 'Official TOC',
  tier2_chapters_description: 'T2 Chapters',
  tier3_title_metadata_only: 'T3 Title Only',
  none_insufficient: 'Insufficient',
};

function fmtDuration(sec) {
  if (!sec || sec <= 0) return 'Duration unknown';
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

function fmtTs(sec) {
  if (sec === null || sec === undefined) return null;
  const total = Math.max(0, Number(sec));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = Math.floor(total % 60);
  const p = (n) => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${p(m)}:${p(s)}` : `${m}:${p(s)}`;
}

function withTimestamp(url, sec) {
  if (!url || sec === null || sec === undefined) return url;
  if (url.includes('youtube.com/watch') || url.includes('youtu.be/')) {
    return `${url}${url.includes('?') ? '&' : '?'}t=${Math.floor(sec)}`;
  }
  return url;
}

function StatusBadge({ status }) {
  const meta = STATUS_META[status] || STATUS_META.unknown_not_verified;
  const Icon = meta.icon;
  return (
    <Badge variant={meta.variant}>
      <Icon className="h-3 w-3" aria-hidden="true" />
      {meta.label}
    </Badge>
  );
}

export function PlaylistComparisonPage() {
  const { subjectId: paramSubjectId } = useParams();
  const navigate = useNavigate();
  const { isAuthenticated } = useAuth();
  const toast = useToast();

  // Subject selector state (when navigating to /compare directly)
  const [subjectInfo, setSubjectInfo] = useState(null);
  const [selectedSubjectId, setSelectedSubjectId] = useState(paramSubjectId || '');
  const [syllabusVersions, setSyllabusVersions] = useState([]);
  const [pickedVersionId, setPickedVersionId] = useState('');
  const [semesters, setSemesters] = useState([]);
  const [pickedSemesterId, setPickedSemesterId] = useState('');
  const [subjectsList, setSubjectsList] = useState([]);

  // Playlist catalog & selection (2–6)
  const [playlists, setPlaylists] = useState([]);
  const [plQuery, setPlQuery] = useState('');
  const [plLangFilter, setPlLangFilter] = useState('');
  const [plCostFilter, setPlCostFilter] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [loadingPlaylists, setLoadingPlaylists] = useState(true);

  // Sync YouTube playlist URL
  const [syncModalOpen, setSyncModalOpen] = useState(false);
  const [syncUrl, setSyncUrl] = useState('');
  const [syncing, setSyncing] = useState(false);
  const [activeJobId, setActiveJobId] = useState(null);

  // Comparison result state
  const [comparison, setComparison] = useState(null);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState('');
  const [matrixFilter, setMatrixFilter] = useState('all');

  // Saved comparisons
  const [savedList, setSavedList] = useState([]);
  const [saveModalOpen, setSaveModalOpen] = useState(false);
  const [saveName, setSaveName] = useState('');
  const [saveNotes, setSaveNotes] = useState('');
  const [savingComp, setSavingComp] = useState(false);

  const loadPlaylists = useCallback(async () => {
    setLoadingPlaylists(true);
    try {
      const params = { page_size: 40 };
      if (plQuery.trim()) params.q = plQuery.trim();
      if (plLangFilter) params.language = plLangFilter;
      if (plCostFilter) params.cost_type = plCostFilter;
      const res = await playlistApi.listPlaylists(params);
      setPlaylists(res.items || []);
    } catch (err) {
      toast.error(err.message || 'Could not load playlists.');
    } finally {
      setLoadingPlaylists(false);
    }
  }, [plQuery, plLangFilter, plCostFilter, toast]);

  useEffect(() => {
    const t = window.setTimeout(loadPlaylists, 180);
    return () => window.clearTimeout(t);
  }, [loadPlaylists]);

  useEffect(() => {
    if (paramSubjectId) {
      setSelectedSubjectId(paramSubjectId);
    }
  }, [paramSubjectId]);

  useEffect(() => {
    if (!selectedSubjectId) {
      setSubjectInfo(null);
      return;
    }
    academicApi
      .getSubject(selectedSubjectId)
      .then((s) => setSubjectInfo(s))
      .catch(() => setSubjectInfo(null));
  }, [selectedSubjectId]);

  useEffect(() => {
    academicApi
      .listSyllabusVersions({ page_size: 30 })
      .then((res) => setSyllabusVersions(res.items || res || []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!pickedVersionId) {
      setSemesters([]);
      setPickedSemesterId('');
      return;
    }
    academicApi
      .listSemesters(pickedVersionId)
      .then((res) => setSemesters(res.items || res || []))
      .catch(() => setSemesters([]));
  }, [pickedVersionId]);

  useEffect(() => {
    if (!pickedSemesterId) {
      setSubjectsList([]);
      return;
    }
    academicApi
      .listSubjects(pickedSemesterId)
      .then((res) => setSubjectsList(res.items || res || []))
      .catch(() => setSubjectsList([]));
  }, [pickedSemesterId]);

  const loadSaved = useCallback(async () => {
    if (!isAuthenticated) {
      setSavedList([]);
      return;
    }
    try {
      const list = await playlistApi.listSavedComparisons();
      setSavedList(list || []);
    } catch {
      // Non-fatal
    }
  }, [isAuthenticated]);

  useEffect(() => {
    loadSaved();
  }, [loadSaved]);

  const onJobComplete = useCallback(
    (job) => {
      setActiveJobId(null);
      if (job.status === 'succeeded') {
        toast.success('Playlist sync completed.');
        loadPlaylists();
      } else {
        toast.error(`Playlist sync ended: ${job.status}.`);
      }
    },
    [loadPlaylists, toast],
  );
  const activeJob = useJobPolling(activeJobId, onJobComplete);

  function togglePlaylist(id) {
    setSelectedIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 6) {
        toast.info('You can compare up to 6 playlists at once.');
        return prev;
      }
      return [...prev, id];
    });
  }

  async function handleCompare(overrideSubjectId = null, overrideIds = null) {
    const sid = overrideSubjectId || selectedSubjectId;
    const ids = overrideIds || selectedIds;
    if (!sid) {
      toast.info('Select a syllabus subject first.');
      return;
    }
    if (ids.length < 2) {
      toast.info('Select at least 2 playlists to compare.');
      return;
    }
    setComparing(true);
    setError('');
    try {
      const res = await playlistApi.comparePlaylists({
        subject_id: sid,
        playlist_resource_ids: ids,
      });
      setComparison(res);
    } catch (err) {
      setError(err.message || 'Playlist comparison failed.');
    } finally {
      setComparing(false);
    }
  }

  async function handleSyncPlaylist(e) {
    e.preventDefault();
    if (!syncUrl.trim()) return;
    setSyncing(true);
    try {
      const res = await playlistApi.syncPlaylist({
        playlist_url: syncUrl.trim(),
        max_pages: 2,
        async_job: false,
      });
      if (res.queued && res.job) {
        setActiveJobId(res.job.id);
        toast.success('Playlist sync job queued.');
      } else {
        toast.success(
          `Synced "${res.playlist?.title || 'playlist'}" (${res.playlist?.video_count || 0} videos).`,
        );
        await loadPlaylists();
      }
      setSyncUrl('');
      setSyncModalOpen(false);
    } catch (err) {
      toast.error(err.message || 'Could not sync playlist.');
    } finally {
      setSyncing(false);
    }
  }

  async function handleSaveComparison(e) {
    e.preventDefault();
    if (!saveName.trim() || !selectedSubjectId || selectedIds.length < 2) return;
    setSavingComp(true);
    try {
      await playlistApi.saveComparison({
        subject_id: selectedSubjectId,
        name: saveName.trim(),
        playlist_resource_ids: selectedIds,
        notes: saveNotes.trim() || null,
      });
      toast.success('Comparison saved.');
      setSaveName('');
      setSaveNotes('');
      setSaveModalOpen(false);
      await loadSaved();
    } catch (err) {
      toast.error(err.message || 'Could not save comparison.');
    } finally {
      setSavingComp(false);
    }
  }

  async function handleDeleteSaved(id) {
    try {
      await playlistApi.deleteSavedComparison(id);
      toast.success('Saved comparison deleted.');
      setSavedList((prev) => prev.filter((item) => item.id !== id));
    } catch (err) {
      toast.error(err.message || 'Could not delete saved comparison.');
    }
  }

  const filteredMatrix = (comparison?.topic_matrix || []).filter(
    (row) => matrixFilter === 'all' || row.overall_status === matrixFilter,
  );

  return (
    <PublicLayout>
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0">
            <Link
              to={selectedSubjectId ? `/subjects/${selectedSubjectId}` : '/resources'}
              className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-electric-soft"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
              {selectedSubjectId ? 'Back to Subject Details' : 'Back to Resources'}
            </Link>
            <h1 className="mt-2 flex items-center gap-2.5 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
              <GitCompare className="h-6 w-6 shrink-0 text-electric-soft" aria-hidden="true" />
              Playlist Comparison &amp; Combine Engine
            </h1>
            <p className="mt-1 max-w-3xl text-sm text-muted">
              Compare 2 to 6 playlists against syllabus topics using evidence-backed transcripts
              and metadata. Titles alone never confirm coverage; Unknown stays distinct from
              Missing.
            </p>
          </div>
          {isAuthenticated && (
            <Button variant="outline" size="sm" onClick={() => setSyncModalOpen(true)}>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Sync YouTube Playlist
            </Button>
          )}
        </div>

        {activeJob && (
          <Alert variant="info">
            Syncing playlist job <span className="font-mono text-xs">{activeJob.status}</span> (
            {activeJob.progress_percent}%)
          </Alert>
        )}

        {/* Subject Picker + Saved Comparisons */}
        <Card>
          <h2 className="text-sm font-semibold text-ivory">1. Target Syllabus Subject</h2>
          {subjectInfo ? (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-electric/40 bg-electric/10 px-4 py-3.5">
              <div className="min-w-0">
                <Badge variant="violet">{subjectInfo.code}</Badge>
                <p className="mt-1.5 text-sm font-semibold text-ivory">{subjectInfo.title}</p>
                <p className="text-xs text-muted">
                  {[subjectInfo.university_name, subjectInfo.semester_label]
                    .filter(Boolean)
                    .join(' • ')}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link
                  to={`/coverage/${subjectInfo.id}`}
                  className="rounded-xl border border-electric/35 bg-surface px-3 py-1.5 text-xs font-medium text-electric-soft hover:bg-elevated"
                >
                  Open Coverage Intelligence
                </Link>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setSelectedSubjectId('');
                    setSubjectInfo(null);
                    setComparison(null);
                    navigate('/compare');
                  }}
                >
                  Change Subject
                </Button>
              </div>
            </div>
          ) : (
            <div className="mt-3 grid gap-3 sm:grid-cols-3">
              <Select
                id="cmp-version"
                label="Syllabus Version"
                value={pickedVersionId}
                onChange={(e) => {
                  setPickedVersionId(e.target.value);
                  setPickedSemesterId('');
                }}
              >
                <option value="">Choose version...</option>
                {syllabusVersions.map((sv) => (
                  <option key={sv.id} value={sv.id}>
                    {sv.version_label} ({sv.visibility})
                  </option>
                ))}
              </Select>
              <Select
                id="cmp-sem"
                label="Semester"
                value={pickedSemesterId}
                onChange={(e) => setPickedSemesterId(e.target.value)}
                disabled={!pickedVersionId}
              >
                <option value="">Choose semester...</option>
                {semesters.map((sem) => (
                  <option key={sem.id} value={sem.id}>
                    {sem.label}
                  </option>
                ))}
              </Select>
              <Select
                id="cmp-subj"
                label="Subject"
                value={selectedSubjectId}
                onChange={(e) => {
                  setSelectedSubjectId(e.target.value);
                  setComparison(null);
                }}
                disabled={!pickedSemesterId}
              >
                <option value="">Choose subject...</option>
                {subjectsList.map((subj) => (
                  <option key={subj.id} value={subj.id}>
                    {subj.code} — {subj.title}
                  </option>
                ))}
              </Select>
            </div>
          )}

          {savedList.length > 0 && (
            <div className="mt-4 border-t border-line pt-4">
              <p className="text-xs font-medium text-muted">Your Saved Comparisons</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {savedList.map((sc) => (
                  <div
                    key={sc.id}
                    className="inline-flex items-center gap-2 rounded-xl border border-line-strong bg-surface px-3 py-1.5 text-xs"
                  >
                    <button
                      type="button"
                      className="font-medium text-ivory hover:text-electric-soft"
                      onClick={() => {
                        setSelectedSubjectId(sc.subject_id);
                        setSelectedIds(sc.playlist_resource_ids);
                        handleCompare(sc.subject_id, sc.playlist_resource_ids);
                      }}
                    >
                      {sc.name} ({sc.playlist_resource_ids.length})
                    </button>
                    <button
                      type="button"
                      aria-label={`Delete ${sc.name}`}
                      onClick={() => handleDeleteSaved(sc.id)}
                      className="text-muted hover:text-rose-300"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>

        {/* Playlist Selection */}
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-ivory">
              2. Select 2–6 Playlists ({selectedIds.length}/6 selected)
            </h2>
            <div className="flex flex-wrap gap-2">
              {isAuthenticated && selectedIds.length >= 2 && selectedSubjectId && (
                <Button variant="outline" size="sm" onClick={() => setSaveModalOpen(true)}>
                  <BookmarkPlus className="h-3.5 w-3.5" aria-hidden="true" />
                  Save Comparison
                </Button>
              )}
              <Button
                variant="primary"
                size="sm"
                onClick={() => handleCompare()}
                loading={comparing}
                disabled={selectedIds.length < 2 || !selectedSubjectId}
              >
                <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
                Compare Playlists
              </Button>
            </div>
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-3">
            <Input
              id="pl-search"
              label="Search Playlists"
              placeholder="Title or channel..."
              value={plQuery}
              onChange={(e) => setPlQuery(e.target.value)}
            />
            <Select
              id="pl-lang"
              label="Language"
              value={plLangFilter}
              onChange={(e) => setPlLangFilter(e.target.value)}
            >
              <option value="">All languages</option>
              <option value="en">English</option>
              <option value="hi">Hindi</option>
              <option value="hinglish">Hinglish</option>
            </Select>
            <Select
              id="pl-cost"
              label="Access Type"
              value={plCostFilter}
              onChange={(e) => setPlCostFilter(e.target.value)}
            >
              <option value="">All access types</option>
              <option value="free">Free</option>
              <option value="preview_only">Preview Only</option>
              <option value="paid">Paid</option>
            </Select>
          </div>

          {loadingPlaylists ? (
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <Skeleton className="h-28" />
              <Skeleton className="h-28" />
            </div>
          ) : playlists.length === 0 ? (
            <p className="mt-4 rounded-xl border border-dashed border-line-strong bg-surface p-4 text-sm text-muted">
              No playlists are in the catalog yet. Discover playlists on the{' '}
              <Link to="/resources" className="font-medium text-electric-soft hover:underline">
                Resource Discovery
              </Link>{' '}
              page or sync a YouTube playlist URL above.
            </p>
          ) : (
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {playlists.map((pl) => {
                const picked = selectedIds.includes(pl.resource_id);
                return (
                  <button
                    key={pl.resource_id}
                    type="button"
                    onClick={() => togglePlaylist(pl.resource_id)}
                    className={`min-w-0 rounded-2xl border p-4 text-left transition-all ${
                      picked
                        ? 'border-electric bg-electric/15 shadow-glow-violet'
                        : 'border-line bg-surface hover:border-electric/50 hover:bg-elevated/60'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="break-words text-sm font-semibold text-ivory [overflow-wrap:anywhere]">
                        {pl.title}
                      </p>
                      <Badge variant={picked ? 'lime' : 'neutral'}>
                        {picked ? 'Selected' : 'Select'}
                      </Badge>
                    </div>
                    <p className="mt-1 text-xs text-muted">
                      {pl.channel_title || 'Unknown channel'} • {pl.video_count} videos •{' '}
                      {fmtDuration(pl.total_duration_seconds)}
                    </p>
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      <Badge variant="neutral" className="uppercase">
                        {pl.language}
                      </Badge>
                      <Badge variant={pl.cost_type === 'free' ? 'lime' : 'ivory'} className="capitalize">
                        {pl.cost_type.replace('_', ' ')}
                      </Badge>
                      <Badge variant={pl.verification_status === 'verified' ? 'violet' : 'dashed'}>
                        {pl.verification_status}
                      </Badge>
                      <Badge variant="neutral">
                        Captions: {pl.caption_ready_count}/{pl.video_count}
                      </Badge>
                      <Badge variant="neutral">
                        Transcripts: {pl.transcript_ready_count}/{pl.video_count}
                      </Badge>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </Card>

        {error && <Alert variant="error">{error}</Alert>}

        {/* Comparison Results */}
        {comparison && (
          <div className="space-y-6">
            {comparison.notices?.length > 0 && (
              <div className="space-y-2">
                {comparison.notices.map((n, i) => (
                  <Alert key={i} variant="info">
                    {n}
                  </Alert>
                ))}
              </div>
            )}

            {/* Playlist Evaluation Cards */}
            <section className="space-y-3">
              <h2 className="font-display text-lg font-bold text-ivory">
                Playlist Evaluation — Verified Facts vs AI Assessments
              </h2>
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                {comparison.playlists.map((pl) => (
                  <Card key={pl.playlist_resource_id} className="space-y-3.5 p-5">
                    <div>
                      <a
                        href={pl.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 break-words text-sm font-semibold text-ivory hover:text-electric-soft [overflow-wrap:anywhere]"
                      >
                        {pl.title}
                        <ExternalLink className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      </a>
                      <p className="mt-0.5 text-xs text-muted">
                        {pl.channel_title || 'Channel N/A'}
                      </p>
                    </div>

                    <div className="rounded-xl border border-line bg-surface p-3 text-xs">
                      <p className="mb-1.5 flex items-center gap-1.5 font-semibold text-ivory">
                        <ShieldCheck className="h-3.5 w-3.5 text-ivory" />
                        Verified Metadata &amp; Accessibility
                      </p>
                      <div className="grid grid-cols-2 gap-1 text-[11px] text-muted">
                        <span>Videos: {pl.video_count}</span>
                        <span>Duration: {fmtDuration(pl.total_duration_seconds)}</span>
                        <span className="uppercase">Lang: {pl.language}</span>
                        <span className="capitalize">Access: {pl.cost_type}</span>
                        <span>Captions: {Math.round(pl.accessibility_caption_ratio * 100)}%</span>
                        <span>
                          Transcripts: {Math.round(pl.transcript_availability_ratio * 100)}%
                        </span>
                      </div>
                    </div>

                    <div className="rounded-xl border border-dashed border-electric/35 bg-electric/5 p-3 text-xs">
                      <p className="mb-2 flex items-center justify-between font-semibold text-ivory">
                        <span className="inline-flex items-center gap-1.5">
                          <Layers className="h-3.5 w-3.5 text-electric-soft" />
                          Evidence-Based Coverage
                        </span>
                        <span className="font-mono text-lime">{pl.coverage_percent}%</span>
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge variant="lime">Full: {pl.fully_covered_count}</Badge>
                        <Badge variant="violet">Partial: {pl.partially_covered_count}</Badge>
                        <Badge variant="danger">Missing: {pl.missing_count}</Badge>
                        <Badge variant="dashed">Unknown: {pl.unknown_not_verified_count}</Badge>
                      </div>
                      <p className="mt-2 text-[11px] text-muted">
                        Evidence-backed topics: {pl.evidence_backed_percent}% • Human-verified:{' '}
                        {pl.human_verified_topic_count}
                      </p>
                    </div>
                  </Card>
                ))}
              </div>
            </section>

            {/* Independent Student Progress Summary */}
            {comparison.student_progress_counts && (
              <Card className="border-lime/25">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h3 className="flex items-center gap-1.5 text-sm font-semibold text-lime">
                      <Clock className="h-4 w-4" />
                      Your Independent Student Progress
                    </h3>
                    <p className="text-xs text-muted">
                      Read-only snapshot — never modified by playlist comparison or AI runs.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Badge variant="lime">
                      Completed: {comparison.student_progress_counts.completed || 0}
                    </Badge>
                    <Badge variant="violet">
                      In Progress: {comparison.student_progress_counts.in_progress || 0}
                    </Badge>
                    <Badge variant="neutral">
                      Not Started: {comparison.student_progress_counts.not_started || 0}
                    </Badge>
                  </div>
                </div>
              </Card>
            )}

            {/* Missing vs Unknown — Strictly Separate */}
            <div className="grid gap-4 md:grid-cols-2">
              <Card className="border-rose-400/30">
                <h3 className="flex items-center gap-1.5 text-sm font-semibold text-rose-200">
                  <XCircle className="h-4 w-4" aria-hidden="true" />
                  Confirmed Missing Topics ({comparison.missing_topics.length})
                </h3>
                <p className="mt-1 text-xs text-muted">
                  Inspectable evidence exists and confirms these topics are absent from all
                  compared playlists.
                </p>
                {comparison.missing_topics.length === 0 ? (
                  <p className="mt-3 text-xs text-muted">No confirmed missing topics.</p>
                ) : (
                  <ul className="mt-3 space-y-1.5 text-xs">
                    {comparison.missing_topics.map((mt) => (
                      <li
                        key={mt.topic_id}
                        className="rounded-lg border border-rose-400/30 bg-rose-950/25 px-3 py-2 text-rose-100"
                      >
                        Unit {mt.unit_number}: {mt.topic_title}
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card className="border-dashed border-line-strong">
                <h3 className="flex items-center gap-1.5 text-sm font-semibold text-ivory">
                  <HelpCircle className="h-4 w-4 text-muted" aria-hidden="true" />
                  Unknown / Not Verified Topics ({comparison.unknown_topics.length})
                </h3>
                <p className="mt-1 text-xs text-muted">
                  Lack sufficient transcript/TOC evidence. Never counted as Missing.
                </p>
                {comparison.unknown_topics.length === 0 ? (
                  <p className="mt-3 text-xs text-muted">
                    All topics have inspectable evidence.
                  </p>
                ) : (
                  <ul className="mt-3 max-h-52 space-y-1.5 overflow-y-auto text-xs">
                    {comparison.unknown_topics.map((ut) => (
                      <li
                        key={ut.topic_id}
                        className="rounded-lg border border-dashed border-line-strong bg-surface px-3 py-2 text-muted"
                      >
                        Unit {ut.unit_number}: {ut.topic_title}
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>

            {/* Greedy Combine Plan */}
            {comparison.combine_plan.length > 0 && (
              <Card>
                <h2 className="flex items-center gap-2 font-display text-base font-bold text-ivory">
                  <ListVideo className="h-4 w-4 text-lime" aria-hidden="true" />
                  Recommended Combine Plan
                </h2>
                <p className="mt-1 text-xs text-muted">
                  Covers {comparison.combine_summary.covered_topic_count} topic(s) using{' '}
                  {comparison.combine_summary.distinct_playlists_used} playlist(s) to minimize
                  switching. Estimated duration:{' '}
                  {fmtDuration(comparison.combine_summary.estimated_total_duration_seconds)}.
                </p>
                <div className="mt-4 space-y-2">
                  {comparison.combine_plan.map((step) => (
                    <div
                      key={step.topic_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface px-4 py-3 text-xs"
                    >
                      <div className="min-w-0">
                        <p className="font-semibold text-ivory">
                          Unit {step.unit_number}: {step.topic_title}
                        </p>
                        <p className="mt-0.5 text-muted">
                          {step.chosen_playlist_title}
                          {step.chosen_video_title ? ` → ${step.chosen_video_title}` : ''}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={step.effective_status} />
                        <Badge variant="neutral">
                          {TIER_SHORT[step.evidence_tier] || step.evidence_tier}
                        </Badge>
                        {step.chosen_video_url && (
                          <a
                            href={withTimestamp(step.chosen_video_url, step.timestamp_start_sec)}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 font-medium text-electric-soft hover:underline"
                          >
                            {step.timestamp_start_sec !== null
                              ? `Watch @ ${fmtTs(step.timestamp_start_sec)}`
                              : 'Open Video'}
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </Card>
            )}

            {/* Topic-by-Topic Comparison Matrix */}
            <Card className="overflow-hidden p-0">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
                <h2 className="font-display text-base font-bold text-ivory">
                  Topic-by-Topic Comparison Matrix
                </h2>
                <div className="flex flex-wrap gap-1.5">
                  {[
                    ['all', 'All'],
                    ['fully_covered', 'Full'],
                    ['partially_covered', 'Partial'],
                    ['missing', 'Missing'],
                    ['unknown_not_verified', 'Unknown'],
                  ].map(([k, lbl]) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setMatrixFilter(k)}
                      className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                        matrixFilter === k
                          ? 'border-electric bg-electric/20 text-ivory'
                          : 'border-line-strong bg-surface text-muted hover:text-ivory'
                      }`}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-line text-left text-xs">
                  <thead className="bg-surface text-muted">
                    <tr>
                      <th className="px-4 py-3 font-semibold uppercase tracking-wide">
                        Syllabus Topic
                      </th>
                      <th className="px-4 py-3 font-semibold uppercase tracking-wide">Overall</th>
                      {comparison.playlists.map((pl) => (
                        <th
                          key={pl.playlist_resource_id}
                          className="px-4 py-3 font-semibold uppercase tracking-wide"
                        >
                          {pl.title}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {filteredMatrix.map((row) => (
                      <tr key={row.topic_id} className="align-top transition-colors hover:bg-surface/60">
                        <td className="px-4 py-3.5">
                          <p className="font-semibold text-ivory">{row.topic_title}</p>
                          <p className="text-[11px] text-muted">Unit {row.unit_number}</p>
                        </td>
                        <td className="px-4 py-3.5">
                          <StatusBadge status={row.overall_status} />
                        </td>
                        {row.cells.map((cell) => (
                          <td key={cell.playlist_resource_id} className="space-y-1.5 px-4 py-3.5">
                            <StatusBadge status={cell.effective_coverage_status} />
                            <div className="flex flex-wrap gap-1 text-[10px]">
                              <span className="rounded-md border border-line-strong bg-elevated px-1.5 py-0.5 text-ivory-dim">
                                {TIER_SHORT[cell.evidence_tier] || cell.evidence_tier}
                              </span>
                              <span className="rounded-md border border-line-strong bg-elevated px-1.5 py-0.5 text-muted">
                                {cell.source_origin === 'verified_human'
                                  ? 'Human Verified'
                                  : cell.source_origin === 'ai_evidence'
                                    ? 'AI Evidence'
                                    : 'No Evidence'}
                              </span>
                            </div>
                            {cell.best_video_url && (
                              <a
                                href={withTimestamp(
                                  cell.best_video_url,
                                  cell.timestamp_start_sec,
                                )}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-[11px] font-medium text-electric-soft hover:underline"
                              >
                                {cell.timestamp_start_sec !== null
                                  ? `@ ${fmtTs(cell.timestamp_start_sec)}`
                                  : 'Open video'}
                                <ExternalLink className="h-2.5 w-2.5" />
                              </a>
                            )}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>
        )}
      </div>

      {/* Sync Playlist Modal */}
      <Modal
        open={syncModalOpen}
        onClose={() => setSyncModalOpen(false)}
        title="Sync Official YouTube Playlist"
      >
        <form onSubmit={handleSyncPlaylist} className="space-y-4">
          <p className="text-xs leading-relaxed text-muted">
            Fetches playlist videos, durations, and caption availability booleans using the
            official YouTube Data API v3 (never scrapes captions).
          </p>
          <Input
            id="yt-playlist-url"
            label="YouTube Playlist URL"
            placeholder="https://www.youtube.com/playlist?list=..."
            value={syncUrl}
            onChange={(e) => setSyncUrl(e.target.value)}
            required
          />
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setSyncModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={syncing}>
              Sync Now
            </Button>
          </div>
        </form>
      </Modal>

      {/* Save Comparison Modal */}
      <Modal
        open={saveModalOpen}
        onClose={() => setSaveModalOpen(false)}
        title="Save Playlist Comparison"
      >
        <form onSubmit={handleSaveComparison} className="space-y-4">
          <Input
            id="save-cmp-name"
            label="Comparison Name"
            placeholder="e.g., DBMS Best Hindi vs English Playlists"
            value={saveName}
            onChange={(e) => setSaveName(e.target.value)}
            required
          />
          <div className="space-y-1.5">
            <label htmlFor="save-cmp-notes" className="block text-xs font-medium uppercase tracking-wide text-ivory-dim">
              Notes (optional)
            </label>
            <textarea
              id="save-cmp-notes"
              rows={3}
              value={saveNotes}
              onChange={(e) => setSaveNotes(e.target.value)}
              className="w-full rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 text-sm text-ivory focus:border-electric focus:bg-elevated/60 focus:outline-none"
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setSaveModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="lime" loading={savingComp}>
              Save
            </Button>
          </div>
        </form>
      </Modal>
    </PublicLayout>
  );
}
