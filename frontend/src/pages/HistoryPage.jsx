import React, { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Search,
  Eye,
  FileDown,
  Trash2,
  ScanSearch,
  Filter,
  Calendar,
  RefreshCw,
  MapPin,
} from 'lucide-react';
import {
  fetchHistory,
  deleteAnalysis,
  getMediaUrl,
  downloadAnalysisReport,
} from '../services/api';
import { getLocalizedCategory } from '../i18n';
import QualityBadge from '../components/QualityBadge';
import ConfirmModal from '../components/ConfirmModal';
import BodyMapTracker from '../components/BodyMapTracker';

const CATEGORY_CODES = ['akiec', 'bcc', 'bkl', 'df', 'mel', 'nv', 'vasc'];

export default function HistoryPage() {
  const { t, i18n } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get('tab') === 'bodymap' ? 'bodymap' : 'list';
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [categoryFilter, setCategoryFilter] = useState('');
  const [qualityFilter, setQualityFilter] = useState('');
  const [searchTerm, setSearchTerm] = useState('');
  const [deletingId, setDeletingId] = useState(null);
  const [downloadingId, setDownloadingId] = useState(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);

  const loadHistory = async (langOverride) => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchHistory({
        category: categoryFilter,
        quality: qualityFilter,
        lang: langOverride || i18n.language || 'en',
      });
      setItems(res.items || []);
      setTotal(res.total || 0);
    } catch (err) {
      setError(err.message || 'Unable to load analysis history.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadHistory(i18n.language || 'en');
  }, [categoryFilter, qualityFilter, i18n.language]);

  const categoryOptions = useMemo(() => {
    const map = new Map();
    for (const code of CATEGORY_CODES) {
      map.set(code, t(`categories.${code}.name`));
    }
    for (const item of items) {
      if (!item.predicted_category) continue;
      const code = item.predicted_category.toLowerCase();
      const label =
        i18n.language && i18n.language !== 'en' && item.predicted_category_name
          ? item.predicted_category_name
          : getLocalizedCategory(code, { name: item.predicted_category_name }).name;
      map.set(code, label);
    }
    return Array.from(map.entries());
  }, [items, i18n.language, t]);

  const filteredItems = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return items;
    return items.filter((item) => {
      const locName = (
        i18n.language && i18n.language !== 'en' && item.predicted_category_name
          ? item.predicted_category_name
          : getLocalizedCategory(item.predicted_category, {
              name: item.predicted_category_name,
            }).name
      ).toLowerCase();
      return (
        String(item.id).includes(q) ||
        (item.original_filename || '').toLowerCase().includes(q) ||
        item.predicted_category.toLowerCase().includes(q) ||
        (item.predicted_category_name || '').toLowerCase().includes(q) ||
        (item.predicted_short_name || '').toLowerCase().includes(q) ||
        locName.includes(q)
      );
    });
  }, [items, searchTerm, i18n.language]);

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

  const executeDelete = async () => {
    if (!confirmDeleteId) return;
    const id = confirmDeleteId;
    setDeletingId(id);
    try {
      await deleteAnalysis(id);
      setItems((prev) => prev.filter((item) => item.id !== id));
      setTotal((cnt) => Math.max(0, cnt - 1));
      setConfirmDeleteId(null);
    } catch (err) {
      setError(err.message || 'Failed to delete record.');
      setConfirmDeleteId(null);
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-extrabold text-navy-900">{t('history.title')}</h1>
          <p className="text-sm text-slate-600">{t('history.subtitle', { total })}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="inline-flex rounded-xl border border-slate-300 bg-white p-1">
            <button
              type="button"
              onClick={() => setSearchParams({})}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-bold transition-colors ${
                activeTab === 'list' ? 'bg-navy-900 text-white' : 'text-slate-600 hover:bg-slate-50'
              }`}
            >
              <Calendar className="h-3.5 w-3.5" />
              Scan History
            </button>
            <button
              type="button"
              onClick={() => setSearchParams({ tab: 'bodymap' })}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-bold transition-colors ${
                activeTab === 'bodymap' ? 'bg-navy-900 text-white' : 'text-slate-600 hover:bg-slate-50'
              }`}
            >
              <MapPin className="h-3.5 w-3.5" />
              Body Map &amp; Evolution
            </button>
          </div>
          {activeTab === 'list' && (
            <button type="button" onClick={() => loadHistory()} className="btn-secondary px-3.5 py-2 text-xs">
              <RefreshCw className="h-4 w-4" />
              {t('history.refreshBtn')}
            </button>
          )}
          <Link to="/analyze" className="btn-primary text-xs">
            <ScanSearch className="h-4 w-4" />
            {t('history.newAnalysisBtn')}
          </Link>
        </div>
      </div>

      {activeTab === 'bodymap' ? (
        <BodyMapTracker />
      ) : (
        <>

      {/* Filters Toolbar */}
      <div className="med-card p-4 grid gap-3 grid-cols-1 md:grid-cols-12">
        <div className="relative md:col-span-5 min-w-0">
          <Search className="pointer-events-none absolute start-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder={t('history.searchPlaceholder')}
            className="w-full min-w-0 rounded-xl border border-slate-300 bg-white ps-9 pe-3 py-2 text-xs text-navy-900 focus:border-medical-500 focus:outline-none"
          />
        </div>
        <div className="md:col-span-4 flex items-center gap-2 min-w-0">
          <Filter className="h-4 w-4 text-slate-400 shrink-0" />
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="w-full min-w-0 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900 focus:border-medical-500 focus:outline-none"
          >
            <option value="">{t('history.allCategories')}</option>
            {categoryOptions.map(([code, label]) => (
              <option key={code} value={code}>
                {code.toUpperCase()} — {label}
              </option>
            ))}
          </select>
        </div>
        <div className="md:col-span-3 min-w-0">
          <select
            value={qualityFilter}
            onChange={(e) => setQualityFilter(e.target.value)}
            className="w-full min-w-0 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900 focus:border-medical-500 focus:outline-none"
          >
            <option value="">{t('history.allQualities')}</option>
            <option value="good">{t('quality.good')}</option>
            <option value="warning">{t('quality.warning')}</option>
            <option value="unsuitable">{t('quality.unsuitable')}</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="med-card border-red-200 bg-red-50 p-4 text-sm text-red-700">{error}</div>
      )}

      {loading ? (
        <div className="med-card p-10 text-center text-sm text-slate-500">
          {t('history.loading')}
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="med-card p-12 text-center space-y-3">
          <p className="text-base font-bold text-navy-900">{t('history.noMatchesTitle')}</p>
          <p className="text-xs text-slate-500">
            {total === 0 ? t('history.noMatchesEmpty') : t('history.noMatchesFilter')}
          </p>
          {total === 0 && (
            <Link to="/analyze" className="btn-medical text-xs">
              <ScanSearch className="h-4 w-4" />
              {t('history.startAnalysisBtn')}
            </Link>
          )}
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filteredItems.map((item) => {
            const loc =
              i18n.language && i18n.language !== 'en' && item.predicted_category_name
                ? { name: item.predicted_category_name }
                : getLocalizedCategory(item.predicted_category, {
                    name: item.predicted_category_name,
                  });
            return (
              <div key={item.id} className="med-card-hover overflow-hidden flex flex-col">
                <div className="relative h-44 bg-navy-950 overflow-hidden flex items-center justify-center">
                  {item.image_url ? (
                    <img
                      src={getMediaUrl(item.image_url)}
                      alt={loc.name}
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <div className="px-4 text-center space-y-1">
                      <p className="text-xs font-bold text-slate-200">Photo Not Stored (Private)</p>
                      <p className="text-[11px] text-slate-400">
                        Zero-retention privacy — only your private summary is kept.
                      </p>
                    </div>
                  )}
                  <div dir="ltr" className="bidi-isolate absolute top-2.5 start-2.5">
                    <span className="inline-block rounded-lg bg-navy-900/90 px-2 py-1 text-[11px] font-bold text-white shadow-sm">
                      #{item.id} • {item.predicted_category.toUpperCase()}
                    </span>
                  </div>
                  <div className="absolute top-2.5 end-2.5 max-w-[58%] rounded-full bg-slate-950/75 backdrop-blur-md p-0.5 shadow-md">
                    <QualityBadge
                      status={item.image_quality_status}
                      unsuitable={item.unsuitable_flag}
                    />
                  </div>
                  {item.prediction_status && (
                    <div className="absolute bottom-2.5 start-2.5 max-w-[calc(100%-1.25rem)]">
                      <span
                        className={`inline-block max-w-full truncate rounded-lg px-2 py-1 text-[10px] font-extrabold shadow-sm ${
                          item.prediction_status === 'NORMAL'
                            ? 'bg-emerald-600/95 text-white'
                            : item.prediction_status === 'INCONCLUSIVE'
                              ? 'bg-amber-600/95 text-white'
                              : 'bg-medical-600/95 text-white'
                        }`}
                      >
                        {item.prediction_status === 'NORMAL'
                          ? t('results.statusNormal')
                          : item.prediction_status === 'INCONCLUSIVE'
                            ? t('results.statusInconclusive')
                            : t('results.statusPossibleLesion')}
                      </span>
                    </div>
                  )}
                </div>

                <div className="p-4 flex-1 flex flex-col justify-between space-y-4 min-w-0">
                  <div className="space-y-1.5 min-w-0">
                    <h2 className="text-sm font-extrabold text-navy-900 leading-snug break-words">
                      {item.prediction_status === 'NORMAL'
                        ? t('results.outcomeNormalTitle')
                        : item.prediction_status === 'INCONCLUSIVE'
                          ? t('results.statusInconclusive')
                          : loc.name}
                    </h2>
                    <p className="text-xs text-slate-500 truncate">
                      {item.original_filename || t('results.uploadedImage')}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
                      <span className="inline-flex items-center gap-1 text-slate-500">
                        <Calendar className="h-3.5 w-3.5 shrink-0" />
                        <span dir="ltr" className="bidi-isolate">{new Date(item.analysis_date).toLocaleDateString()}</span>
                      </span>
                      {item.prediction_status === 'POSSIBLE LESION' ? (
                        <span className="font-extrabold text-medical-700 tabular-nums">
                          <span dir="ltr" className="bidi-isolate">{item.confidence_percentage.toFixed(2)}%</span>{' '}
                          {t('history.confSuffix')}
                        </span>
                      ) : (
                        <span
                          className={`font-bold ${
                            item.prediction_status === 'NORMAL'
                              ? 'text-emerald-700'
                              : 'text-amber-700'
                          }`}
                        >
                          {item.prediction_status === 'NORMAL'
                            ? t('results.statusNormal')
                            : t('results.statusInconclusive')}
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
                    <Link
                      to={`/results/${item.id}`}
                      className="btn-primary flex-1 px-3 py-2 text-xs"
                    >
                      <Eye className="h-3.5 w-3.5 shrink-0" />
                      {t('history.detailsBtn')}
                    </Link>
                    <button
                      type="button"
                      disabled={downloadingId === item.id}
                      onClick={() => handleDownloadReport(item.id)}
                      className="btn-secondary px-3 py-2 text-xs"
                    >
                      <FileDown className="h-3.5 w-3.5 text-medical-600 shrink-0" />
                      {t('history.reportBtn')}
                    </button>
                    <button
                      type="button"
                      disabled={deletingId === item.id}
                      onClick={() => setConfirmDeleteId(item.id)}
                      className="btn-danger px-2.5 py-2 text-xs"
                      aria-label={`Delete analysis ${item.id}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
        </>
      )}

      <ConfirmModal
        open={Boolean(confirmDeleteId)}
        title="Delete Analysis Record"
        message={`Permanently delete analysis #${confirmDeleteId} and its private report from your account?`}
        confirmLabel="Delete"
        danger
        busy={Boolean(deletingId)}
        onConfirm={executeDelete}
        onCancel={() => setConfirmDeleteId(null)}
      />
    </div>
  );
}
