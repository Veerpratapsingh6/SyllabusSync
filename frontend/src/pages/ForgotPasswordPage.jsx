import { useState } from 'react';
import { Link } from 'react-router-dom';
import { authApi } from '../api/authApi.js';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert } from '../components/ui/Feedback.jsx';
import { Input } from '../components/ui/FormControls.jsx';

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setMessage('');
    setSubmitting(true);
    try {
      const res = await authApi.forgotPassword({ email });
      setMessage(res.message);
    } catch (err) {
      setError(err.message || 'Could not process request.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-md px-4 py-16">
        <Card className="border-line-strong p-7 sm:p-8">
          <h1 className="font-display text-xl font-bold text-ivory">Reset your password</h1>
          <p className="mt-1.5 text-sm text-muted">
            Enter your account email and we will send a one-time reset link if it exists.
          </p>
          {error && (
            <Alert variant="error" className="mt-4">
              {error}
            </Alert>
          )}
          {message && (
            <Alert variant="success" className="mt-4">
              {message}
            </Alert>
          )}
          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <Input
              id="forgot-email"
              label="Email address"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            <Button type="submit" className="w-full" size="lg" loading={submitting}>
              Send Reset Link
            </Button>
          </form>
          <p className="mt-5 text-center text-sm text-muted">
            <Link to="/login" className="font-medium text-electric-soft hover:underline">
              Back to sign in
            </Link>
          </p>
        </Card>
      </div>
    </PublicLayout>
  );
}
