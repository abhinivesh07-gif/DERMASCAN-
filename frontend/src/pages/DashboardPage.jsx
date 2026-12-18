import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  ScanSearch,
  Database,
  Activity,
  FileDown,
  Eye,
  BarChart3,
  Clock,
  ShieldCheck,
  UserCircle2,
  Trash2,
  CheckCircle2,
  Cloud,
  RefreshCw,
  ExternalLink,
  Lock,
} from 'lucide-react';
import {
  fetchStatistics,
  fetchCurrentUser,
  registerUser,
  loginUser,
  deleteUserRecords,
  fetchHybridUpdates,
  fetchSyncQueue,
  runPendingSync,
  cancelSyncRecord,
  getMediaUrl,
  downloadAnalysisReport,
} from '../services/api';
import { getLocalizedCategory } from '../i18n';
import QualityBadge from '../components/QualityBadge';
import MedicalDisclaimer from '../components/MedicalDisclaimer';
import DashboardCharts from '../components/DashboardCharts';
import ConfirmModal from '../components/ConfirmModal';

export default function DashboardPage({
  health,
  currentUser,
  isBrowserOnline = true,
  hybridStatus,
  onHybridChange,
}) {
  const { t, i18n } = useTranslation();
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Local user profile state
  const [activeUser, setActiveUser] = useState(null);
  const [authMode, setAuthMode] = useState('none');
  const [formState, setFormState] = useState({ username: '', email: '', password: '' });
  const [authMsg, setAuthMsg] = useState({ type: '', text: '' });
  const [clearing, setClearing] = useState(false);
  const [downloadingId, setDownloadingId] = useState(null);
  const [confirmClearOpen, setConfirmClearOpen] = useState(false);

  // Hybrid online/offline sync & updates state
  const [syncQueue, setSyncQueue] = useState([]);
  const [updatesInfo, setUpdatesInfo] = useState(null);
  const [checkingUpdates, setCheckingUpdates] = useState(false);
  const [syncingNow, setSyncingNow] = useState(false);
  const [hybridNotice, setHybridNotice] = useState('');

  const loadData = async (langOverride) => {
    setLoading(true);
    setError('');
    try {
      const lang = langOverride || i18n.language || 'en';
      const [statsRes, userRes, queueRes] = await Promise.all([
        fetchStatistics(lang),
        fetchCurrentUser().catch(() => null),
        fetchSyncQueue().catch(() => ({ items: [] })),
      ]);
      setStats(statsRes);
      setSyncQueue(queueRes?.items || []);
      if (currentUser) {
        setActiveUser(currentUser);
      } else {
        const savedUser = localStorage.getItem('dermascan_username');
        const savedId = localStorage.getItem('dermascan_user_id');
        if (savedUser && savedId) {
          setActiveUser({ id: Number(savedId), username: savedUser });
        } else if (userRes) {
          setActiveUser(userRes);
        }
      }
    } catch (err) {
      setError(err.message || t('dashboard.loadError'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData(i18n.language || 'en');
  }, [i18n.language]);

  const handleDownloadReport = async (reportId) => {
    if (downloadingId === reportId) return;
    setDownloadingId(reportId);
    setError('');
    try {
      await downloadAnalysisReport(reportId, i18n.language);
    } catch (err) {
      setError(err.message || 'Unable to download PDF report.');
    } finally {
      setDownloadingId(null);
    }
  };

  const handleCheckUpdates = async () => {
    setCheckingUpdates(true);
    setHybridNotice('');
    try {
      const info = await fetchHybridUpdates(isBrowserOnline);
      setUpdatesInfo(info);
      setHybridNotice(info.status_message || '');
    } catch (err) {
      setHybridNotice(err.message || '');
    } finally {
      setCheckingUpdates(false);
    }
  };

  const handleRunSync = async () => {
    setSyncingNow(true);
    setHybridNotice('');
    try {
      const res = await runPendingSync(isBrowserOnline);
      setHybridNotice(res.message || '');
      const queueRes = await fetchSyncQueue().catch(() => ({ items: [] }));
      setSyncQueue(queueRes?.items || []);
      if (onHybridChange) onHybridChange();
    } catch (err) {
      setHybridNotice(err.message || '');
    } finally {
      setSyncingNow(false);
    }
  };

  const handleCancelSync = async (syncId) => {
    try {
      await cancelSyncRecord(syncId);
      setSyncQueue((prev) => prev.filter((item) => item.id !== syncId));
      if (onHybridChange) onHybridChange();
    } catch (err) {
      setHybridNotice(err.message || '');
    }
  };

  const handleAuthSubmit = async (e) => {
    e.preventDefault();
    setAuthMsg({ type: '', text: '' });
    try {
      const user =
        authMode === 'register'
          ? await registerUser(formState)
          : await loginUser({ username: formState.username, password: formState.password });
      localStorage.setItem('dermascan_user_id', String(user.id));
      localStorage.setItem('dermascan_username', user.username);
      setActiveUser(user);
      setAuthMode('none');
      setFormState({ username: '', email: '', password: '' });
      setAuthMsg({ type: 'success', text: `${user.username}` });
      loadData();
    } catch (err) {
      setAuthMsg({ type: 'error', text: err.message || 'Authentication failed.' });
    }
  };

  const executeClearMyRecords = async () => {
    if (!activeUser) return;
    setClearing(true);
    try {
      const res = await deleteUserRecords(activeUser.id);
      if (res.status === 'deleted') {
        localStorage.removeItem('dermascan_token');
        localStorage.removeItem('dermascan_user_id');
        localStorage.removeItem('dermascan_username');
        localStorage.removeItem('dermascan_email');
      }
      setAuthMsg({ type: 'success', text: res.message });
      setConfirmClearOpen(false);
      await loadData();
      if (onHybridChange) onHybridChange();
    } catch (err) {
      setAuthMsg({ type: 'error', text: err.message });
    } finally {
      setClearing(false);
    }
  };

  if (loading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 animate-pulse">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="med-card h-28 bg-white/70" />
        ))}
      </div>
    );
  }

  if (error) {
    return (
      <div className="med-card border-red-200 bg-red-50 p-6 text-red-800 space-y-3">
        <p className="font-bold">{t('dashboard.loadError')}</p>
        <p className="text-sm">{error}</p>
        <button type="button" onClick={loadData} className="btn-secondary text-xs">
          {t('dashboard.retry')}
        </button>
      </div>
    );
  }

  const maxCatCount = Math.max(
    1,
    ...(stats?.category_breakdown?.map((c) => c.count) || [1])
  );
  const pendingCount = syncQueue.filter((item) => item.sync_status === 'pending').length;
  const syncedCount = syncQueue.filter((item) => item.sync_status === 'synced').length;

  return (
    <div className="space-y-6">
      {/* Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-navy-900">{t('dashboard.title')}</h1>
          <p className="text-sm text-slate-600">{t('dashboard.subtitle')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <Link to="/assistant" className="btn-secondary">
            {t('dashboard.assistantBtn')}
          </Link>
          <Link to="/analyze" className="btn-primary">
            <ScanSearch className="h-4.5 w-4.5" />
            {t('dashboard.quickAnalyzeBtn')}
          </Link>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="med-card p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              {t('dashboard.totalAnalyses')}
            </span>
            <Activity className="h-5 w-5 text-medical-600" />
          </div>
          <p className="mt-3 text-3xl font-extrabold text-navy-900 tabular-nums">
            {stats?.total_analyses ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {t('dashboard.completedToday', { count: stats?.analyses_today ?? 0 })}
          </p>
        </div>

        <div className="med-card p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              {t('dashboard.avgConfidence')}
            </span>
            <BarChart3 className="h-5 w-5 text-medical-600" />
          </div>
          <p className="mt-3 text-3xl font-extrabold text-navy-900 tabular-nums">
            {stats?.total_analyses ? `${stats.average_confidence.toFixed(1)}%` : '—'}
          </p>
          <p className="mt-1 text-xs text-slate-500">{t('dashboard.acrossSaved')}</p>
        </div>

        <div className="med-card p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              {t('dashboard.privateStorage')}
            </span>
            <Database className="h-5 w-5 text-emerald-600" />
          </div>
          <div className="mt-3 flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
            <span className="text-lg font-extrabold text-navy-900">{t('dashboard.active')}</span>
          </div>
          <p className="mt-1 text-xs text-slate-500">{t('dashboard.savedPrivately')}</p>
        </div>

        <div className="med-card p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
              {t('dashboard.offlineEngine')}
            </span>
            <ShieldCheck className="h-5 w-5 text-medical-600" />
          </div>
          <p className="mt-3 text-lg font-extrabold text-navy-900">
            {health?.model_loaded ? t('dashboard.ready') : t('dashboard.initializing')}
          </p>
          <p className="mt-1 text-xs text-slate-500 truncate">
            {t('dashboard.worksWithoutInternet')}
          </p>
        </div>
      </div>

      {/* Visual Analysis Trends & Breakdowns */}
      <DashboardCharts
        trends={stats?.analysis_trends || []}
        categories={stats?.category_breakdown || []}
        quality={stats?.quality_breakdown || { good: 0, warning: 0, unsuitable: 0 }}
      />

      {/* Hybrid Online + Offline Control Center */}
      <section id="hybrid-sync" className="med-card p-5 sm:p-6 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <Cloud className="h-5 w-5 text-medical-600" />
              <h2 className="text-base font-extrabold text-navy-900">
                {t('dashboard.hybrid.title')}
              </h2>
            </div>
            <p className="text-xs text-slate-600">{t('dashboard.hybrid.subtitle')}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleCheckUpdates}
              disabled={checkingUpdates}
              className="btn-secondary px-3.5 py-2 text-xs"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${checkingUpdates ? 'animate-spin' : ''}`} />
              {checkingUpdates
                ? t('dashboard.hybrid.checking')
                : t('dashboard.hybrid.checkUpdatesBtn')}
            </button>
            <button
              type="button"
              onClick={handleRunSync}
              disabled={syncingNow || pendingCount === 0 || !isBrowserOnline}
              className="btn-medical px-3.5 py-2 text-xs"
            >
              <Cloud className="h-3.5 w-3.5" />
              {syncingNow
                ? t('dashboard.hybrid.syncing')
                : t('dashboard.hybrid.syncNowBtn')}
            </button>
          </div>
        </div>

        <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
          <div className="min-w-0 rounded-xl border border-slate-200 bg-slate-50 p-3">
            <p className="text-[11px] font-semibold text-slate-500">
              {t('dashboard.hybrid.appVersion')}
            </p>
            <p className="mt-1 text-sm font-extrabold text-navy-900 bidi-isolate" dir="ltr">
              v{hybridStatus?.app_version || '2.0.0'}
            </p>
          </div>
          <div className="min-w-0 rounded-xl border border-slate-200 bg-slate-50 p-3">
            <p className="text-[11px] font-semibold text-slate-500">
              {t('dashboard.hybrid.modelStatus')}
            </p>
            <p className="mt-1 text-sm font-extrabold text-emerald-700 break-words">
              {t('dashboard.hybrid.upToDate')}
            </p>
          </div>
          <div className="min-w-0 rounded-xl border border-amber-200 bg-amber-50/70 p-3">
            <p className="text-[11px] font-semibold text-amber-800">
              {t('dashboard.hybrid.pendingSync')}
            </p>
            <p className="mt-1 text-sm font-extrabold text-amber-900 tabular-nums">
              {pendingCount}
            </p>
          </div>
          <div className="min-w-0 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3">
            <p className="text-[11px] font-semibold text-emerald-800">
              {t('dashboard.hybrid.syncedCount')}
            </p>
            <p className="mt-1 text-sm font-extrabold text-emerald-900 tabular-nums">
              {syncedCount}
            </p>
          </div>
        </div>

        {hybridNotice && (
          <div className="rounded-xl border border-medical-200 bg-medical-50/70 px-4 py-2.5 text-xs font-medium text-navy-900">
            {hybridNotice}
          </div>
        )}

        <div className="grid gap-5 lg:grid-cols-2">
          {/* Sync Queue */}
          <div className="rounded-xl border border-slate-200 p-4 space-y-3">
            <h3 className="text-xs font-extrabold uppercase tracking-wider text-navy-900">
              {t('dashboard.hybrid.syncQueueTitle')}
            </h3>
            {syncQueue.length === 0 ? (
              <p className="text-xs text-slate-500 leading-relaxed">
                {t('dashboard.hybrid.syncQueueEmpty')}
              </p>
            ) : (
              <div className="divide-y divide-slate-100">
                {syncQueue.slice(0, 6).map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center justify-between gap-2 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <span className="font-bold text-navy-900 bidi-isolate" dir="ltr">#{item.analysis_id}</span>{' '}
                      <span className="uppercase text-slate-600 bidi-isolate" dir="ltr">{item.predicted_category}</span>
                      <span
                        className={`ms-2 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          item.sync_status === 'synced'
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {item.sync_status === 'synced'
                          ? t('dashboard.hybrid.syncedCount')
                          : t('dashboard.hybrid.pendingSync')}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleCancelSync(item.id)}
                      className="text-[11px] font-semibold text-red-600 hover:underline"
                    >
                      {t('dashboard.hybrid.removeSync')}
                    </button>
                  </div>
                ))}
              </div>
            )}
            <p className="flex items-center gap-1.5 text-[11px] text-slate-500 pt-1">
              <Lock className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
              <span>{t('dashboard.hybrid.privacyGuarantee')}</span>
            </p>
          </div>

          {/* Optional Online Resources */}
          <div className="rounded-xl border border-slate-200 p-4 space-y-3">
            <h3 className="text-xs font-extrabold uppercase tracking-wider text-navy-900">
              {t('dashboard.hybrid.onlineResourcesTitle')}
            </h3>
            {updatesInfo?.online_resources?.length > 0 && isBrowserOnline ? (
              <ul className="space-y-2 text-xs">
                {updatesInfo.online_resources.map((res) => (
                  <li key={res.url}>
                    <a
                      href={res.url}
                      target="_blank"
                      rel="noreferrer"
                      className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-semibold text-navy-900 hover:border-medical-300 hover:bg-medical-50"
                    >
                      <span className="truncate">{res.title}</span>
                      <ExternalLink className="h-3.5 w-3.5 shrink-0 text-medical-600" />
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-slate-500 leading-relaxed">
                {t('dashboard.hybrid.offlineResourcesNote')}
              </p>
            )}
          </div>
        </div>
      </section>

      {/* Main Grid: Recent History + Category Breakdown */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="med-card lg:col-span-8 overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
            <div className="flex items-center gap-2">
              <Clock className="h-4.5 w-4.5 text-medical-600" />
              <h2 className="text-base font-bold text-navy-900">
                {t('dashboard.recentHistoryTitle')}
              </h2>
            </div>
            <Link
              to="/history"
              className="inline-flex items-center gap-1 text-xs font-bold text-medical-600 hover:text-medical-700"
            >
              <span>{t('dashboard.viewAll')}</span>
              <span className="inline-block rtl:rotate-180" aria-hidden="true">&rarr;</span>
            </Link>
          </div>

          {!stats?.recent_analyses?.length ? (
            <div className="p-10 text-center space-y-3">
              <p className="text-sm font-semibold text-navy-900">
                {t('dashboard.noAnalysesTitle')}
              </p>
              <p className="text-xs text-slate-500">{t('dashboard.noAnalysesDesc')}</p>
              <Link to="/analyze" className="btn-medical text-xs">
                <ScanSearch className="h-4 w-4" />
                {t('dashboard.startFirstBtn')}
              </Link>
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {stats.recent_analyses.map((item) => {
                const locCat =
                  i18n.language && i18n.language !== 'en' && item.predicted_short_name
                    ? { name: item.predicted_short_name }
                    : getLocalizedCategory(item.predicted_category, {
                        name: item.predicted_short_name,
                      });
                return (
                  <div
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-4 px-5 py-3.5 hover:bg-medical-50/40 transition-colors"
                  >
                    <div className="flex items-center gap-3.5 min-w-0">
                      <img
                        src={getMediaUrl(item.image_url)}
                        alt={locCat.name}
                        className="h-12 w-12 shrink-0 rounded-xl border border-slate-200 object-cover"
                      />
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <Link
                            to={`/results/${item.id}`}
                            className="truncate text-sm font-bold text-navy-900 hover:text-medical-600"
                          >
                            {item.prediction_status === 'NORMAL'
                              ? t('results.outcomeNormalTitle')
                              : item.prediction_status === 'INCONCLUSIVE'
                                ? t('results.statusInconclusive')
                                : locCat.name}
                          </Link>
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                              item.prediction_status === 'NORMAL'
                                ? 'bg-emerald-100 text-emerald-800'
                                : item.prediction_status === 'INCONCLUSIVE'
                                  ? 'bg-amber-100 text-amber-900'
                                  : 'bg-navy-100 text-navy-800'
                            }`}
                          >
                            {item.prediction_status === 'NORMAL'
                              ? t('results.statusNormal')
                              : item.prediction_status === 'INCONCLUSIVE'
                                ? t('results.statusInconclusive')
                                : t('results.statusPossibleLesion')}
                          </span>
                        </div>
                        <p className="text-xs text-slate-500">
                          <span dir="ltr" className="bidi-isolate">#{item.id}</span> •{' '}
                          <span dir="ltr" className="bidi-isolate">{new Date(item.analysis_date).toLocaleString()}</span>
                          {item.prediction_status === 'POSSIBLE LESION' && (
                            <>
                              {' '}•{' '}
                              <strong dir="ltr" className="bidi-isolate">{item.confidence_percentage.toFixed(1)}%</strong>
                            </>
                          )}
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <QualityBadge
                        status={item.image_quality_status}
                        unsuitable={item.unsuitable_flag}
                      />
                      <Link to={`/results/${item.id}`} className="btn-secondary px-3 py-1.5 text-xs">
                        <Eye className="h-3.5 w-3.5" />
                        {t('dashboard.viewBtn')}
                      </Link>
                      <button
                        type="button"
                        disabled={downloadingId === item.id}
                        onClick={() => handleDownloadReport(item.id)}
                        className="btn-medical px-3 py-1.5 text-xs"
                      >
                        <FileDown className="h-3.5 w-3.5" />
                        {t('dashboard.pdfBtn')}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="space-y-6 lg:col-span-4">
          <div className="med-card p-5 space-y-3.5">
            <h2 className="text-base font-bold text-navy-900">
              {t('dashboard.categoryDistTitle')}
            </h2>
            <div className="space-y-2.5">
              {(stats?.category_breakdown || []).map((c) => {
                const locCat =
                  i18n.language && i18n.language !== 'en' && c.short_name
                    ? { name: c.short_name }
                    : getLocalizedCategory(c.code, { name: c.short_name });
                return (
                  <div key={c.code} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-navy-900 truncate pe-2">
                        {locCat.name}{' '}
                        <span className="text-slate-400 uppercase">({c.code})</span>
                      </span>
                      <span className="font-bold text-slate-700 tabular-nums">{c.count}</span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                      <div
                        className="h-full rounded-full bg-medical-500 transition-all"
                        style={{
                          width: `${c.count > 0 ? Math.max((c.count / maxCatCount) * 100, 6) : 0}%`,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="med-card p-5 space-y-3.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <UserCircle2 className="h-5 w-5 text-navy-900" />
                <h2 className="text-sm font-bold text-navy-900">{t('dashboard.profileTitle')}</h2>
              </div>
              <span className="rounded-full bg-medical-100 px-2 py-0.5 text-[10px] font-bold text-medical-700">
                {t('dashboard.privateProfile')}
              </span>
            </div>

            <p className="text-xs text-slate-600">
              {t('dashboard.activeProfile')}{' '}
              <strong className="text-navy-900">{activeUser?.username || 'local_user'}</strong>
            </p>

            {authMsg.text && (
              <div
                className={`rounded-xl px-3 py-2 text-xs font-medium flex items-center gap-2 ${
                  authMsg.type === 'error'
                    ? 'bg-red-50 text-red-700 border border-red-200'
                    : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                }`}
              >
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                <span>{authMsg.text}</span>
              </div>
            )}

            {authMode === 'none' ? (
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setAuthMode('login')}
                  className="btn-secondary px-3 py-1.5 text-xs"
                >
                  {t('dashboard.switchLogin')}
                </button>
                <button
                  type="button"
                  onClick={() => setAuthMode('register')}
                  className="btn-secondary px-3 py-1.5 text-xs"
                >
                  {t('dashboard.createProfile')}
                </button>
                <button
                  type="button"
                  disabled={clearing || !stats?.total_analyses}
                  onClick={() => setConfirmClearOpen(true)}
                  className="btn-danger px-3 py-1.5 text-xs"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  {t('dashboard.clearRecords')}
                </button>
              </div>
            ) : (
              <form onSubmit={handleAuthSubmit} className="space-y-2.5">
                <input
                  type="text"
                  required
                  minLength={3}
                  placeholder={t('dashboard.usernamePlaceholder')}
                  value={formState.username}
                  onChange={(e) => setFormState({ ...formState, username: e.target.value })}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-medical-500 focus:outline-none"
                />
                {authMode === 'register' && (
                  <input
                    type="email"
                    required
                    placeholder={t('dashboard.emailPlaceholder')}
                    value={formState.email}
                    onChange={(e) => setFormState({ ...formState, email: e.target.value })}
                    className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-medical-500 focus:outline-none"
                  />
                )}
                <input
                  type="password"
                  required
                  minLength={6}
                  placeholder={t('dashboard.passwordPlaceholder')}
                  value={formState.password}
                  onChange={(e) => setFormState({ ...formState, password: e.target.value })}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-medical-500 focus:outline-none"
                />
                <div className="flex gap-2">
                  <button type="submit" className="btn-primary px-3 py-1.5 text-xs flex-1">
                    {authMode === 'register'
                      ? t('dashboard.registerLocally')
                      : t('dashboard.signIn')}
                  </button>
                  <button
                    type="button"
                    onClick={() => setAuthMode('none')}
                    className="btn-secondary px-3 py-1.5 text-xs"
                  >
                    {t('dashboard.cancel')}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      </div>

      <MedicalDisclaimer compact />

      <ConfirmModal
        open={confirmClearOpen}
        title={t('dashboard.clearRecords')}
        message={t('dashboard.clearConfirm')}
        confirmLabel={t('dashboard.clearRecords')}
        danger
        busy={clearing}
        onConfirm={executeClearMyRecords}
        onCancel={() => setConfirmClearOpen(false)}
      />
    </div>
  );
}
