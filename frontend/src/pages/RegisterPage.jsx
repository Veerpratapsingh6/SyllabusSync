import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Check, Circle, Sparkles } from 'lucide-react';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert } from '../components/ui/Feedback.jsx';
import { Input, Select } from '../components/ui/FormControls.jsx';

const PASSWORD_RULES = [
  { id: 'len', label: 'At least 8 characters', test: (p) => p.length >= 8 },
  { id: 'upper', label: 'One uppercase letter', test: (p) => /[A-Z]/.test(p) },
  { id: 'lower', label: 'One lowercase letter', test: (p) => /[a-z]/.test(p) },
  { id: 'digit', label: 'One number', test: (p) => /\d/.test(p) },
  { id: 'symbol', label: 'One special character', test: (p) => /[^A-Za-z0-9]/.test(p) },
];

export function RegisterPage() {
  const { register } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    confirm_password: '',
    preferred_language: 'en',
  });
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  function updateField(field, value) {
    setForm((prev) => ({ ...prev, [field]: value }));
    setError('');
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');

    if (form.password !== form.confirm_password) {
      setError('Passwords do not match.');
      return;
    }
    const failedRule = PASSWORD_RULES.find((r) => !r.test(form.password));
    if (failedRule) {
      setError(`Password requirement not met: ${failedRule.label}.`);
      return;
    }

    setSubmitting(true);
    try {
      await register({
        full_name: form.full_name,
        email: form.email,
        password: form.password,
        preferred_language: form.preferred_language,
      });
      toast.success('Account created! Check your email to verify your address.');
      navigate('/profile');
    } catch (err) {
      setError(err.message || 'Unable to create account. Please try again.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto flex max-w-md flex-col justify-center px-4 py-12 sm:py-16">
        <Card className="border-line-strong p-7 sm:p-8">
          <div className="mb-6 flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#E5E5E5] bg-[#F5F5F5] text-[#111111]">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <h1 className="font-display text-xl font-bold text-[#111111]">Create account</h1>
              <p className="text-xs text-muted">100% free across every university</p>
            </div>
          </div>

          {error && (
            <Alert variant="error" className="mb-5">
              {error}
            </Alert>
          )}

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <Input
              id="full_name"
              label="Full name"
              autoComplete="name"
              required
              value={form.full_name}
              onChange={(e) => updateField('full_name', e.target.value)}
              placeholder="Aarav Sharma"
            />
            <Input
              id="email"
              label="Email address"
              type="email"
              autoComplete="email"
              required
              value={form.email}
              onChange={(e) => updateField('email', e.target.value)}
              placeholder="you@university.edu"
            />
            <Select
              id="preferred_language"
              label="Preferred learning language"
              value={form.preferred_language}
              onChange={(e) => updateField('preferred_language', e.target.value)}
            >
              <option value="en">English</option>
              <option value="hi">Hindi</option>
              <option value="both">Both (English &amp; Hindi)</option>
            </Select>
            <Input
              id="password"
              label="Password"
              type="password"
              autoComplete="new-password"
              required
              value={form.password}
              onChange={(e) => updateField('password', e.target.value)}
              placeholder="Create a strong password"
            />

            <ul className="grid grid-cols-1 gap-1.5 rounded-xl border border-line bg-surface p-3.5 text-xs sm:grid-cols-2">
              {PASSWORD_RULES.map((rule) => {
                const passed = rule.test(form.password);
                return (
                  <li
                    key={rule.id}
                    className={`flex items-center gap-1.5 transition-colors ${passed ? 'text-[#111111]' : 'text-muted'}`}
                  >
                    {passed ? (
                      <Check className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    ) : (
                      <Circle className="h-3 w-3 shrink-0" aria-hidden="true" />
                    )}
                    {rule.label}
                  </li>
                );
              })}
            </ul>

            <Input
              id="confirm_password"
              label="Confirm password"
              type="password"
              autoComplete="new-password"
              required
              value={form.confirm_password}
              onChange={(e) => updateField('confirm_password', e.target.value)}
              placeholder="Repeat your password"
            />

            <Button type="submit" className="w-full" size="lg" loading={submitting}>
              Create Free Account
            </Button>
          </form>

          <p className="mt-6 border-t border-line pt-5 text-center text-sm text-muted">
            Already have an account?{' '}
            <Link to="/login" className="font-semibold text-[#444444] hover:underline">
              Sign in
            </Link>
          </p>
        </Card>
      </div>
    </PublicLayout>
  );
}
