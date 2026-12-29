import { useCallback, useEffect, useState } from 'react';
import { Archive, RotateCcw } from 'lucide-react';
import { adminApi } from '../../api/adminApi.js';
import { useToast } from '../../context/ToastContext.jsx';
import { AdminLayout } from '../../layouts/AdminLayout.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Card } from '../../components/ui/Card.jsx';
import { Alert, Badge } from '../../components/ui/Feedback.jsx';
import { Input, Select } from '../../components/ui/FormControls.jsx';
import { ConfirmDialog } from '../../components/ui/Modal.jsx';

export function UniversityManagementPage() {
  const toast = useToast();

  const [universities, setUniversities] = useState([]);
  const [programmes, setProgrammes] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [activeUnivId, setActiveUnivId] = useState('');
  const [error, setError] = useState('');

  const [univForm, setUnivForm] = useState({
    name: '',
    short_name: '',
    slug: '',
    country: 'India',
    state: '',
    city: '',
    official_website: '',
  });
  const [progForm, setProgForm] = useState({
    name: '',
    code: '',
    degree_level: '',
    duration_years: '',
  });
  const [deptForm, setDeptForm] = useState({
    name: '',
    code: '',
    programme_id: '',
  });

  const [archiveTarget, setArchiveTarget] = useState(null);
  const [busy, setBusy] = useState(false);

  const loadUniversities = useCallback(async () => {
    try {
      const res = await adminApi.listUniversities({ include_archived: true, page_size: 100 });
      setUniversities(res.items || []);
    } catch (err) {
      setError(err.message || 'Could not load universities.');
    }
  }, []);

  const loadChildren = useCallback(async (univId) => {
    if (!univId) {
      setProgrammes([]);
      setDepartments([]);
      return;
    }
    try {
      const [p, d] = await Promise.all([
        adminApi.listProgrammes({ university_id: univId, include_archived: true }),
        adminApi.listDepartments({ university_id: univId, include_archived: true }),
      ]);
      setProgrammes(p);
      setDepartments(d);
    } catch (err) {
      toast.error(err.message || 'Could not load programmes/departments.');
    }
  }, [toast]);

  useEffect(() => {
    loadUniversities();
  }, [loadUniversities]);

  useEffect(() => {
    loadChildren(activeUnivId);
  }, [activeUnivId, loadChildren]);

  async function handleCreateUniversity(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const created = await adminApi.createUniversity({
        ...univForm,
        short_name: univForm.short_name || null,
        state: univForm.state || null,
        city: univForm.city || null,
        official_website: univForm.official_website || null,
      });
      toast.success(`Added ${created.name}.`);
      setUnivForm({
        name: '',
        short_name: '',
        slug: '',
        country: 'India',
        state: '',
        city: '',
        official_website: '',
      });
      await loadUniversities();
      setActiveUnivId(created.id);
    } catch (err) {
      toast.error(err.message || 'Could not create university.');
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateProgramme(e) {
    e.preventDefault();
    if (!activeUnivId) return;
    setBusy(true);
    try {
      await adminApi.createProgramme({
        university_id: activeUnivId,
        name: progForm.name,
        code: progForm.code,
        degree_level: progForm.degree_level || null,
        duration_years: progForm.duration_years ? Number(progForm.duration_years) : null,
      });
      toast.success('Programme added.');
      setProgForm({ name: '', code: '', degree_level: '', duration_years: '' });
      await loadChildren(activeUnivId);
    } catch (err) {
      toast.error(err.message || 'Could not create programme.');
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateDepartment(e) {
    e.preventDefault();
    if (!activeUnivId) return;
    setBusy(true);
    try {
      await adminApi.createDepartment({
        university_id: activeUnivId,
        programme_id: deptForm.programme_id || null,
        name: deptForm.name,
        code: deptForm.code,
      });
      toast.success('Department added.');
      setDeptForm({ name: '', code: '', programme_id: '' });
      await loadChildren(activeUnivId);
    } catch (err) {
      toast.error(err.message || 'Could not create department.');
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmArchive() {
    if (!archiveTarget) return;
    setBusy(true);
    try {
      if (archiveTarget.kind === 'university') {
        await adminApi.archiveUniversity(archiveTarget.id);
        await loadUniversities();
      } else if (archiveTarget.kind === 'programme') {
        await adminApi.archiveProgramme(archiveTarget.id);
        await loadChildren(activeUnivId);
      } else if (archiveTarget.kind === 'department') {
        await adminApi.archiveDepartment(archiveTarget.id);
        await loadChildren(activeUnivId);
      }
      toast.success(`${archiveTarget.label} archived (historical data preserved).`);
      setArchiveTarget(null);
    } catch (err) {
      toast.error(err.message || 'Archive failed.');
    } finally {
      setBusy(false);
    }
  }

  async function handleRestoreUniversity(id) {
    try {
      await adminApi.restoreUniversity(id);
      toast.success('University restored.');
      await loadUniversities();
    } catch (err) {
      toast.error(err.message || 'Restore failed.');
    }
  }

  return (
    <AdminLayout>
      <div className="space-y-6">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-electric-soft">
            Academic Hierarchy
          </p>
          <h1 className="mt-1 font-display text-2xl font-bold tracking-tight text-ivory sm:text-3xl">
            University Management
          </h1>
          <p className="mt-1 text-sm text-muted">
            Dynamically manage universities, programmes, and departments. Destructive deletes are
            disabled in favor of soft-archiving.
          </p>
        </div>

        {error && <Alert variant="error">{error}</Alert>}

        <Card>
          <h2 className="font-display text-base font-bold text-ivory">Add University</h2>
          <form onSubmit={handleCreateUniversity} className="mt-4 grid gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
            <Input
              id="univ-name"
              label="University name"
              required
              value={univForm.name}
              onChange={(e) => setUnivForm((p) => ({ ...p, name: e.target.value }))}
            />
            <Input
              id="univ-short"
              label="Short name"
              value={univForm.short_name}
              onChange={(e) => setUnivForm((p) => ({ ...p, short_name: e.target.value }))}
            />
            <Input
              id="univ-slug"
              label="Slug (lowercase-hyphens)"
              required
              placeholder="e.g. sample-tech-univ"
              value={univForm.slug}
              onChange={(e) => setUnivForm((p) => ({ ...p, slug: e.target.value }))}
            />
            <Input
              id="univ-city"
              label="City"
              value={univForm.city}
              onChange={(e) => setUnivForm((p) => ({ ...p, city: e.target.value }))}
            />
            <Input
              id="univ-state"
              label="State"
              value={univForm.state}
              onChange={(e) => setUnivForm((p) => ({ ...p, state: e.target.value }))}
            />
            <Input
              id="univ-web"
              label="Official website"
              type="url"
              placeholder="https://..."
              value={univForm.official_website}
              onChange={(e) => setUnivForm((p) => ({ ...p, official_website: e.target.value }))}
            />
            <div className="flex justify-end sm:col-span-2 lg:col-span-3">
              <Button type="submit" variant="primary" loading={busy}>
                Create University
              </Button>
            </div>
          </form>
        </Card>

        <Card className="overflow-hidden p-0">
          <div className="border-b border-line px-5 py-4">
            <h2 className="font-display text-base font-bold text-ivory">
              Registered Universities
            </h2>
          </div>
          {universities.length === 0 ? (
            <p className="px-5 py-6 text-sm text-muted">No universities added yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-line bg-surface text-xs uppercase tracking-wide text-muted">
                  <tr>
                    <th className="px-5 py-3 font-semibold">Name</th>
                    <th className="px-5 py-3 font-semibold">Slug</th>
                    <th className="px-5 py-3 font-semibold">Status</th>
                    <th className="px-5 py-3 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {universities.map((u) => (
                    <tr
                      key={u.id}
                      className={`transition-colors ${
                        activeUnivId === u.id ? 'bg-electric/12' : 'hover:bg-surface/70'
                      }`}
                    >
                      <td className="px-5 py-3">
                        <button
                          type="button"
                          onClick={() => setActiveUnivId(u.id)}
                          className="text-left font-semibold text-ivory hover:text-electric-soft"
                        >
                          {u.name}
                        </button>
                      </td>
                      <td className="px-5 py-3 font-mono text-xs text-muted">{u.slug}</td>
                      <td className="px-5 py-3">
                        <Badge variant={u.is_archived ? 'dashed' : 'lime'}>
                          {u.is_archived ? 'Archived' : 'Active'}
                        </Badge>
                      </td>
                      <td className="px-5 py-3 text-right">
                        {u.is_archived ? (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => handleRestoreUniversity(u.id)}
                          >
                            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                            Restore
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            variant="danger"
                            onClick={() =>
                              setArchiveTarget({ kind: 'university', id: u.id, label: u.name })
                            }
                          >
                            <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                            Archive
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        {activeUnivId && (
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <h2 className="font-display text-base font-bold text-ivory">Programmes</h2>
              <form onSubmit={handleCreateProgramme} className="mt-4 grid gap-3 sm:grid-cols-2">
                <Input
                  id="prog-name"
                  label="Programme name"
                  required
                  value={progForm.name}
                  onChange={(e) => setProgForm((p) => ({ ...p, name: e.target.value }))}
                />
                <Input
                  id="prog-code"
                  label="Code"
                  required
                  value={progForm.code}
                  onChange={(e) => setProgForm((p) => ({ ...p, code: e.target.value }))}
                />
                <Input
                  id="prog-level"
                  label="Degree level"
                  placeholder="UG / PG"
                  value={progForm.degree_level}
                  onChange={(e) => setProgForm((p) => ({ ...p, degree_level: e.target.value }))}
                />
                <Input
                  id="prog-dur"
                  label="Duration (years)"
                  type="number"
                  step="0.5"
                  min="0.5"
                  max="10"
                  value={progForm.duration_years}
                  onChange={(e) => setProgForm((p) => ({ ...p, duration_years: e.target.value }))}
                />
                <div className="flex justify-end sm:col-span-2">
                  <Button type="submit" size="sm" loading={busy}>
                    Add Programme
                  </Button>
                </div>
              </form>
              <ul className="mt-4 space-y-2">
                {programmes.map((p) => (
                  <li
                    key={p.id}
                    className="flex items-center justify-between gap-2 rounded-xl border border-line bg-surface px-3.5 py-2.5 text-sm"
                  >
                    <div>
                      <span className="font-medium text-ivory">{p.name}</span>{' '}
                      <span className="font-mono text-xs text-muted">({p.code})</span>
                    </div>
                    {p.is_archived ? (
                      <Badge variant="dashed">Archived</Badge>
                    ) : (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          setArchiveTarget({ kind: 'programme', id: p.id, label: p.name })
                        }
                      >
                        Archive
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </Card>

            <Card>
              <h2 className="font-display text-base font-bold text-ivory">Departments</h2>
              <form onSubmit={handleCreateDepartment} className="mt-4 space-y-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Input
                    id="dept-name"
                    label="Department name"
                    required
                    value={deptForm.name}
                    onChange={(e) => setDeptForm((p) => ({ ...p, name: e.target.value }))}
                  />
                  <Input
                    id="dept-code"
                    label="Code"
                    required
                    value={deptForm.code}
                    onChange={(e) => setDeptForm((p) => ({ ...p, code: e.target.value }))}
                  />
                </div>
                <Select
                  id="dept-prog"
                  label="Scope to programme (optional)"
                  value={deptForm.programme_id}
                  onChange={(e) => setDeptForm((p) => ({ ...p, programme_id: e.target.value }))}
                >
                  <option value="">Shared across all programmes in university</option>
                  {programmes
                    .filter((p) => !p.is_archived)
                    .map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.code})
                      </option>
                    ))}
                </Select>
                <div className="flex justify-end">
                  <Button type="submit" size="sm" loading={busy}>
                    Add Department
                  </Button>
                </div>
              </form>
              <ul className="mt-4 space-y-2">
                {departments.map((d) => (
                  <li
                    key={d.id}
                    className="flex items-center justify-between gap-2 rounded-xl border border-line bg-surface px-3.5 py-2.5 text-sm"
                  >
                    <div>
                      <span className="font-medium text-ivory">{d.name}</span>{' '}
                      <span className="text-xs text-muted">
                        ({d.code}){d.programme_id ? '' : ' • Shared'}
                      </span>
                    </div>
                    {d.is_archived ? (
                      <Badge variant="dashed">Archived</Badge>
                    ) : (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          setArchiveTarget({ kind: 'department', id: d.id, label: d.name })
                        }
                      >
                        Archive
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        )}

        <ConfirmDialog
          open={Boolean(archiveTarget)}
          onClose={() => setArchiveTarget(null)}
          onConfirm={handleConfirmArchive}
          title="Confirm Soft-Archive"
          description={`Archive "${archiveTarget?.label}"? Historical academic records and references remain intact.`}
          confirmLabel="Archive"
          loading={busy}
        />
      </div>
    </AdminLayout>
  );
}
