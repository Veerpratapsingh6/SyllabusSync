import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Building2, CheckCircle2, Search } from 'lucide-react';
import { academicApi } from '../api/academicApi.js';
import { useAuth } from '../context/AuthContext.jsx';
import { useToast } from '../context/ToastContext.jsx';
import { PublicLayout } from '../layouts/PublicLayout.jsx';
import { Button } from '../components/ui/Button.jsx';
import { Card } from '../components/ui/Card.jsx';
import { Alert, Badge, Skeleton } from '../components/ui/Feedback.jsx';
import { Input, Select } from '../components/ui/FormControls.jsx';

export function UniversitySelectionPage() {
  const { isAuthenticated, user, refreshUser } = useAuth();
  const toast = useToast();

  const [query, setQuery] = useState('');
  const [universities, setUniversities] = useState([]);
  const [loadingUnivs, setLoadingUnivs] = useState(true);
  const [error, setError] = useState('');

  const [selectedUniv, setSelectedUniv] = useState('');
  const [programmes, setProgrammes] = useState([]);
  const [selectedProg, setSelectedProg] = useState('');
  const [departments, setDepartments] = useState([]);
  const [selectedDept, setSelectedDept] = useState('');
  const [regulations, setRegulations] = useState([]);
  const [selectedReg, setSelectedReg] = useState('');
  const [versions, setVersions] = useState([]);
  const [selectedVer, setSelectedVer] = useState('');
  const [semesters, setSemesters] = useState([]);
  const [selectedSem, setSelectedSem] = useState('');
  const [subjects, setSubjects] = useState([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    setLoadingUnivs(true);
    setError('');
    const timer = window.setTimeout(() => {
      academicApi
        .listUniversities({ q: query.trim() || undefined, page_size: 50 })
        .then((res) => {
          if (active) setUniversities(res.items || []);
        })
        .catch((err) => {
          if (active) setError(err.message || 'Could not load universities.');
        })
        .finally(() => {
          if (active) setLoadingUnivs(false);
        });
    }, 200);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [query]);

  useEffect(() => {
    setProgrammes([]);
    setSelectedProg('');
    setDepartments([]);
    setSelectedDept('');
    setRegulations([]);
    setSelectedReg('');
    setVersions([]);
    setSelectedVer('');
    setSemesters([]);
    setSelectedSem('');
    setSubjects([]);
    if (!selectedUniv) return;
    academicApi.listProgrammes(selectedUniv).then(setProgrammes).catch(() => {});
  }, [selectedUniv]);

  useEffect(() => {
    setDepartments([]);
    setSelectedDept('');
    setRegulations([]);
    setSelectedReg('');
    setVersions([]);
    setSelectedVer('');
    setSemesters([]);
    setSelectedSem('');
    setSubjects([]);
    if (!selectedProg || !selectedUniv) return;
    academicApi.listDepartments(selectedProg, selectedUniv).then(setDepartments).catch(() => {});
    academicApi
      .listRegulations({ university_id: selectedUniv, programme_id: selectedProg })
      .then(setRegulations)
      .catch(() => {});
  }, [selectedProg, selectedUniv]);

  useEffect(() => {
    if (!selectedProg || !selectedUniv) return;
    academicApi
      .listRegulations({
        university_id: selectedUniv,
        programme_id: selectedProg,
        department_id: selectedDept || undefined,
      })
      .then(setRegulations)
      .catch(() => {});
    setSelectedReg('');
  }, [selectedDept, selectedProg, selectedUniv]);

  useEffect(() => {
    setVersions([]);
    setSelectedVer('');
    setSemesters([]);
    setSelectedSem('');
    setSubjects([]);
    if (!selectedReg) return;
    academicApi
      .listSyllabusVersions({ academic_regulation_id: selectedReg })
      .then(setVersions)
      .catch(() => {});
  }, [selectedReg]);

  useEffect(() => {
    setSemesters([]);
    setSelectedSem('');
    setSubjects([]);
    if (!selectedVer) return;
    academicApi.listSemesters(selectedVer).then(setSemesters).catch(() => {});
  }, [selectedVer]);

  useEffect(() => {
    setSubjects([]);
    if (!selectedSem) return;
    academicApi.listSubjects(selectedSem).then(setSubjects).catch(() => {});
  }, [selectedSem]);

  async function handleSaveSelection() {
    if (!isAuthenticated) {
      toast.info('Sign in to save your university selection.');
      return;
    }
    setSaving(true);
    try {
      await academicApi.saveAcademicProfile({
        university_id: selectedUniv || null,
        programme_id: selectedProg || null,
        department_id: selectedDept || null,
        academic_regulation_id: selectedReg || null,
        syllabus_version_id: selectedVer || null,
        current_semester_id: selectedSem || null,
      });
      await refreshUser();
      toast.success('Academic selection saved to your profile.');
    } catch (err) {
      toast.error(err.message || 'Could not save academic profile.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <PublicLayout>
      <div className="mx-auto max-w-7xl space-y-6 px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
              Academic Catalog
            </p>
            <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
              University &amp; Syllabus Explorer
            </h1>
            <p className="mt-1 text-sm text-muted">
              Select your university, programme, regulation, syllabus version, and semester to
              browse subjects and topics.
            </p>
          </div>
          {user?.academic_profile?.university_id && (
            <Badge variant="lime">
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              Profile Configured
            </Badge>
          )}
        </div>

        {error && <Alert variant="error">{error}</Alert>}

        <Card>
          <div className="relative mb-6 max-w-md">
            <Search
              className="pointer-events-none absolute left-3.5 top-[34px] h-4 w-4 text-muted"
              aria-hidden="true"
            />
            <Input
              id="univ-search"
              label="Search universities"
              placeholder="Filter by name, abbreviation, or city..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="pl-10"
            />
          </div>

          {loadingUnivs ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Skeleton className="h-24" />
              <Skeleton className="h-24" />
              <Skeleton className="h-24" />
            </div>
          ) : universities.length === 0 ? (
            <Alert variant="info">
              No universities match your search yet. Administrators can add universities dynamically
              from the Admin Console, or you can upload your own syllabus PDF directly on the{' '}
              <Link to="/syllabi" className="font-semibold text-lime underline">
                Syllabus Upload
              </Link>{' '}
              page.
            </Alert>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {universities.map((u) => {
                const active = selectedUniv === u.id;
                return (
                  <button
                    key={u.id}
                    type="button"
                    onClick={() => setSelectedUniv(u.id)}
                    className={`rounded-2xl border p-4 text-left transition-all duration-150 ${
                      active
                        ? 'border-electric bg-electric/15 shadow-glow-violet'
                        : 'border-line bg-surface hover:border-electric/45 hover:bg-elevated/60'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span
                        className={`inline-flex h-9 w-9 items-center justify-center rounded-xl border ${
                          active
                            ? 'border-electric/50 bg-electric text-obsidian'
                            : 'border-line-strong bg-card text-electric-soft'
                        }`}
                      >
                        <Building2 className="h-4 w-4" aria-hidden="true" />
                      </span>
                      {u.is_verified && <Badge variant="lime">Verified</Badge>}
                    </div>
                    <p className="mt-3.5 text-sm font-semibold text-ivory">{u.name}</p>
                    <p className="mt-0.5 text-xs text-muted">
                      {[u.short_name, u.city, u.state, u.country].filter(Boolean).join(' • ')}
                    </p>
                  </button>
                );
              })}
            </div>
          )}
        </Card>

        {selectedUniv && (
          <Card className="border-electric/30">
            <h2 className="font-display text-lg font-bold text-ivory">
              Academic Hierarchy Selection
            </h2>
            <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Select
                id="sel-prog"
                label="Programme"
                value={selectedProg}
                onChange={(e) => setSelectedProg(e.target.value)}
              >
                <option value="">Select programme...</option>
                {programmes.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.code})
                  </option>
                ))}
              </Select>

              <Select
                id="sel-dept"
                label="Department (optional)"
                value={selectedDept}
                onChange={(e) => setSelectedDept(e.target.value)}
                disabled={!selectedProg}
              >
                <option value="">All / Shared departments</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} ({d.code})
                  </option>
                ))}
              </Select>

              <Select
                id="sel-reg"
                label="Academic Regulation"
                value={selectedReg}
                onChange={(e) => setSelectedReg(e.target.value)}
                disabled={!selectedProg}
              >
                <option value="">Select regulation...</option>
                {regulations.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} ({r.effective_from_year})
                  </option>
                ))}
              </Select>

              <Select
                id="sel-ver"
                label="Syllabus Version"
                value={selectedVer}
                onChange={(e) => setSelectedVer(e.target.value)}
                disabled={!selectedReg}
              >
                <option value="">Select syllabus version...</option>
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.version_label}
                    {v.effective_year ? ` (${v.effective_year})` : ''}
                  </option>
                ))}
              </Select>

              <Select
                id="sel-sem"
                label="Semester"
                value={selectedSem}
                onChange={(e) => setSelectedSem(e.target.value)}
                disabled={!selectedVer}
              >
                <option value="">Select semester...</option>
                {semesters.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </Select>
            </div>

            {isAuthenticated && (
              <div className="mt-5 flex justify-end border-t border-line pt-4">
                <Button onClick={handleSaveSelection} loading={saving} disabled={!selectedUniv}>
                  Save Academic Selection
                </Button>
              </div>
            )}
          </Card>
        )}

        {selectedSem && (
          <Card>
            <h2 className="font-display text-lg font-bold text-ivory">Subjects</h2>
            {subjects.length === 0 ? (
              <p className="mt-3 text-sm text-muted">
                No active subjects are published in this semester yet.
              </p>
            ) : (
              <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {subjects.map((subj) => (
                  <Link
                    key={subj.id}
                    to={`/subjects/${subj.id}`}
                    className="group rounded-2xl border border-line bg-surface p-4 transition-all hover:border-electric/60 hover:bg-elevated/60"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Badge variant="violet">{subj.code}</Badge>
                      <span className="text-xs text-muted">{subj.credits} credits</span>
                    </div>
                    <h3 className="mt-3 text-sm font-semibold text-ivory group-hover:text-electric-soft">
                      {subj.title}
                    </h3>
                    <div className="mt-3 flex items-center justify-between text-xs text-muted">
                      <span className="capitalize">{subj.subject_type}</span>
                      <span className="inline-flex items-center gap-1 font-medium text-lime">
                        View units
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </Card>
        )}
      </div>
    </PublicLayout>
  );
}
