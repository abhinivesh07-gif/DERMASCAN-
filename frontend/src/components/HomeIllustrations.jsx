import React from 'react';
import { useTranslation } from 'react-i18next';
import { Cpu, ShieldCheck, Layers, Globe, CheckCircle2 } from 'lucide-react';
import { getDirection } from '../i18n';

/**
 * Custom offline vector AI Medical Imaging Illustration for the Hero Split-Screen.
 * Zero external image/CDN calls; fully localized across all 14 languages.
 */
export function HeroMedicalIllustration({ health }) {
  const { t, i18n } = useTranslation();
  const modelReady = Boolean(health?.model_loaded);
  const currentDir = getDirection(i18n.language);

  return (
    <div className="relative mx-auto w-full max-w-xl" dir={currentDir}>
      {/* Ambient cyan & light-blue glow */}
      <div className="pointer-events-none absolute -inset-4 rounded-[32px] bg-gradient-to-tr from-medical-400/25 via-cyan-300/20 to-navy-600/20 blur-2xl" />

      {/* Main Glassmorphic Medical Imaging Frame */}
      <div className="relative overflow-hidden rounded-[26px] border border-white/25 bg-gradient-to-br from-navy-950 via-navy-900 to-[#0e3966] p-5 sm:p-6 text-white shadow-2xl">
        {/* Top Window Status Bar */}
        <div className="flex items-center justify-between gap-2 border-b border-white/10 pb-3.5">
          <div className="flex items-center gap-2 min-w-0">
            <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-cyan-400 animate-pulse" />
            <span className="text-xs font-bold tracking-wide text-cyan-100 truncate">
              {t('home.illusHeader')}
            </span>
          </div>
          <span className="shrink-0 rounded-full border border-cyan-400/30 bg-cyan-400/15 px-2.5 py-0.5 text-[10px] font-bold text-cyan-200">
            {modelReady ? t('home.illusReady') : t('home.illusLocal')}
          </span>
        </div>

        {/* Vector Dermoscopic Optical Reticle + Visual Attention Schematic */}
        <div className="relative mt-4 overflow-hidden rounded-2xl border border-white/10 bg-[#071a31] p-4" dir="ltr">
          <svg
            viewBox="0 0 460 230"
            className="w-full h-auto"
            role="img"
            aria-label={t('home.illusHeader')}
          >
            <defs>
              <radialGradient id="camHeat" cx="50%" cy="50%" r="50%">
                <stop offset="0%" stopColor="#f97316" stopOpacity="0.88" />
                <stop offset="42%" stopColor="#eab308" stopOpacity="0.58" />
                <stop offset="72%" stopColor="#38bdf8" stopOpacity="0.28" />
                <stop offset="100%" stopColor="#071a31" stopOpacity="0" />
              </radialGradient>
              <linearGradient id="scanBeam" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#38bdf8" stopOpacity="0" />
                <stop offset="50%" stopColor="#38bdf8" stopOpacity="0.9" />
                <stop offset="100%" stopColor="#38bdf8" stopOpacity="0" />
              </linearGradient>
              <pattern id="medGrid" width="20" height="20" patternUnits="userSpaceOnUse">
                <path
                  d="M 20 0 L 0 0 0 20"
                  fill="none"
                  stroke="#38bdf8"
                  strokeOpacity="0.08"
                  strokeWidth="1"
                />
              </pattern>
            </defs>

            <rect width="460" height="230" fill="url(#medGrid)" />

            <g transform="translate(115, 115)">
              <circle r="76" fill="none" stroke="#38bdf8" strokeOpacity="0.25" strokeWidth="1.5" strokeDasharray="4 4" />
              <circle r="56" fill="#0d2c4f" stroke="#7dd3fc" strokeOpacity="0.55" strokeWidth="1.5" />
              <ellipse cx="4" cy="-2" rx="40" ry="32" fill="url(#camHeat)" />
              <path
                d="M -22 -4 C -18 -24, 14 -26, 24 -8 C 30 6, 16 24, -4 22 C -20 20, -26 10, -22 -4 Z"
                fill="none"
                stroke="#f8fafc"
                strokeOpacity="0.75"
                strokeWidth="1.5"
                strokeDasharray="3 3"
              />
              <path d="M -68 -48 V -68 H -48" fill="none" stroke="#38bdf8" strokeWidth="2.5" strokeLinecap="round" />
              <path d="M 48 -68 H 68 V -48" fill="none" stroke="#38bdf8" strokeWidth="2.5" strokeLinecap="round" />
              <path d="M -68 48 V 68 H -48" fill="none" stroke="#38bdf8" strokeWidth="2.5" strokeLinecap="round" />
              <path d="M 48 68 H 68 V 48" fill="none" stroke="#38bdf8" strokeWidth="2.5" strokeLinecap="round" />
              <line x1="-82" y1="0" x2="82" y2="0" stroke="url(#scanBeam)" strokeWidth="1.5" />
              <line x1="0" y1="-82" x2="0" y2="82" stroke="#38bdf8" strokeOpacity="0.25" strokeWidth="1" />
              <rect
                x="-66"
                y="-1.5"
                width="132"
                height="3"
                rx="1.5"
                fill="url(#scanBeam)"
                className="animate-scan-sweep"
              />
            </g>

            <g stroke="#38bdf8" strokeOpacity="0.45" strokeWidth="1.4" fill="none">
              <path d="M 196 80 C 232 80, 232 62, 268 62" />
              <path d="M 196 115 C 232 115, 232 115, 268 115" />
              <path d="M 196 150 C 232 150, 232 168, 268 168" />
            </g>
            <g fill="#38bdf8">
              <circle cx="196" cy="80" r="3" />
              <circle cx="196" cy="115" r="3.5" />
              <circle cx="196" cy="150" r="3" />
            </g>

            <g transform="translate(274, 34)">
              <rect width="168" height="44" rx="10" fill="#102e52" stroke="#38bdf8" strokeOpacity="0.4" />
              <text x="12" y="19" fill="#7dd3fc" fontSize="9" fontWeight="700">
                {t('home.illusStep1Title')}
              </text>
              <text x="12" y="34" fill="#e2e8f0" fontSize="10" fontWeight="600">
                {t('home.illusStep1Sub')}
              </text>
            </g>

            <g transform="translate(274, 92)">
              <rect width="168" height="46" rx="10" fill="#0e4a7b" stroke="#38bdf8" strokeOpacity="0.7" />
              <text x="12" y="19" fill="#bae6fd" fontSize="9" fontWeight="700">
                {t('home.illusStep2Title')}
              </text>
              <text x="12" y="35" fill="#ffffff" fontSize="10" fontWeight="700">
                {t('home.illusStep2Sub')}
              </text>
            </g>

            <g transform="translate(274, 152)">
              <rect width="168" height="44" rx="10" fill="#102e52" stroke="#34d399" strokeOpacity="0.45" />
              <text x="12" y="19" fill="#6ee7b7" fontSize="9" fontWeight="700">
                {t('home.illusStep3Title')}
              </text>
              <text x="12" y="34" fill="#e2e8f0" fontSize="10" fontWeight="600">
                {t('home.illusStep3Sub')}
              </text>
            </g>
          </svg>
        </div>

        {/* Bottom Glassmorphic Benefit Chips */}
        <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {[
            { icon: Cpu, label: t('home.illusChip1Label'), value: t('home.illusChip1Val') },
            { icon: Layers, label: t('home.illusChip2Label'), value: t('home.illusChip2Val') },
            { icon: ShieldCheck, label: t('home.illusChip3Label'), value: t('home.illusChip3Val') },
            { icon: Globe, label: t('home.illusChip4Label'), value: t('home.illusChip4Val') },
          ].map(({ icon: Icon, label, value }) => (
            <div
              key={label}
              className="min-w-0 rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 backdrop-blur-sm"
            >
              <div className="flex items-center gap-1.5 text-[10px] font-semibold text-cyan-200/90">
                <Icon className="h-3.5 w-3.5 text-cyan-300 shrink-0" />
                <span className="truncate">{label}</span>
              </div>
              <p className="mt-1 text-xs font-extrabold text-white truncate">{value}</p>
            </div>
          ))}
        </div>

        <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-medical-200/85">
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
            <span>{t('home.illusFooter')}</span>
          </span>
          <span
            dir="ltr"
            className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 text-[10px] font-bold text-emerald-200 tabular-nums"
          >
            72 AI + 28 Ref • Zero-Retention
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
