import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  BookMarked,
  CheckCircle2,
  FileSearch,
  GitCompare,
  Globe2,
  HelpCircle,
  Layers,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { apiClient } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Badge } from '../components/ui/Feedback.jsx';

const FEATURES = [
  {
    icon: FileSearch,
    title: 'Evidence-Based Coverage',
    description:
      'Every topic is checked against actual transcripts, chapters, and verified syllabi — never blindly trusted from video titles.',
    accent: 'violet',
  },
  {
    icon: Layers,
    title: 'Multi-University Architecture',
    description:
      'Supports multiple universities, programmes, regulations, and syllabus versions, plus custom PDF uploads for unlisted colleges.',
    accent: 'lime',
  },
  {
    icon: Globe2,
    title: 'Hindi & English Support',
    description:
      'Discover lectures, playlists, notes, and textbooks tailored to your exact syllabus in English or Hindi.',
    accent: 'ivory',
  },
  {
    icon: BookMarked,
    title: 'Legitimate Textbooks Only',
    description:
      'Identifies textbooks explicitly named in your syllabus with official purchase, preview, and library links.',
    accent: 'violet',
  },
  {
    icon: ShieldCheck,
    title: 'Three Independent States',
    description:
      'AI coverage estimates, human verification status, and your personal study progress are stored and shown separately.',
    accent: 'lime',
  },
  {
    icon: HelpCircle,
    title: 'Honest Uncertainty',
    description:
      'When transcripts are unavailable, topics are marked Unknown / Not Verified — never falsely labeled missing or covered.',
    accent: 'ivory',
  },
];

const WORKFLOW_STEPS = [
  {
    num: '01',
    title: 'Select or Upload Syllabus',
    desc: 'Pick your university syllabus or upload a scanned / digital PDF (English + Hindi OCR).',
  },
  {
    num: '02',
    title: 'Discover & Compare',
    desc: 'Find free YouTube playlists, NPTEL/SWAYAM courses, and legal textbooks mapped to every topic.',
  },
  {
    num: '03',
    title: 'Verify Evidence & Plan',
    desc: 'Inspect transcript-backed coverage reports and build a personal week-by-week study schedule.',
  },
];

