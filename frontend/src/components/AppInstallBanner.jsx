import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Download, X, Share, MoreVertical, Smartphone, CheckCircle2 } from 'lucide-react';
import logoImg from '../assets/logo.png';

const DISMISS_KEY = 'dermascan_install_banner_dismissed';

function isRunningStandalone() {
  if (typeof window === 'undefined') return false;
  try {
    return (
      window.matchMedia('(display-mode: standalone)').matches ||
      window.matchMedia('(display-mode: minimal-ui)').matches ||
      window.navigator.standalone === true
    );
  } catch {
    return false;
  }
}

function detectPlatform() {
  if (typeof navigator === 'undefined') return 'desktop';
  const ua = navigator.userAgent || '';
  const isIos = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  if (isIos) return 'ios';
  if (/Android/i.test(ua)) return 'android';
  return 'desktop';
}

export function useAppInstall() {
  const [deferredPrompt, setDeferredPrompt] = useState(null);
  const [isStandalone, setIsStandalone] = useState(() => isRunningStandalone());
  const [guideOpen, setGuideOpen] = useState(false);

  useEffect(() => {
    setIsStandalone(isRunningStandalone());

    const handleBeforeInstall = (e) => {
      e.preventDefault();
      setDeferredPrompt(e);
    };

    const handleInstalled = () => {
      setDeferredPrompt(null);
      setIsStandalone(true);
      setGuideOpen(false);
    };

    const mql = window.matchMedia?.('(display-mode: standalone)');
    const handleDisplayChange = () => setIsStandalone(isRunningStandalone());

    window.addEventListener('beforeinstallprompt', handleBeforeInstall);
    window.addEventListener('appinstalled', handleInstalled);
    if (mql?.addEventListener) mql.addEventListener('change', handleDisplayChange);

    return () => {
      window.removeEventListener('beforeinstallprompt', handleBeforeInstall);
      window.removeEventListener('appinstalled', handleInstalled);
      if (mql?.removeEventListener) mql.removeEventListener('change', handleDisplayChange);
    };
  }, []);

  const triggerInstall = async () => {
    if (deferredPrompt) {
      try {
        deferredPrompt.prompt();
        const choice = await deferredPrompt.userChoice;
        if (choice?.outcome === 'accepted') {
          setDeferredPrompt(null);
          return;
        }
      } catch {
        // Fallback to manual install guide modal below
      }
      setDeferredPrompt(null);
    }
    setGuideOpen(true);
  };

  return {
    isStandalone,
    hasNativePrompt: Boolean(deferredPrompt),
    guideOpen,
    setGuideOpen,
    triggerInstall,
    platform: detectPlatform(),
  };
}

