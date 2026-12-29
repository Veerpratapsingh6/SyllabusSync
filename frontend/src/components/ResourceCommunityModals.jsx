import { useCallback, useEffect, useState } from 'react';
import { Flag, MessageSquare, Star } from 'lucide-react';
import { communityApi } from '../api/communityApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { Button } from './ui/Button.jsx';
import { Alert, Badge, Skeleton } from './ui/Feedback.jsx';
import { Input, Select } from './ui/FormControls.jsx';
import { Modal } from './ui/Modal.jsx';

export function ResourceReviewsModal({ resource, onClose }) {
  const { isAuthenticated, user } = useAuth();
  const toast = useToast();
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(false);
  const [rating, setRating] = useState('5');
  const [reviewText, setReviewText] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(() => {
    if (!resource) return;
    setLoading(true);
    communityApi
      .listReviews(resource.id)
      .then((res) => setSummary(res))
      .catch((err) => toast.error(err.message || 'Could not load reviews.'))
      .finally(() => setLoading(false));
  }, [resource, toast]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleSubmit(e) {
    e.preventDefault();
    if (!resource) return;
    setSubmitting(true);
    try {
      await communityApi.createReview(resource.id, {
        rating: Number(rating),
        review_text: reviewText.trim() || null,
      });
      toast.success('Review posted!');
      setReviewText('');
      load();
    } catch (err) {
      toast.error(err.message || 'Could not post review.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={Boolean(resource)}
      onClose={onClose}
      title={`Reviews — ${resource?.title || ''}`}
      maxWidth="max-w-xl"
    >
      <div className="space-y-4">
        <Alert variant="info">
          Student reviews reflect personal opinions and are separate from verified resource
          metadata and evidence-based AI coverage.
        </Alert>

        {loading ? (
          <Skeleton className="h-28" />
        ) : (
          summary && (
            <>
              <div className="flex flex-wrap items-center gap-3 text-sm">
                <Badge variant="lime">
                  <Star className="h-3.5 w-3.5" aria-hidden="true" />
                  {summary.average_rating !== null
                    ? `${summary.average_rating} / 5`
                    : 'No ratings yet'}
                </Badge>
                <span className="text-xs text-muted">
                  {summary.review_count} published review(s)
                </span>
              </div>

              {isAuthenticated && (
                <form
                  onSubmit={handleSubmit}
                  className="space-y-3 rounded-xl border border-line bg-surface p-4"
                >
                  <div className="grid gap-3 sm:grid-cols-3">
                    <Select
                      id="rv-rating"
                      label="Your Rating"
                      value={rating}
                      onChange={(e) => setRating(e.target.value)}
                    >
                      <option value="5">5 — Excellent</option>
                      <option value="4">4 — Good</option>
                      <option value="3">3 — Adequate</option>
                      <option value="2">2 — Needs Improvement</option>
                      <option value="1">1 — Poor</option>
                    </Select>
                    <div className="sm:col-span-2">
                      <Input
                        id="rv-text"
                        label="Feedback (optional)"
                        placeholder="How well did this explain the syllabus topic?"
                        value={reviewText}
                        onChange={(e) => setReviewText(e.target.value)}
                      />
                    </div>
                  </div>
                  <div className="flex justify-end">
                    <Button type="submit" size="sm" loading={submitting}>
                      <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
                      Post Review
                    </Button>
                  </div>
                </form>
              )}

              <div className="max-h-64 space-y-2.5 overflow-y-auto pr-1">
                {summary.items.length === 0 ? (
                  <p className="text-xs text-muted">No student reviews yet.</p>
                ) : (
                  summary.items.map((rv) => (
                    <div key={rv.id} className="rounded-xl border border-line bg-surface p-3.5 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-ivory">
                          {rv.reviewer_name || 'Student'}
                          {rv.user_id === user?.id ? ' (You)' : ''}
                        </span>
                        <div className="flex items-center gap-1.5">
                          {rv.moderation_status !== 'published' && (
                            <Badge variant="dashed">{rv.moderation_status}</Badge>
                          )}
                          <Badge variant="lime">{rv.rating}/5</Badge>
                        </div>
                      </div>
                      {rv.review_text && <p className="mt-1.5 leading-relaxed text-muted">{rv.review_text}</p>}
                    </div>
                  ))
                )}
              </div>
            </>
          )
        )}
      </div>
    </Modal>
  );
}

export function ResourceReportModal({ resource, onClose }) {
  const toast = useToast();
  const [reportType, setReportType] = useState('broken_link');
  const [description, setDescription] = useState('');
  const [evidenceUrl, setEvidenceUrl] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    if (!resource) return;
    setSubmitting(true);
    try {
      await communityApi.createReport(resource.id, {
        report_type: reportType,
        description: description.trim(),
        evidence_url: evidenceUrl.trim() || null,
      });
      toast.success('Report submitted for admin moderation.');
      setDescription('');
      setEvidenceUrl('');
      onClose();
    } catch (err) {
      toast.error(err.message || 'Could not submit report.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={Boolean(resource)}
      onClose={onClose}
      title={`Report Resource — ${resource?.title || ''}`}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <Select
          id="rep-type"
          label="Report Category"
          value={reportType}
          onChange={(e) => setReportType(e.target.value)}
        >
          <option value="broken_link">Broken Link</option>
          <option value="incorrect_content">Incorrect Content</option>
          <option value="misleading_coverage">Misleading Coverage</option>
          <option value="copyright_violation">Copyright Violation</option>
          <option value="wrong_language">Wrong Language</option>
          <option value="spam">Spam</option>
          <option value="other">Other</option>
        </Select>
        <div className="space-y-1.5">
          <label htmlFor="rep-desc" className="block text-xs font-medium uppercase tracking-wide text-ivory-dim">
            Description (min 10 characters)
          </label>
          <textarea
            id="rep-desc"
            rows={3}
            minLength={10}
            required
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="w-full rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 text-sm text-ivory placeholder:text-muted/60 transition-colors focus:border-electric focus:bg-elevated/60 focus:outline-none"
            placeholder="Describe the issue clearly..."
          />
        </div>
        <Input
          id="rep-ev"
          label="Evidence URL (optional)"
          type="url"
          placeholder="https://..."
          value={evidenceUrl}
          onChange={(e) => setEvidenceUrl(e.target.value)}
        />
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="danger" loading={submitting}>
            <Flag className="h-3.5 w-3.5" aria-hidden="true" />
            Submit Report
          </Button>
        </div>
      </form>
    </Modal>
  );
}
