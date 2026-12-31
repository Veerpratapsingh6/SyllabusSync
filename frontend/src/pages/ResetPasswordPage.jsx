import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { authApi } from '../api/authApi.js';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert } from '../components/ui/Feedback.jsx';
import { Input } from '../components/ui/FormControls.jsx';

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get('token') || '');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setMessage('');
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await authApi.resetPassword({ token, new_password: newPassword });
      setMessage(res.message);
    } catch (err) {
      setError(err.message || 'Reset link is invalid or expired.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-md px-4 py-16">
        <Card className="border-line-strong p-7 sm:p-8">
          <h1 className="font-display text-xl font-bold text-[#111111]">Choose a new password</h1>
          <p className="mt-1.5 text-sm text-muted">
            Your active sessions will be signed out once your password is reset.
          </p>
          {error && (
            <Alert variant="error" className="mt-4">
              {error}
            </Alert>
          )}
          {message && (
            <Alert variant="success" className="mt-4">
              {message}{' '}
              <Link to="/login" className="font-semibold text-[#111111] underline">
                Sign in now
              </Link>
            </Alert>
          )}
          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <Input
              id="reset-token"
              label="Reset token"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
            <Input
              id="reset-password"
              label="New password"
              type="password"
              autoComplete="new-password"
              required
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
            />
            <Input
              id="reset-confirm"
              label="Confirm new password"
              type="password"
              autoComplete="new-password"
              required
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
            />
            <Button type="submit" className="w-full" size="lg" loading={submitting}>
              Update Password
            </Button>
          </form>
        </Card>
      </div>
    </PublicLayout>
  );
}
