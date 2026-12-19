import React, { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Search,
  ShieldAlert,
  ScanSearch,
  CheckCircle2,
  AlertTriangle,
  Cloud,
  BookOpen,
  X,
  Stethoscope,
  ShieldCheck,
  MessageSquare,
} from 'lucide-react';
import { fetchKnowledgeCentre, assessConditionInput } from '../services/api';
import { getLocalizedCategory } from '../i18n';
import { Card, CardContent, CardHeader, CardTitle, CardDescription, Badge, Input } from '../components/ui/primitives';
import MedicalDisclaimer from '../components/MedicalDisclaimer';

export default function KnowledgePage() {
  const { t, i18n } = useTranslation();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [modeFilter, setModeFilter] = useState<'all' | 'dermoscopic' | 'clinical' | 'reference'>('all');
  const [groupFilter, setGroupFilter] = useState<'all' | 'inflammatory' | 'infection' | 'pigment_hair' | 'high_risk'>('all');
  const [riskOnly, setRiskOnly] = useState(false);
  const [selectedCondition, setSelectedCondition] = useState<any>(null);
  const [assessQuery, setAssessQuery] = useState('');
  const [assessLoading, setAssessLoading] = useState(false);
  const [assessResult, setAssessResult] = useState<any>(null);

  useEffect(() => {
    if (!selectedCondition) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSelectedCondition(null);
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKey);
    };
  }, [selectedCondition]);

  const matchesGroupFilter = (item: any, gf: string) => {
    if (gf === 'all') return true;
    const grp = `${item.clinical_group || ''} ${item.code || ''} ${item.name || ''}`.toLowerCase();
    if (gf === 'high_risk') {
      return (
        item.risk_level === 'high' ||
        item.urgency === 'emergency' ||
        item.urgency === 'high' ||
        /malignant|carcinoma|melanoma|sarcoma|lymphoma|stevens_johnson|actini|akiec|ack|bcc|scc/.test(grp)
      );
    }
    if (gf === 'inflammatory') {
      return /inflammatory|dermatitis|eczema|psoriasis|rosacea|lichen|urticaria|pityriasis|prurigo|lupus|papulosquamous|allergic|pilosebaceous|acne|hidradenitis/.test(grp);
    }
    if (gf === 'infection') {
      return /fungal|bacterial|viral|parasitic|mycosis|tinea|scabies|impetigo|cellulitis|folliculitis|boil|abscess|shingles|herpes|cold_sore|wart|molluscum|chickenpox|paronychia|nail_fungus|insect_bite/.test(grp);
    }
    if (gf === 'pigment_hair') {
      return /pigment|vitiligo|melasma|alopecia|hair|acanthosis|keloid|keratosis|milia|dermatofibroma|nevus|nev\b|bkl|nv\b|vasc/.test(grp);
    }
    return true;
  };

  const handleAssessSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assessQuery.trim() || assessLoading) return;
    setAssessLoading(true);
    try {
      const res = await assessConditionInput(assessQuery.trim(), 3, i18n.language || 'en');
      setAssessResult(res);
    } catch {
      setAssessResult(null);
    } finally {
      setAssessLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    fetchKnowledgeCentre(i18n.language || 'en')
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(err.message || 'Unable to load skin knowledge centre.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    // Also re-localize any open condition assessment immediately when language switches
    if (assessQuery.trim().length >= 2 && assessResult) {
      assessConditionInput(assessQuery.trim(), 3, i18n.language || 'en')
        .then((res) => {
          if (active) setAssessResult(res);
        })
        .catch(() => {});
    }
    return () => {
      active = false;
    };
  }, [i18n.language]);

  const filtered = useMemo(() => {
    if (!data?.conditions) return [];
    const q = search.trim().toLowerCase();
    return data.conditions.filter((item: any) => {
      if (modeFilter !== 'all' && item.mode !== modeFilter) return false;
      if (!matchesGroupFilter(item, groupFilter)) return false;
      if (riskOnly && item.risk_level !== 'high') return false;
      if (!q) return true;
      const loc = getLocalizedCategory(item.code, { name: item.name, desc: item.description });
      return (
        (item.name || '').toLowerCase().includes(q) ||
        (item.simple_name || '').toLowerCase().includes(q) ||
        loc.name.toLowerCase().includes(q) ||
        (item.code || '').toLowerCase().includes(q) ||
        (item.clinical_group || '').toLowerCase().includes(q) ||
        (item.description || '').toLowerCase().includes(q) ||
        (item.common_body_sites || '').toLowerCase().includes(q) ||
        (Array.isArray(item.differential_diagnoses) &&
          item.differential_diagnoses.some((d: string) => d.toLowerCase().includes(q))) ||
        (Array.isArray(item.symptoms) &&
          item.symptoms.some((s: string) => s.toLowerCase().includes(q)))
      );
    });
  }, [data, search, modeFilter, groupFilter, riskOnly]);

  if (loading) {
    return (
      <div className="med-card p-10 text-center text-sm text-slate-500">
        {t('knowledge.title')}...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="med-card border-red-200 bg-red-50 p-6 text-sm text-red-700">
        {error || 'Knowledge Centre unavailable.'}
      </div>
    );
  }

  const abcdeList = (t('knowledge.abcde', { returnObjects: true }) as any[]) || data.abcde_guide || [];
  const careTips = (t('knowledge.careTips', { returnObjects: true }) as string[]) || data.general_care_tips || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-extrabold text-navy-900">{t('knowledge.title')}</h1>
            <Badge variant="success">
              <Cloud className="h-3 w-3" />
              {t('knowledge.offlineBadge')}
            </Badge>
          </div>
          <p className="text-sm text-slate-600 mt-0.5">
            {t('knowledge.subtitle', {
              derm: data.dermoscopic_count,
              clin: data.clinical_count,
            })}
          </p>
        </div>
        <Link to="/analyze" className="btn-primary text-xs">
          <ScanSearch className="h-4 w-4" />
          {t('knowledge.startOfflineBtn')}
        </Link>
      </div>

      {/* Instant Offline Skin Disease & Symptom Clinical Assessment */}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>
              {data.ui?.offline_assess_title || 'AI Skin Condition & Symptom Guide (All 65 Conditions)'}
            </CardTitle>
            <Badge variant="success">
              <Cloud className="h-3 w-3" />
              {t('knowledge.offlineBadge')}
            </Badge>
          </div>
          <CardDescription>
            {data.ui?.offline_assess_desc ||
              'Type any skin disease name or symptom in your own language to understand its meaning, symptoms, causes, and safe next steps.'}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={handleAssessSubmit} className="flex flex-wrap items-center gap-2">
            <Input
              value={assessQuery}
              onChange={(e) => setAssessQuery(e.target.value)}
              placeholder={
                data.ui?.offline_assess_placeholder ||
                'Type a skin condition or symptom (e.g. Psoriasis, Shingles, Ringworm, Itchy rash)...'
              }
              className="flex-1 min-w-[220px] text-xs sm:text-sm"
              disabled={assessLoading}
            />
            <button
              type="submit"
              disabled={assessLoading || assessQuery.trim().length < 2}
              className="btn-primary text-xs px-4 py-2.5 shrink-0"
            >
              {assessLoading ? '...' : data.ui?.offline_assess_btn || 'Explain Simply'}
            </button>
          </form>

          {assessResult && (
            <div className="space-y-3 pt-1">
              {assessResult.matches?.length > 0 ? (
                <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                  {assessResult.matches.map((m: any) => (
                    <div
                      key={m.code}
                      className="rounded-2xl border border-medical-200 bg-medical-50/40 p-4 space-y-2.5 text-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="text-sm font-extrabold text-navy-900">{m.simple_name || m.name}</p>
                          <p className="text-[11px] font-semibold text-medical-700">{m.clinical_group}</p>
                        </div>
                        <Badge variant={m.urgency === 'emergency' || m.urgency === 'high' ? 'danger' : 'medical'}>
                          {String(m.urgency || 'routine').toUpperCase()}
                        </Badge>
                      </div>
                      <p className="text-slate-700 leading-relaxed">{m.description}</p>
                      <div>
                        <p className="font-bold text-navy-900">
                          {data.ui?.common_symptoms || 'Common Symptoms'}:
                        </p>
                        <ul className="mt-0.5 space-y-0.5 text-slate-600">
                          {(m.symptoms || []).slice(0, 3).map((s: string, i: number) => (
                            <li key={i}>• {s}</li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <p className="font-bold text-navy-900">
                          {data.ui?.possible_causes || 'Possible Causes'}:
                        </p>
                        <ul className="mt-0.5 space-y-0.5 text-slate-600">
                          {(m.possible_causes || []).slice(0, 2).map((c: string, i: number) => (
                            <li key={i}>• {c}</li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <p className="font-bold text-navy-900">
                          {data.ui?.how_doctors_confirm || 'How Doctors Confirm Diagnosis'}:
                        </p>
                        <ul className="mt-0.5 space-y-0.5 text-slate-600">
                          {(m.diagnostic_methods_used_by_doctors || []).slice(0, 2).map((d: string, i: number) => (
                            <li key={i}>• {d}</li>
                          ))}
                        </ul>
                      </div>
                      <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-2.5 text-[11px] text-amber-950">
                        <strong>{data.ui?.recommended_next_steps || 'Next Steps'}:</strong>{' '}
                        {(m.recommended_next_steps || [])[0] || m.triage_note}
                      </div>
                      <button
                        type="button"
                        onClick={() => setSelectedCondition(m)}
                        className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-medical-300 bg-white px-3 py-2 text-[11.5px] font-bold text-medical-700 hover:bg-medical-50 transition-colors"
                      >
                        <BookOpen className="h-3.5 w-3.5" />
                        Full Diagnosis &amp; Care Guide
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-900">
                  {assessResult.uncertainty_note}
                </div>
              )}
              <p className="text-[11px] text-slate-500">{assessResult.uncertainty_note}</p>
            </div>
          )}
        </CardContent>
      </Card>

      {/* ABCDE Melanoma Guide */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-5 w-5 text-red-600" />
            <CardTitle>{t('knowledge.abcdeTitle')}</CardTitle>
          </div>
          <CardDescription>{t('knowledge.abcdeDesc')}</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
            {abcdeList.map((step: any) => (
              <div
                key={step.letter}
                className="min-w-0 rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 space-y-1.5"
              >
                <div className="flex items-center gap-2">
                  <span dir="ltr" className="bidi-isolate flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-xs font-extrabold text-white">
                    {step.letter}
                  </span>
                  <span className="text-xs font-extrabold text-navy-900 break-words">{step.title}</span>
                </div>
                <p className="text-[11.5px] leading-relaxed text-slate-600 break-words">{step.detail}</p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Search & Mode Filter */}
      <Card>
        <CardContent className="flex flex-wrap items-center gap-3 p-4">
          <div className="relative w-full sm:flex-1 sm:min-w-[220px]">
            <Search className="pointer-events-none absolute start-3 top-3 h-4 w-4 text-slate-400" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t('knowledge.searchPlaceholder')}
              className="ps-9 text-xs"
            />
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {[
              { id: 'all', label: t('knowledge.filterAll', { count: data.total_supported_entries }) },
              { id: 'dermoscopic', label: t('knowledge.filterDerm', { count: data.dermoscopic_count }) },
              { id: 'clinical', label: t('knowledge.filterClinical', { count: data.clinical_count }) },
              { id: 'reference', label: `Reference (${data.reference_count || 28})` },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setModeFilter(tab.id as any)}
                className={`rounded-xl px-3 py-2 text-xs font-bold transition-colors ${
                  modeFilter === tab.id
                    ? 'bg-navy-900 text-white'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                {tab.label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => setRiskOnly((r) => !r)}
              className={`rounded-xl px-3 py-2 text-xs font-bold transition-colors border ${
                riskOnly
                  ? 'border-red-300 bg-red-50 text-red-700'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              {t('knowledge.filterHighRisk')}
            </button>
          </div>
          <div className="w-full flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-100">
            {[
              { id: 'all', label: 'All Groups' },
              { id: 'inflammatory', label: 'Inflammatory' },
              { id: 'infection', label: 'Infections' },
              { id: 'pigment_hair', label: 'Pigment & Hair' },
              { id: 'high_risk', label: 'Malignant / High-Risk' },
            ].map((gf) => (
              <button
                key={gf.id}
                type="button"
                onClick={() => setGroupFilter(gf.id as any)}
                className={`rounded-lg px-2.5 py-1.5 text-[11px] font-bold transition-colors border ${
                  groupFilter === gf.id
                    ? 'border-medical-500 bg-medical-50 text-medical-700'
                    : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                }`}
              >
                {gf.label}
              </button>
            ))}
            <span className="ms-auto text-[11px] font-semibold text-slate-500">
              Showing {filtered.length} of {data.total_supported_entries} conditions
            </span>
          </div>
        </CardContent>
      </Card>

      {/* Condition Cards */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {filtered.map((item: any) => {
          const loc = getLocalizedCategory(item.code, {
            name: item.name,
            group: item.clinical_group,
            desc: item.description,
            triage: item.when_to_see_doctor,
          });
          return (
            <Card key={item.id} className="flex flex-col justify-between">
              <CardHeader className="space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <Badge variant={item.mode === 'clinical' ? 'medical' : item.mode === 'reference' ? 'success' : 'default'}>
                    {item.mode === 'clinical'
                      ? t('analyze.clinicalTitle').split('(')[0].trim()
                      : item.mode === 'reference'
                        ? 'Clinical Reference'
                        : t('analyze.dermoscopicTitle').split('(')[0].trim()}
                  </Badge>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {item.risk_level === 'high' && (
                      <Badge variant="danger">{t('home.priorityReview')}</Badge>
                    )}
                    <span dir="ltr" className="bidi-isolate rounded bg-navy-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-navy-900">
                      {item.code}
                    </span>
                  </div>
                </div>
                <div>
                  <CardTitle className="text-sm leading-snug">
                    {i18n.language !== 'en' ? item.simple_name || item.name : loc.name}
                  </CardTitle>
                  <CardDescription className="mt-0.5">
                    {i18n.language !== 'en' ? item.clinical_group : loc.group}
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 flex-1 flex flex-col justify-between">
                <div className="space-y-2.5">
                  <p className="text-xs leading-relaxed text-slate-600">
                    {i18n.language !== 'en' ? item.description : loc.desc}
                  </p>
                  {Array.isArray(item.symptoms) && item.symptoms.length > 0 && (
                    <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-2.5 space-y-1">
                      <p className="text-[11px] font-bold text-navy-900">
                        {data.ui?.common_symptoms || 'Common Symptoms'}
                      </p>
                      <ul className="space-y-0.5 text-[11px] text-slate-600 leading-snug">
                        {item.symptoms.slice(0, 3).map((sym: string, idx: number) => (
                          <li key={idx} className="flex gap-1.5">
                            <span className="font-bold text-medical-600 shrink-0">•</span>
                            <span>{sym}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
                <div className="space-y-2">
                  <div className="rounded-xl bg-amber-50/70 border border-amber-200/80 p-3 text-[11.5px] text-amber-950">
                    <strong>{t('knowledge.clinicalGuidance')}</strong>{' '}
                    {i18n.language !== 'en' ? item.when_to_see_doctor : loc.triage}
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedCondition(item)}
                    className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-bold text-navy-900 hover:border-medical-400 hover:bg-medical-50 hover:text-medical-700 transition-colors"
                  >
                    <BookOpen className="h-3.5 w-3.5" />
                    Full Diagnosis &amp; Care Guide
                  </button>
                  <p className="text-[10.5px] text-slate-400">
                    {t('knowledge.sourceLabel')} {item.source_dataset}
                  </p>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* General Care & Explicitly Excluded Conditions */}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4.5 w-4.5 text-emerald-600" />
              <CardTitle className="text-sm">{t('knowledge.generalCareTitle')}</CardTitle>
            </div>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2 text-xs text-slate-600 leading-relaxed">
              {careTips.map((tip: string, i: number) => (
                <li key={i} className="flex gap-2">
                  <span className="font-bold text-emerald-600">•</span>
                  <span>{tip}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4.5 w-4.5 text-amber-600" />
              <CardTitle className="text-sm">{t('knowledge.excludedTitle')}</CardTitle>
            </div>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-slate-600 leading-relaxed">
            <p>{t('knowledge.excludedIntro')}</p>
            <ul className="space-y-1.5">
              {(data.excluded_untrained_conditions || []).map((ex: string, i: number) => (
                <li key={i} className="flex gap-2">
                  <span className="font-bold text-amber-700">•</span>
                  <span>{ex}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>

      <MedicalDisclaimer />

      {/* Viewport-centered Clinical Condition Dossier Modal (Portal avoids Framer Motion transform traps) */}
      {selectedCondition &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            className="fixed inset-0 z-[100] flex items-center justify-center bg-black/75 backdrop-blur-sm p-3 sm:p-6"
            role="dialog"
            aria-modal="true"
            aria-labelledby="condition-dossier-title"
            onClick={() => setSelectedCondition(null)}
          >
            <div
              className="w-full max-w-3xl max-h-[88vh] overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={selectedCondition.risk_level === 'high' || selectedCondition.urgency === 'emergency' || selectedCondition.urgency === 'high' ? 'danger' : 'medical'}>
                      {selectedCondition.clinical_group}
                    </Badge>
                    <span dir="ltr" className="bidi-isolate rounded bg-navy-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-navy-900">
                      {selectedCondition.code}
                    </span>
                    {selectedCondition.urgency && (
                      <Badge variant={selectedCondition.urgency === 'emergency' || selectedCondition.urgency === 'high' ? 'danger' : 'default'}>
                        {String(selectedCondition.urgency).toUpperCase()} PRIORITY
                      </Badge>
                    )}
                  </div>
                  <h2 id="condition-dossier-title" className="text-lg font-extrabold text-navy-900 leading-snug">
                    {selectedCondition.simple_name || selectedCondition.name}
                  </h2>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedCondition(null)}
                  aria-label="Close condition guide"
                  className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-navy-900 shrink-0"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>

              <div className="p-5 space-y-4 text-xs leading-relaxed text-slate-700">
                <p className="text-sm text-slate-700">
                  {selectedCondition.clinical_assessment_summary || selectedCondition.description}
                </p>

                {(selectedCondition.common_body_sites || selectedCondition.contagious_status) && (
                  <div className="grid gap-3 sm:grid-cols-2">
                    {selectedCondition.common_body_sites && (
                      <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 space-y-1">
                        <p className="font-extrabold text-navy-900">Typical Body Sites</p>
                        <p>{selectedCondition.common_body_sites}</p>
                      </div>
                    )}
                    {selectedCondition.contagious_status && (
                      <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 space-y-1">
                        <p className="font-extrabold text-navy-900">Contagiousness</p>
                        <p>{selectedCondition.contagious_status}</p>
                      </div>
                    )}
                  </div>
                )}

                {Array.isArray(selectedCondition.symptoms) && selectedCondition.symptoms.length > 0 && (
                  <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 space-y-1.5">
                    <p className="font-extrabold text-navy-900 flex items-center gap-1.5">
                      <Stethoscope className="h-4 w-4 text-medical-600" />
                      {data.ui?.common_symptoms || 'Common Symptoms'}
                    </p>
                    <ul className="space-y-1">
                      {selectedCondition.symptoms.map((s: string, i: number) => (
                        <li key={i} className="flex gap-2">
                          <span className="font-bold text-medical-600 shrink-0">•</span>
                          <span>{s}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div className="grid gap-3 sm:grid-cols-2">
                  {Array.isArray(selectedCondition.possible_causes) && selectedCondition.possible_causes.length > 0 && (
                    <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-1.5">
                      <p className="font-extrabold text-navy-900">
                        {data.ui?.possible_causes || 'Possible Causes & Risk Factors'}
                      </p>
                      <ul className="space-y-1">
                        {selectedCondition.possible_causes.map((c: string, i: number) => (
                          <li key={i} className="flex gap-2">
                            <span className="font-bold text-medical-600 shrink-0">•</span>
                            <span>{c}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {Array.isArray(selectedCondition.diagnostic_methods_used_by_doctors) &&
                    selectedCondition.diagnostic_methods_used_by_doctors.length > 0 && (
                      <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-1.5">
                        <p className="font-extrabold text-navy-900">
                          {data.ui?.how_doctors_confirm || 'How Doctors Confirm Diagnosis'}
                        </p>
                        <ul className="space-y-1">
                          {selectedCondition.diagnostic_methods_used_by_doctors.map((d: string, i: number) => (
                            <li key={i} className="flex gap-2">
                              <span className="font-bold text-navy-700 shrink-0">•</span>
                              <span>{d}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                </div>

                {Array.isArray(selectedCondition.differential_diagnoses) &&
                  selectedCondition.differential_diagnoses.length > 0 && (
                    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-1.5">
                      <p className="font-extrabold text-navy-900">
                        Similar Conditions Doctors Commonly Rule Out (Differential Diagnosis)
                      </p>
                      <div className="flex flex-wrap gap-1.5 pt-0.5">
                        {selectedCondition.differential_diagnoses.map((d: string, i: number) => (
                          <span
                            key={i}
                            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-navy-900"
                          >
                            {d}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                {Array.isArray(selectedCondition.self_care_and_prevention) &&
                  selectedCondition.self_care_and_prevention.length > 0 && (
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 space-y-1.5">
                      <p className="font-extrabold text-emerald-950 flex items-center gap-1.5">
                        <ShieldCheck className="h-4 w-4 text-emerald-600" />
                        Self-Care &amp; Prevention (Non-Prescription Support)
                      </p>
                      <ul className="space-y-1 text-emerald-950">
                        {selectedCondition.self_care_and_prevention.map((tip: string, i: number) => (
                          <li key={i} className="flex gap-2">
                            <span className="font-bold text-emerald-600 shrink-0">•</span>
                            <span>{tip}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                {Array.isArray(selectedCondition.when_to_seek_urgent_care) &&
                  selectedCondition.when_to_seek_urgent_care.length > 0 && (
                    <div className="rounded-xl border border-red-200 bg-red-50 p-4 space-y-1.5 text-red-950">
                      <p className="font-extrabold flex items-center gap-1.5">
                        <AlertTriangle className="h-4 w-4 text-red-600" />
                        {data.ui?.urgent_warning_signs || 'When to Seek Urgent Medical Care'}
                      </p>
                      <ul className="space-y-1">
                        {selectedCondition.when_to_seek_urgent_care.map((w: string, i: number) => (
                          <li key={i} className="flex gap-2">
                            <span className="font-bold text-red-600 shrink-0">•</span>
                            <span>{w}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                <p className="text-[11px] text-slate-500 border-t border-slate-100 pt-3">
                  {selectedCondition.mode === 'reference' || selectedCondition.source_type === 'clinical_reference'
                    ? 'Clinical Reference Guide (not a separate PyTorch image class — used to ground the AI Assistant & educational lookup). '
                    : 'AI Vision-trained condition class + curated clinical reference. '}
                  Educational reference only — never replaces an in-person dermatologist examination. Source:{' '}
                  {selectedCondition.source_dataset}
                </p>
              </div>

              <div className="sticky bottom-0 flex flex-wrap items-center justify-end gap-2 border-t border-slate-200 bg-white px-5 py-3.5">
                <Link
                  to="/assistant"
                  onClick={() => setSelectedCondition(null)}
                  className="btn-secondary px-4 py-2 text-xs"
                >
                  <MessageSquare className="h-3.5 w-3.5" />
                  Ask AI Assistant
                </Link>
                <Link
                  to="/analyze"
                  onClick={() => setSelectedCondition(null)}
                  className="btn-primary px-4 py-2 text-xs"
                >
                  <ScanSearch className="h-3.5 w-3.5" />
                  Scan This Area Now
                </Link>
                <button
                  type="button"
                  onClick={() => setSelectedCondition(null)}
                  className="btn-secondary px-4 py-2 text-xs"
                >
                  Close
                </button>
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
