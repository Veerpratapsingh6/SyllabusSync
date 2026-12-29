import { useCallback, useEffect, useState } from 'react';
import { adminApi } from '../../api/adminApi.js';
import { useAuth } from '../../context/AuthContext.jsx';
import { useToast } from '../../context/ToastContext.jsx';
import { AdminLayout } from '../../layouts/AdminLayout.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Card } from '../../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../../components/ui/Feedback.jsx';
import { Input, Select } from '../../components/ui/FormControls.jsx';

export function ModerationQueuePage() {
  const { user } = useAuth();
  const toast = useToast();
  const [tab, setTab] = useState('reports');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const params = { page_size: 30 };
      if (search.trim()) params.q = search.trim();
      if (tab === 'reports') {
        if (statusFilter) params.status = statusFilter;
        const res = await adminApi.listReports(params);
        setItems(res.items || []);
        setTotal(res.total || 0);
      } else if (tab === 'reviews') {
        if (statusFilter) params.moderation_status = statusFilter;
        const res = await adminApi.listReviews(params);
        setItems(res.items || []);
        setTotal(res.total || 0);
      } else if (tab === 'submissions') {
        if (statusFilter) params.status = statusFilter;
        const res = await adminApi.listSubmissions(params);
        setItems(res.items || []);
        setTotal(res.total || 0);
      } else {
        if (statusFilter) params.role = statusFilter;
        const res = await adminApi.listUsers(params);
        setItems(res.items || []);
        setTotal(res.total || 0);
      }
    } catch (err) {
      setError(err.message || 'Could not load moderation queue.');
    } finally {
      setLoading(false);
    }
  }, [tab, search, statusFilter]);

  useEffect(() => {
    const t = window.setTimeout(load, 180);
    return () => window.clearTimeout(t);
  }, [load]);

  async function handleReportAction(id, status) {
    try {
      await adminApi.resolveReport(id, { status, resolution_note: `Marked ${status} by admin.` });
      toast.success(`Report ${status}.`);
      load();
    } catch (err) {
      toast.error(err.message || 'Failed to update report.');
    }
  }

  async function handleReviewAction(id, moderation_status) {
    try {
      await adminApi.moderateReview(id, {
        moderation_status,
        note: `Moderated to ${moderation_status}.`,
      });
      toast.success(`Review marked ${moderation_status}.`);
      load();
    } catch (err) {
      toast.error(err.message || 'Failed to moderate review.');
    }
  }

  async function handleSubmissionAction(id, status) {
    try {
      await adminApi.reviewSubmission(id, {
        status,
        review_note: `Marked ${status} by admin.`,
      });
      toast.success(`Submission ${status}.`);
      load();
    } catch (err) {
      toast.error(err.message || 'Failed to review submission.');
    }
  }

  async function handleRoleChange(targetId, role) {
    try {
      await adminApi.updateUserRole(targetId, { role });
      toast.success(`User role updated to ${role}.`);
      load();
    } catch (err) {
      toast.error(err.message || 'Failed to update user role.');
    }
  }

  async function handleToggleActive(target) {
    try {
      await adminApi.updateUserRole(target.id, {
        role: target.role,
        is_active: !target.is_active,
      });
      toast.success(
        !target.is_active ? 'Account reactivated.' : 'Account deactivated and sessions revoked.',
      );
      load();
    } catch (err) {
      toast.error(err.message || 'Failed to update account status.');
    }
  }

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
            Trust &amp; Safety
          </p>
          <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
            Moderation &amp; User Management
          </h1>
          <p className="mt-1 text-sm text-muted">
            Every moderation decision is recorded in the append-only admin activity log and
            notifies affected users.
          </p>
        </div>

        {/* Tabs */}
        <div className="flex flex-wrap gap-2">
          {[
            ['reports', 'Resource Reports'],
            ['reviews', 'Review Moderation'],
            ['submissions', 'Contributor Submissions'],
            ['users', 'Users & Roles'],
          ].map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => {
                setTab(key);
                setStatusFilter('');
              }}
              className={`rounded-xl border px-3.5 py-2 text-xs font-semibold transition-all ${
                tab === key
                  ? 'border-electric bg-electric/20 text-ivory shadow-glow-violet'
                  : 'border-line-strong bg-surface text-muted hover:text-ivory'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Filters */}
        <Card className="grid gap-3.5 sm:grid-cols-3">
          <Input
            id="mod-search"
            label="Search"
            placeholder="Search titles, text, or users..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Select
            id="mod-filter"
            label={tab === 'users' ? 'Role Filter' : 'Status Filter'}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All</option>
            {tab === 'reports' && (
              <>
                <option value="open">Open</option>
                <option value="in_review">In Review</option>
                <option value="resolved">Resolved</option>
                <option value="dismissed">Dismissed</option>
              </>
            )}
            {tab === 'reviews' && (
              <>
                <option value="published">Published</option>
                <option value="flagged">Flagged</option>
                <option value="hidden">Hidden</option>
                <option value="removed">Removed</option>
              </>
            )}
            {tab === 'submissions' && (
              <>
                <option value="pending">Pending</option>
                <option value="under_review">Under Review</option>
                <option value="needs_changes">Needs Changes</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
              </>
            )}
            {tab === 'users' && (
              <>
                <option value="student">Student</option>
                <option value="contributor">Contributor</option>
                <option value="admin">Admin</option>
              </>
            )}
          </Select>
          <div className="flex items-end">
            <p className="pb-2.5 text-xs font-medium text-muted">{total} total record(s)</p>
          </div>
        </Card>

        {error && <Alert variant="error">{error}</Alert>}

        {loading ? (
          <Skeleton className="h-48" />
        ) : items.length === 0 ? (
          <Card>
            <p className="text-sm text-muted">No records match your current filter.</p>
          </Card>
        ) : (
          <div className="space-y-3">
            {tab === 'reports' &&
              items.map((rp) => (
                <Card key={rp.id} className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge
                          variant={
                            rp.status === 'open'
                              ? 'danger'
                              : rp.status === 'resolved'
                                ? 'lime'
                                : 'neutral'
                          }
                        >
                          {rp.status}
                        </Badge>
                        <Badge variant="dashed">{rp.report_type.replace('_', ' ')}</Badge>
                        <span className="break-words text-sm font-semibold text-ivory [overflow-wrap:anywhere]">
                          {rp.resource_title}
                        </span>
                      </div>
                      <p className="text-xs leading-relaxed text-muted">{rp.description}</p>
                      <p className="text-[11px] text-muted">
                        Reported by {rp.reporter_name || 'Deleted User'} •{' '}
                        {new Date(rp.created_at).toLocaleString()}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {!['resolved', 'dismissed'].includes(rp.status) && (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => handleReportAction(rp.id, 'in_review')}
                          >
                            In Review
                          </Button>
                          <Button
                            size="sm"
                            variant="lime"
                            onClick={() => handleReportAction(rp.id, 'resolved')}
                          >
                            Resolve
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => handleReportAction(rp.id, 'dismissed')}
                          >
                            Dismiss
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                </Card>
              ))}

            {tab === 'reviews' &&
              items.map((rv) => (
                <Card key={rv.id} className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant={rv.moderation_status === 'published' ? 'lime' : 'danger'}>
                          {rv.moderation_status}
                        </Badge>
                        <Badge variant="violet">Rating: {rv.rating}/5</Badge>
                        <span className="break-words text-sm font-semibold text-ivory [overflow-wrap:anywhere]">
                          {rv.resource_title}
                        </span>
                      </div>
                      <p className="text-xs leading-relaxed text-muted">
                        {rv.review_text || '(No text)'}
                      </p>
                      <p className="text-[11px] text-muted">By {rv.reviewer_name}</p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {rv.moderation_status !== 'removed' && (
                        <>
                          <Button
                            size="sm"
                            variant="lime"
                            onClick={() => handleReviewAction(rv.id, 'published')}
                          >
                            Publish
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => handleReviewAction(rv.id, 'hidden')}
                          >
                            Hide
                          </Button>
                          <Button
                            size="sm"
                            variant="danger"
                            onClick={() => handleReviewAction(rv.id, 'removed')}
                          >
                            Remove
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                </Card>
              ))}

            {tab === 'submissions' &&
              items.map((s) => {
                const isOwn = s.submitted_by === user?.id;
                return (
                  <Card key={s.id} className="p-5">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge
                            variant={
                              s.status === 'approved'
                                ? 'lime'
                                : s.status === 'rejected'
                                  ? 'danger'
                                  : 'dashed'
                            }
                          >
                            {s.status.replace('_', ' ')}
                          </Badge>
                          <span className="break-words text-sm font-semibold text-ivory [overflow-wrap:anywhere]">
                            {s.payload_json?.title || s.submission_type}
                          </span>
                        </div>
                        <p className="text-xs text-muted">
                          By {s.submitter_name || 'User'} • {s.submission_type.replace('_', ' ')}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {!['approved', 'rejected'].includes(s.status) && (
                          <>
                            <Button
                              size="sm"
                              variant="lime"
                              disabled={isOwn}
                              onClick={() => handleSubmissionAction(s.id, 'approved')}
                            >
                              {isOwn ? 'Self-locked' : 'Approve'}
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={isOwn}
                              onClick={() => handleSubmissionAction(s.id, 'needs_changes')}
                            >
                              Needs Changes
                            </Button>
                            <Button
                              size="sm"
                              variant="danger"
                              disabled={isOwn}
                              onClick={() => handleSubmissionAction(s.id, 'rejected')}
                            >
                              Reject
                            </Button>
                          </>
                        )}
                      </div>
                    </div>
                  </Card>
                );
              })}

            {tab === 'users' &&
              items.map((u) => (
                <Card key={u.id} className="flex flex-wrap items-center justify-between gap-3 p-5">
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-ivory">{u.full_name}</p>
                    <p className="truncate text-xs text-muted">{u.email}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={u.is_active ? 'lime' : 'danger'}>
                      {u.is_active ? 'Active' : 'Disabled'}
                    </Badge>
                    <Button
                      size="sm"
                      variant={u.is_active ? 'outline' : 'lime'}
                      disabled={u.id === user?.id}
                      onClick={() => handleToggleActive(u)}
                    >
                      {u.is_active ? 'Deactivate' : 'Activate'}
                    </Button>
                    <select
                      value={u.role}
                      disabled={u.id === user?.id}
                      onChange={(e) => handleRoleChange(u.id, e.target.value)}
                      className="rounded-xl border border-line-strong bg-surface px-3 py-1.5 text-xs font-medium text-ivory focus:border-electric focus:outline-none disabled:opacity-50"
                      aria-label={`Change role for ${u.email}`}
                    >
                      <option value="student">student</option>
                      <option value="contributor">contributor</option>
                      <option value="admin">admin</option>
                    </select>
                  </div>
                </Card>
              ))}
          </div>
        )}
      </div>
    </AdminLayout>
  );
}
