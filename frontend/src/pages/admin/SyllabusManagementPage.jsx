import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, Copy, XCircle } from 'lucide-react';
import { academicApi } from '../../api/academicApi.js';
import { adminApi } from '../../api/adminApi.js';
import { useToast } from '../../context/ToastContext.jsx';
import { AdminLayout } from '../../layouts/AdminLayout.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Card } from '../../components/ui/Card.jsx';
import { Badge } from '../../components/ui/Feedback.jsx';
import { Input, Select } from '../../components/ui/FormControls.jsx';
import { ConfirmDialog } from '../../components/ui/Modal.jsx';

export function SyllabusManagementPage() {
  const toast = useToast();

  const [universities, setUniversities] = useState([]);
  const [selectedUniv, setSelectedUniv] = useState('');
  const [programmes, setProgrammes] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [regulations, setRegulations] = useState([]);
  const [versions, setVersions] = useState([]);
  const [selectedVersion, setSelectedVersion] = useState('');
  const [tree, setTree] = useState(null);

  const [regForm, setRegForm] = useState({
    programme_id: '',
    department_id: '',
    name: '',
    effective_from_year: String(new Date().getFullYear()),
  });
  const [verForm, setVerForm] = useState({
    academic_regulation_id: '',
    version_label: '',
    effective_year: String(new Date().getFullYear()),
  });
  const [semForm, setSemForm] = useState({ semester_number: '1', label: 'Semester 1' });
  const [subjForm, setSubjForm] = useState({
    semester_id: '',
    code: '',
    title: '',
    credits: '4',
    subject_type: 'core',
  });
  const [cloneTarget, setCloneTarget] = useState(null);
  const [cloneLabel, setCloneLabel] = useState('');
  const [busy, setBusy] = useState(false);

  const loadVersions = useCallback(async () => {
    const list = await adminApi.listSyllabusVersions({ include_archived: true });
    setVersions(list);
  }, []);

  useEffect(() => {
    adminApi
      .listUniversities({ include_archived: false, page_size: 100 })
      .then((res) => setUniversities(res.items || []))
      .catch(() => {});
    loadVersions().catch(() => {});
  }, [loadVersions]);

  useEffect(() => {
    if (!selectedUniv) {
      setProgrammes([]);
      setDepartments([]);
      setRegulations([]);
      return;
    }
    Promise.all([
      adminApi.listProgrammes({ university_id: selectedUniv, include_archived: false }),
      adminApi.listDepartments({ university_id: selectedUniv, include_archived: false }),
      adminApi.listRegulations({ university_id: selectedUniv, include_archived: false }),
    ])
      .then(([p, d, r]) => {
        setProgrammes(p);
        setDepartments(d);
        setRegulations(r);
      })
      .catch(() => {});
  }, [selectedUniv]);

  const loadTree = useCallback(async (versionId) => {
    if (!versionId) {
      setTree(null);
      return;
    }
    try {
      const data = await academicApi.getSyllabusVersion(versionId);
      setTree(data);
    } catch {
      setTree(null);
    }
  }, []);

  useEffect(() => {
    loadTree(selectedVersion);
  }, [selectedVersion, loadTree]);

  async function handleCreateRegulation(e) {
    e.preventDefault();
    if (!selectedUniv || !regForm.programme_id) return;
    setBusy(true);
    try {
      await adminApi.createRegulation({
        university_id: selectedUniv,
        programme_id: regForm.programme_id,
        department_id: regForm.department_id || null,
        name: regForm.name,
        effective_from_year: Number(regForm.effective_from_year),
      });
      toast.success('Academic regulation created.');
      setRegForm((p) => ({ ...p, name: '' }));
      const regs = await adminApi.listRegulations({
        university_id: selectedUniv,
        include_archived: false,
      });
      setRegulations(regs);
    } catch (err) {
      toast.error(err.message || 'Could not create academic regulation.');
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateVersion(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const created = await adminApi.createSyllabusVersion({
        academic_regulation_id: verForm.academic_regulation_id || null,
        visibility: 'public_official',
        version_label: verForm.version_label,
        effective_year: Number(verForm.effective_year),
      });
      toast.success(`Syllabus version ${created.version_label} created.`);
      setVerForm((p) => ({ ...p, version_label: '' }));
      await loadVersions();
      setSelectedVersion(created.id);
    } catch (err) {
      toast.error(err.message || 'Could not create syllabus version.');
    } finally {
      setBusy(false);
    }
  }

  async function handleApprove(id) {
    try {
      await adminApi.approveSyllabusVersion(id, { supersede_previous: true });
      toast.success('Syllabus version approved.');
      await loadVersions();
    } catch (err) {
      toast.error(err.message || 'Approval failed.');
    }
  }

  async function handleReject(id) {
    try {
      await adminApi.rejectSyllabusVersion(id);
      toast.info('Syllabus version rejected.');
      await loadVersions();
    } catch (err) {
      toast.error(err.message || 'Rejection failed.');
    }
  }

  async function handleConfirmClone() {
    if (!cloneTarget || !cloneLabel.trim()) return;
    setBusy(true);
    try {
      const cloned = await adminApi.cloneSyllabusRevision(cloneTarget.id, {
        version_label: cloneLabel.trim(),
        clone_structure: true,
      });
      toast.success(`Created revision ${cloned.version_label} preserving original history.`);
      setCloneTarget(null);
      setCloneLabel('');
      await loadVersions();
      setSelectedVersion(cloned.id);
    } catch (err) {
      toast.error(err.message || 'Clone failed.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAddSemester(e) {
    e.preventDefault();
    if (!selectedVersion) return;
    setBusy(true);
    try {
      await adminApi.createSemester({
        syllabus_version_id: selectedVersion,
        semester_number: Number(semForm.semester_number),
        label: semForm.label,
      });
      toast.success('Semester added.');
      await loadTree(selectedVersion);
    } catch (err) {
      toast.error(err.message || 'Could not add semester.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAddSubject(e) {
    e.preventDefault();
    if (!subjForm.semester_id) return;
    setBusy(true);
    try {
      await adminApi.createSubject({
        semester_id: subjForm.semester_id,
        code: subjForm.code,
        title: subjForm.title,
        credits: Number(subjForm.credits),
        subject_type: subjForm.subject_type,
      });
      toast.success('Subject added.');
      setSubjForm((p) => ({ ...p, code: '', title: '' }));
      await loadTree(selectedVersion);
    } catch (err) {
      toast.error(err.message || 'Could not add subject.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-lime">
            Version Control
          </p>
          <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
            Syllabus &amp; Version Management
          </h1>
          <p className="mt-1 text-sm text-muted">
            Create academic regulations, versioned syllabi, clone revisions without overwriting
            history, approve releases, and add semesters and subjects.
          </p>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <h2 className="font-display text-base font-bold text-ivory">
              Create Academic Regulation
            </h2>
            <form onSubmit={handleCreateRegulation} className="mt-4 space-y-3">
              <Select
                id="reg-univ"
                label="University"
                value={selectedUniv}
                onChange={(e) => setSelectedUniv(e.target.value)}
              >
                <option value="">Select university...</option>
                {universities.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name}
                  </option>
                ))}
              </Select>
              <Select
                id="reg-prog"
                label="Programme"
                value={regForm.programme_id}
                onChange={(e) => setRegForm((p) => ({ ...p, programme_id: e.target.value }))}
                disabled={!selectedUniv}
              >
                <option value="">Select programme...</option>
                {programmes.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.code})
                  </option>
                ))}
              </Select>
              <Select
                id="reg-dept"
                label="Department (optional)"
                value={regForm.department_id}
                onChange={(e) => setRegForm((p) => ({ ...p, department_id: e.target.value }))}
                disabled={!selectedUniv}
              >
                <option value="">All / Shared departments</option>
                {departments
                  .filter((d) => !d.programme_id || d.programme_id === regForm.programme_id)
                  .map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name} ({d.code})
                    </option>
                  ))}
              </Select>
              <div className="grid gap-3 sm:grid-cols-2">
                <Input
                  id="reg-name"
                  label="Regulation name"
                  required
                  value={regForm.name}
                  onChange={(e) => setRegForm((p) => ({ ...p, name: e.target.value }))}
                />
                <Input
                  id="reg-year"
                  label="Effective from year"
                  type="number"
                  required
                  value={regForm.effective_from_year}
                  onChange={(e) =>
                    setRegForm((p) => ({ ...p, effective_from_year: e.target.value }))
                  }
                />
              </div>
              <div className="flex justify-end">
                <Button type="submit" size="sm" loading={busy} disabled={!regForm.programme_id}>
                  Create Regulation
                </Button>
              </div>
            </form>
          </Card>

          <Card>
            <h2 className="font-display text-base font-bold text-ivory">
              Create Syllabus Version
            </h2>
            <form onSubmit={handleCreateVersion} className="mt-4 space-y-3">
              <Select
                id="ver-reg"
                label="Academic regulation"
                required
                value={verForm.academic_regulation_id}
                onChange={(e) =>
                  setVerForm((p) => ({ ...p, academic_regulation_id: e.target.value }))
                }
              >
                <option value="">Select regulation...</option>
                {regulations.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} ({r.effective_from_year})
                  </option>
                ))}
              </Select>
              <div className="grid gap-3 sm:grid-cols-2">
                <Input
                  id="ver-label"
                  label="Version label"
                  required
                  placeholder="v2026.1"
                  value={verForm.version_label}
                  onChange={(e) => setVerForm((p) => ({ ...p, version_label: e.target.value }))}
                />
                <Input
                  id="ver-year"
                  label="Effective year"
                  type="number"
                  value={verForm.effective_year}
                  onChange={(e) => setVerForm((p) => ({ ...p, effective_year: e.target.value }))}
                />
              </div>
              <div className="flex justify-end">
                <Button
                  type="submit"
                  size="sm"
                  loading={busy}
                  disabled={!verForm.academic_regulation_id}
                >
                  Create Draft Version
                </Button>
              </div>
            </form>
          </Card>
        </div>

        <Card className="overflow-hidden p-0">
          <div className="border-b border-line px-5 py-4">
            <h2 className="font-display text-base font-bold text-ivory">All Syllabus Versions</h2>
          </div>
          {versions.length === 0 ? (
            <p className="px-5 py-6 text-sm text-muted">No syllabus versions yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-line bg-surface text-xs uppercase tracking-wide text-muted">
                  <tr>
                    <th className="px-5 py-3 font-semibold">Label</th>
                    <th className="px-5 py-3 font-semibold">Visibility</th>
                    <th className="px-5 py-3 font-semibold">Approval</th>
                    <th className="px-5 py-3 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {versions.map((v) => (
                    <tr
                      key={v.id}
                      className={`transition-colors ${
                        selectedVersion === v.id ? 'bg-electric/12' : 'hover:bg-surface/70'
                      }`}
                    >
                      <td className="px-5 py-3">
                        <button
                          type="button"
                          onClick={() => setSelectedVersion(v.id)}
                          className="font-semibold text-ivory hover:text-electric-soft"
                        >
                          {v.version_label}
                        </button>
                      </td>
                      <td className="px-5 py-3 text-xs text-muted">{v.visibility}</td>
                      <td className="px-5 py-3">
                        <Badge
                          variant={
                            v.approval_status === 'approved'
                              ? 'lime'
                              : v.approval_status === 'rejected'
                                ? 'danger'
                                : 'dashed'
                          }
                        >
                          {v.approval_status}
                        </Badge>
                      </td>
                      <td className="px-5 py-3">
                        <div className="flex justify-end gap-2">
                          {v.approval_status !== 'approved' && (
                            <Button
                              size="sm"
                              variant="lime"
                              onClick={() => handleApprove(v.id)}
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                              Approve
                            </Button>
                          )}
                          {v.approval_status === 'pending_review' && (
                            <Button
                              size="sm"
                              variant="danger"
                              onClick={() => handleReject(v.id)}
                            >
                              <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                              Reject
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              setCloneTarget(v);
                              setCloneLabel(`${v.version_label}-rev`);
                            }}
                          >
                            <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                            New Revision
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {tree && (
          <Card>
            <h2 className="font-display text-base font-bold text-ivory">
              Structure for Version: {tree.version_label}
            </h2>
            <div className="mt-4 grid gap-6 lg:grid-cols-2">
              <form
                onSubmit={handleAddSemester}
                className="space-y-3 rounded-xl border border-line bg-surface p-4"
              >
                <p className="text-sm font-semibold text-ivory">Add Semester</p>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Input
                    id="sem-num"
                    label="Number"
                    type="number"
                    min="1"
                    required
                    value={semForm.semester_number}
                    onChange={(e) => setSemForm((p) => ({ ...p, semester_number: e.target.value }))}
                  />
                  <Input
                    id="sem-label"
                    label="Label"
                    required
                    value={semForm.label}
                    onChange={(e) => setSemForm((p) => ({ ...p, label: e.target.value }))}
                  />
                </div>
                <Button type="submit" size="sm" loading={busy}>
                  Add Semester
                </Button>
              </form>

              <form
                onSubmit={handleAddSubject}
                className="space-y-3 rounded-xl border border-line bg-surface p-4"
              >
                <p className="text-sm font-semibold text-ivory">Add Subject</p>
                <Select
                  id="subj-sem"
                  label="Semester"
                  required
                  value={subjForm.semester_id}
                  onChange={(e) => setSubjForm((p) => ({ ...p, semester_id: e.target.value }))}
                >
                  <option value="">Select semester...</option>
                  {tree.semesters.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </Select>
                <div className="grid gap-3 sm:grid-cols-3">
                  <Input
                    id="subj-code"
                    label="Code"
                    required
                    value={subjForm.code}
                    onChange={(e) => setSubjForm((p) => ({ ...p, code: e.target.value }))}
                  />
                  <Input
                    id="subj-credits"
                    label="Credits"
                    type="number"
                    step="0.5"
                    value={subjForm.credits}
                    onChange={(e) => setSubjForm((p) => ({ ...p, credits: e.target.value }))}
                  />
                  <Select
                    id="subj-type"
                    label="Type"
                    value={subjForm.subject_type}
                    onChange={(e) => setSubjForm((p) => ({ ...p, subject_type: e.target.value }))}
                  >
                    <option value="core">Core</option>
                    <option value="elective">Elective</option>
                    <option value="lab">Lab</option>
                    <option value="project">Project</option>
                    <option value="audit">Audit</option>
                  </Select>
                </div>
                <Input
                  id="subj-title"
                  label="Subject title"
                  required
                  value={subjForm.title}
                  onChange={(e) => setSubjForm((p) => ({ ...p, title: e.target.value }))}
                />
                <Button type="submit" size="sm" loading={busy} disabled={!subjForm.semester_id}>
                  Add Subject
                </Button>
              </form>
            </div>

            <div className="mt-6 space-y-3">
              {tree.semesters.map((sem) => (
                <div key={sem.id} className="rounded-xl border border-line bg-surface p-4">
                  <p className="text-sm font-semibold text-ivory">{sem.label}</p>
                  {sem.subjects.length === 0 ? (
                    <p className="mt-1 text-xs text-muted">No subjects yet.</p>
                  ) : (
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      {sem.subjects.map((subj) => (
                        <Link
                          key={subj.id}
                          to={`/subjects/${subj.id}`}
                          className="rounded-lg border border-line-strong bg-card px-3 py-1.5 text-xs font-medium text-ivory transition-colors hover:border-electric hover:text-electric-soft"
                        >
                          {subj.code}: {subj.title}
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </Card>
        )}

        <ConfirmDialog
          open={Boolean(cloneTarget)}
          onClose={() => setCloneTarget(null)}
          onConfirm={handleConfirmClone}
          title="Clone New Syllabus Revision"
          description={`Creates a brand-new draft revision based on "${cloneTarget?.version_label}" while keeping the original version immutable.`}
          confirmLabel="Create Revision"
          loading={busy}
        >
          <Input
            id="clone-label"
            label="New version label"
            required
            value={cloneLabel}
            onChange={(e) => setCloneLabel(e.target.value)}
          />
        </ConfirmDialog>
      </div>
    </AdminLayout>
  );
}
