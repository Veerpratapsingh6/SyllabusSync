import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, BookOpen, ExternalLink, RefreshCw, Search } from 'lucide-react';
import { resourceApi } from '../api/resourceApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Input } from '../components/ui/FormControls.jsx';

export function BookRecommendationsPage() {
  const { subjectId } = useParams();
  const { isAuthenticated, initializing } = useAuth();
  const toast = useToast();

  const [subjectBooks, setSubjectBooks] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState([]);
  const [searchNotices, setSearchNotices] = useState([]);
  const [searching, setSearching] = useState(false);
  const [refreshingBooks, setRefreshingBooks] = useState(false);

  async function handleRefreshBooks() {
    if (!isAuthenticated) {
      toast.info('Please sign in to refresh textbook recommendations.');
      return;
    }
    setRefreshingBooks(true);
    try {
      const updated = await resourceApi.refreshSubjectBooks(subjectId, 6);
      setSubjectBooks(updated);
      toast.success('Textbook recommendations refreshed from legal sources.');
    } catch (err) {
      toast.error(err.message || 'Could not refresh textbook recommendations.');
    } finally {
      setRefreshingBooks(false);
    }
  }

  useEffect(() => {
    // Wait for AuthContext silent refresh before issuing protected/private subject request.
    if (initializing) {
      setLoading(true);
      return undefined;
    }
    let active = true;
    setLoading(true);
    setError('');
    resourceApi
      .getSubjectBooks(subjectId)
      .then((data) => {
        if (!active) return;
        setSubjectBooks(data);
        setSearchQuery(data.subject_title || '');
      })
      .catch((err) => {
        if (!active) return;
        if (err?.status === 401) {
          setError('Please sign in to view textbook recommendations for this subject.');
        } else if (err?.status === 403) {
          setError('You do not have permission to view textbooks for this subject.');
        } else {
          setError(err.message || 'Could not load textbook recommendations.');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [subjectId, initializing, isAuthenticated]);

  async function handleBookSearch(e) {
    e.preventDefault();
    if (!isAuthenticated) {
      toast.info('Please sign in to search Google Books and Open Library.');
      return;
    }
    if (!searchQuery.trim()) return;
    setSearching(true);
    setSearchNotices([]);
    try {
      const res = await resourceApi.searchBooks(searchQuery.trim(), 8);
      setSearchResults(res.items || []);
      setSearchNotices(res.notices || []);
    } catch (err) {
      toast.error(err.message || 'Book search failed.');
    } finally {
      setSearching(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
        <Link
          to={`/subjects/${subjectId}`}
          className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-[#444444]"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Subject Details
        </Link>

        {loading && <Skeleton className="h-52" />}
        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && subjectBooks && (
          <>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <Badge variant="violet">{subjectBooks.subject_code}</Badge>
                <h1 className="mt-2.5 font-display text-2xl font-bold tracking-tight text-[#111111] sm:text-3xl">
                  Standard Textbooks — {subjectBooks.subject_title}
                </h1>
                <p className="mt-1 text-sm text-muted">
                  Prioritizes books explicitly cited in your syllabus with legal preview, library,
                  and official publisher links only.
                </p>
              </div>
              {isAuthenticated && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleRefreshBooks}
                  loading={refreshingBooks}
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  Refresh Recommendations
                </Button>
              )}
            </div>

            {(subjectBooks.notices || []).map((n, idx) => (
              <Alert key={`sub-notice-${idx}`} variant="info">
                {n}
              </Alert>
            ))}

            {(subjectBooks.recommended_books || []).length > 0 && (
              <Card>
                <div className="flex items-center gap-2">
                  <BookOpen className="h-4 w-4 text-[#444444]" aria-hidden="true" />
                  <h2 className="font-display text-lg font-bold text-[#111111]">
                    Saved Textbook Recommendations ({subjectBooks.recommended_books.length})
                  </h2>
                </div>
                <p className="mt-1 text-xs text-muted">
                  Loaded from saved records (zero API quota on normal page visits). Books are
                  deduplicated by ISBN and labeled honestly when chapter mappings are unverified.
                </p>
                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  {subjectBooks.recommended_books.map((b, idx) => (
                    <div
                      key={`${b.external_provider}-${b.external_id || b.isbn_13 || idx}`}
                      className="flex min-w-0 flex-col justify-between rounded-xl border border-line bg-surface p-4"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap gap-1.5">
                          <Badge
                            variant={
                              b.relevance_scope === 'syllabus_prescribed' ? 'lime' : 'violet'
                            }
                          >
                            {b.relevance_scope === 'syllabus_prescribed'
                              ? 'Syllabus Prescribed'
                              : 'Subject Relevant'}
                          </Badge>
                          <Badge
                            variant={
                              b.metadata_completeness === 'complete'
                                ? 'lime'
                                : b.metadata_completeness === 'partial'
                                  ? 'ivory'
                                  : 'dashed'
                            }
                            className="capitalize"
                          >
                            Metadata: {b.metadata_completeness}
                          </Badge>
                          <Badge variant={b.is_chapter_mapping_verified ? 'lime' : 'dashed'}>
                            {b.is_chapter_mapping_verified
                              ? 'Chapters Verified'
                              : 'Chapters Unverified'}
                          </Badge>
                        </div>
                        <p className="mt-2.5 break-words text-sm font-semibold text-[#111111] [overflow-wrap:anywhere]">
                          {b.title}
                        </p>
                        <p className="mt-0.5 text-xs text-muted">
                          {[b.author_or_instructor, b.publisher, b.edition, b.publication_year]
                            .filter(Boolean)
                            .join(' • ') || 'Partial metadata only'}
                        </p>
                        {(b.isbn_13 || b.isbn_10) && (
                          <p className="mt-1 font-mono text-[11px] text-muted">
                            ISBN: {b.isbn_13 || b.isbn_10}
                          </p>
                        )}
                        <p className="mt-1.5 text-[11px] text-[#555555]">{b.relevance_note}</p>
                      </div>
                      <a
                        href={b.preview_url || b.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-[#444444] hover:underline"
                      >
                        {b.preview_url ? 'Legal Preview' : 'Open Listing'} (
                        {b.external_provider.replace('_', ' ')})
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </div>
                  ))}
                </div>
              </Card>
            )}

            <Card>
              <div className="flex items-center gap-2">
                <BookOpen className="h-4 w-4 text-[#111111]" aria-hidden="true" />
                <h2 className="font-display text-lg font-bold text-[#111111]">
                  Prescribed &amp; Reference Books From Syllabus
                </h2>
              </div>

              {subjectBooks.syllabus_textbooks.length === 0 ? (
                <p className="mt-3 text-sm text-muted">
                  No textbooks were extracted from this syllabus yet. Use the legal book lookup
                  below to search Google Books and Open Library.
                </p>
              ) : (
                <div className="mt-4 space-y-3">
                  {subjectBooks.syllabus_textbooks.map((tb) => (
                    <div
                      key={tb.id}
                      className="rounded-xl border border-line bg-surface p-4 text-sm"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <p className="font-semibold text-[#111111]">
                            {tb.extracted_title || tb.raw_citation_text}
                          </p>
                          <p className="mt-0.5 text-xs text-muted">
                            {[tb.extracted_author, tb.extracted_publisher, tb.extracted_edition]
                              .filter(Boolean)
                              .join(' • ') || 'Edition/publisher not yet verified'}
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          <Badge variant="ivory" className="capitalize">
                            {tb.book_role}
                          </Badge>
                          <Badge variant={tb.is_chapter_mapping_verified ? 'lime' : 'dashed'}>
                            {tb.is_chapter_mapping_verified
                              ? 'Chapters Verified'
                              : 'Chapters Unverified'}
                          </Badge>
                        </div>
                      </div>
                      {tb.relevant_chapters_text && (
                        <p className="mt-2 text-xs text-muted">
                          Chapters noted: {tb.relevant_chapters_text}
                        </p>
                      )}
                      {tb.linked_resource && (
                        <a
                          href={tb.linked_resource.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="mt-3 inline-flex items-center gap-1.5 text-xs font-semibold text-[#444444] hover:underline"
                        >
                          Open Legal Listing ({tb.linked_resource.legal_link_type.replace('_', ' ')})
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card>
              <h2 className="font-display text-lg font-bold text-[#111111]">
                Search Google Books &amp; Open Library
              </h2>
              <p className="mt-1 text-xs text-muted">
                Pirated downloads are strictly excluded. Editions and chapter mappings remain
                marked unverified until backed by an official source.
              </p>

              <form onSubmit={handleBookSearch} className="mt-4 flex flex-wrap items-end gap-3">
                <div className="min-w-[240px] flex-1">
                  <Input
                    id="book-search-q"
                    label="Query"
                    placeholder="Title, author, or ISBN..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                  />
                </div>
                <Button type="submit" loading={searching} className="py-2.5">
                  <Search className="h-4 w-4" aria-hidden="true" />
                  Search Legal Sources
                </Button>
              </form>

              {searchNotices.map((n, idx) => (
                <Alert key={idx} variant="info" className="mt-3">
                  {n}
                </Alert>
              ))}

              {searchResults.length > 0 && (
                <div className="mt-5 grid gap-4 sm:grid-cols-2">
                  {searchResults.map((b, idx) => (
                    <div
                      key={`${b.external_provider}-${b.external_id || idx}`}
                      className="flex min-w-0 flex-col justify-between rounded-xl border border-line bg-surface p-4 transition-colors hover:border-line-strong"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap gap-1.5">
                          <Badge variant={b.cost_type === 'free' ? 'lime' : 'ivory'}>
                            {b.cost_type.replace('_', ' ')}
                          </Badge>
                          <Badge variant="violet">{b.external_provider.replace('_', ' ')}</Badge>
                          <Badge variant="dashed">Chapters Unverified</Badge>
                        </div>
                        <p className="mt-2.5 break-words text-sm font-semibold text-[#111111] [overflow-wrap:anywhere]">
                          {b.title}
                        </p>
                        <p className="mt-0.5 text-xs text-muted">
                          {[b.author_or_instructor, b.publisher, b.publication_year]
                            .filter(Boolean)
                            .join(' • ')}
                        </p>
                        {(b.isbn_13 || b.isbn_10) && (
                          <p className="mt-1 font-mono text-[11px] text-muted">
                            ISBN: {b.isbn_13 || b.isbn_10}
                          </p>
                        )}
                      </div>
                      <a
                        href={b.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-[#444444] hover:underline"
                      >
                        View on{' '}
                        {b.external_provider === 'google_books' ? 'Google Books' : 'Open Library'}
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </>
        )}
      </div>
    </PublicLayout>
  );
}
