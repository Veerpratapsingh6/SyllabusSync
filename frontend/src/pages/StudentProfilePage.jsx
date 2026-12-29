import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, Download, KeyRound, LogOut, Mail, Shield, Trash2 } from 'lucide-react';
import { authApi } from '../api/authApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge } from '../components/ui/Feedback.jsx';
import { Input, Select } from '../components/ui/FormControls.jsx';
import { ConfirmDialog } from '../components/ui/Modal.jsx';

const ROLE_LABELS = {
  student: 'Student',
  contributor: 'Contributor',
  admin: 'Administrator',
};

export function StudentProfilePage() {
  const { user, refreshUser, logoutAll, clearSession } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  const [profileForm, setProfileForm] = useState({
    full_name: user?.full_name || '',
    preferred_language: user?.preferred_language || 'en',
    avatar_url: user?.avatar_url || '',
  });
  const [savingProfile, setSavingProfile] = useState(false);

  const [pwForm, setPwForm] = useState({
    current_password: '',
    new_password: '',
    confirm_password: '',
  });
  const [savingPw, setSavingPw] = useState(false);
  const [pwError, setPwError] = useState('');

  const [resending, setResending] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [loggingOutAll, setLoggingOutAll] = useState(false);

  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState('');

  useEffect(() => {
    if (user) {
      setProfileForm({
        full_name: user.full_name || '',
        preferred_language: user.preferred_language || 'en',
        avatar_url: user.avatar_url || '',
      });
    }
  }, [user]);

  async function handleSaveProfile(e) {
    e.preventDefault();
    setSavingProfile(true);
    try {
      await authApi.updateMe({
        full_name: profileForm.full_name,
        preferred_language: profileForm.preferred_language,
        avatar_url: profileForm.avatar_url.trim() || null,
      });
      await refreshUser();
      toast.success('Profile updated.');
    } catch (err) {
      toast.error(err.message || 'Could not update profile.');
    } finally {
      setSavingProfile(false);
    }
  }

  async function handleResendVerification() {
    setResending(true);
    try {
      const res = await authApi.resendVerification();
      toast.success(res.message);
    } catch (err) {
      toast.error(err.message || 'Could not resend verification email.');
    } finally {
      setResending(false);
    }
  }

  async function handleChangePassword(e) {
    e.preventDefault();
    setPwError('');
    if (pwForm.new_password !== pwForm.confirm_password) {
      setPwError('New passwords do not match.');
      return;
    }
    setSavingPw(true);
    try {
      const res = await authApi.changePassword({
        current_password: pwForm.current_password,
        new_password: pwForm.new_password,
      });
      setPwForm({ current_password: '', new_password: '', confirm_password: '' });
      toast.success(res.message);
    } catch (err) {
      setPwError(err.message || 'Could not update password.');
    } finally {
      setSavingPw(false);
    }
  }

  async function handleExport() {
    setExporting(true);
    try {
      const data = await authApi.exportMe();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `syllabussync-data-export.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success('Your data export has been downloaded.');
    } catch (err) {
      toast.error(err.message || 'Could not export your data.');
    } finally {
      setExporting(false);
    }
  }

  async function handleLogoutAll() {
    setLoggingOutAll(true);
    try {
      await logoutAll();
      toast.info('Signed out from all devices.');
      navigate('/login');
    } catch (err) {
      toast.error(err.message || 'Failed to revoke active sessions.');
    } finally {
      setLoggingOutAll(false);
    }
  }

  async function handleDeleteAccount() {
    setDeleteError('');
    if (!deletePassword) {
      setDeleteError('Please enter your password to confirm account deletion.');
      return;
    }
    setDeleting(true);
    try {
      await authApi.deleteMe({ password: deletePassword });
      clearSession();
      setDeleteOpen(false);
      toast.info('Your account has been deactivated and anonymized.');
      navigate('/');
    } catch (err) {
      setDeleteError(err.message || 'Could not delete account.');
    } finally {
      setDeleting(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-4xl space-y-6 px-4 py-10 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
              Settings
            </p>
            <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
              Account &amp; Profile
            </h1>
            <p className="mt-1 text-sm text-muted">
              Manage your personal details, security settings, and privacy controls.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="violet">
              <Shield className="h-3.5 w-3.5" aria-hidden="true" />
              {ROLE_LABELS[user?.role] || user?.role}
            </Badge>
            {user?.is_email_verified ? (
              <Badge variant="lime">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                Verified
              </Badge>
            ) : (
              <Badge variant="dashed">Email Unverified</Badge>
            )}
          </div>
        </div>

        {!user?.is_email_verified && (
          <Alert variant="info">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="inline-flex items-center gap-2">
                <Mail className="h-4 w-4 text-electric-soft" aria-hidden="true" />
                Verify <strong>{user?.email}</strong> to keep account recovery enabled.
              </span>
              <Button
                variant="outline"
                size="sm"
                loading={resending}
                onClick={handleResendVerification}
              >
                Resend Verification Email
              </Button>
            </div>
          </Alert>
        )}

        <Card>
          <h2 className="font-display text-lg font-bold text-ivory">Personal Information</h2>
          <p className="mt-1 text-xs text-muted">Signed in as {user?.email}</p>
          <form onSubmit={handleSaveProfile} className="mt-5 grid gap-4 sm:grid-cols-2">
            <Input
              id="profile-name"
              label="Full name"
              required
              value={profileForm.full_name}
              onChange={(e) => setProfileForm((p) => ({ ...p, full_name: e.target.value }))}
            />
            <Select
              id="profile-language"
              label="Preferred language"
              value={profileForm.preferred_language}
              onChange={(e) =>
                setProfileForm((p) => ({ ...p, preferred_language: e.target.value }))
              }
            >
              <option value="en">English</option>
              <option value="hi">Hindi</option>
              <option value="both">Both (English &amp; Hindi)</option>
            </Select>
            <div className="sm:col-span-2">
              <Input
                id="profile-avatar"
                label="Avatar URL (optional)"
                type="url"
                placeholder="https://..."
                value={profileForm.avatar_url}
                onChange={(e) => setProfileForm((p) => ({ ...p, avatar_url: e.target.value }))}
              />
            </div>
            <div className="flex justify-end sm:col-span-2">
              <Button type="submit" loading={savingProfile}>
                Save Changes
              </Button>
            </div>
          </form>
        </Card>

        <Card>
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-electric-soft" aria-hidden="true" />
            <h2 className="font-display text-lg font-bold text-ivory">Change Password</h2>
          </div>
          {pwError && (
            <Alert variant="error" className="mt-4">
              {pwError}
            </Alert>
          )}
          <form onSubmit={handleChangePassword} className="mt-5 grid gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <Input
                id="current-password"
                label="Current password"
                type="password"
                autoComplete="current-password"
                required
                value={pwForm.current_password}
                onChange={(e) => setPwForm((p) => ({ ...p, current_password: e.target.value }))}
              />
            </div>
            <Input
              id="new-password"
              label="New password"
              type="password"
              autoComplete="new-password"
              required
              value={pwForm.new_password}
              onChange={(e) => setPwForm((p) => ({ ...p, new_password: e.target.value }))}
            />
            <Input
              id="confirm-new-password"
              label="Confirm new password"
              type="password"
              autoComplete="new-password"
              required
              value={pwForm.confirm_password}
              onChange={(e) => setPwForm((p) => ({ ...p, confirm_password: e.target.value }))}
            />
            <div className="flex justify-end sm:col-span-2">
              <Button type="submit" variant="secondary" loading={savingPw}>
                Update Password
              </Button>
            </div>
          </form>
        </Card>

        <Card>
          <h2 className="font-display text-lg font-bold text-ivory">Privacy &amp; Sessions</h2>
          <p className="mt-1 text-sm text-muted">
            Export a JSON copy of your profile, study plans, bookmarks, and activity, or sign out
            across all devices.
          </p>
          <div className="mt-5 flex flex-wrap gap-3">
            <Button variant="outline" loading={exporting} onClick={handleExport}>
              <Download className="h-4 w-4" aria-hidden="true" />
              Export My Data (JSON)
            </Button>
            <Button variant="outline" loading={loggingOutAll} onClick={handleLogoutAll}>
              <LogOut className="h-4 w-4" aria-hidden="true" />
              Sign Out All Devices
            </Button>
          </div>
        </Card>

        <Card className="border-rose-400/35 bg-rose-950/15">
          <h2 className="font-display text-lg font-bold text-rose-200">Delete Account</h2>
          <p className="mt-1 text-sm text-muted">
            Deactivates your login and anonymizes your personal details. Shared academic records
            and immutable audit logs are preserved.
          </p>
          <div className="mt-4">
            <Button
              variant="danger"
              onClick={() => {
                setDeletePassword('');
                setDeleteError('');
                setDeleteOpen(true);
              }}
            >
              <Trash2 className="h-4 w-4" aria-hidden="true" />
              Delete My Account
            </Button>
          </div>
        </Card>

        <ConfirmDialog
          open={deleteOpen}
          onClose={() => setDeleteOpen(false)}
          onConfirm={handleDeleteAccount}
          title="Confirm Account Deletion"
          description="This action permanently anonymizes your email, name, and active sessions. Enter your current password to continue."
          confirmLabel="Deactivate & Anonymize"
          loading={deleting}
        >
          {deleteError && (
            <Alert variant="error" className="mb-3">
              {deleteError}
            </Alert>
          )}
          <Input
            id="delete-password-confirm"
            label="Current password"
            type="password"
            autoComplete="current-password"
            required
            value={deletePassword}
            onChange={(e) => setDeletePassword(e.target.value)}
          />
        </ConfirmDialog>
      </div>
    </PublicLayout>
  );
}
