import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { authApi } from '../api/authApi.js';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert } from '../components/ui/Feedback.jsx';

export function VerifyEmailPage() {
  const [params] = useSearchParams();
  const token = params.get('token');
  const [status, setStatus] = useState(token ? 'verifying' : 'missing');
  const [message, setMessage] = useState('');

  useEffect(() => {
    if (!token) return;
    let active = true;
    authApi
      .verifyEmail({ token })
      .then((res) => {
        if (active) {
          setStatus('success');
          setMessage(res.message);
        }
      })
      .catch((err) => {
        if (active) {
          setStatus('error');
          setMessage(err.message || 'Verification link is invalid or expired.');
        }
      });
    return () => {
      active = false;
    };
  }, [token]);

  return (
    <PublicLayout>
      <div className="mx-auto max-w-md px-4 py-16">
        <Card className="border-line-strong p-7 text-center sm:p-8">
          <h1 className="font-display text-xl font-bold text-[#111111]">Email Verification</h1>
          <div className="mt-5 text-left">
            {status === 'verifying' && <Alert variant="info">Verifying your email address...</Alert>}
            {status === 'success' && <Alert variant="success">{message}</Alert>}
            {status === 'error' && <Alert variant="error">{message}</Alert>}
            {status === 'missing' && (
              <Alert variant="error">No verification token was found in the URL.</Alert>
            )}
          </div>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link to="/profile">
              <Button>Go to Profile</Button>
            </Link>
            <Link to="/login">
              <Button variant="outline">Sign In</Button>
            </Link>
          </div>
        </Card>
      </div>
    </PublicLayout>
  );
}