export function LandingPage() {
  const { isAuthenticated } = useAuth();
  const [apiStatus, setApiStatus] = useState('checking');

  useEffect(() => {
    let active = true;
    apiClient
      .get('/health/ready')
      .then((res) => {
        if (active) setApiStatus(res.data?.status === 'ready' ? 'ready' : 'degraded');
      })
      .catch(() => {
        if (active) setApiStatus('offline');
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <PublicLayout>
      {/* Hero Section */}
      <section className="relative overflow-hidden border-b border-line/60">
        <div className="pointer-events-none absolute inset-0 bg-subtle-grid opacity-70" aria-hidden="true" />
        <div
          className="pointer-events-none absolute -top-32 left-1/2 h-[420px] w-[780px] -translate-x-1/2 rounded-full bg-electric/15 blur-3xl"
          aria-hidden="true"
        />

        <div className="relative mx-auto max-w-7xl px-4 pb-20 pt-16 sm:px-6 sm:pb-24 sm:pt-24 lg:px-8">
          <div className="mx-auto max-w-4xl text-center">
            <div className="mb-6 flex flex-wrap items-center justify-center gap-2.5">
              <Badge variant="lime">
                <Sparkles className="h-3 w-3" aria-hidden="true" />
                100% Free for Students
              </Badge>
              <Badge variant={apiStatus === 'ready' ? 'violet' : 'dashed'}>
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    apiStatus === 'ready'
                      ? 'bg-lime'
                      : apiStatus === 'checking'
                        ? 'animate-pulse bg-electric'
                        : 'bg-rose-400'
                  }`}
                  aria-hidden="true"
                />
                {apiStatus === 'ready'
                  ? 'System Online'
                  : apiStatus === 'checking'
                    ? 'Checking status...'
                    : 'Service degraded'}
              </Badge>
            </div>

            <h1 className="font-display text-4xl font-extrabold tracking-tight text-ivory sm:text-6xl sm:leading-[1.08]">
              Your Syllabus. Your Resources.{' '}
              <span className="text-brand-gradient">Your Learning Path.</span>
            </h1>

            <p className="mx-auto mt-6 max-w-2xl text-base leading-relaxed text-muted sm:text-lg">
              Stop guessing whether a playlist matches your university exam. SyllabusSync checks
              actual learning content against your syllabus topics, surfaces what is missing or
              unverified, and turns it into a personalized roadmap.
            </p>

            <div className="mt-9 flex flex-wrap items-center justify-center gap-3">
              {isAuthenticated ? (
                <>
                  <Link to="/dashboard">
                    <Button size="lg">
                      Open Student Dashboard
                      <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </Button>
                  </Link>
                  <Link to="/compare">
                    <Button variant="outline" size="lg">
                      <GitCompare className="h-4 w-4" aria-hidden="true" />
                      Compare Playlists
                    </Button>
                  </Link>
                </>
              ) : (
                <>
                  <Link to="/register">
                    <Button size="lg">
                      Get Started Free
                      <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </Button>
                  </Link>
                  <Link to="/universities">
                    <Button variant="outline" size="lg">
                      Explore Universities
                    </Button>
                  </Link>
                </>
              )}
            </div>
          </div>

          {/* 3-Step Workflow Strip */}
          <div className="mx-auto mt-16 grid max-w-5xl gap-4 md:grid-cols-3">
            {WORKFLOW_STEPS.map((step) => (
              <div
                key={step.num}
                className="rounded-2xl border border-line bg-surface/80 p-5 backdrop-blur-sm"
              >
                <span className="font-mono text-xs font-semibold text-lime">{step.num}</span>
                <h2 className="mt-2 text-sm font-semibold text-ivory">{step.title}</h2>
                <p className="mt-1.5 text-xs leading-relaxed text-muted">{step.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Feature Grid */}
      <section className="mx-auto max-w-7xl px-4 py-20 sm:px-6 lg:px-8">
        <div className="mb-10 max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
            Built for Exam Clarity
          </p>
          <h2 className="mt-2 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
            Everything students need to study with verified coverage
          </h2>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, description, accent }) => {
            const iconBox =
              accent === 'lime'
                ? 'border-lime/30 bg-lime/10 text-lime'
                : accent === 'ivory'
                  ? 'border-ivory/25 bg-ivory/10 text-ivory'
                  : 'border-electric/35 bg-electric/15 text-electric-soft';
            return (
              <Card key={title} interactive className="flex flex-col">
                <div
                  className={`mb-4 inline-flex h-11 w-11 items-center justify-center rounded-xl border ${iconBox}`}
                >
                  <Icon className="h-5 w-5" aria-hidden="true" />
                </div>
                <h3 className="text-base font-semibold text-ivory">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted">{description}</p>
              </Card>
            );
          })}
        </div>

        {/* Coverage Transparency Showcase */}
        <Card className="mt-14 border-electric/30 bg-gradient-to-br from-card via-surface to-card p-7 sm:p-8">
          <div className="flex flex-col items-start justify-between gap-6 lg:flex-row lg:items-center">
            <div className="max-w-xl">
              <p className="text-xs font-semibold uppercase tracking-widest text-lime">
                Evidence Transparency
              </p>
              <h2 className="mt-1.5 font-display text-xl font-bold text-ivory sm:text-2xl">
                Four distinct coverage states — zero guesswork
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-muted">
                Lack of transcript evidence never gets misrepresented as missing content. Every
                classification keeps AI analysis, human verification, and your study progress
                strictly independent.
              </p>
            </div>
            <div className="flex flex-wrap gap-2.5">
              <Badge variant="lime" className="px-3 py-1.5">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                Fully Covered
              </Badge>
              <Badge variant="violet" className="px-3 py-1.5">
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                Partially Covered
              </Badge>
              <Badge variant="danger" className="px-3 py-1.5">
                <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                Missing
              </Badge>
              <Badge variant="dashed" className="px-3 py-1.5">
                <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
                Unknown / Not Verified
              </Badge>
            </div>
          </div>
        </Card>
      </section>
    </PublicLayout>
  );
}
