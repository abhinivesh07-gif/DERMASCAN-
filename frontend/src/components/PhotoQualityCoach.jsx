import React from 'react';
import { motion } from 'framer-motion';
import {
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Focus,
  Sun,
  Maximize2,
  Scan,
  Camera,
  UploadCloud,
} from 'lucide-react';

const STATUS_STYLE = {
  pass: {
    pill: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    icon: CheckCircle2,
    iconColor: 'text-emerald-600 dark:text-emerald-400',
    dot: 'bg-emerald-500',
  },
  warn: {
    pill: 'border-amber-200 bg-amber-50 text-amber-800',
    icon: AlertTriangle,
    iconColor: 'text-amber-600 dark:text-amber-400',
    dot: 'bg-amber-500',
  },
  fail: {
    pill: 'border-red-200 bg-red-50 text-red-700',
    icon: XCircle,
    iconColor: 'text-red-600 dark:text-red-400',
    dot: 'bg-red-500',
  },
};

const GRADE_THEME = {
  excellent: {
    container: 'border-emerald-200 bg-emerald-50/40 dark:border-emerald-900/60 dark:bg-emerald-950/25',
    ringStroke: '#10b981',
    badge: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300',
    scoreText: 'text-emerald-700 dark:text-emerald-400',
  },
  fair: {
    container: 'border-amber-200 bg-amber-50/40 dark:border-amber-900/60 dark:bg-amber-950/25',
    ringStroke: '#f59e0b',
    badge: 'bg-amber-100 text-amber-900 dark:bg-amber-950/70 dark:text-amber-300',
    scoreText: 'text-amber-800 dark:text-amber-400',
  },
  poor: {
    container: 'border-red-200 bg-red-50/90 dark:border-red-900/70 dark:bg-red-950/35',
    ringStroke: '#ef4444',
    badge: 'bg-red-100 text-red-800 dark:bg-red-950/80 dark:text-red-300',
    scoreText: 'text-red-700 dark:text-red-400',
  },
};

/**
 * Interactive Pre-Scan Photo Quality & Lighting Coach card shown immediately
 * after selecting or capturing a skin photo on AnalyzePage.
 */
