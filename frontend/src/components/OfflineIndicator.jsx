import React from 'react';
import { useTranslation } from 'react-i18next';
import { Wifi, Cloud, RefreshCw, AlertTriangle, Lock } from 'lucide-react';

/**
 * Online AI Service & Sync Status Indicator:
 *   - GREEN:  Online – Connected
 *   - YELLOW: Synchronization Pending / Initializing
 *   - RED:    Service Unavailable
 */
export default function OfflineIndicator({
  health,
  isBrowserOnline,
  pendingSyncCount = 0,
  compact = false,
  headerPill = false,
}) {
  const { t } = useTranslation();
  const backendUp = Boolean(health && health.database_connected);
  const modelReady = Boolean(health && health.model_loaded);
  const hasPendingSync = Number(pendingSyncCount) > 0;

  let mode = 'online'; // 'online' | 'sync_pending' | 'init' | 'down'
  if (!backendUp || !isBrowserOnline) {
    mode = 'down';
  } else if (!modelReady) {
    mode = 'init';
  } else if (hasPendingSync) {
    mode = 'sync_pending';
  } else {
    mode = 'online';
  }

  const fullTitle = {
    online: t('status.onlineConnected'),
    sync_pending: t('status.syncPendingCount', { count: pendingSyncCount }),
    init: t('status.initializing'),
    down: t('status.serviceOffline'),
  }[mode];

  if (compact) {
    const styles = {
      online: 'border-emerald-200 bg-emerald-50 text-emerald-800',
      sync_pending: 'border-amber-300 bg-amber-50 text-amber-900',
      init: 'border-amber-200 bg-amber-50 text-amber-800',
      down: 'border-red-200 bg-red-50 text-red-700',
    }[mode];

    const dot = {
      online: 'bg-emerald-500 animate-pulse',
      sync_pending: 'bg-amber-500 animate-pulse',
      init: 'bg-amber-500',
      down: 'bg-red-500',
    }[mode];

    return (
      <div
        title={fullTitle}
        className={`inline-flex items-center justify-center gap-1.5 border text-[11px] font-bold leading-normal whitespace-nowrap ${
          headerPill
            ? 'h-9 rounded-xl px-2.5 max-w-[144px] xl:max-w-[186px]'
            : 'max-w-full rounded-full px-3 py-1'
        } ${styles}`}
        data-hybrid-status={mode}
      >
        <span className={`h-2 w-2 rounded-full shrink-0 ${dot}`} />
        {mode === 'online' && (
          <>
            <Wifi className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{fullTitle}</span>
          </>
        )}
        {mode === 'sync_pending' && (
          <>
            <RefreshCw className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{fullTitle}</span>
          </>
        )}
        {mode === 'init' && (
          <>
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{fullTitle}</span>
          </>
        )}
        {mode === 'down' && <span className="truncate">{fullTitle}</span>}
      </div>
    );
  }

  const bannerColors = {
    online: 'border-emerald-400/30 from-[#091830] via-[#0c2444] to-[#0a3650]',
    sync_pending: 'border-amber-400/40 from-[#161c36] via-[#272744] to-[#4a3812]',
    init: 'border-amber-300/30 from-[#0d182d] to-[#122645]',
    down: 'border-red-400/30 from-[#1a1024] to-[#3f121e]',
  }[mode];

  const pillColors = {
    online: 'bg-emerald-500/20 text-emerald-200 border-emerald-400/40',
    sync_pending: 'bg-amber-500/25 text-amber-200 border-amber-400/40',
    init: 'bg-amber-500/20 text-amber-200 border-amber-400/30',
    down: 'bg-red-500/20 text-red-200 border-red-400/30',
  }[mode];

  const pillLabel = {
    online: t('status.onlineConnected'),
    sync_pending: t('status.syncPending'),
    init: t('status.initializing'),
    down: t('status.serviceOffline'),
  }[mode];

  const heading = {
    online: t('status.bannerOnlineTitle'),
    sync_pending: t('status.bannerSyncTitle', { count: pendingSyncCount }),
    init: t('status.initializing'),
    down: t('status.serviceOffline'),
  }[mode];

  return (
    <div
      className={`rounded-2xl border bg-gradient-to-r p-4 text-white shadow-sm ${bannerColors}`}
      data-hybrid-status={mode}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white/10 text-cyan-300">
            {mode === 'online' && <Cloud className="h-5 w-5 text-emerald-300" />}
            {mode === 'sync_pending' && <RefreshCw className="h-5 w-5 text-amber-300" />}
            {(mode === 'init' || mode === 'down') && <AlertTriangle className="h-5 w-5 text-amber-300" />}
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-bold tracking-tight">{heading}</span>
              <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${pillColors}`}>
                {pillLabel}
              </span>
            </div>
            <p className="mt-0.5 text-xs text-medical-100/90">{t('status.bannerDesc')}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-medical-100">
          <span className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-2.5 py-1">
            <Lock className="h-3.5 w-3.5 text-emerald-300" />
            <span>{t('status.privacyOnDevice')}</span>
          </span>
        </div>
      </div>
    </div>
  );
}
