import React from 'react';
import { useTranslation } from 'react-i18next';
import { ShieldAlert } from 'lucide-react';

export const MANDATORY_DISCLAIMER =
  'DermaScan AI provides experimental AI-based image analysis and is not a substitute for professional medical diagnosis. Predictions may be inaccurate. Consult a qualified dermatologist for medical evaluation.';

export default function MedicalDisclaimer({ compact = false, className = '' }) {
  const { t } = useTranslation();
  return (
    <div
      role="alert"
      className={`rounded-2xl border border-amber-300/90 bg-amber-50/95 text-amber-950 ${
        compact ? 'px-4 py-3' : 'p-4 sm:p-5'
      } ${className}`}
    >
      <div className="flex items-start gap-3">
        <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-amber-200/70 text-amber-800">
          <ShieldAlert className="h-4.5 w-4.5" />
        </div>
        <div className="space-y-1">
          <p className="text-xs font-bold uppercase tracking-wider text-amber-900">
            {t('disclaimer.heading')}
          </p>
          <p className="text-sm leading-relaxed text-amber-950/90">
            {t('disclaimer.body')}
          </p>
        </div>
      </div>
    </div>
  );
}
