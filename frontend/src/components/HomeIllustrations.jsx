import React from 'react';
import { useTranslation } from 'react-i18next';
import { Cpu, ShieldCheck, Layers, Globe, CheckCircle2 } from 'lucide-react';
import { getDirection } from '../i18n';

/**
 * Calm, editorial Clinical Screening Overview card for the Hero Split-Screen.
 * Matte surface, 1px hairline borders, zero glow/radar effects; localized across 14 languages.
 */
export function HeroMedicalIllustration({ health }) {
  const { t, i18n } = useTranslation();
  const modelReady = Boolean(health?.model_loaded);
  const currentDir = getDirection(i18n.language);

  const steps = [
    {
      num: '01',
      title: t('home.illusStep1Title'),
      sub: t('home.illusStep1Sub'),
      badge: t('home.illusBadgePass'),
      badgeCls: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    },
    {
      num: '02',
      title: t('home.illusStep2Title'),
      sub: t('home.illusStep2Sub'),
      badge: t('home.illusBadgeCalibrated'),
      badgeCls: 'border-slate-200 bg-slate-100 text-slate-700',
    },
    {
      num: '03',
      title: t('home.illusStep3Title'),
      sub: t('home.illusStep3Sub'),
      badge: t('home.illusBadgePrivate'),
      badgeCls: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    },
  ];

  return (
    <div className="relative mx-auto w-full max-w-xl" dir={currentDir}>
      <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white dark:bg-[#141917] dark:border-[#26302c] p-5 sm:p-6 shadow-sm">
        {/* Card Header */}
        <div className="flex items-center justify-between gap-3 border-b border-slate-100 dark:border-[#232c28] pb-3.5">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              {t('home.illusOverviewLabel')}
            </p>
            <p className="mt-0.5 text-sm font-bold text-navy-900 truncate">
              {t('home.illusHeader')}
            </p>
          </div>
          <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[10.5px] font-semibold text-emerald-800">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-600" />
            {modelReady ? t('home.illusReady') : t('home.illusLocal')}
          </span>
        </div>

        {/* 3 Clean Numbered Workflow Rows */}
        <div className="mt-4 space-y-2.5">
          {steps.map((s) => (
            <div
              key={s.num}
              className="flex items-center justify-between gap-3 rounded-xl border border-slate-200/80 bg-slate-50/70 dark:bg-[#181e1b] dark:border-[#26302c] px-3.5 py-3"
            >
              <div className="flex items-center gap-3 min-w-0">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white dark:bg-[#111513] dark:border-[#2c3733] text-xs font-mono font-bold text-navy-900 tabular-nums">
                  {s.num}
                </span>
                <div className="min-w-0">
                  <p className="text-[11px] font-semibold text-slate-500 truncate">{s.title}</p>
                  <p className="text-xs sm:text-[13px] font-bold text-navy-900 truncate">{s.sub}</p>
                </div>
              </div>
              <span
                className={`shrink-0 rounded-md border px-2 py-0.5 text-[10px] font-semibold ${s.badgeCls}`}
              >
                {s.badge}
              </span>
            </div>
          ))}
        </div>

        {/* 2x2 Calm Summary Metrics */}
        <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {[
            { icon: Cpu, label: t('home.illusChip1Label'), value: t('home.illusChip1Val') },
            { icon: Layers, label: t('home.illusChip2Label'), value: t('home.illusChip2Val') },
            { icon: ShieldCheck, label: t('home.illusChip3Label'), value: t('home.illusChip3Val') },
            { icon: Globe, label: t('home.illusChip4Label'), value: t('home.illusChip4Val') },
          ].map(({ icon: Icon, label, value }) => (
            <div
              key={label}
              className="min-w-0 rounded-xl border border-slate-200/80 bg-white dark:bg-[#111513] dark:border-[#242e2a] px-3.5 py-2.5"
            >
              <div className="flex items-center gap-1.5 text-[10.5px] font-medium text-slate-500">
                <Icon className="h-3.5 w-3.5 text-medical-600 shrink-0" />
                <span className="truncate">{label}</span>
              </div>
              <p className="mt-0.5 text-xs font-bold text-navy-900 truncate">{value}</p>
            </div>
          ))}
        </div>

        {/* Card Footer */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 dark:border-[#232c28] pt-3 text-[11px] text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
            <span>{t('home.illusFooter')}</span>
          </span>
          <span
            className="font-mono text-[10.5px] font-semibold text-slate-500 tabular-nums"
          >
            {t('home.illusZeroStored')}
          </span>
        </div>
      </div>
    </div>
  );
}

/**
 * Abstract, non-photographic schematic medical emblems for each of the 7 HAM10000
 * lesion categories so no misleading or fake clinical photography is ever displayed.
 */
export function LesionSchematicIcon({ code }) {
  const palette = {
    mel: { bg: '#FEF2F2', ring: '#DC2626', accent: '#991B1B' },
    nv: { bg: '#EFF6FF', ring: '#1D4ED8', accent: '#1E3A8A' },
    bcc: { bg: '#FFF7ED', ring: '#EA580C', accent: '#9A3412' },
    akiec: { bg: '#FFFBEB', ring: '#D97706', accent: '#92400E' },
    bkl: { bg: '#F0F9FF', ring: '#0284C7', accent: '#075985' },
    df: { bg: '#F5F3FF', ring: '#7C3AED', accent: '#4C1D95' },
    vasc: { bg: '#FDF2F8', ring: '#DB2777', accent: '#9D174D' },
  }[code] || { bg: '#F0F9FF', ring: '#0284C7', accent: '#0B2545' };

  return (
    <div
      className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border"
      style={{ backgroundColor: palette.bg, borderColor: `${palette.ring}33` }}
      aria-hidden="true"
    >
      <svg viewBox="0 0 44 44" className="h-8 w-8">
        <circle
          cx="22"
          cy="22"
          r="17"
          fill="none"
          stroke={palette.ring}
          strokeWidth="1.5"
          strokeDasharray="3 2.5"
          opacity="0.65"
        />
        {code === 'mel' && (
          <>
            <path
              d="M15 20 C16 12, 27 11, 30 18 C33 24, 26 32, 18 30 C13 28, 13 24, 15 20 Z"
              fill={palette.ring}
              opacity="0.28"
              stroke={palette.accent}
              strokeWidth="1.6"
            />
            <circle cx="24" cy="20" r="3.2" fill={palette.accent} />
          </>
        )}
        {code === 'nv' && (
          <circle
            cx="22"
            cy="22"
            r="8.5"
            fill={palette.ring}
            opacity="0.28"
            stroke={palette.accent}
            strokeWidth="1.8"
          />
        )}
        {code === 'bcc' && (
          <>
            <circle
              cx="22"
              cy="22"
              r="9.5"
              fill={palette.ring}
              opacity="0.2"
              stroke={palette.accent}
              strokeWidth="2"
            />
            <circle cx="22" cy="22" r="4" fill="none" stroke={palette.ring} strokeWidth="1.6" />
          </>
        )}
        {code === 'akiec' && (
          <polygon
            points="22,11 31,17 29,29 15,29 13,17"
            fill={palette.ring}
            opacity="0.24"
            stroke={palette.accent}
            strokeWidth="1.7"
          />
        )}
        {code === 'bkl' && (
          <>
            <ellipse
              cx="22"
              cy="22"
              rx="10"
              ry="7.5"
              fill={palette.ring}
              opacity="0.25"
              stroke={palette.accent}
              strokeWidth="1.7"
            />
            <circle cx="19" cy="21" r="1.4" fill={palette.accent} />
            <circle cx="25" cy="23" r="1.4" fill={palette.accent} />
          </>
        )}
        {code === 'df' && (
          <>
            <circle cx="22" cy="22" r="10" fill={palette.ring} opacity="0.2" />
            <circle cx="22" cy="22" r="4.8" fill="#ffffff" stroke={palette.accent} strokeWidth="1.7" />
          </>
        )}
        {code === 'vasc' && (
          <>
            <circle cx="18" cy="20" r="4.2" fill={palette.ring} opacity="0.45" />
            <circle cx="26" cy="20" r="3.6" fill={palette.ring} opacity="0.6" />
            <circle cx="22" cy="26" r="4" fill={palette.accent} opacity="0.5" />
          </>
        )}
      </svg>
    </div>
  );
}
