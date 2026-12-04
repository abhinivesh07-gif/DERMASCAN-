import React, { useEffect, useState } from 'react';
import {
  FlaskConical,
  CheckCircle2,
  XCircle,
  ShieldCheck,
  Database,
  GitBranch,
  RotateCcw,
  Play,
  ArrowUpCircle,
  RefreshCw,
  Trash2,
  Lock,
} from 'lucide-react';
import {
  fetchMlopsOverview,
  fetchContributions,
  annotateContribution,
  verifyContribution,
  revokeContributionConsent,
  fetchDatasetVersions,
  createDatasetVersion,
  fetchModelVersions,
  triggerControlledRetrain,
  promoteModelVersion,
  rollbackModelVersion,
  getMediaUrl,
} from '../services/api';
import { Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Badge, Input } from '../components/ui/primitives';

type TabKey = 'queue' | 'datasets' | 'models';

export default function MlopsPage() {
  const [tab, setTab] = useState<TabKey>('queue');
  const [overview, setOverview] = useState<any>(null);
  const [contributions, setContributions] = useState<any[]>([]);
  const [datasets, setDatasets] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState({ type: '', text: '' });

  // Annotation inputs keyed by contribution id
  const [annotatorName, setAnnotatorName] = useState('Dr. Clinical Reviewer');
  const [verifierName, setVerifierName] = useState('Dr. Independent Verifier');
  const [selectedLabels, setSelectedLabels] = useState<Record<number, string>>({});
  const [reviewNotes, setReviewNotes] = useState<Record<number, string>>({});

  // Dataset / Retrain controls
  const [dsMode, setDsMode] = useState('dermoscopic');
  const [dsNotes, setDsNotes] = useState('');
  const [retrainMode, setRetrainMode] = useState('dermoscopic');
  const [retrainEpochs, setRetrainEpochs] = useState(2);
  const [busy, setBusy] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [ov, ct, ds, md] = await Promise.all([
        fetchMlopsOverview(),
        fetchContributions(),
        fetchDatasetVersions(),
        fetchModelVersions(),
      ]);
      setOverview(ov);
      setContributions(ct.items || []);
      setDatasets(ds.items || []);
      setModels(md.items || []);
    } catch (err: any) {
      setMessage({ type: 'error', text: err.message || 'Failed to load MLOps workspace.' });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const flash = (type: string, text: string) => setMessage({ type, text });

  const handleAnnotate = async (c: any) => {
    const label = selectedLabels[c.id];
    if (!label) {
      flash('error', 'Select an expert clinical label first (AI suggestion is never auto-applied).');
      return;
    }
    setBusy(true);
    try {
      await annotateContribution(c.id, {
        expert_label: label,
        annotator_name: annotatorName || 'Clinical Annotator',
        notes: reviewNotes[c.id] || '',
      });
      flash('success', `Contribution #${c.id} annotated as "${label.toUpperCase()}". Ready for independent verification.`);
      await loadAll();
    } catch (err: any) {
      flash('error', err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async (c: any, approved: boolean) => {
    setBusy(true);
    try {
      await verifyContribution(c.id, {
        approved,
        verifier_name: verifierName || 'Independent Verifier',
        notes: reviewNotes[c.id] || '',
      });
      flash(
        'success',
        approved
          ? `Contribution #${c.id} verified & moved to approved research dataset storage.`
          : `Contribution #${c.id} rejected and excluded from training.`
      );
      await loadAll();
    } catch (err: any) {
      flash('error', err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRevoke = async (id: number) => {
    if (!window.confirm('Revoke research consent and permanently delete the anonymized copy?')) return;
    setBusy(true);
    try {
      await revokeContributionConsent(id);
      flash('success', `Consent revoked for #${id} and anonymized image permanently deleted.`);
      await loadAll();
    } catch (err: any) {
      flash('error', err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleCreateDataset = async () => {
    setBusy(true);
    try {
      const dv = await createDatasetVersion({
        mode: dsMode,
        notes: dsNotes,
        created_by: verifierName || 'mlops_reviewer',
      });
      setDsNotes('');
      flash('success', `Created immutable dataset version ${dv.version_tag} (${dv.total_samples} samples, +${dv.added_verified_count} newly verified).`);
      await loadAll();
    } catch (err: any) {
      flash('error', err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRetrain = async () => {
    setBusy(true);
    try {
      const mv = await triggerControlledRetrain({
        mode: retrainMode,
        epochs: Number(retrainEpochs),
        notes: `Controlled offline fine-tune (${retrainEpochs} epochs)`,
      });
      flash(
        'success',
        `Controlled retraining started for candidate ${mv.version_tag}. Production model stays live with zero downtime — click Refresh to check evaluation results.`
      );
      await loadAll();
    } catch (err: any) {
      flash('error', err.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePromote = async (mv: any) => {
    if (!window.confirm(`Promote ${mv.version_tag} to active production for ${mv.mode} mode?`)) return;
    setBusy(true);
    try {
      await promoteModelVersion(mv.id);
      flash('success', `Promoted ${mv.version_tag} to live production (hot-reloaded without downtime).`);
      await loadAll();
    } catch (err: any) {
      flash('error', err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRollback = async (mode: string, targetId?: number) => {
    if (!window.confirm(`Roll back active ${mode} model to previous local version?`)) return;
    setBusy(true);
    try {
      const mv = await rollbackModelVersion({ mode, target_version_id: targetId || null });
      flash('success', `Rolled back ${mode} mode to ${mv.version_tag} immediately.`);
      await loadAll();
    } catch (err: any) {
      flash('error', err.message);
    } finally {
      setBusy(false);
    }
  };

  const counts = overview?.contribution_counts || {};

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-extrabold text-navy-900">
              Continuous Model Improvement &amp; Governance
            </h1>
            <Badge variant="medical">Local Offline MLOps</Badge>
          </div>
          <p className="text-sm text-slate-600">
            Explicit-consent anonymized research storage, expert annotation &amp; verification,
            versioned datasets, controlled retraining, and instant model rollback.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={loadAll} disabled={loading}>
          <RefreshCw className="h-4 w-4" />
          Refresh Status
        </Button>
      </div>

      {/* Governance KPI Strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {[
          { label: 'Pending Annotation', val: counts.pending_annotation ?? 0, tone: 'text-amber-700' },
          { label: 'Awaiting Verification', val: counts.annotated ?? 0, tone: 'text-medical-700' },
          { label: 'Verified & Approved', val: counts.verified ?? 0, tone: 'text-emerald-700' },
          { label: 'Dataset Versions', val: overview?.dataset_versions_count ?? 0, tone: 'text-navy-900' },
          { label: 'Tracked Models', val: overview?.model_versions_count ?? 0, tone: 'text-navy-900' },
        ].map((k) => (
          <Card key={k.label}>
            <CardContent className="p-4">
              <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">{k.label}</p>
              <p className={`mt-1 text-2xl font-extrabold tabular-nums ${k.tone}`}>{k.val}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {message.text && (
        <div
          className={`rounded-2xl border px-4 py-3 text-xs font-semibold ${
            message.type === 'error'
              ? 'border-red-200 bg-red-50 text-red-800'
              : 'border-emerald-200 bg-emerald-50 text-emerald-800'
          }`}
        >
          {message.text}
        </div>
      )}

      {/* Workspace Tabs */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 rounded-2xl bg-white p-1.5 border border-slate-200 shadow-sm">
        {[
          { key: 'queue', label: '1. Expert Annotation & Verification', icon: ShieldCheck },
          { key: 'datasets', label: '2. Dataset Versioning', icon: Database },
          { key: 'models', label: '3. Retraining & Rollback', icon: GitBranch },
        ].map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key as TabKey)}
            className={`flex items-center justify-center gap-2 rounded-xl py-2.5 px-3 text-xs font-bold transition-all ${
              tab === key ? 'bg-navy-900 text-white shadow-sm' : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Icon className="h-4 w-4" />
            <span className="truncate">{label}</span>
          </button>
        ))}
      </div>

      {/* TAB 1: Expert Annotation & Independent Verification */}
      {tab === 'queue' && (
        <div className="space-y-4">
          <Card>
            <CardContent className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">Annotator Identity (Stage 1)</label>
                <Input
                  value={annotatorName}
                  onChange={(e) => setAnnotatorName(e.target.value)}
                  placeholder="Dr. Annotator"
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">Independent Verifier (Stage 2)</label>
                <Input
                  value={verifierName}
                  onChange={(e) => setVerifierName(e.target.value)}
                  placeholder="Dr. Verifier"
                />
              </div>
            </CardContent>
          </Card>

          {contributions.length === 0 ? (
            <Card>
              <CardContent className="py-10 text-center space-y-2">
                <FlaskConical className="mx-auto h-10 w-10 text-medical-500" />
                <p className="text-sm font-bold text-navy-900">No consented research images yet</p>
                <p className="text-xs text-slate-500 max-w-md mx-auto">
                  Images only enter this isolated research queue when a user explicitly opts in on
                  the Analyze or Results page. EXIF metadata and user identities are stripped automatically.
                </p>
              </CardContent>
            </Card>
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              {contributions.map((c) => {
                const taxonomy = overview?.taxonomies?.[c.analysis_mode] || [];
                return (
                  <Card key={c.id}>
                    <CardHeader className="flex-row items-center justify-between space-y-0">
                      <div>
                        <CardTitle className="text-sm">
                          Research Item #{c.id} ({c.analysis_mode.toUpperCase()})
                        </CardTitle>
                        <CardDescription>
                          SHA-256: {c.image_sha256.slice(0, 14)}… • Consent {c.consent_version}
                        </CardDescription>
                      </div>
                      <Badge
                        variant={
                          c.status === 'verified'
                            ? 'success'
                            : c.status === 'annotated'
                              ? 'medical'
                              : c.status === 'rejected' || c.status === 'revoked'
                                ? 'danger'
                                : 'warning'
                        }
                      >
                        {c.status.replace('_', ' ')}
                      </Badge>
                    </CardHeader>
                    <CardContent className="space-y-3">
                      <div className="flex gap-3">
                        <div className="h-24 w-24 shrink-0 overflow-hidden rounded-xl bg-navy-950 flex items-center justify-center">
                          {c.anon_image_url ? (
                            <img
                              src={getMediaUrl(c.anon_image_url)}
                              alt={`Anonymized research sample ${c.id}`}
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <Lock className="h-6 w-6 text-slate-400" />
                          )}
                        </div>
                        <div className="text-xs space-y-1 flex-1 min-w-0">
                          <p className="text-slate-600">
                            <strong>AI Suggestion (Read-Only):</strong>{' '}
                            <span className="uppercase font-bold text-slate-800">
                              {c.ai_suggested_category || 'None'}
                            </span>{' '}
                            <span className="text-[11px] text-amber-700">(NOT ground truth)</span>
                          </p>
                          <p className="text-slate-600">
                            <strong>Expert Label:</strong>{' '}
                            <span className="font-bold text-navy-900">
                              {c.expert_label ? `${c.expert_label_name} (${c.expert_label.toUpperCase()})` : 'Unannotated'}
                            </span>
                          </p>
                          {c.annotator_name && (
                            <p className="text-[11px] text-slate-500">
                              Annotated by {c.annotator_name}
                              {c.verified_by ? ` • Verified by ${c.verified_by}` : ''}
                            </p>
                          )}
                        </div>
                      </div>

                      {!c.consent_revoked && c.status !== 'verified' && (
                        <div className="space-y-2 border-t border-slate-100 pt-3">
                          <div className="flex gap-2">
                            <select
                              value={selectedLabels[c.id] ?? c.expert_label ?? ''}
                              onChange={(e) =>
                                setSelectedLabels({ ...selectedLabels, [c.id]: e.target.value })
                              }
                              className="flex-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
                            >
                              <option value="">Select Verified Clinical Label...</option>
                              {taxonomy.map((t: any) => (
                                <option key={t.code} value={t.code}>
                                  {t.short_name} ({t.code.toUpperCase()})
                                </option>
                              ))}
                            </select>
                            <Button
                              size="sm"
                              disabled={busy}
                              onClick={() => handleAnnotate(c)}
                            >
                              Save Annotation
                            </Button>
                          </div>

                          <Input
                            value={reviewNotes[c.id] || ''}
                            onChange={(e) =>
                              setReviewNotes({ ...reviewNotes, [c.id]: e.target.value })
                            }
                            placeholder="Optional clinical review notes..."
                            className="text-xs py-1.5"
                          />

                          {c.status === 'annotated' && (
                            <div className="flex gap-2 pt-1">
                              <Button
                                variant="medical"
                                size="sm"
                                className="flex-1"
                                disabled={busy}
                                onClick={() => handleVerify(c, true)}
                              >
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Approve &amp; Verify for Training
                              </Button>
                              <Button
                                variant="destructive"
                                size="sm"
                                disabled={busy}
                                onClick={() => handleVerify(c, false)}
                              >
                                <XCircle className="h-3.5 w-3.5" />
                                Reject
                              </Button>
                            </div>
                          )}
                        </div>
                      )}

                      {!c.consent_revoked && (
                        <div className="flex justify-end">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleRevoke(c.id)}
                            className="inline-flex items-center gap-1 text-[11px] font-semibold text-red-600 hover:text-red-700"
                          >
                            <Trash2 className="h-3 w-3" />
                            Revoke Consent &amp; Delete Copy
                          </button>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: Dataset Versioning */}
      {tab === 'datasets' && (
        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle>Create Immutable Dataset Snapshot</CardTitle>
              <CardDescription>
                Bundles the base verified dataset + ONLY expert-verified, active-consent anonymized research images.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-wrap items-end gap-3">
              <div className="flex flex-col space-y-1">
                <label className="text-xs font-bold text-navy-900">Target Mode</label>
                <select
                  value={dsMode}
                  onChange={(e) => setDsMode(e.target.value)}
                  className="rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-xs font-semibold text-navy-900"
                >
                  <option value="dermoscopic">Dermoscopic (HAM10000 + Verified)</option>
                  <option value="clinical">Clinical Smartphone (SCIN+PAD-UFES-20 + Verified)</option>
                </select>
              </div>
              <div className="flex-1 min-w-[200px] space-y-1">
                <label className="text-xs font-bold text-navy-900">Snapshot Release Notes</label>
                <Input
                  value={dsNotes}
                  onChange={(e) => setDsNotes(e.target.value)}
                  placeholder="e.g., Added Q4 dermatologist-verified images"
                />
              </div>
              <Button variant="medical" disabled={busy} onClick={handleCreateDataset}>
                <Database className="h-4 w-4" />
                Create Dataset Version
              </Button>
            </CardContent>
          </Card>

          <div className="grid gap-4 md:grid-cols-2">
            {datasets.map((d) => (
              <Card key={d.id}>
                <CardHeader className="flex-row items-center justify-between space-y-0">
                  <div>
                    <CardTitle className="text-sm">{d.version_tag}</CardTitle>
                    <CardDescription>
                      {d.base_dataset_name} • {new Date(d.created_at).toLocaleString()}
                    </CardDescription>
                  </div>
                  <Badge variant="medical">{d.mode}</Badge>
                </CardHeader>
                <CardContent className="space-y-2 text-xs text-slate-600">
                  <p>
                    <strong>Total Samples:</strong> {d.total_samples.toLocaleString()} (
                    <strong className="text-emerald-700">+{d.added_verified_count} newly verified</strong>)
                  </p>
                  <p className="truncate">
                    <strong>SHA-256:</strong> <code>{d.dataset_sha256.slice(0, 24)}…</code>
                  </p>
                  {d.notes && <p>{d.notes}</p>}
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      )}

      {/* TAB 3: Controlled Retraining, Evaluation, Promotion & Rollback */}
      {tab === 'models' && (
        <div className="space-y-5">
          <Card>
            <CardHeader>
              <CardTitle>Controlled Offline Candidate Retraining (Zero Downtime)</CardTitle>
              <CardDescription>
                Trains a new candidate checkpoint in the background while the active production model
                continues serving predictions uninterrupted. Candidates are evaluated independently and
                never auto-promoted.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-wrap items-end gap-3">
              <div className="flex flex-col space-y-1">
                <label className="text-xs font-bold text-navy-900">Model Mode</label>
                <select
                  value={retrainMode}
                  onChange={(e) => setRetrainMode(e.target.value)}
                  className="rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-xs font-semibold text-navy-900"
                >
                  <option value="dermoscopic">Dermoscopic Mode</option>
                  <option value="clinical">Clinical Smartphone Mode</option>
                </select>
              </div>
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">Fine-Tune Epochs</label>
                <Input
                  type="number"
                  min={1}
                  max={10}
                  value={retrainEpochs}
                  onChange={(e) => setRetrainEpochs(Number(e.target.value))}
                  className="w-24"
                />
              </div>
              <Button disabled={busy} onClick={handleRetrain}>
                <Play className="h-4 w-4" />
                Start Controlled Retrain
              </Button>
              <Button
                variant="outline"
                disabled={busy}
                onClick={() => handleRollback(retrainMode)}
              >
                <RotateCcw className="h-4 w-4" />
                Quick Rollback ({retrainMode})
              </Button>
            </CardContent>
          </Card>

          <div className="space-y-3">
            {models.map((m) => (
              <Card key={m.id} className={m.is_active ? 'border-emerald-300 bg-emerald-50/25' : ''}>
                <CardContent className="flex flex-wrap items-center justify-between gap-4">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-extrabold text-navy-900">{m.version_tag}</span>
                      <Badge variant="medical">{m.mode}</Badge>
                      <Badge
                        variant={
                          m.is_active
                            ? 'success'
                            : m.status === 'candidate'
                              ? 'warning'
                              : m.status === 'failed'
                                ? 'danger'
                                : 'outline'
                        }
                      >
                        {m.is_active ? 'ACTIVE PRODUCTION' : m.status.toUpperCase()}
                      </Badge>
                    </div>
                    <p className="text-xs text-slate-600">{m.notes}</p>
                    <div className="flex flex-wrap gap-3 text-xs font-semibold text-navy-800 pt-1">
                      <span>Acc: {m.accuracy != null ? `${(m.accuracy * 100).toFixed(2)}%` : '—'}</span>
                      <span>Macro F1: {m.macro_f1 != null ? `${(m.macro_f1 * 100).toFixed(2)}%` : '—'}</span>
                      <span>Sens: {m.macro_sensitivity != null ? `${(m.macro_sensitivity * 100).toFixed(2)}%` : '—'}</span>
                      <span>Spec: {m.macro_specificity != null ? `${(m.macro_specificity * 100).toFixed(2)}%` : '—'}</span>
                      <span>ECE: {m.calibration_ece != null ? m.calibration_ece.toFixed(4) : '—'}</span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    {!m.is_active && (m.status === 'candidate' || m.status === 'archived') && (
                      <Button
                        size="sm"
                        variant={m.status === 'candidate' ? 'medical' : 'outline'}
                        disabled={busy}
                        onClick={() =>
                          m.status === 'candidate'
                            ? handlePromote(m)
                            : handleRollback(m.mode, m.id)
                        }
                      >
                        {m.status === 'candidate' ? (
                          <>
                            <ArrowUpCircle className="h-3.5 w-3.5" />
                            Promote to Production
                          </>
                        ) : (
                          <>
                            <RotateCcw className="h-3.5 w-3.5" />
                            Roll Back to This Version
                          </>
                        )}
                      </Button>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
