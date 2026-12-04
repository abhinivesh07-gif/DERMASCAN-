import React from 'react';
import { useTranslation } from 'react-i18next';
import { CheckCircle2, AlertTriangle, XCircle } from 'lucide-react';

export default function QualityBadge({ status = 'good', unsuitable = false }) {
  const { t } = useTranslation();
  const effective = unsuitable || status === 'unsuitable' ? 'unsuitable' : status;

  if (effective === 'unsuitable') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700">
        <XCircle className="h-3.5 w-3.5 shrink-0" />
        <span>{t('quality.unsuitable')}</span>
      </span>
    );
  }
  if (effective === 'warning') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-800">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
        <span>{t('quality.warning')}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
      <span>{t('quality.good')}</span>
    </span>
  );
}
