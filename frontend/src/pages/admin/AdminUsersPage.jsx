import { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  RefreshCw,
  Search,
  Shield,
  ShieldCheck,
  UserCheck,
  UserX,
  Users,
} from 'lucide-react';
import { adminApi } from '../../api/adminApi.js';
import { useAuth } from '../../context/AuthContext.jsx';
import { useToast } from '../../context/ToastContext.jsx';
import { PublicLayout } from '../../layouts/PublicLayout.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Card } from '../../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../../components/ui/Feedback.jsx';
import { Input, Select } from '../../components/ui/FormControls.jsx';
import { Modal } from '../../components/ui/Modal.jsx';

function formatDate(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return '—';
  }
}

const ROLE_OPTIONS = [
  { value: 'student', label: 'Student' },
  { value: 'contributor', label: 'Contributor' },
  { value: 'admin', label: 'Admin' },
];

export function AdminUsersPage() {
  const { initializing, isAuthenticated, user: currentUser } = useAuth();
  const toast = useToast();

  const [users, setUsers] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Unified confirmation modal for both role changes and activate/deactivate
  // shape: { user, action: 'status' | 'role', nextActive?, nextRole? }
  const [confirmAction, setConfirmAction] = useState(null);
  const [updating, setUpdating] = useState(false);

  const pageSize = 20;

  const loadUsers = useCallback(
    async (nextPage = page) => {
      setLoading(true);
      setError('');
      try {
        const params = { page: nextPage, page_size: pageSize };
        if (roleFilter) params.role = roleFilter;
        if (statusFilter === 'active') params.is_active = true;
        if (statusFilter === 'inactive') params.is_active = false;
        if (search.trim()) params.q = search.trim();

        const res = await adminApi.listUsers(params);
        setUsers(res.items || []);
        setTotal(res.total || 0);
        setHasNext(Boolean(res.has_next));
        setPage(res.page || nextPage);
      } catch (err) {
        if (err?.status === 403) {
          setError('Administrator permissions are required to view user accounts.');
        } else {
          setError(err.message || 'Could not load users.');
        }
      } finally {
        setLoading(false);
      }
    },
    [page, roleFilter, statusFilter, search]
  );

  useEffect(() => {
    if (initializing) {
      setLoading(true);
      return;
    }
    if (!isAuthenticated || currentUser?.role !== 'admin') {
      setLoading(false);
      return;
    }
    loadUsers(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initializing, isAuthenticated, currentUser?.role, roleFilter, statusFilter]);

  function handleSearchSubmit(e) {
    e.preventDefault();
    loadUsers(1);
  }

  function requestRoleChange(user, nextRole) {
    if (!nextRole || nextRole === user.role || user.id === currentUser?.id) return;
    setConfirmAction({ user, action: 'role', nextRole });
  }

  function requestStatusChange(user) {
    if (user.id === currentUser?.id) return;
    setConfirmAction({ user, action: 'status', nextActive: !user.is_active });
  }

  async function handleConfirmAction() {
    if (!confirmAction) return;
    const { user: target, action, nextActive, nextRole } = confirmAction;
    setUpdating(true);
    try {
      const payload =
        action === 'role'
          ? { role: nextRole }
          : { role: target.role, is_active: nextActive };
      const updated = await adminApi.updateUserRole(target.id, payload);
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      if (action === 'role') {
        toast.success(`${updated.full_name}'s role changed to ${updated.role}.`);
      } else {
        toast.success(
          nextActive
            ? `${updated.full_name} has been activated.`
            : `${updated.full_name} has been deactivated and signed out.`
        );
      }
      setConfirmAction(null);
    } catch (err) {
      toast.error(err.message || 'Could not update user account.');
    } finally {
      setUpdating(false);
    }
  }

  const activeCount = users.filter((u) => u.is_active).length;
  const inactiveCount = users.filter((u) => !u.is_active).length;
  const adminCount = users.filter((u) => u.role === 'admin').length;

  return (
    <PublicLayout>
      <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6 sm:py-10">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-widest text-[#555555]">
              <Shield className="h-3.5 w-3.5" aria-hidden="true" />
              Administration
            </p>
            <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-[#111111] sm:text-3xl">
              User Management
            </h1>
            <p className="mt-1 text-xs text-[#666666]">
              Search, filter, update roles, and activate or deactivate other user accounts. You
              cannot change your own role or deactivate your own account.
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={() => loadUsers(page)} disabled={loading}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        </div>

        {/* Summary Strip */}
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Card className="p-4">
            <p className="flex items-center gap-1.5 text-xs text-[#666666]">
              <Users className="h-3.5 w-3.5" aria-hidden="true" />
              Matching Users
            </p>
            <p className="mt-1 font-display text-2xl font-bold text-[#111111]">{total}</p>
          </Card>
          <Card className="p-4">
            <p className="flex items-center gap-1.5 text-xs text-[#666666]">
              <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Active (Page)
            </p>
            <p className="mt-1 font-display text-2xl font-bold text-[#111111]">{activeCount}</p>
          </Card>
          <Card className="p-4">
            <p className="flex items-center gap-1.5 text-xs text-[#666666]">
              <UserX className="h-3.5 w-3.5" aria-hidden="true" />
              Inactive (Page)
            </p>
            <p className="mt-1 font-display text-2xl font-bold text-[#111111]">{inactiveCount}</p>
          </Card>
          <Card className="p-4">
            <p className="flex items-center gap-1.5 text-xs text-[#666666]">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Admins (Page)
            </p>
            <p className="mt-1 font-display text-2xl font-bold text-[#111111]">{adminCount}</p>
          </Card>
        </div>

        {/* Filters */}
        <Card className="p-4">
          <form
            onSubmit={handleSearchSubmit}
            className="grid gap-3 sm:grid-cols-[1fr_170px_170px_auto] sm:items-end"
          >
            <Input
              id="admin-user-search"
              label="Search users"
              placeholder="Search by name or email..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Select
              id="admin-role-filter"
              label="Role"
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
            >
              <option value="">All roles</option>
              <option value="student">Student</option>
              <option value="contributor">Contributor</option>
              <option value="admin">Admin</option>
            </Select>
            <Select
              id="admin-status-filter"
              label="Status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </Select>
            <Button type="submit" variant="primary" size="md" className="w-full sm:w-auto">
              <Search className="h-4 w-4" aria-hidden="true" />
              Search
            </Button>
          </form>
        </Card>

        {loading && (
          <div className="space-y-3">
            <Skeleton className="h-16" />
            <Skeleton className="h-16" />
            <Skeleton className="h-16" />
          </div>
        )}

        {!loading && error && (
          <Alert variant="error">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>{error}</span>
              <Button variant="outline" size="sm" onClick={() => loadUsers(page)}>
                Retry
              </Button>
            </div>
          </Alert>
        )}

        {!loading && !error && users.length === 0 && (
          <Card className="p-8 text-center">
            <p className="text-sm font-medium text-[#111111]">No matching users found.</p>
            <p className="mt-1 text-xs text-[#666666]">
              Try adjusting your search query or filters.
            </p>
          </Card>
        )}

        {!loading && !error && users.length > 0 && (
          <>
            {/* Desktop table */}
            <Card className="hidden overflow-hidden p-0 md:block">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-[#E5E5E5] bg-[#F7F7F7] text-xs font-semibold uppercase tracking-wider text-[#555555]">
                    <tr>
                      <th className="px-4 py-3">User</th>
                      <th className="px-4 py-3">Role</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3">Email</th>
                      <th className="px-4 py-3">Registered</th>
                      <th className="px-4 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E5E5E5]">
                    {users.map((u) => {
                      const isSelf = u.id === currentUser?.id;
                      const isAdmin = u.role === 'admin';
                      return (
                        <tr key={u.id} className="hover:bg-[#FAFAFA]">
                          <td className="px-4 py-3.5">
                            <p className="font-semibold text-[#111111]">{u.full_name}</p>
                            <p className="text-xs text-[#666666]">{u.email}</p>
                          </td>
                          <td className="px-4 py-3.5">
                            {isSelf ? (
                              <Badge variant="lime" className="capitalize">
                                {u.role}
                              </Badge>
                            ) : (
                              <select
                                aria-label={`Role for ${u.full_name}`}
                                value={u.role}
                                onChange={(e) => requestRoleChange(u, e.target.value)}
                                className="rounded-lg border border-[#D4D4D4] bg-white px-2.5 py-1.5 text-xs font-medium text-[#111111] focus:border-black focus:outline-none"
                              >
                                {ROLE_OPTIONS.map((opt) => (
                                  <option key={opt.value} value={opt.value}>
                                    {opt.label}
                                  </option>
                                ))}
                              </select>
                            )}
                          </td>
                          <td className="px-4 py-3.5">
                            <Badge variant={u.is_active ? 'lime' : 'danger'}>
                              {u.is_active ? 'Active' : 'Inactive'}
                            </Badge>
                          </td>
                          <td className="px-4 py-3.5">
                            {u.is_email_verified ? (
                              <span className="inline-flex items-center gap-1 text-xs font-medium text-[#111111]">
                                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                                Verified
                              </span>
                            ) : (
                              <span className="text-xs text-[#666666]">Unverified</span>
                            )}
                          </td>
                          <td className="px-4 py-3.5 text-xs text-[#666666]">
                            {formatDate(u.created_at)}
                          </td>
                          <td className="px-4 py-3.5 text-right">
                            {isSelf ? (
                              <span className="inline-flex items-center gap-1 rounded-md border border-[#E5E5E5] bg-[#F7F7F7] px-2.5 py-1 text-xs font-medium text-[#555555]">
                                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                                Your Account
                              </span>
                            ) : (
                              <Button
                                variant={u.is_active ? 'outline' : 'primary'}
                                size="sm"
                                onClick={() => requestStatusChange(u)}
                              >
                                {isAdmin && u.is_active
                                  ? 'Deactivate Admin'
                                  : u.is_active
                                    ? 'Deactivate'
                                    : 'Activate'}
                              </Button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Card>

            {/* Mobile cards */}
            <div className="space-y-3 md:hidden">
              {users.map((u) => {
                const isSelf = u.id === currentUser?.id;
                const isAdmin = u.role === 'admin';
                return (
                  <Card key={u.id} className="space-y-3 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-[#111111]">{u.full_name}</p>
                        <p className="truncate text-xs text-[#666666]">{u.email}</p>
                      </div>
                      <Badge variant={u.is_active ? 'lime' : 'danger'}>
                        {u.is_active ? 'Active' : 'Inactive'}
                      </Badge>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs text-[#666666]">
                      <Badge variant={isAdmin ? 'lime' : 'neutral'} className="capitalize">
                        {u.role}
                      </Badge>
                      <span>{u.is_email_verified ? 'Email Verified' : 'Email Unverified'}</span>
                      <span>• Joined {formatDate(u.created_at)}</span>
                    </div>
                    <div className="space-y-2 border-t border-[#E5E5E5] pt-2.5">
                      {isSelf ? (
                        <span className="inline-flex items-center gap-1 rounded-md border border-[#E5E5E5] bg-[#F7F7F7] px-2.5 py-1 text-xs font-medium text-[#555555]">
                          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                          Your Account
                        </span>
                      ) : (
                        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                          <select
                            aria-label={`Role for ${u.full_name}`}
                            value={u.role}
                            onChange={(e) => requestRoleChange(u, e.target.value)}
                            className="w-full rounded-lg border border-[#D4D4D4] bg-white px-3 py-2 text-xs font-medium text-[#111111] focus:border-black focus:outline-none"
                          >
                            {ROLE_OPTIONS.map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                Role: {opt.label}
                              </option>
                            ))}
                          </select>
                          <Button
                            variant={u.is_active ? 'outline' : 'primary'}
                            size="sm"
                            className="w-full"
                            onClick={() => requestStatusChange(u)}
                          >
                            {u.is_active ? 'Deactivate Account' : 'Activate Account'}
                          </Button>
                        </div>
                      )}
                    </div>
                  </Card>
                );
              })}
            </div>

            {/* Pagination */}
            {(page > 1 || hasNext) && (
              <div className="flex items-center justify-between gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => loadUsers(page - 1)}
                >
                  Previous
                </Button>
                <span className="text-xs text-[#666666]">Page {page}</span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!hasNext}
                  onClick={() => loadUsers(page + 1)}
                >
                  Next
                </Button>
              </div>
            )}
          </>
        )}
      </div>

      {/* Confirmation Modal */}
      <Modal
        open={Boolean(confirmAction)}
        onClose={() => {
          if (!updating) setConfirmAction(null);
        }}
        title={
          confirmAction?.action === 'role'
            ? 'Confirm Role Change?'
            : confirmAction?.nextActive
              ? 'Activate User Account?'
              : 'Deactivate User Account?'
        }
      >
        {confirmAction && (
          <div className="space-y-4">
            <p className="text-sm text-[#444444]">
              {confirmAction.action === 'role' ? (
                <>
                  Change role for <strong>{confirmAction.user.full_name}</strong> (
                  {confirmAction.user.email}) from{' '}
                  <strong className="capitalize">{confirmAction.user.role}</strong> to{' '}
                  <strong className="capitalize">{confirmAction.nextRole}</strong>? This takes
                  effect on their next request and is recorded in the admin activity log.
                </>
              ) : confirmAction.nextActive ? (
                <>
                  Activating <strong>{confirmAction.user.full_name}</strong> (
                  {confirmAction.user.email}) will restore their ability to sign in to
                  SyllabusSync.
                </>
              ) : (
                <>
                  Deactivating <strong>{confirmAction.user.full_name}</strong> (
                  {confirmAction.user.email}) will immediately revoke all of their active sessions.
                  Their learning data and syllabus history remain preserved.
                </>
              )}
            </p>
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={updating}
                onClick={() => setConfirmAction(null)}
              >
                Cancel
              </Button>
              <Button
                variant="primary"
                size="sm"
                loading={updating}
                onClick={handleConfirmAction}
              >
                {confirmAction.action === 'role'
                  ? 'Confirm Role Change'
                  : confirmAction.nextActive
                    ? 'Confirm Activate'
                    : 'Confirm Deactivate'}
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </PublicLayout>
  );
}
