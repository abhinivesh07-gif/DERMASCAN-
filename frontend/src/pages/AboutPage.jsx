import React, { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ShieldCheck,
  Lock,
  BookOpen,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
} from 'lucide-react';
import { fetchModelInfo } from '../services/api';
import { getLocalizedCategory } from '../i18n';
import MedicalDisclaimer from '../components/MedicalDisclaimer';

export default function AboutPage() {
  const { t } = useTranslation();
  const [info, setInfo] = useState(null);
  const [activeModelTab, setActiveModelTab] = useState('dermoscopic');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    fetchModelInfo()
      .then((data) => setInfo(data))
      .catch((err) => setError(err.message || 'Unable to load platform details.'))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="med-card p-10 text-center text-sm text-slate-500">
        {t('about.title')}...
      </div>
    );
  }

  if (error || !info) {
    return (
      <div className="med-card border-red-200 bg-red-50 p-6 text-sm text-red-700">
        {error || 'Information is currently unavailable.'}
      </div>
    );
  }

  const activeModel = info.models?.[activeModelTab] || info;
  const evalMetrics = activeModel.evaluation_metrics;
  const overall = evalMetrics?.overall;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-extrabold text-navy-900">{t('about.title')}</h1>
        <p className="text-sm text-slate-600">{t('about.subtitle')}</p>
      </div>

      {/* Overview & Dataset Attribution */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="med-card p-6 space-y-3">
          <div className="flex items-center gap-2 text-navy-900">
            <ShieldCheck className="h-5 w-5 text-medical-600" />
            <h2 className="text-base font-bold">{t('about.helpsTitle')}</h2>
          </div>
          <p className="text-xs leading-relaxed text-slate-600">{t('about.helpsIntro')}</p>
          <ul className="space-y-2 text-xs text-slate-600 leading-relaxed">
            {[1, 2, 3, 4].map((num) => (
              <li key={num}>• {t(`about.helps${num}`)}</li>
            ))}
          </ul>
        </div>

        <div className="med-card p-6 space-y-3">
          <div className="flex items-center gap-2 text-navy-900">
            <BookOpen className="h-5 w-5 text-medical-600" />
            <h2 className="text-base font-bold">{t('about.datasetsTitle')}</h2>
          </div>
          <p className="text-xs leading-relaxed text-slate-600">{t('about.datasetsDesc')}</p>
          <div className="rounded-xl bg-medical-50/70 border border-medical-100 p-3.5 text-xs space-y-1.5">
            <p className="font-bold text-navy-900">{t('about.honestTitle')}</p>
            <p className="text-slate-700 leading-relaxed">{t('about.honestDesc')}</p>
          </div>
        </div>
      </div>

      {/* Real Held-Out Test Set Evaluation Metrics */}
      <div className="med-card p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-navy-900">
            <BarChart3 className="h-5 w-5 text-medical-600" />
            <h2 className="text-base font-bold">{t('about.perfTitle')}</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveModelTab('dermoscopic')}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold ${
                activeModelTab === 'dermoscopic'
                  ? 'bg-navy-900 text-white'
                  : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
              }`}
            >
              {t('about.tabDerm')}
            </button>
            <button
              type="button"
              onClick={() => setActiveModelTab('clinical')}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold ${
                activeModelTab === 'clinical'
                  ? 'bg-medical-600 text-white'
                  : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
              }`}
            >
              {t('about.tabClin')}
            </button>
          </div>
        </div>

        {evalMetrics && (
          <div className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 border border-emerald-200 px-3 py-1 text-xs font-bold text-emerald-700">
            <CheckCircle2 className="h-3.5 w-3.5" />
            {t('about.measuredOn', {
              samples: evalMetrics.test_samples,
              classes: evalMetrics.classes.length,
            })}
          </div>
        )}

        {overall ? (
          <>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[
                { label: t('about.overallAcc'), val: `${(overall.accuracy * 100).toFixed(1)}%` },
                {
                  label: t('about.avgSens'),
                  val: `${((overall.macro_sensitivity ?? overall.macro_recall) * 100).toFixed(1)}%`,
                },
                {
                  label: t('about.avgSpec'),
                  val:
                    overall.macro_specificity != null
                      ? `${(overall.macro_specificity * 100).toFixed(1)}%`
                      : '—',
                },
                {
                  label: t('about.avgPrec'),
                  val: `${(overall.macro_precision * 100).toFixed(1)}%`,
                },
              ].map((m) => (
                <div
                  key={m.label}
                  className="rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 text-center"
                >
                  <p className="text-[11px] font-semibold text-slate-500">{m.label}</p>
                  <p className="mt-1 text-xl font-extrabold text-navy-900 tabular-nums">{m.val}</p>
                </div>
              ))}
            </div>

            {/* Mobile-Friendly Stacked Metric Cards (< sm: zero horizontal clipping on 360px phones) */}
            <div className="grid gap-2.5 sm:hidden min-w-0">
              {evalMetrics.classes.map((c) => {
                const pc = evalMetrics.per_class[c];
                const loc = getLocalizedCategory(c, { name: pc.short_name });
                return (
                  <div
                    key={c}
                    className="min-w-0 overflow-hidden rounded-xl border border-slate-200 bg-slate-50/80 p-3 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5 min-w-0">
                      <div className="min-w-0 flex-1 flex flex-wrap items-center gap-1.5">
                        <span
                          dir="ltr"
                          className="bidi-isolate max-w-full break-all rounded bg-navy-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-navy-800"
                        >
                          {c}
                        </span>
                        <span className="min-w-0 break-words text-xs font-bold text-navy-900">
                          {loc.name}
                        </span>
                      </div>
                      <span
                        dir="ltr"
                        className="bidi-isolate shrink-0 text-[11px] font-semibold text-slate-500 tabular-nums"
                      >
                        {pc.support} {t('about.colCases')}
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-1.5 text-center min-w-0">
                      <div className="min-w-0 rounded-lg bg-white/80 border border-slate-200/70 px-1 py-1.5">
                        <p className="text-[10px] text-slate-500 truncate">{t('about.colPrecision')}</p>
                        <p dir="ltr" className="bidi-isolate text-xs font-extrabold text-navy-900 tabular-nums">
                          {(pc.precision * 100).toFixed(1)}%
                        </p>
                      </div>
                      <div className="min-w-0 rounded-lg bg-white/80 border border-slate-200/70 px-1 py-1.5">
                        <p className="text-[10px] text-slate-500 truncate">{t('about.colSensitivity')}</p>
                        <p dir="ltr" className="bidi-isolate text-xs font-extrabold text-navy-900 tabular-nums">
                          {((pc.sensitivity ?? pc.recall) * 100).toFixed(1)}%
                        </p>
                      </div>
                      <div className="min-w-0 rounded-lg bg-white/80 border border-slate-200/70 px-1 py-1.5">
                        <p className="text-[10px] text-slate-500 truncate">{t('about.colSpecificity')}</p>
                        <p dir="ltr" className="bidi-isolate text-xs font-extrabold text-navy-900 tabular-nums">
                          {pc.specificity != null ? `${(pc.specificity * 100).toFixed(1)}%` : '—'}
                        </p>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Full Validation Table (sm+ viewports) */}
            <div className="hidden sm:block overflow-x-auto max-w-full" data-lenis-prevent>
              <table className="w-full text-start text-xs border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 bg-navy-900 text-white">
                    <th className="py-2.5 px-3 text-start rounded-ss-lg">
                      {t('about.colCategory')}
                    </th>
                    <th className="py-2.5 px-2 text-end">{t('about.colPrecision')}</th>
                    <th className="py-2.5 px-2 text-end">{t('about.colSensitivity')}</th>
                    <th className="py-2.5 px-2 text-end">{t('about.colSpecificity')}</th>
                    <th className="py-2.5 px-3 text-end rounded-se-lg">{t('about.colCases')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {evalMetrics.classes.map((c) => {
                    const pc = evalMetrics.per_class[c];
                    const loc = getLocalizedCategory(c, { name: pc.short_name });
                    return (
                      <tr key={c} className="hover:bg-medical-50/40">
                        <td className="py-2.5 px-3 font-semibold text-navy-900">
                          <span dir="ltr" className="bidi-isolate me-2 inline-block rounded bg-navy-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-navy-800">
                            {c}
                          </span>
                          {loc.name}
                        </td>
                        <td className="py-2.5 px-2 text-end tabular-nums">
                          <span dir="ltr" className="bidi-isolate">{(pc.precision * 100).toFixed(1)}%</span>
                        </td>
                        <td className="py-2.5 px-2 text-end tabular-nums">
                          <span dir="ltr" className="bidi-isolate">{((pc.sensitivity ?? pc.recall) * 100).toFixed(1)}%</span>
                        </td>
                        <td className="py-2.5 px-2 text-end tabular-nums">
                          <span dir="ltr" className="bidi-isolate">
                            {pc.specificity != null ? `${(pc.specificity * 100).toFixed(1)}%` : '—'}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 text-end text-slate-500 tabular-nums">
                          <span dir="ltr" className="bidi-isolate">{pc.support}</span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-xl p-4">
            Validation metrics for <strong>{activeModelTab}</strong> mode are currently unavailable.
          </p>
        )}
      </div>

      {/* Privacy & Limitations */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="med-card p-6 space-y-3">
          <div className="flex items-center gap-2 text-navy-900">
            <Lock className="h-5 w-5 text-emerald-600" />
            <h2 className="text-base font-bold">{t('about.privacyTitle')}</h2>
          </div>
          <ul className="space-y-2 text-xs text-slate-600 leading-relaxed">
            {[1, 2, 3, 4].map((num) => (
              <li key={num}>• {t(`about.privacy${num}`)}</li>
            ))}
          </ul>
        </div>

        <div className="med-card p-6 space-y-3">
          <div className="flex items-center gap-2 text-navy-900">
            <AlertTriangle className="h-5 w-5 text-amber-600" />
            <h2 className="text-base font-bold">{t('about.limitsTitle')}</h2>
          </div>
          <ul className="space-y-2 text-xs text-slate-600 leading-relaxed">
            {['lim1', 'lim2', 'lim3'].map((k) => (
              <li key={k}>• {t(`pdf.${k}`)}</li>
            ))}
          </ul>
        </div>
      </div>

      <MedicalDisclaimer />
    </div>
  );
}