export default function PhotoQualityCoach({
  quality,
  onRetakeCamera,
  onChooseAnother,
  disabled = false,
}) {
  if (!quality || !quality.metrics) return null;

  const gradeTheme = GRADE_THEME[quality.grade] || GRADE_THEME.fair;
  const radius = 22;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - Math.max(0, Math.min(100, quality.score)) / 100);

  const tiles = [
    {
      key: 'sharpness',
      title: 'Focus & Sharpness',
      icon: Focus,
      metric: quality.metrics.sharpness,
    },
    {
      key: 'lighting',
      title: 'Lighting & Glare',
      icon: Sun,
      metric: quality.metrics.lighting,
    },
    {
      key: 'framing',
      title: 'Framing & Distance',
      icon: Maximize2,
      metric: quality.metrics.framing,
    },
    {
      key: 'resolution',
      title: 'Resolution',
      icon: Scan,
      metric: quality.metrics.resolution,
    },
  ];

  return (
    <motion.div
      data-testid="photo-quality-coach"
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.32, ease: [0.22, 1, 0.36, 1] }}
      className={`rounded-2xl border p-4 space-y-3.5 ${gradeTheme.container}`}
    >
      {/* Header Row with Animated Quality Score Ring */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="relative flex h-14 w-14 shrink-0 items-center justify-center">
            <svg className="h-14 w-14 -rotate-90" viewBox="0 0 56 56" aria-hidden="true">
              <circle
                cx="28"
                cy="28"
                r={radius}
                fill="none"
                stroke="currentColor"
                strokeWidth="4.5"
                className="text-slate-200 dark:text-slate-700/70"
              />
              <motion.circle
                cx="28"
                cy="28"
                r={radius}
                fill="none"
                stroke={gradeTheme.ringStroke}
                strokeWidth="4.5"
                strokeLinecap="round"
                strokeDasharray={circumference}
                initial={{ strokeDashoffset: circumference }}
                animate={{ strokeDashoffset: dashOffset }}
                transition={{ duration: 0.75, ease: [0.22, 1, 0.36, 1] }}
              />
            </svg>
            <span
              dir="ltr"
              className={`absolute text-xs font-black bidi-isolate ${gradeTheme.scoreText}`}
            >
              {quality.score}
            </span>
          </div>

          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <Camera className="h-3.5 w-3.5 text-medical-600 shrink-0" />
              <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-500">
                Pre-Scan Photo Quality Coach
              </span>
            </div>
            <p className="mt-0.5 text-sm font-extrabold text-navy-900 leading-snug">
              {quality.headline}
            </p>
          </div>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold shrink-0 ${gradeTheme.badge}`}
        >
          <span
            className={`h-2 w-2 rounded-full ${
              quality.isNonSkin
                ? 'bg-red-500'
                : quality.verifyingSkin
                ? 'bg-emerald-400 animate-pulse'
                : quality.grade === 'excellent'
                ? 'bg-emerald-500'
                : quality.grade === 'fair'
                ? 'bg-amber-500'
                : 'bg-red-500'
            }`}
          />
          {quality.isNonSkin
            ? 'No Skin Detected'
            : quality.verifyingSkin
            ? 'Verifying Skin…'
            : quality.grade === 'excellent'
            ? 'Ready'
            : quality.grade === 'fair'
            ? 'Check Tips'
            : 'Retake Advised'}
        </span>
      </div>

      {/* 4 Diagnostic Quality Metric Tiles */}
      <div className="grid gap-2 sm:grid-cols-2">
        {tiles.map(({ key, title, icon: MetricIcon, metric }) => {
          if (!metric) return null;
          const st = STATUS_STYLE[metric.status] || STATUS_STYLE.warn;
          const StatusIcon = st.icon;
          return (
            <div
              key={key}
              className="flex items-center justify-between gap-2.5 rounded-xl border border-slate-200/80 bg-white/90 dark:bg-[#141917] dark:border-[#26302b] px-3 py-2.5"
            >
              <div className="flex items-center gap-2 min-w-0">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 dark:bg-[#1b231f] text-medical-600">
                  <MetricIcon className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <p className="text-[11px] font-semibold text-slate-500 leading-tight">
                    {title}
                  </p>
                  <p className="text-xs font-bold text-navy-900 truncate">
                    {metric.label}
                  </p>
                </div>
              </div>
              <StatusIcon className={`h-4 w-4 shrink-0 ${st.iconColor}`} />
            </div>
          );
        })}
      </div>

      {/* Actionable Coaching Tips (when any metric can be improved) */}
      {quality.tips && quality.tips.length > 0 && (
        <div className="rounded-xl border border-slate-200/80 bg-white/80 dark:bg-[#141917] dark:border-[#26302b] p-3 space-y-1.5">
          <p className="text-[11px] font-extrabold uppercase tracking-wider text-navy-900">
            How to Get a Clearer Scan
          </p>
          <ul className="space-y-1 text-xs text-slate-700 leading-relaxed">
            {quality.tips.map((tip, idx) => (
              <li key={idx} className="flex items-start gap-1.5">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-medical-600" />
                <span>{tip}</span>
              </li>
            ))}
          </ul>

          {quality.grade === 'poor' && !disabled && (
            <div className="flex flex-wrap items-center gap-2 pt-2">
              {onRetakeCamera && (
                <button
                  type="button"
                  onClick={onRetakeCamera}
                  className="btn-medical px-3.5 py-1.5 text-xs"
                >
                  <Camera className="h-3.5 w-3.5" />
                  Retake with Live Coach
                </button>
              )}
              {onChooseAnother && (
                <button
                  type="button"
                  onClick={onChooseAnother}
                  className="btn-secondary px-3.5 py-1.5 text-xs"
                >
                  <UploadCloud className="h-3.5 w-3.5" />
                  Upload Clearer Photo
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </motion.div>
  );
}
