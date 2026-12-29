import { useCallback, useEffect, useState } from 'react';
import {
  Bookmark,
  BookmarkCheck,
  Clock,
  ExternalLink,
  Flag,
  MessageSquare,
  Search,
  Sparkles,
} from 'lucide-react';
import { resourceApi } from '../api/resourceApi.js';
import {
  ResourceReportModal,
  ResourceReviewsModal,
} from '../components/ResourceCommunityModals.jsx';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Input, Select } from '../components/ui/FormControls.jsx';

function formatDuration(seconds) {
  if (!seconds || seconds <= 0) return null;
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

export function ResourceDiscoveryPage() {
  const { isAuthenticated } = useAuth();
  const toast = useToast();

  const [filters, setFilters] = useState({
    q: '',
    language: '',
    resource_type: '',
    difficulty_level: '',
    cost_type: '',
    verification_status: '',
    max_duration: '',
  });
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ items: [], total: 0, has_next: false });
  const [bookmarkMap, setBookmarkMap] = useState({});
  const [loading, setLoading] = useState(true);
  const [discovering, setDiscovering] = useState(false);
  const [notices, setNotices] = useState([]);
  const [officialLinks, setOfficialLinks] = useState(null);
  const [error, setError] = useState('');
  const [reviewRes, setReviewRes] = useState(null);
  const [reportRes, setReportRes] = useState(null);

  const loadResources = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const params = { page, page_size: 12 };
      Object.entries(filters).forEach(([k, v]) => {
        if (v !== '') params[k] = v;
      });
      const res = await resourceApi.listResources(params);
      setData(res);
    } catch (err) {
      setError(err.message || 'Could not load resources.');
    } finally {
      setLoading(false);
    }
  }, [filters, page]);

  const loadBookmarks = useCallback(async () => {
    if (!isAuthenticated) {
      setBookmarkMap({});
      return;
    }
    try {
      const list = await resourceApi.listBookmarks();
      const map = {};
      list.forEach((b) => {
        map[b.resource_id] = b.id;
      });
      setBookmarkMap(map);
    } catch {
      // Non-fatal
    }
  }, [isAuthenticated]);

  useEffect(() => {
    const timer = window.setTimeout(loadResources, 200);
    return () => window.clearTimeout(timer);
  }, [loadResources]);

  useEffect(() => {
    loadBookmarks();
  }, [loadBookmarks]);

  async function handleDiscover() {
    if (!isAuthenticated) {
      toast.info('Please sign in to trigger external YouTube discovery.');
      return;
    }
    if (!filters.q.trim()) {
      toast.info('Enter a syllabus topic or subject keyword first.');
      return;
    }
    setDiscovering(true);
    setNotices([]);
    try {
      const res = await resourceApi.discover({
        query: filters.q.trim(),
        language: filters.language === 'hi' ? 'hi' : filters.language === 'en' ? 'en' : 'both',
        include_playlists: true,
        max_results: 6,
      });
      setNotices(res.notices || []);
      setOfficialLinks(res.official_search_links || null);
      toast.success(`Found ${res.discovered_count} matching resources.`);
      await loadResources();
    } catch (err) {
      toast.error(err.message || 'Discovery failed.');
    } finally {
      setDiscovering(false);
    }
  }

  async function handleToggleBookmark(resourceId) {
    if (!isAuthenticated) {
      toast.info('Sign in to bookmark resources.');
      return;
    }
    const existingId = bookmarkMap[resourceId];
    try {
      if (existingId) {
        await resourceApi.removeBookmark(existingId);
        setBookmarkMap((prev) => {
          const next = { ...prev };
          delete next[resourceId];
          return next;
        });
        toast.info('Bookmark removed.');
      } else {
        const created = await resourceApi.addBookmark({ resource_id: resourceId });
        setBookmarkMap((prev) => ({ ...prev, [resourceId]: created.id }));
        toast.success('Resource bookmarked.');
      }
    } catch (err) {
      toast.error(err.message || 'Could not update bookmark.');
    }
  }

  function updateFilter(key, val) {
    setPage(1);
    setFilters((prev) => ({ ...prev, [key]: val }));
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
              Curated &amp; Live Discovery
            </p>
            <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
              Learning Resource Discovery
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-muted">
              Search syllabus-aligned YouTube videos, playlists, NPTEL/SWAYAM courses, textbooks,
              and notes in Hindi &amp; English. Free and paid sources are clearly labeled.
            </p>
          </div>
          <Button variant="secondary" loading={discovering} onClick={handleDiscover}>
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            Discover From YouTube
          </Button>
        </div>

        <Card>
          <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
            <div className="relative sm:col-span-2">
              <Search
                className="pointer-events-none absolute left-3.5 top-[34px] h-4 w-4 text-muted"
                aria-hidden="true"
              />
              <Input
                id="res-search"
                label="Search keyword or topic"
                placeholder="e.g. Relational Algebra, Normalization, Operating Systems..."
                value={filters.q}
                onChange={(e) => updateFilter('q', e.target.value)}
                className="pl-10"
              />
            </div>

            <Select
              id="res-lang"
              label="Language"
              value={filters.language}
              onChange={(e) => updateFilter('language', e.target.value)}
            >
              <option value="">All languages</option>
              <option value="en">English</option>
              <option value="hi">Hindi</option>
              <option value="hinglish">Hinglish</option>
            </Select>

            <Select
              id="res-type"
              label="Resource type"
              value={filters.resource_type}
              onChange={(e) => updateFilter('resource_type', e.target.value)}
            >
              <option value="">All types</option>
              <option value="youtube_video">YouTube Video</option>
              <option value="youtube_playlist">YouTube Playlist</option>
              <option value="nptel_course">NPTEL Course</option>
              <option value="swayam_course">SWAYAM Course</option>
              <option value="textbook">Textbook</option>
              <option value="notes">Notes</option>
              <option value="documentation">Documentation</option>
              <option value="practice">Practice</option>
            </Select>

            <Select
              id="res-diff"
              label="Difficulty"
              value={filters.difficulty_level}
              onChange={(e) => updateFilter('difficulty_level', e.target.value)}
            >
              <option value="">All levels</option>
              <option value="beginner">Beginner</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
            </Select>

            <Select
              id="res-cost"
              label="Cost"
              value={filters.cost_type}
              onChange={(e) => updateFilter('cost_type', e.target.value)}
            >
              <option value="">Free &amp; Paid</option>
              <option value="free">Free</option>
              <option value="paid">Paid</option>
              <option value="freemium">Freemium</option>
              <option value="preview_only">Preview Only</option>
              <option value="library_only">Library Only</option>
            </Select>

            <Select
              id="res-dur"
              label="Max duration"
              value={filters.max_duration}
              onChange={(e) => updateFilter('max_duration', e.target.value)}
            >
              <option value="">Any duration</option>
              <option value="1800">Under 30 min</option>
              <option value="3600">Under 1 hour</option>
              <option value="10800">Under 3 hours</option>
            </Select>

            <Select
              id="res-ver"
              label="Verification status"
              value={filters.verification_status}
              onChange={(e) => updateFilter('verification_status', e.target.value)}
            >
              <option value="">Any status</option>
              <option value="verified">Human Verified</option>
              <option value="unverified">Unverified</option>
              <option value="community_pending">Pending Review</option>
            </Select>
          </div>
        </Card>

        {notices.map((note, idx) => (
          <Alert key={idx} variant="info">
            {note}
          </Alert>
        ))}

        {officialLinks && (
          <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
            <span>Official open course catalogs:</span>
            <a
              href={officialLinks.nptel_catalog}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-medium text-electric-soft hover:underline"
            >
              NPTEL Courses <ExternalLink className="h-3 w-3" />
            </a>
            <a
              href={officialLinks.swayam_explorer}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-medium text-lime hover:underline"
            >
              SWAYAM Explorer <ExternalLink className="h-3 w-3" />
            </a>
          </div>
        )}

        {error && <Alert variant="error">{error}</Alert>}

        {loading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Skeleton className="h-48" />
            <Skeleton className="h-48" />
            <Skeleton className="h-48" />
          </div>
        ) : data.items.length === 0 ? (
          <Card>
            <p className="text-sm text-muted">
              No resources match these filters yet. Try broadening your search, importing curated
              NPTEL/SWAYAM CSV entries from the Admin API, or clicking Discover From YouTube once
              your API key is configured.
            </p>
          </Card>
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {data.items.map((res) => {
                const dur = formatDuration(res.duration_seconds);
                const bookmarked = Boolean(bookmarkMap[res.id]);
                const isFree = res.cost_type === 'free';
                return (
                  <Card
                    key={res.id}
                    interactive
                    className="flex min-w-0 flex-col justify-between gap-4 overflow-hidden p-5"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant={isFree ? 'lime' : 'ivory'}>
                          {res.cost_type.replace('_', ' ')}
                        </Badge>
                        <Badge variant="neutral">{res.language.toUpperCase()}</Badge>
                        <Badge variant={res.verification_status === 'verified' ? 'violet' : 'dashed'}>
                          {res.verification_status === 'verified' ? 'Verified' : 'Unverified'}
                        </Badge>
                      </div>
                      <h2 className="mt-3 break-words text-sm font-semibold leading-snug text-ivory [overflow-wrap:anywhere]">
                        {res.title}
                      </h2>
                      <p className="mt-1 break-words text-xs text-muted [overflow-wrap:anywhere]">
                        {res.resource_type.replace('_', ' ')}
                        {res.author_or_instructor ? ` • ${res.author_or_instructor}` : ''}
                      </p>
                      {dur && (
                        <p className="mt-2 inline-flex items-center gap-1 text-xs text-ivory-dim">
                          <Clock className="h-3 w-3 text-electric-soft" aria-hidden="true" />
                          {dur}
                        </p>
                      )}
                      {res.description && (
                        <p className="mt-2 line-clamp-2 break-words text-xs leading-relaxed text-muted [overflow-wrap:anywhere]">
                          {res.description}
                        </p>
                      )}
                    </div>

                    <div className="flex items-center justify-between gap-2 border-t border-line pt-3">
                      <a
                        href={res.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 text-xs font-semibold text-electric-soft hover:text-ivory hover:underline"
                      >
                        Open Resource
                        <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                      </a>
                      <div className="flex items-center gap-0.5">
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-label="Reviews and ratings"
                          onClick={() => setReviewRes(res)}
                          className="px-2"
                        >
                          <MessageSquare className="h-4 w-4 text-muted" />
                        </Button>
                        {isAuthenticated && (
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label="Report resource"
                            onClick={() => setReportRes(res)}
                            className="px-2"
                          >
                            <Flag className="h-4 w-4 text-muted" />
                          </Button>
                        )}
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-label={bookmarked ? 'Remove bookmark' : 'Bookmark resource'}
                          onClick={() => handleToggleBookmark(res.id)}
                          className="px-2"
                        >
                          {bookmarked ? (
                            <BookmarkCheck className="h-4 w-4 text-lime" />
                          ) : (
                            <Bookmark className="h-4 w-4 text-muted" />
                          )}
                        </Button>
                      </div>
                    </div>
                  </Card>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4 text-xs text-muted">
              <span>
                Showing {data.items.length} of {data.total} resources
              </span>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!data.has_next}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </div>
      <ResourceReviewsModal resource={reviewRes} onClose={() => setReviewRes(null)} />
      <ResourceReportModal resource={reportRes} onClose={() => setReportRes(null)} />
    </PublicLayout>
  );
}
