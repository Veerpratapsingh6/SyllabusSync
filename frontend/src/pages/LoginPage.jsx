import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { BookOpen } from 'lucide-react';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert } from '../components/ui/Feedback.jsx';
import { Input } from '../components/ui/FormControls.jsx';

export function LoginPage() {
  const { login } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const destination = location.state?.from || '/dashboard';

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await login({ email, password });
      toast.success('Welcome back!');
      navigate(destination, { replace: true });
    } catch (err) {
      setError(err.message || 'Unable to sign in. Please check your credentials.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto flex max-w-md flex-col justify-center px-4 py-14 sm:py-20">
        <Card className="border-line-strong p-7 sm:p-8">
          <div className="mb-6 flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-electric/15 text-electric-soft ring-1 ring-inset ring-electric/35">
              <BookOpen className="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <h1 className="font-display text-xl font-bold text-ivory">Sign in</h1>
              <p className="text-xs text-muted">Continue to SyllabusSync</p>
            </div>
          </div>

          {error && (
            <Alert variant="error" className="mb-5">
              {error}
            </Alert>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <Input
              id="login-email"
              label="Email address"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@university.edu"
            />
            <Input
              id="login-password"
              label="Password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
            />

            <div className="flex justify-end">
              <Link
                to="/forgot-password"
                className="text-xs font-medium text-electric-soft hover:text-ivory hover:underline"
              >
                Forgot password?
              </Link>
            </div>

            <Button type="submit" className="w-full" size="lg" loading={submitting}>
              Sign In
            </Button>
          </form>

          <p className="mt-6 border-t border-line pt-5 text-center text-sm text-muted">
            New to SyllabusSync?{' '}
            <Link to="/register" className="font-semibold text-lime hover:underline">
              Create a free account
            </Link>
          </p>
        </Card>
      </div>
    </PublicLayout>
  );
}
