import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  BookOpen,
  CheckCircle2,
  CheckSquare,
  ChevronDown,
  ChevronRight,
  Globe,
  Layers,
  Search,
  Sparkles,
  Square,
} from 'lucide-react';
import { academicApi } from '../../api/academicApi.js';
import { learningPathApi } from '../../api/learningPathApi.js';
import { syllabusApi } from '../../api/syllabusApi.js';
import { useToast } from '../../context/ToastContext.jsx';
import { Button } from '../ui/Button.jsx';
import { Card } from '../ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../ui/Feedback.jsx';

const LANGUAGE_OPTIONS = [
  { value: 'en', label: 'English', desc: 'Prefer English playlists & lectures' },
  { value: 'hi', label: 'Hindi', desc: 'Prefer Hindi playlists & lectures' },
  { value: 'both', label: 'Both', desc: 'Allow English & Hindi resources' },
];

export function MultiSubjectSelector({ syllabusVersionId }) {
  const toast = useToast();
  const navigate = useNavigate();

  const [tree, setTree] = useState(null);
  const [selectedIds, setSelectedIds] = useState([]);
  const [preferredLanguage, setPreferredLanguage] = useState('en');
  const [savedSummary, setSavedSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [genError, setGenError] = useState('');
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');

  // Expandable unit/topic preview cache per subjectId (real DB data)
  const [expanded, setExpanded] = useState({});
  const [subjectDetails, setSubjectDetails] = useState({});
  const [loadingSubjectId, setLoadingSubjectId] = useState(null);

  const loadData = useCallback(async () => {
    if (!syllabusVersionId) return;
    setLoading(true);
    setError('');
    try {
      const [versionTree, sel] = await Promise.all([
        academicApi.getSyllabusVersion(syllabusVersionId),
        syllabusApi.getSelectedSubjects(syllabusVersionId),
      ]);
      setTree(versionTree);
      setSelectedIds(sel.selected_subject_ids || []);
      setPreferredLanguage(sel.preferred_language || 'en');
      if ((sel.selected_subject_ids || []).length > 0) {
        setSavedSummary(sel);
      }
    } catch (err) {
      setError(err.message || 'Could not load subjects for selection.');
    } finally {
      setLoading(false);
    }
  }, [syllabusVersionId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const allSubjects = useMemo(() => {
    if (!tree?.semesters) return [];
    const list = [];
    for (const sem of tree.semesters) {
      for (const subj of sem.subjects || []) {
        list.push({
          ...subj,
          semester_number: sem.semester_number,
          semester_label: sem.label,
        });
      }
    }
    return list;
  }, [tree]);

  const filteredSemesters = useMemo(() => {
    if (!tree?.semesters) return [];
    const q = query.trim().toLowerCase();
    if (!q) return tree.semesters;
    return tree.semesters
      .map((sem) => ({
        ...sem,
        subjects: (sem.subjects || []).filter(
          (s) =>
            s.code.toLowerCase().includes(q) ||
            s.title.toLowerCase().includes(q) ||
            (sem.label || '').toLowerCase().includes(q)
        ),
      }))
      .filter((sem) => sem.subjects.length > 0);
  }, [tree, query]);

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);
  const unselectedCount = Math.max(0, allSubjects.length - selectedIds.length);

  function toggleSubject(subjectId) {
    setSelectedIds((prev) =>
      prev.includes(subjectId) ? prev.filter((id) => id !== subjectId) : [...prev, subjectId]
    );
  }

  function handleSelectAll() {
    setSelectedIds(allSubjects.map((s) => s.id));
  }

  function handleDeselectAll() {
    setSelectedIds([]);
  }

  async function toggleExpand(subjectId) {
    const isOpen = Boolean(expanded[subjectId]);
    setExpanded((prev) => ({ ...prev, [subjectId]: !isOpen }));
    if (!isOpen && !subjectDetails[subjectId]) {
      setLoadingSubjectId(subjectId);
      try {
        const detail = await academicApi.getSubject(subjectId);
        setSubjectDetails((prev) => ({ ...prev, [subjectId]: detail }));
      } catch (err) {
        toast.error(err.message || 'Could not load subject units and topics.');
      } finally {
        setLoadingSubjectId(null);
      }
    }
  }

  async function handleConfirmSelection() {
    setSaving(true);
    setError('');
    try {
      const res = await syllabusApi.updateSelectedSubjects(syllabusVersionId, {
        subject_ids: selectedIds,
        preferred_language: preferredLanguage,
      });
      setSelectedIds(res.selected_subject_ids || []);
      setPreferredLanguage(res.preferred_language || preferredLanguage);
      setSavedSummary(res);
      toast.success(
        res.selected_count > 0
          ? `Saved ${res.selected_count} selected subject(s).`
          : 'Cleared active subject selection. All subjects remain preserved.'
      );
    } catch (err) {
      setError(err.message || 'Could not save your subject selection.');
    } finally {
      setSaving(false);
    }
  }

  async function handleGenerateResources() {
    if (generating || !savedSummary || savedSummary.selected_count === 0) return;
    setGenerating(true);
    setGenError('');
    try {
      const run = await learningPathApi.generate({
        syllabus_version_id: syllabusVersionId,
        subject_ids: savedSummary.selected_subject_ids,
        preferred_language: savedSummary.preferred_language,
      });
      toast.success(
        run.reused_existing_run
          ? 'Resuming your active resource generation run.'
          : `Queued resource discovery for ${run.total_subjects} subject(s).`
      );
      navigate(`/learning-paths/${run.id}`);
    } catch (err) {
      setGenError(err.message || 'Could not start resource generation.');
    } finally {
      setGenerating(false);
    }
  }

  if (loading) {
    return (
      <Card className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
      </Card>
    );
  }

  if (error && !tree) {
    return (
      <Alert variant="error">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>{error}</span>
          <Button variant="outline" size="sm" onClick={loadData}>
            Retry
          </Button>
        </div>
      </Alert>
    );
  }

  return (
    <section id="subject-selection" className="space-y-5">
      <Card className="space-y-6 border-line bg-card">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-widest text-[#111111]">
              Step 2 • Multi-Subject Selection
            </p>
            <h2 className="mt-1 font-display text-xl font-bold text-[#111111] sm:text-2xl">
              Choose Subjects &amp; Resource Language
            </h2>
            <p className="mt-1 max-w-2xl text-sm text-muted">
              Select the subjects you want to focus on right now. Unselected subjects are
              preserved in your syllabus so you can activate them later.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={selectedIds.length > 0 ? 'lime' : 'neutral'}>
              {selectedIds.length} of {allSubjects.length} selected
            </Badge>
            {unselectedCount > 0 && (
              <Badge variant="dashed">{unselectedCount} preserved for later</Badge>
            )}
          </div>
        </div>

        {error && <Alert variant="error">{error}</Alert>}

        {/* Language Preference Selector */}
        <div className="space-y-2.5 rounded-2xl border border-line bg-surface p-4">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#555555]">
            <Globe className="h-4 w-4 text-[#444444]" aria-hidden="true" />
            <span>Preferred Resource Language</span>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-3">
            {LANGUAGE_OPTIONS.map((opt) => {
              const active = preferredLanguage === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setPreferredLanguage(opt.value)}
                  aria-pressed={active}
                  className={`rounded-xl border px-3.5 py-3 text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#111111] ${
                    active
                      ? 'border-black bg-[#F5F5F5] text-[#111111]'
                      : 'border-line-strong bg-card text-[#555555] hover:border-[#999999]'
                  }`}
                >
                  <p className="text-sm font-semibold">{opt.label}</p>
                  <p className="mt-0.5 text-xs text-muted">{opt.desc}</p>
                </button>
              );
            })}
          </div>
        </div>

        {/* Search + Bulk Actions */}
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative w-full min-w-0 sm:max-w-sm">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter by code, title, or semester..."
              aria-label="Filter detected subjects"
              className="w-full rounded-xl border border-line-strong bg-surface py-2 pl-9 pr-3 text-sm text-[#111111] placeholder:text-muted focus:border-black focus:outline-none"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={handleSelectAll}
              disabled={allSubjects.length === 0 || selectedIds.length === allSubjects.length}
            >
              <CheckSquare className="h-4 w-4" aria-hidden="true" />
              Select All
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={handleDeselectAll}
              disabled={selectedIds.length === 0}
            >
              <Square className="h-4 w-4" aria-hidden="true" />
              Deselect All
            </Button>
          </div>
        </div>

        {/* Subjects Grouped by Semester */}
        {filteredSemesters.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line-strong bg-surface p-6 text-center text-sm text-muted">
            No subjects match your filter.
          </p>
        ) : (
          <div className="space-y-4">
            {filteredSemesters.map((sem) => (
              <div
                key={sem.id}
                className="space-y-3 rounded-2xl border border-line bg-[#F7F7F7] p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-[#111111]">{sem.label}</h3>
                  <Badge variant="neutral">{sem.subjects.length} subjects</Badge>
                </div>

                <div className="space-y-2.5">
                  {sem.subjects.map((subj) => {
                    const isChecked = selectedSet.has(subj.id);
                    const isOpen = Boolean(expanded[subj.id]);
                    const detail = subjectDetails[subj.id];
                    return (
                      <div
                        key={subj.id}
                        className={`rounded-xl border transition-colors ${
                          isChecked
                            ? 'border-[#D4D4D4] bg-surface'
                            : 'border-line bg-card hover:border-line-strong'
                        }`}
                      >
                        <div className="flex flex-col gap-3 p-3.5 sm:flex-row sm:items-center sm:justify-between">
                          <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-3">
                            <input
                              type="checkbox"
                              checked={isChecked}
                              onChange={() => toggleSubject(subj.id)}
                              className="mt-1 h-4 w-4 shrink-0 rounded border-line-strong bg-surface accent-electric"
                            />
                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                                <span className="font-mono text-xs font-semibold text-[#444444]">
                                  {subj.code}
                                </span>
                                <span className="break-words text-sm font-semibold text-[#111111]">
                                  {subj.title}
                                </span>
                              </div>
                              <p className="mt-0.5 text-xs text-muted">
                                {subj.credits} credits • {subj.subject_type}
                              </p>
                            </div>
                          </label>

                          <div className="flex shrink-0 items-center justify-between gap-2 pl-7 sm:justify-end sm:pl-0">
                            <Badge variant={isChecked ? 'lime' : 'dashed'}>
                              {isChecked ? 'Selected' : 'Preserved'}
                            </Badge>
                            <button
                              type="button"
                              onClick={() => toggleExpand(subj.id)}
                              aria-expanded={isOpen}
                              className="inline-flex items-center gap-1 rounded-lg border border-line-strong bg-surface px-2.5 py-1.5 text-xs font-medium text-[#555555] transition-colors hover:border-[#999999] hover:text-[#111111]"
                            >
                              {isOpen ? (
                                <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                              ) : (
                                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                              )}
                              Units &amp; Topics
                            </button>
                          </div>
                        </div>

                        {isOpen && (
                          <div className="border-t border-line bg-[#F7F7F7] px-4 py-3">
                            {loadingSubjectId === subj.id && !detail ? (
                              <Skeleton className="h-16" />
                            ) : detail?.units?.length ? (
                              <div className="space-y-3">
                                {detail.units.map((unit) => (
                                  <div key={unit.id} className="space-y-1.5">
                                    <p className="flex items-center gap-1.5 text-xs font-semibold text-[#111111]">
                                      <Layers
                                        className="h-3.5 w-3.5 text-[#444444]"
                                        aria-hidden="true"
                                      />
                                      Unit {unit.unit_number}: {unit.title}
                                    </p>
                                    {unit.topics?.length ? (
                                      <ul className="ml-5 list-disc space-y-0.5 text-xs text-muted">
                                        {unit.topics.map((topic) => (
                                          <li key={topic.id}>{topic.title}</li>
                                        ))}
                                      </ul>
                                    ) : (
                                      <p className="ml-5 text-xs italic text-muted">
                                        No topics extracted for this unit.
                                      </p>
                                    )}
                                  </div>
                                ))}
                              </div>
                            ) : (
                              <p className="text-xs text-muted">
                                No units have been recorded for this subject yet.
                              </p>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Confirm Footer */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-line pt-4">
          <p className="text-xs text-muted">
            Selected subjects are saved per student account and do not alter the underlying
            syllabus structure.
          </p>
          <Button variant="lime" loading={saving} onClick={handleConfirmSelection}>
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
            Confirm Selected Subjects ({selectedIds.length})
          </Button>
        </div>
      </Card>

      {/* Phase B -> Phase C Entry Point (Honest Handoff, no fake generation) */}
      {savedSummary && savedSummary.selected_count > 0 && (
        <Card className="space-y-4 border-[#D4D4D4] bg-surface">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-widest text-[#111111]">
                <Sparkles className="h-4 w-4" aria-hidden="true" />
                <span>Selection Confirmed • Resource Generation Entry Point</span>
              </div>
              <h3 className="mt-1 font-display text-lg font-bold text-[#111111]">
                Ready for {savedSummary.selected_count} Selected Subject
                {savedSummary.selected_count === 1 ? '' : 's'}
              </h3>
              <p className="mt-1 text-xs text-muted">
                Language preference:{' '}
                <span className="font-semibold text-[#111111]">
                  {savedSummary.preferred_language === 'en'
                    ? 'English'
                    : savedSummary.preferred_language === 'hi'
                      ? 'Hindi'
                      : 'English & Hindi'}
                </span>{' '}
                • {savedSummary.total_available_subjects - savedSummary.selected_count} other
                detected subject(s) remain preserved for later activation.
              </p>
            </div>
            <Badge variant="lime">Ready to Generate</Badge>
          </div>

          <div className="flex flex-wrap gap-2">
            {savedSummary.selected_subjects.map((item) => (
              <Link key={item.subject_id} to={`/learning-paths/subjects/${item.subject_id}`}>
                <Badge
                  variant="ivory"
                  className="cursor-pointer transition-colors hover:border-[#999999]"
                >
                  <BookOpen className="h-3 w-3 text-[#111111]" aria-hidden="true" />
                  {item.code}: {item.title} ({item.unit_count}u / {item.topic_count}t)
                </Badge>
              </Link>
            ))}
          </div>

          {genError && <Alert variant="error">{genError}</Alert>}

          <p className="text-xs text-muted">
            Automatically discover candidate YouTube playlists, map videos to syllabus topics,
            and search supplementary resources for uncovered topics using your saved selections
            and language preference.
          </p>

          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="lime"
              loading={generating}
              disabled={generating || saving}
              onClick={handleGenerateResources}
            >
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              Generate Resources ({savedSummary.selected_count})
            </Button>
            {savedSummary.selected_subjects[0] && (
              <Link to={`/learning-paths/subjects/${savedSummary.selected_subjects[0].subject_id}`}>
                <Button variant="ghost" size="sm">
                  View {savedSummary.selected_subjects[0].code} Path
                </Button>
              </Link>
            )}
          </div>
        </Card>
      )}
    </section>
  );
}
