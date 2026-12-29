import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, BookMarked, ChevronDown, ChevronRight } from 'lucide-react';
import { academicApi } from '../api/academicApi.js';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';

export function SubjectDetailsPage() {
  const { subjectId } = useParams();
  const [subject, setSubject] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [openUnits, setOpenUnits] = useState({});

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    academicApi
      .getSubject(subjectId)
      .then((data) => {
        if (!active) return;
        setSubject(data);
        if (data.units?.[0]) {
          setOpenUnits({ [data.units[0].id]: true });
        }
      })
      .catch((err) => {
        if (active) setError(err.message || 'Could not load subject details.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [subjectId]);

  function toggleUnit(id) {
    setOpenUnits((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-5xl space-y-6 px-4 py-10 sm:px-6">
        <Link
          to="/universities"
          className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-electric-soft"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to University Explorer
        </Link>

        {loading && (
          <div className="space-y-4">
            <Skeleton className="h-32" />
            <Skeleton className="h-52" />
          </div>
        )}

        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && subject && (
          <>
            <Card className="border-electric/30 bg-gradient-to-br from-card via-surface to-card">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="violet">{subject.code}</Badge>
                <Badge variant="neutral">{subject.credits} credits</Badge>
                <Badge variant="neutral" className="capitalize">
                  {subject.subject_type}
                </Badge>
                <Badge variant="dashed">Version {subject.syllabus_version_label}</Badge>
              </div>
              <h1 className="mt-3 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
                {subject.title}
              </h1>
              <p className="mt-1.5 text-xs text-muted">
                {[subject.university_name, subject.programme_name, subject.semester_label]
                  .filter(Boolean)
                  .join(' • ')}
              </p>
              {subject.description && (
                <p className="mt-4 text-sm leading-relaxed text-muted">{subject.description}</p>
              )}
              <div className="mt-5 flex flex-wrap gap-2.5">
                <Link
                  to={`/coverage/${subject.id}`}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-electric px-3.5 py-2 text-xs font-semibold text-obsidian shadow-glow-violet transition-colors hover:bg-electric-hover"
                >
                  View Coverage Intelligence
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
                <Link
                  to={`/compare/${subject.id}`}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-line-strong bg-surface px-3.5 py-2 text-xs font-medium text-ivory transition-colors hover:border-electric/50 hover:bg-elevated"
                >
                  Compare Playlists
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
                <Link
                  to={`/books/${subject.id}`}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-line-strong bg-surface px-3.5 py-2 text-xs font-medium text-ivory transition-colors hover:border-lime/50 hover:bg-elevated"
                >
                  Standard Book Finder
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
            </Card>

            <section className="space-y-3">
              <h2 className="font-display text-lg font-bold text-ivory">
                Syllabus Units &amp; Topics
              </h2>
              {subject.units.length === 0 ? (
                <Card>
                  <p className="text-sm text-muted">No units have been added to this subject yet.</p>
                </Card>
              ) : (
                subject.units.map((unit) => {
                  const isOpen = Boolean(openUnits[unit.id]);
                  return (
                    <Card key={unit.id} className="overflow-hidden p-0">
                      <button
                        type="button"
                        onClick={() => toggleUnit(unit.id)}
                        className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left transition-colors hover:bg-surface"
                        aria-expanded={isOpen}
                      >
                        <div className="flex items-center gap-3">
                          {isOpen ? (
                            <ChevronDown className="h-4 w-4 text-electric-soft" aria-hidden="true" />
                          ) : (
                            <ChevronRight className="h-4 w-4 text-muted" aria-hidden="true" />
                          )}
                          <div>
                            <p className="text-sm font-semibold text-ivory">
                              Unit {unit.unit_number}: {unit.title}
                            </p>
                            <p className="mt-0.5 text-xs text-muted">
                              {unit.topics.length} topics
                              {unit.recommended_hours
                                ? ` • ${unit.recommended_hours} hrs recommended`
                                : ''}
                            </p>
                          </div>
                        </div>
                      </button>

                      {isOpen && (
                        <div className="divide-y divide-line border-t border-line bg-surface/60">
                          {unit.topics.length === 0 ? (
                            <p className="px-5 py-4 text-sm text-muted">
                              No topics added to this unit yet.
                            </p>
                          ) : (
                            unit.topics.map((topic) => (
                              <Link
                                key={topic.id}
                                to={`/subjects/${subject.id}/topics/${topic.id}`}
                                className="flex items-center justify-between gap-4 px-5 py-3.5 transition-colors hover:bg-elevated/70"
                              >
                                <div className="min-w-0">
                                  <p className="text-sm font-medium text-ivory">{topic.title}</p>
                                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
                                    <span className="capitalize">{topic.difficulty_level}</span>
                                    {topic.subtopics?.length > 0 && (
                                      <span>• {topic.subtopics.length} subtopics</span>
                                    )}
                                    {topic.estimated_minutes && (
                                      <span>• {topic.estimated_minutes} min</span>
                                    )}
                                  </div>
                                </div>
                                <span className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-lime">
                                  Open
                                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                                </span>
                              </Link>
                            ))
                          )}
                        </div>
                      )}
                    </Card>
                  );
                })
              )}
            </section>

            <Card>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <BookMarked className="h-4 w-4 text-lime" aria-hidden="true" />
                  <h2 className="font-display text-lg font-bold text-ivory">Syllabus Textbooks</h2>
                </div>
                <Link
                  to={`/books/${subject.id}`}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-electric-soft hover:underline"
                >
                  Open Book Finder
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>
              </div>
              {subject.textbooks.length === 0 ? (
                <p className="mt-2 text-sm text-muted">
                  No textbooks are linked to this subject yet. Use the Standard Book Finder to
                  search legal previews and catalog records.
                </p>
              ) : (
                <ul className="mt-4 space-y-3">
                  {subject.textbooks.map((tb) => (
                    <li
                      key={tb.id}
                      className="rounded-xl border border-line bg-surface p-3.5 text-sm"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-medium text-ivory">
                          {tb.extracted_title || tb.raw_citation_text}
                        </p>
                        <Badge variant={tb.is_chapter_mapping_verified ? 'lime' : 'dashed'}>
                          {tb.is_chapter_mapping_verified
                            ? 'Chapters Verified'
                            : 'Chapters Unverified'}
                        </Badge>
                      </div>
                      {tb.extracted_author && (
                        <p className="mt-1 text-xs text-muted">{tb.extracted_author}</p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </>
        )}
      </div>
    </PublicLayout>
  );
}
