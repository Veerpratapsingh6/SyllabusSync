import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookMarked,
  FileSearch,
  Globe2,
  Layers,
  ShieldCheck,
  Sparkles,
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
      'Every topic is evaluated against inspectable transcripts and syllabus content — never guessed from video titles.',
  },
  {
    icon: Layers,
    title: 'Subject-Wise Learning Paths',
    description:
      'Select your subjects once and get matched primary playlists, supplementary videos, and topic-level mappings.',
  },
  {
    icon: Globe2,
    title: 'English & Hindi Support',
    description:
      'Discover lectures, explanations, and practice questions aligned with your preferred language.',
  },
  {
    icon: BookMarked,
    title: 'Legitimate Textbooks Only',
    description:
      'Find syllabus-relevant standard textbooks with official preview and open catalog links.',
  },
  {
    icon: ShieldCheck,
    title: 'Three Independent States',
    description:
      'AI coverage, human verification, and your personal progress are stored and displayed separately.',
  },
  {
    icon: Sparkles,
    title: 'AI Study Assistant & Practice',
    description:
      'Generate on-demand notes, summaries, and server-graded MCQs without inflating topic completion.',
  },
];

const WORKFLOW_STEPS = [
  {
    num: '01',
    title: 'Upload Your Syllabus',
    desc: 'Upload a digital or scanned college syllabus PDF (English + Hindi OCR supported).',
  },
  {
    num: '02',
    title: 'Select Subjects',
    desc: 'Review extracted units and topics, pick your subjects, and choose a preferred language.',
  },
  {
    num: '03',
    title: 'Study With Verified Paths',
    desc: 'Open curated playlists, inspect coverage evidence, practice MCQs, and track progress.',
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
      <section className="border-b border-[#E5E5E5] bg-white">
        <div className="mx-auto max-w-6xl px-4 pb-20 pt-20 sm:px-6 sm:pb-24 sm:pt-28 lg:px-8">
          <div className="mx-auto max-w-3xl text-center">
            {apiStatus === 'ready' && (
              <p className="mb-5 text-xs font-medium uppercase tracking-[0.18em] text-[#666666]">
                Free for Students
              </p>
            )}

            <h1 className="font-display text-4xl font-bold tracking-tight text-[#111111] sm:text-6xl sm:leading-[1.06]">
              Your Syllabus. Your Resources. Your Learning Path.
            </h1>

            <p className="mx-auto mt-6 max-w-2xl text-base leading-relaxed text-[#666666] sm:text-lg">
              Upload your syllabus PDF once. SyllabusSync extracts your subjects, matches the best
              free learning resources, verifies what is actually covered, and organizes your study
              plan.
            </p>

            <div className="mt-10 flex flex-wrap items-center justify-center gap-3">
              {isAuthenticated ? (
                <>
                  <Link to="/dashboard">
                    <Button size="lg">
                      Open Dashboard
                      <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </Button>
                  </Link>
                  <Link to="/syllabi">
                    <Button variant="outline" size="lg">
                      Upload Syllabus
                    </Button>
                  </Link>
                </>
              ) : (
                <>
                  <Link to="/register">
                    <Button size="lg">
                      Get Started
                      <ArrowRight className="h-4 w-4" aria-hidden="true" />
                    </Button>
                  </Link>
                  <Link to="/login">
                    <Button variant="outline" size="lg">
                      Sign In
                    </Button>
                  </Link>
                </>
              )}
            </div>
          </div>

          {/* 3-Step Workflow Strip */}
          <div className="mx-auto mt-20 grid max-w-5xl gap-4 md:grid-cols-3">
            {WORKFLOW_STEPS.map((step) => (
              <div
                key={step.num}
                className="rounded-xl border border-[#E5E5E5] bg-[#F7F7F7] p-6 transition-colors duration-150 hover:border-[#CCCCCC]"
              >
                <span className="font-mono text-xs text-[#999999]">{step.num}</span>
                <h2 className="mt-2.5 text-sm font-semibold text-[#111111]">{step.title}</h2>
                <p className="mt-1.5 text-xs leading-relaxed text-[#666666]">{step.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Feature Grid */}
      <section className="mx-auto max-w-6xl px-4 py-20 sm:px-6 lg:px-8">
        <div className="mb-12 max-w-2xl">
          <p className="text-xs font-medium uppercase tracking-[0.18em] text-[#666666]">
            How It Helps
          </p>
          <h2 className="mt-2 font-display text-2xl font-bold tracking-tight text-[#111111] sm:text-3xl">
            Focused tools built around your actual syllabus
          </h2>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, description }) => (
            <Card key={title} interactive className="flex flex-col">
              <Icon className="mb-4 h-5 w-5 text-[#111111]" aria-hidden="true" />
              <h3 className="text-base font-semibold text-[#111111]">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-[#666666]">{description}</p>
            </Card>
          ))}
        </div>

        {/* Coverage States */}
        <Card className="mt-14 bg-[#F7F7F7] p-7 sm:p-8">
          <div className="flex flex-col items-start justify-between gap-6 lg:flex-row lg:items-center">
            <div className="max-w-xl">
              <p className="text-xs font-medium uppercase tracking-[0.18em] text-[#666666]">
                Honest Coverage Reporting
              </p>
              <h2 className="mt-1.5 font-display text-xl font-bold text-[#111111] sm:text-2xl">
                Four distinct coverage states
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-[#666666]">
                When transcripts are unavailable, topics remain Unknown / Not Verified instead of
                being guessed as missing or covered.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Badge variant="lime" className="px-3 py-1.5">
                Fully Covered
              </Badge>
              <Badge variant="warning" className="px-3 py-1.5">
                Partially Covered
              </Badge>
              <Badge variant="danger" className="px-3 py-1.5">
                Missing
              </Badge>
              <Badge variant="dashed" className="px-3 py-1.5">
                Unknown / Not Verified
              </Badge>
            </div>
          </div>
        </Card>
      </section>
    </PublicLayout>
  );
}
