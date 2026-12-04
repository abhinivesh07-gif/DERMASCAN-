import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Search,
  ShieldAlert,
  ScanSearch,
  CheckCircle2,
  AlertTriangle,
  WifiOff,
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
  const [modeFilter, setModeFilter] = useState<'all' | 'dermoscopic' | 'clinical'>('all');
  const [riskOnly, setRiskOnly] = useState(false);
  const [assessQuery, setAssessQuery] = useState('');
  const [assessLoading, setAssessLoading] = useState(false);
  const [assessResult, setAssessResult] = useState<any>(null);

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
        if (active) setError(err.message || 'Unable to load offline knowledge centre.');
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
        (Array.isArray(item.symptoms) &&
          item.symptoms.some((s: string) => s.toLowerCase().includes(q)))
      );
    });
  }, [data, search, modeFilter, riskOnly]);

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
              <WifiOff className="h-3 w-3" />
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
              {data.ui?.offline_assess_title || 'Offline Skin Condition & Symptom Guide (All 65 Conditions)'}
            </CardTitle>
            <Badge variant="success">
              <WifiOff className="h-3 w-3" />
              {t('knowledge.offlineBadge')}
            </Badge>
          </div>
          <CardDescription>
            {data.ui?.offline_assess_desc ||
              'Type any skin disease name or symptom in your own language to understand its meaning, symptoms, causes, and safe next steps — works 100% offline.'}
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
                  <Badge variant={item.mode === 'clinical' ? 'medical' : 'default'}>
                    {item.mode === 'clinical'
                      ? t('analyze.clinicalTitle').split('(')[0].trim()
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
    </div>
  );
}
