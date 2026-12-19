import React, { useEffect } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, X } from 'lucide-react';
import { getDirection } from '../i18n';

/**
 * Accessible, localized, RTL-aware confirmation modal rendered via a React Portal
 * directly into document.body so parent CSS transforms (e.g. Framer Motion wrappers)
 * never trap `position: fixed` off-screen or in the middle of a tall page.
 */
export default function ConfirmModal({
  open,
  title,
  message,
  confirmLabel,
  cancelLabel,
  danger = false,
  busy = false,
  onConfirm,
  onCancel,
}) {
  const { t, i18n } = useTranslation();

  useEffect(() => {
    if (!open) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const handleKey = (e) => {
      if (e.key === 'Escape' && !busy) {
        onCancel?.();
      }
    };
    document.addEventListener('keydown', handleKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', handleKey);
    };
  }, [open, busy, onCancel]);

  if (!open || typeof document === 'undefined') return null;

  return createPortal(
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/70 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-modal-title"
      dir={getDirection(i18n.language)}
      onClick={() => {
        if (!busy) onCancel?.();
      }}
    >
      <div
        className="w-full max-w-md max-h-[85vh] overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 sm:p-6 shadow-2xl space-y-4 min-w-0"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            <div
              className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${
                danger
                  ? 'bg-red-100 text-red-700'
                  : 'bg-medical-100 text-medical-700'
              }`}
            >
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div className="min-w-0 space-y-1">
              <h2
                id="confirm-modal-title"
                className="text-sm sm:text-base font-extrabold text-navy-900 leading-snug break-words"
              >
                {title}
              </h2>
              <p className="text-xs sm:text-sm leading-relaxed text-slate-600 break-words">
                {message}
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            aria-label={cancelLabel || t('dashboard.cancel')}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-navy-900 shrink-0"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 pt-2 border-t border-slate-100">
          <button
            type="button"
            disabled={busy}
            onClick={onCancel}
            className="btn-secondary px-4 py-2 text-xs"
          >
            {cancelLabel || t('dashboard.cancel')}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className={`${danger ? 'btn-danger-solid' : 'btn-primary'} px-4 py-2 text-xs`}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
