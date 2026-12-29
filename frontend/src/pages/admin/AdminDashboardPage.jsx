import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Building2, FileSpreadsheet, ShieldAlert } from 'lucide-react';
import { adminApi } from '../../api/adminApi.js';
import { AdminLayout } from '../../layouts/AdminLayout.jsx';
import { Card } from '../../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../../components/ui/Feedback.jsx';

const STAT_META = [
  { key: 'universities', label: 'Universities', accent: 'violet' },
  { key: 'programmes', label: 'Programmes', accent: 'neutral' },
  { key: 'departments', label: 'Departments', accent: 'neutral' },
  { key: 'academic_regulations', label: 'Regulations', accent: 'neutral' },
  { key: 'syllabus_versions', label: 'Syllabus Versions', accent: 'violet' },
  { key: 'pending_syllabus_approvals', label: 'Pending Approvals', accent: 'lime' },
  { key: 'subjects', label: 'Subjects', accent: 'neutral' },
  { key: 'topics', label: 'Topics', accent: 'neutral' },
  { key: 'users', label: 'Users', accent: 'ivory' },
  { key: 'resources', label: 'Resources', accent: 'lime' },
  { key: 'open_reports', label: 'Open Reports', accent: 'danger' },
  { key: 'pending_submissions', label: 'Pending Submissions', accent: 'lime' },
];

export function AdminDashboardPage() {
  const [stats, setStats] = useState(null);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    Promise.all([adminApi.getStats(), adminApi.listActivityLogs({ page_size: 12 })])
      .then(([statsData, logsData]) => {
        if (!active) return;
        setStats(statsData);
        setLogs(logsData.items || []);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Could not load admin dashboard.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-lime">
            Platform Governance
          </p>
          <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
            Admin Dashboard
          </h1>
          <p className="mt-1 text-sm text-muted">
            Live platform metrics, academic hierarchy controls, and append-only audit activity.
          </p>
        </div>

        {error && <Alert variant="error">{error}</Alert>}

        {loading ? (
          <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
            {Array.from({ length: 8 }).map((_, idx) => (
              <Skeleton key={idx} className="h-24" />
            ))}
          </div>
        ) : (
          <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
            {STAT_META.map(({ key, label, accent }) => {
              const numColor =
                accent === 'lime'
                  ? 'text-lime'
                  : accent === 'violet'
                    ? 'text-electric-soft'
                    : accent === 'danger'
                      ? 'text-rose-200'
                      : 'text-ivory';
              return (
                <Card key={key} className="p-5">
                  <p className="text-xs font-medium text-muted">{label}</p>
                  <p className={`mt-2 font-display text-3xl font-bold ${numColor}`}>
                    {stats?.[key] ?? 0}
                  </p>
                </Card>
              );
            })}
          </div>
        )}

        <div className="grid gap-4 md:grid-cols-3">
          <Link to="/admin/universities" className="group">
            <Card interactive className="h-full">
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-electric/35 bg-electric/15 text-electric-soft">
                <Building2 className="h-5 w-5" aria-hidden="true" />
              </span>
              <h2 className="mt-4 font-display text-base font-bold text-ivory">
                University Management
              </h2>
              <p className="mt-1.5 text-sm text-muted">
                Add, edit, archive, and restore universities, programmes, and departments.
              </p>
              <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-electric-soft">
                Open manager
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
            </Card>
          </Link>

          <Link to="/admin/syllabi" className="group">
            <Card interactive className="h-full">
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-lime/35 bg-lime/10 text-lime">
                <FileSpreadsheet className="h-5 w-5" aria-hidden="true" />
              </span>
              <h2 className="mt-4 font-display text-base font-bold text-ivory">
                Syllabus &amp; Version Management
              </h2>
              <p className="mt-1.5 text-sm text-muted">
                Manage academic regulations, syllabus versions, approvals, revisions, and topics.
              </p>
              <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-lime">
                Open manager
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
            </Card>
          </Link>

          <Link to="/admin/moderation" className="group">
            <Card interactive className="h-full">
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-ivory/25 bg-ivory/10 text-ivory">
                <ShieldAlert className="h-5 w-5" aria-hidden="true" />
              </span>
              <h2 className="mt-4 font-display text-base font-bold text-ivory">
                Moderation &amp; User Queue
              </h2>
              <p className="mt-1.5 text-sm text-muted">
                Resolve reports, moderate reviews, approve contributor submissions, and manage
                user roles.
              </p>
              <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-ivory">
                Open queue
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
            </Card>
          </Link>
        </div>

        <Card className="overflow-hidden p-0">
          <div className="border-b border-line px-5 py-4">
            <h2 className="font-display text-base font-bold text-ivory">
              Recent Admin Activity Logs
            </h2>
            <p className="text-xs text-muted">Append-only audit trail protected by DB trigger.</p>
          </div>
          {logs.length === 0 ? (
            <p className="px-5 py-6 text-sm text-muted">No administrative actions recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-line bg-surface text-xs uppercase tracking-wide text-muted">
                  <tr>
                    <th className="px-5 py-3 font-semibold">Action</th>
                    <th className="px-5 py-3 font-semibold">Entity</th>
                    <th className="px-5 py-3 font-semibold">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {logs.map((entry) => (
                    <tr key={entry.id} className="transition-colors hover:bg-surface/70">
                      <td className="px-5 py-3">
                        <Badge variant="violet">{entry.action}</Badge>
                      </td>
                      <td className="px-5 py-3 font-mono text-xs text-muted">
                        {entry.entity_type}
                        {entry.entity_id ? ` • ${entry.entity_id.slice(0, 8)}` : ''}
                      </td>
                      <td className="px-5 py-3 text-xs text-muted">
                        {new Date(entry.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </AdminLayout>
  );
}
