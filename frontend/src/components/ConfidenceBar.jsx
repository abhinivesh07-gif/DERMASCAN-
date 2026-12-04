import React from 'react';

export default function ConfidenceBar({
  label,
  code,
  percentage,
  rank,
  clinicalGroup,
  highlight = false,
}) {
  const clamped = Math.max(0, Math.min(100, Number(percentage) || 0));

  return (
    <div
      className={`rounded-xl border p-3.5 transition-colors ${
        highlight
          ? 'border-medical-300 bg-medical-50/70'
          : 'border-slate-200/80 bg-white hover:border-slate-300'
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            {rank && (
              <span
                dir="ltr"
                className={`bidi-isolate inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-[11px] font-bold ${
                  highlight ? 'bg-navy-900 text-white' : 'bg-slate-200 text-slate-700'
                }`}
              >
                #{rank}
              </span>
            )}
            <span className="truncate text-sm font-bold text-navy-900 max-w-full">{label}</span>
            <span
              dir="ltr"
              className="bidi-isolate shrink-0 rounded bg-navy-100 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-navy-800"
            >
              {code}
            </span>
          </div>
          {clinicalGroup && (
            <p className="mt-0.5 text-xs text-slate-500 break-words">{clinicalGroup}</p>
          )}
        </div>
        <span
          dir="ltr"
          className={`bidi-isolate shrink-0 text-sm font-bold tabular-nums ${
            highlight ? 'text-medical-700' : 'text-navy-900'
          }`}
        >
          {clamped.toFixed(2)}%
        </span>
      </div>

      <div className="mt-2.5 h-2.5 w-full overflow-hidden rounded-full bg-slate-200/80">
        <div
          className={`h-full rounded-full transition-all duration-500 ${
            highlight
              ? 'bg-gradient-to-r from-navy-900 to-medical-500'
              : 'bg-medical-400'
          }`}
          style={{ width: `${Math.max(clamped, 1.5)}%` }}
        />
      </div>
    </div>
  );
}
