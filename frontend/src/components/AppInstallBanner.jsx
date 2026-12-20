import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { Download, X, Share, MoreVertical, Smartphone, CheckCircle2, Copy, Check } from 'lucide-react';
import logoImg from '../assets/logo.png';

const DISMISS_KEY = 'dermascan_install_banner_dismissed';
const INSTALL_URL = 'https://dermascan-ai-production-acc80431.up.railway.app/?source=app';
const QR_VIEWBOX_SIZE = 45;
const QR_PATH_D = 'M4 4h7v1h-7zM14 4h4v1h-4zM20 4h1v1h-1zM22 4h1v1h-1zM24 4h2v1h-2zM28 4h1v1h-1zM32 4h1v1h-1zM34 4h7v1h-7zM4 5h1v1h-1zM10 5h1v1h-1zM14 5h1v1h-1zM16 5h2v1h-2zM20 5h4v1h-4zM25 5h2v1h-2zM28 5h1v1h-1zM31 5h2v1h-2zM34 5h1v1h-1zM40 5h1v1h-1zM4 6h1v1h-1zM6 6h3v1h-3zM10 6h1v1h-1zM12 6h4v1h-4zM17 6h1v1h-1zM19 6h2v1h-2zM23 6h3v1h-3zM28 6h1v1h-1zM30 6h1v1h-1zM34 6h1v1h-1zM36 6h3v1h-3zM40 6h1v1h-1zM4 7h1v1h-1zM6 7h3v1h-3zM10 7h1v1h-1zM12 7h1v1h-1zM14 7h1v1h-1zM18 7h4v1h-4zM23 7h1v1h-1zM26 7h1v1h-1zM28 7h4v1h-4zM34 7h1v1h-1zM36 7h3v1h-3zM40 7h1v1h-1zM4 8h1v1h-1zM6 8h3v1h-3zM10 8h1v1h-1zM12 8h2v1h-2zM15 8h3v1h-3zM22 8h3v1h-3zM26 8h2v1h-2zM29 8h1v1h-1zM32 8h1v1h-1zM34 8h1v1h-1zM36 8h3v1h-3zM40 8h1v1h-1zM4 9h1v1h-1zM10 9h1v1h-1zM12 9h1v1h-1zM14 9h1v1h-1zM20 9h1v1h-1zM22 9h1v1h-1zM24 9h1v1h-1zM26 9h1v1h-1zM29 9h4v1h-4zM34 9h1v1h-1zM40 9h1v1h-1zM4 10h7v1h-7zM12 10h1v1h-1zM14 10h1v1h-1zM16 10h1v1h-1zM18 10h1v1h-1zM20 10h1v1h-1zM22 10h1v1h-1zM24 10h1v1h-1zM26 10h1v1h-1zM28 10h1v1h-1zM30 10h1v1h-1zM32 10h1v1h-1zM34 10h7v1h-7zM12 11h1v1h-1zM15 11h3v1h-3zM19 11h2v1h-2zM27 11h1v1h-1zM30 11h1v1h-1zM4 12h1v1h-1zM6 12h5v1h-5zM13 12h2v1h-2zM16 12h1v1h-1zM19 12h1v1h-1zM22 12h1v1h-1zM24 12h4v1h-4zM29 12h4v1h-4zM34 12h5v1h-5zM4 13h2v1h-2zM8 13h1v1h-1zM11 13h1v1h-1zM19 13h2v1h-2zM25 13h1v1h-1zM27 13h1v1h-1zM29 13h2v1h-2zM32 13h1v1h-1zM37 13h1v1h-1zM39 13h1v1h-1zM4 14h2v1h-2zM7 14h1v1h-1zM9 14h5v1h-5zM17 14h2v1h-2zM21 14h2v1h-2zM24 14h3v1h-3zM28 14h8v1h-8zM37 14h4v1h-4zM5 15h2v1h-2zM9 15h1v1h-1zM11 15h1v1h-1zM13 15h1v1h-1zM16 15h3v1h-3zM20 15h1v1h-1zM25 15h2v1h-2zM28 15h1v1h-1zM32 15h1v1h-1zM34 15h1v1h-1zM36 15h1v1h-1zM40 15h1v1h-1zM4 16h2v1h-2zM10 16h1v1h-1zM12 16h2v1h-2zM15 16h1v1h-1zM17 16h1v1h-1zM20 16h3v1h-3zM26 16h1v1h-1zM28 16h2v1h-2zM33 16h2v1h-2zM36 16h5v1h-5zM6 17h1v1h-1zM9 17h1v1h-1zM12 17h1v1h-1zM14 17h2v1h-2zM17 17h2v1h-2zM20 17h2v1h-2zM23 17h3v1h-3zM27 17h1v1h-1zM32 17h1v1h-1zM35 17h1v1h-1zM39 17h1v1h-1zM7 18h5v1h-5zM16 18h2v1h-2zM19 18h1v1h-1zM21 18h1v1h-1zM24 18h2v1h-2zM28 18h1v1h-1zM30 18h4v1h-4zM35 18h3v1h-3zM39 18h2v1h-2zM4 19h1v1h-1zM9 19h1v1h-1zM13 19h3v1h-3zM17 19h2v1h-2zM20 19h3v1h-3zM24 19h5v1h-5zM30 19h1v1h-1zM35 19h2v1h-2zM4 20h3v1h-3zM9 20h2v1h-2zM13 20h2v1h-2zM17 20h2v1h-2zM20 20h1v1h-1zM23 20h1v1h-1zM25 20h1v1h-1zM29 20h8v1h-8zM38 20h2v1h-2zM5 21h3v1h-3zM9 21h1v1h-1zM11 21h2v1h-2zM14 21h2v1h-2zM17 21h3v1h-3zM21 21h2v1h-2zM24 21h4v1h-4zM29 21h2v1h-2zM35 21h1v1h-1zM37 21h1v1h-1zM39 21h1v1h-1zM4 22h9v1h-9zM15 22h1v1h-1zM19 22h2v1h-2zM22 22h2v1h-2zM30 22h6v1h-6zM39 22h2v1h-2zM5 23h3v1h-3zM9 23h1v1h-1zM13 23h2v1h-2zM16 23h1v1h-1zM18 23h2v1h-2zM22 23h5v1h-5zM28 23h1v1h-1zM30 23h1v1h-1zM32 23h3v1h-3zM40 23h1v1h-1zM4 24h1v1h-1zM6 24h7v1h-7zM14 24h3v1h-3zM18 24h2v1h-2zM21 24h3v1h-3zM26 24h1v1h-1zM29 24h2v1h-2zM32 24h3v1h-3zM36 24h3v1h-3zM5 25h2v1h-2zM9 25h1v1h-1zM11 25h1v1h-1zM16 25h3v1h-3zM23 25h1v1h-1zM26 25h2v1h-2zM32 25h2v1h-2zM37 25h1v1h-1zM5 26h2v1h-2zM9 26h2v1h-2zM12 26h1v1h-1zM14 26h1v1h-1zM16 26h1v1h-1zM19 26h2v1h-2zM22 26h1v1h-1zM26 26h1v1h-1zM28 26h2v1h-2zM31 26h2v1h-2zM34 26h4v1h-4zM40 26h1v1h-1zM4 27h2v1h-2zM7 27h2v1h-2zM11 27h1v1h-1zM14 27h4v1h-4zM19 27h1v1h-1zM23 27h2v1h-2zM28 27h1v1h-1zM31 27h1v1h-1zM33 27h4v1h-4zM40 27h1v1h-1zM4 28h2v1h-2zM8 28h1v1h-1zM10 28h5v1h-5zM16 28h2v1h-2zM19 28h1v1h-1zM22 28h5v1h-5zM28 28h4v1h-4zM33 28h2v1h-2zM36 28h1v1h-1zM38 28h1v1h-1zM40 28h1v1h-1zM4 29h1v1h-1zM12 29h1v1h-1zM15 29h6v1h-6zM25 29h1v1h-1zM27 29h1v1h-1zM33 29h1v1h-1zM35 29h1v1h-1zM37 29h2v1h-2zM4 30h1v1h-1zM7 30h1v1h-1zM10 30h4v1h-4zM15 30h2v1h-2zM18 30h1v1h-1zM22 30h1v1h-1zM24 30h3v1h-3zM31 30h1v1h-1zM34 30h3v1h-3zM39 30h2v1h-2zM4 31h1v1h-1zM7 31h3v1h-3zM12 31h1v1h-1zM16 31h2v1h-2zM20 31h1v1h-1zM22 31h1v1h-1zM25 31h1v1h-1zM30 31h2v1h-2zM35 31h1v1h-1zM39 31h1v1h-1zM4 32h1v1h-1zM7 32h2v1h-2zM10 32h2v1h-2zM16 32h3v1h-3zM20 32h3v1h-3zM26 32h2v1h-2zM29 32h10v1h-10zM40 32h1v1h-1zM12 33h2v1h-2zM17 33h1v1h-1zM21 33h1v1h-1zM23 33h3v1h-3zM27 33h1v1h-1zM31 33h2v1h-2zM36 33h2v1h-2zM39 33h1v1h-1zM4 34h7v1h-7zM13 34h3v1h-3zM17 34h1v1h-1zM19 34h3v1h-3zM24 34h2v1h-2zM29 34h1v1h-1zM32 34h1v1h-1zM34 34h1v1h-1zM36 34h1v1h-1zM38 34h3v1h-3zM4 35h1v1h-1zM10 35h1v1h-1zM12 35h2v1h-2zM16 35h1v1h-1zM21 35h6v1h-6zM30 35h1v1h-1zM32 35h1v1h-1zM36 35h2v1h-2zM39 35h2v1h-2zM4 36h1v1h-1zM6 36h3v1h-3zM10 36h1v1h-1zM12 36h2v1h-2zM15 36h2v1h-2zM19 36h2v1h-2zM23 36h1v1h-1zM25 36h1v1h-1zM27 36h1v1h-1zM29 36h8v1h-8zM38 36h3v1h-3zM4 37h1v1h-1zM6 37h3v1h-3zM10 37h1v1h-1zM12 37h1v1h-1zM15 37h1v1h-1zM17 37h1v1h-1zM19 37h1v1h-1zM22 37h1v1h-1zM24 37h1v1h-1zM26 37h4v1h-4zM33 37h2v1h-2zM36 37h1v1h-1zM38 37h1v1h-1zM40 37h1v1h-1zM4 38h1v1h-1zM6 38h3v1h-3zM10 38h1v1h-1zM12 38h2v1h-2zM17 38h1v1h-1zM19 38h2v1h-2zM23 38h1v1h-1zM25 38h1v1h-1zM32 38h1v1h-1zM37 38h1v1h-1zM39 38h2v1h-2zM4 39h1v1h-1zM10 39h1v1h-1zM15 39h2v1h-2zM18 39h2v1h-2zM22 39h5v1h-5zM30 39h1v1h-1zM32 39h1v1h-1zM34 39h1v1h-1zM36 39h1v1h-1zM40 39h1v1h-1zM4 40h7v1h-7zM12 40h4v1h-4zM17 40h1v1h-1zM19 40h5v1h-5zM26 40h1v1h-1zM28 40h2v1h-2zM34 40h1v1h-1zM36 40h1v1h-1zM38 40h3v1h-3z';

