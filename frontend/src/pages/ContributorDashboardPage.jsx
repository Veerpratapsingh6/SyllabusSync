import { useCallback, useEffect, useState } from 'react';
import { ExternalLink, Plus, Send, ShieldCheck } from 'lucide-react';
import { communityApi } from '../api/communityApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Input, Select } from '../components/ui/FormControls.jsx';
import { Modal } from '../components/ui/Modal.jsx';

const STATUS_BADGE = {
  pending: 'dashed',
  under_review: 'violet',
  needs_changes: 'danger',
  approved: 'lime',
  rejected: 'danger',
};

export function ContributorDashboardPage() {
  const { user } = useAuth();
  const toast = useToast();
  const canPeerReview = user?.role === 'contributor' || user?.role === 'admin';

  const [mySubs, setMySubs] = useState([]);
  const [queueSubs, setQueueSubs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [showForm, setShowForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [form, setForm] = useState({
    submission_type: 'new_resource',
    title: '',
    url: '',
    resource_type: 'youtube_video',
    external_provider: 'youtube',
    language: 'en',
    cost_type: 'free',
    description: '',
  });

  const [reviewTarget, setReviewTarget] = useState(null);
  const [reviewStatus, setReviewStatus] = useState('approved');
  const [reviewNote, setReviewNote] = useState('');
  const [savingReview, setSavingReview] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const mine = await communityApi.listMySubmissions();
      setMySubs(mine || []);
      if (canPeerReview) {
        const q = await communityApi.listPeerReviewQueue('pending');
        setQueueSubs(q || []);
      }
    } catch (err) {
      setError(err.message || 'Could not load contributor submissions.');
    } finally {
      setLoading(false);
    }
  }, [canPeerReview]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    try {
      await communityApi.createSubmission({
        submission_type: form.submission_type,
        payload_json: {
          title: form.title.trim(),
          url: form.url.trim() || undefined,
          resource_type: form.resource_type,
          external_provider: form.external_provider,
          language: form.language,
          cost_type: form.cost_type,
          description: form.description.trim() || undefined,
        },
      });
      toast.success('Submission sent for review!');
      setShowForm(false);
      setForm({
        submission_type: 'new_resource',
        title: '',
        url: '',
        resource_type: 'youtube_video',
        external_provider: 'youtube',
        language: 'en',
        cost_type: 'free',
        description: '',
      });
      await loadData();
    } catch (err) {
      toast.error(err.message || 'Submission failed.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSavePeerReview(e) {
    e.preventDefault();
    if (!reviewTarget) return;
    setSavingReview(true);
    try {
      await communityApi.reviewSubmission(reviewTarget.id, {
        status: reviewStatus,
        review_note: reviewNote.trim() || null,
      });
      toast.success(`Submission marked as ${reviewStatus.replace('_', ' ')}.`);
      setReviewTarget(null);
      setReviewNote('');
      await loadData();
    } catch (err) {
      toast.error(err.message || 'Review failed.');
    } finally {
      setSavingReview(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
              Community Curation
            </p>
            <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
              Contributor Dashboard
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-muted">
              Submit free, legal educational resources and corrections. Self-approval is strictly
              blocked on the backend; peer/admin review creates verified catalog entries.
            </p>
          </div>
          <Button variant="primary" size="sm" onClick={() => setShowForm((p) => !p)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {showForm ? 'Close Form' : 'New Submission'}
          </Button>
        </div>

        {showForm && (
          <Card className="border-electric/35">
            <h2 className="font-display text-base font-bold text-ivory">
              Submit Resource or Correction
            </h2>
            <form onSubmit={handleSubmit} className="mt-4 space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Select
                  id="sub-type"
                  label="Submission Type"
                  value={form.submission_type}
                  onChange={(e) => setForm({ ...form, submission_type: e.target.value })}
                >
                  <option value="new_resource">New Resource</option>
                  <option value="missing_topic_resource">Missing Topic Resource</option>
                  <option value="metadata_correction">Metadata Correction</option>
                  <option value="coverage_correction">Coverage Correction</option>
                  <option value="transcript_submission">Transcript Submission</option>
                  <option value="syllabus_suggestion">Syllabus Suggestion</option>
                </Select>
                <Input
                  id="sub-title"
                  label="Title"
                  required
                  placeholder="Resource title or correction summary"
                  value={form.title}
                  onChange={(e) => setForm({ ...form, title: e.target.value })}
                />
              </div>

              <Input
                id="sub-url"
                label="Official Source URL"
                type="url"
                required={['new_resource', 'missing_topic_resource'].includes(
                  form.submission_type,
                )}
                placeholder="https://www.youtube.com/watch?v=... or https://nptel.ac.in/..."
                value={form.url}
                onChange={(e) => setForm({ ...form, url: e.target.value })}
              />

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Select
                  id="sub-rtype"
                  label="Resource Type"
                  value={form.resource_type}
                  onChange={(e) => setForm({ ...form, resource_type: e.target.value })}
                >
                  <option value="youtube_video">YouTube Video</option>
                  <option value="youtube_playlist">YouTube Playlist</option>
                  <option value="nptel_course">NPTEL Course</option>
                  <option value="swayam_course">SWAYAM Course</option>
                  <option value="textbook">Textbook</option>
                  <option value="documentation">Official Docs</option>
                  <option value="notes">Open Notes</option>
                </Select>
                <Select
                  id="sub-prov"
                  label="Provider"
                  value={form.external_provider}
                  onChange={(e) => setForm({ ...form, external_provider: e.target.value })}
                >
                  <option value="youtube">YouTube</option>
                  <option value="nptel">NPTEL</option>
                  <option value="swayam">SWAYAM</option>
                  <option value="official_docs">Official Docs</option>
                  <option value="open_library">Open Library</option>
                  <option value="other">Other</option>
                </Select>
                <Select
                  id="sub-lang"
                  label="Language"
                  value={form.language}
                  onChange={(e) => setForm({ ...form, language: e.target.value })}
                >
                  <option value="en">English</option>
                  <option value="hi">Hindi</option>
                  <option value="hinglish">Hinglish</option>
                  <option value="other">Other</option>
                </Select>
                <Select
                  id="sub-cost"
                  label="Access Type"
                  value={form.cost_type}
                  onChange={(e) => setForm({ ...form, cost_type: e.target.value })}
                >
                  <option value="free">Free</option>
                  <option value="preview_only">Preview Only</option>
                  <option value="paid">Paid (Official)</option>
                  <option value="library_only">Library Only</option>
                </Select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="sub-desc" className="block text-xs font-medium uppercase tracking-wide text-ivory-dim">
                  Notes / Description
                </label>
                <textarea
                  id="sub-desc"
                  rows={3}
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                  className="w-full rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 text-sm text-ivory placeholder:text-muted/60 focus:border-electric focus:outline-none"
                  placeholder="Why this resource helps cover the syllabus topic..."
                />
              </div>

              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setShowForm(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="lime" loading={submitting}>
                  <Send className="h-3.5 w-3.5" aria-hidden="true" />
                  Submit for Review
                </Button>
              </div>
            </form>
          </Card>
        )}

        {error && <Alert variant="error">{error}</Alert>}

        {/* My Submissions */}
        <section className="space-y-3">
          <h2 className="font-display text-lg font-bold text-ivory">My Submissions</h2>
          {loading ? (
            <Skeleton className="h-32" />
          ) : mySubs.length === 0 ? (
            <Card>
              <p className="text-sm text-muted">You haven&apos;t submitted any items yet.</p>
            </Card>
          ) : (
            <div className="space-y-3">
              {mySubs.map((s) => (
                <Card key={s.id} className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="break-words text-sm font-semibold text-ivory [overflow-wrap:anywhere]">
                        {s.payload_json?.title || s.submission_type}
                      </p>
                      <p className="mt-0.5 text-xs capitalize text-muted">
                        {s.submission_type.replace('_', ' ')} •{' '}
                        {new Date(s.created_at).toLocaleDateString()}
                      </p>
                      {s.payload_json?.url && (
                        <a
                          href={s.payload_json.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="mt-1.5 inline-flex items-center gap-1 break-all text-xs font-medium text-electric-soft hover:underline"
                        >
                          {s.payload_json.url}
                          <ExternalLink className="h-3 w-3 shrink-0" />
                        </a>
                      )}
                      {s.review_note && (
                        <p className="mt-2 text-xs text-ivory-dim">
                          <strong>Reviewer note:</strong> {s.review_note}
                        </p>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {s.duplicate_of_submission_id && (
                        <Badge variant="dashed">Possible Duplicate</Badge>
                      )}
                      <Badge variant={STATUS_BADGE[s.status] || 'neutral'} className="capitalize">
                        {s.status.replace('_', ' ')}
                      </Badge>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </section>

        {/* Peer Review Queue */}
        {canPeerReview && (
          <section className="space-y-3">
            <h2 className="flex items-center gap-2 font-display text-lg font-bold text-ivory">
              <ShieldCheck className="h-5 w-5 text-lime" aria-hidden="true" />
              Peer Review Queue (Pending)
            </h2>
            {queueSubs.length === 0 ? (
              <Card>
                <p className="text-sm text-muted">No pending submissions in the review queue.</p>
              </Card>
            ) : (
              <div className="space-y-3">
                {queueSubs.map((s) => {
                  const isOwn = s.submitted_by === user?.id;
                  return (
                    <Card key={s.id} className="p-5">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="min-w-0">
                          <p className="break-words text-sm font-semibold text-ivory [overflow-wrap:anywhere]">
                            {s.payload_json?.title || s.submission_type}
                          </p>
                          <p className="text-xs text-muted">
                            By {s.submitter_name || 'User'} •{' '}
                            {s.submission_type.replace('_', ' ')}
                          </p>
                        </div>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={isOwn}
                          onClick={() => {
                            setReviewTarget(s);
                            setReviewStatus(user?.role === 'admin' ? 'approved' : 'under_review');
                            setReviewNote('');
                          }}
                        >
                          {isOwn ? 'Own Submission (Locked)' : 'Review'}
                        </Button>
                      </div>
                    </Card>
                  );
                })}
              </div>
            )}
          </section>
        )}
      </div>

      <Modal
        open={Boolean(reviewTarget)}
        onClose={() => setReviewTarget(null)}
        title="Review Submission"
      >
        <form onSubmit={handleSavePeerReview} className="space-y-4">
          <p className="text-xs text-muted">{reviewTarget?.payload_json?.title}</p>
          <Select
            id="peer-status"
            label="Decision"
            value={reviewStatus}
            onChange={(e) => setReviewStatus(e.target.value)}
          >
            {user?.role === 'admin' && (
              <>
                <option value="approved">Approve (publish to catalog)</option>
                <option value="rejected">Reject</option>
              </>
            )}
            <option value="under_review">Under Review (triage)</option>
            <option value="needs_changes">Needs Changes</option>
          </Select>
          <Input
            id="peer-note"
            label="Review Note"
            value={reviewNote}
            onChange={(e) => setReviewNote(e.target.value)}
            placeholder="Reason or feedback for the contributor..."
          />
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setReviewTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="lime" loading={savingReview}>
              Save Decision
            </Button>
          </div>
        </form>
      </Modal>
    </PublicLayout>
  );
}
