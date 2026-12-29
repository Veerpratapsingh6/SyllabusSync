import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, CheckCheck } from 'lucide-react';
import { communityApi } from '../api/communityApi.js';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';

export function NotificationsPage() {
  const toast = useToast();
  const [data, setData] = useState({ items: [], unread_count: 0, total: 0 });
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await communityApi.listNotifications({ unread_only: unreadOnly, page_size: 40 });
      setData(res);
    } catch (err) {
      setError(err.message || 'Could not load notifications.');
    } finally {
      setLoading(false);
    }
  }, [unreadOnly]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleMarkRead(id) {
    try {
      await communityApi.markRead(id);
      await load();
    } catch (err) {
      toast.error(err.message || 'Could not mark notification as read.');
    }
  }

  async function handleMarkAllRead() {
    try {
      await communityApi.markAllRead();
      toast.success('All notifications marked read.');
      await load();
    } catch (err) {
      toast.error(err.message || 'Could not update notifications.');
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-4xl space-y-6 px-4 py-10 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
              Inbox
            </p>
            <h1 className="mt-1 flex items-center gap-2.5 font-display text-2xl font-bold text-ivory sm:text-3xl">
              <Bell className="h-6 w-6 text-electric-soft" aria-hidden="true" />
              Notifications
            </h1>
            <p className="mt-1 text-sm text-muted">
              Moderation updates, submission decisions, and community alerts.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant={unreadOnly ? 'primary' : 'outline'}
              size="sm"
              onClick={() => setUnreadOnly((p) => !p)}
            >
              {unreadOnly ? 'Showing Unread' : 'Unread Only'} ({data.unread_count})
            </Button>
            {data.unread_count > 0 && (
              <Button variant="lime" size="sm" onClick={handleMarkAllRead}>
                <CheckCheck className="h-4 w-4" aria-hidden="true" />
                Mark All Read
              </Button>
            )}
          </div>
        </div>

        {loading && <Skeleton className="h-48" />}
        {!loading && error && <Alert variant="error">{error}</Alert>}

        {!loading && !error && data.items.length === 0 && (
          <Card>
            <p className="text-sm text-muted">
              {unreadOnly ? 'You are all caught up — no unread notifications.' : 'No notifications yet.'}
            </p>
          </Card>
        )}

        {!loading && !error && data.items.length > 0 && (
          <div className="space-y-3">
            {data.items.map((n) => (
              <Card
                key={n.id}
                className={`p-5 ${
                  n.is_read
                    ? 'opacity-80'
                    : 'border-electric/45 bg-gradient-to-r from-electric/10 via-card to-card'
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      {!n.is_read && <Badge variant="lime">Unread</Badge>}
                      <p className="text-sm font-semibold text-ivory">{n.title}</p>
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-muted">{n.message}</p>
                    <p className="mt-1.5 text-[11px] text-muted">
                      {new Date(n.created_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex items-center gap-2.5">
                    {n.link_path && (
                      <Link
                        to={n.link_path}
                        className="text-xs font-semibold text-electric-soft hover:underline"
                      >
                        View
                      </Link>
                    )}
                    {!n.is_read && (
                      <Button variant="outline" size="sm" onClick={() => handleMarkRead(n.id)}>
                        Mark Read
                      </Button>
                    )}
                  </div>
                </div>
              </Card>
            ))}
          </div>
        )}
      </div>
    </PublicLayout>
  );
}