function InstallQrSvg() {
  return (
    <svg
      viewBox={`0 0 ${QR_VIEWBOX_SIZE} ${QR_VIEWBOX_SIZE}`}
      width="116"
      height="116"
      role="img"
      aria-label="QR code to install DermaScan AI on your phone"
      className="block h-[116px] w-[116px] shrink-0 rounded-lg bg-white p-1.5 border border-slate-200"
      shapeRendering="crispEdges"
    >
      <rect width={QR_VIEWBOX_SIZE} height={QR_VIEWBOX_SIZE} fill="#ffffff" />
      <path d={QR_PATH_D} fill="#101211" />
    </svg>
  );
}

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
  const [copied, setCopied] = useState(false);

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

  const handleCopyLink = async () => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(INSTALL_URL);
      } else {
        const ta = document.createElement('textarea');
        ta.value = INSTALL_URL;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard errors
    }
  };

  return createPortal(
    <div
      className="fixed inset-0 z-[90] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="install-guide-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md max-h-[90dvh] overflow-y-auto rounded-2xl border border-slate-200 bg-white dark:bg-[#141917] dark:border-[#2a332f] p-5 sm:p-6 shadow-2xl space-y-4"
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
              <div className="flex items-center gap-3.5 rounded-xl border border-slate-200 bg-slate-50/90 dark:bg-[#181e1b] dark:border-[#26302c] p-3">
                <InstallQrSvg />
                <div className="min-w-0 space-y-1">
                  <p className="text-xs font-bold text-navy-900">
                    Scan with Phone Camera to Install
                  </p>
                  <p className="text-[11.5px] leading-relaxed text-slate-600 dark:text-slate-300">
                    Point your Android or iPhone camera here to open DermaScan and add it as a full-screen app icon.
                  </p>
                </div>
              </div>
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

        <div className="flex flex-col sm:flex-row gap-2">
          <button
            type="button"
            onClick={handleCopyLink}
            className="btn-secondary flex-1 justify-center gap-1.5 py-2.5 text-sm font-semibold"
          >
            {copied ? (
              <>
                <Check className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                <span>Copied!</span>
              </>
            ) : (
              <>
                <Copy className="h-4 w-4" />
                <span>Copy App Link</span>
              </>
            )}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="btn-primary flex-1 justify-center py-2.5 text-sm font-semibold"
          >
            Got it
          </button>
        </div>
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