function InstallGuideModal({ open, onClose, platform }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open || typeof document === 'undefined') return null;

  const isIos = platform === 'ios';
  const isAndroid = platform === 'android';

  return createPortal(
    <div
      className="fixed inset-0 z-[90] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="install-guide-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white dark:bg-[#141917] dark:border-[#2a332f] p-5 sm:p-6 shadow-2xl space-y-4"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <img
              src={logoImg}
              alt="DermaScan"
              className="h-11 w-11 shrink-0 rounded-xl border border-slate-200 dark:border-[#2a332f]"
            />
            <div className="min-w-0">
              <h2 id="install-guide-title" className="text-base font-bold text-navy-900 truncate">
                Download DermaScan App
              </h2>
              <p className="text-xs text-slate-600">
                Full standalone app — no .apk file required
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close install guide"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 hover:text-navy-900"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-2.5 text-xs sm:text-sm text-slate-700 dark:text-slate-200">
          {isIos && (
            <>
              <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/80 dark:bg-[#181e1b] dark:border-[#26302c] p-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-navy-900 text-[11px] font-bold text-white">1</span>
                <p className="leading-relaxed">
                  In <strong>Safari</strong>, tap the <strong>Share</strong> icon (<Share className="inline h-3.5 w-3.5 mx-0.5 align-text-bottom" />) at the bottom of your screen.
                </p>
              </div>
              <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/80 dark:bg-[#181e1b] dark:border-[#26302c] p-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-navy-900 text-[11px] font-bold text-white">2</span>
                <p className="leading-relaxed">
                  Scroll down and tap <strong>Add to Home Screen</strong>, then tap <strong>Add</strong>.
                </p>
              </div>
            </>
          )}

          {isAndroid && (
            <>
              <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/80 dark:bg-[#181e1b] dark:border-[#26302c] p-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-navy-900 text-[11px] font-bold text-white">1</span>
                <p className="leading-relaxed">
                  In <strong>Chrome, Brave, or Edge</strong>, tap the browser menu (<MoreVertical className="inline h-3.5 w-3.5 mx-0.5 align-text-bottom" />) in the corner.
                </p>
              </div>
              <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/80 dark:bg-[#181e1b] dark:border-[#26302c] p-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-navy-900 text-[11px] font-bold text-white">2</span>
                <p className="leading-relaxed">
                  Tap <strong>Install app</strong> or <strong>Add to Home screen</strong>, then confirm <strong>Install</strong>.
                </p>
              </div>
            </>
          )}

          {!isIos && !isAndroid && (
            <>
              <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/80 dark:bg-[#181e1b] dark:border-[#26302c] p-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-navy-900 text-[11px] font-bold text-white">1</span>
                <p className="leading-relaxed">
                  In <strong>Chrome, Brave, or Edge</strong>, click the <strong>Install</strong> icon inside the right side of the address bar.
                </p>
              </div>
              <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/80 dark:bg-[#181e1b] dark:border-[#26302c] p-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-navy-900 text-[11px] font-bold text-white">2</span>
                <p className="leading-relaxed">
                  Or open the browser menu → <strong>Save and share / Install DermaScan</strong> to launch it as its own app window.
                </p>
              </div>
            </>
          )}
        </div>

        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/80 dark:bg-[#14221c] dark:border-[#243d32] px-3 py-2.5 text-[11.5px] text-emerald-900 dark:text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700 dark:text-emerald-400" />
          <span>
            Installs directly as a complete standalone app with its own icon and full-screen phone fit — no .apk file needed.
          </span>
        </div>

        <button
          type="button"
          onClick={onClose}
          className="btn-primary w-full justify-center py-2.5 text-sm font-semibold"
        >
          Got it
        </button>
      </div>
    </div>,
    document.body
  );
}

export default function AppInstallBanner({ installState }) {
  const { isStandalone, hasNativePrompt, guideOpen, setGuideOpen, triggerInstall, platform } =
    installState;
  const [dismissed, setDismissed] = useState(() => {
    try {
      return sessionStorage.getItem(DISMISS_KEY) === '1';
    } catch {
      return false;
    }
  });

  if (isStandalone) return null;

  const handleDismiss = () => {
    setDismissed(true);
    try {
      sessionStorage.setItem(DISMISS_KEY, '1');
    } catch {
      // ignore storage restriction
    }
  };

  return (
    <>
      {!dismissed && (
        <div
          role="region"
          aria-label="Download DermaScan App"
          className="w-full border-b border-slate-200 bg-slate-50/95 dark:bg-[#141917] dark:border-[#242e2a] no-print"
        >
          <div className="mx-auto flex max-w-[1560px] items-center justify-between gap-2.5 px-3 py-2 sm:px-5 pl-[max(0.75rem,env(safe-area-inset-left))] pr-[max(0.75rem,env(safe-area-inset-right))]">
            <div className="flex items-center gap-2.5 min-w-0">
              <img
                src={logoImg}
                alt="DermaScan"
                className="h-8 w-8 shrink-0 rounded-lg border border-slate-200 dark:border-[#2a332f]"
              />
              <div className="min-w-0 leading-tight">
                <p className="flex items-center gap-1.5 text-xs sm:text-[13px] font-bold text-navy-900 truncate">
                  <Smartphone className="h-3.5 w-3.5 text-emerald-700 shrink-0 hidden sm:inline" />
                  <span className="truncate">Download DermaScan App</span>
                </p>
                <p className="text-[11px] text-slate-600 truncate">
                  Full standalone app for your phone — fits natively, no .apk required
                </p>
              </div>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={triggerInstall}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-navy-900 px-3 text-[11.5px] font-semibold text-white hover:opacity-90 transition-opacity whitespace-nowrap"
              >
                <Download className="h-3.5 w-3.5 shrink-0" />
                <span>{hasNativePrompt ? 'Install App' : 'Get App'}</span>
              </button>
              <button
                type="button"
                onClick={handleDismiss}
                aria-label="Dismiss app download banner"
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-200/70 hover:text-navy-900 dark:border-[#2a332f]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}

      <InstallGuideModal
        open={guideOpen}
        onClose={() => setGuideOpen(false)}
        platform={platform}
      />
    </>
  );
}
