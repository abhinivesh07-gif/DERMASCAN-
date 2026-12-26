import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  FileDown,
  ArrowLeft,
  Trash2,
  AlertTriangle,
  Eye,
  Layers,
  ScanSearch,
  Flag,
  ChevronDown,
  ChevronUp,
  Info,
  ShieldAlert,
  ShieldCheck,
  Printer,
  Bot,
  ClipboardCheck,
  HeartPulse,
  CloudUpload,
  MapPin,
  ExternalLink,
  Stethoscope,
  BookOpen,
} from 'lucide-react';
import {
  fetchAnalysisById,
  deleteAnalysis,
  setAnalysisUnsuitable,
  contributeAnalysisForResearch,
  queueRecordForSync,
  getMediaUrl,
  downloadAnalysisReport,
} from '../services/api';
import { getLocalizedCategory } from '../i18n';
import QualityBadge from '../components/QualityBadge';
import ConfidenceBar from '../components/ConfidenceBar';
import MedicalDisclaimer from '../components/MedicalDisclaimer';
import ConfirmModal from '../components/ConfirmModal';

export default function ResultsPage({ onHybridChange }) {
  const { t, i18n } = useTranslation();
  const { id } = useParams();
  const location = useLocation();
  const navigate = useNavigate();

  const [analysis, setAnalysis] = useState(location.state?.analysis || null);
  const [loading, setLoading] = useState(!location.state?.analysis);
  const [error, setError] = useState('');
  const [showAllClasses, setShowAllClasses] = useState(false);
  const [togglingFlag, setTogglingFlag] = useState(false);
  const [contributing, setContributing] = useState(false);
  const [contributedId, setContributedId] = useState(
    location.state?.analysis?.research_contribution_id || null
  );
  const [queueingBackup, setQueueingBackup] = useState(false);
  const [backupQueued, setBackupQueued] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [actionError, setActionError] = useState('');
  const [pendingModal, setPendingModal] = useState(null); // 'research' | 'backup' | 'delete' | null

  useEffect(() => {
    let active = true;
    async function load() {
      if (!location.state?.analysis) {
        setLoading(true);
      }
      setError('');
      try {
        const data = await fetchAnalysisById(id, i18n.language || 'en');
        if (active) setAnalysis(data);
      } catch (err) {
        if (active && !location.state?.analysis) {
          setError(err.message || t('results.unavailable'));
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, [id, i18n.language, t]);

  const handleToggleUnsuitable = async () => {
    if (!analysis) return;
    setTogglingFlag(true);
    setActionError('');
    try {
      const updated = await setAnalysisUnsuitable(
        analysis.id,
        !analysis.unsuitable_flag,
        i18n.language || 'en'
      );
      setAnalysis(updated);
    } catch (err) {
      setActionError(err.message || 'Failed to update image suitability status.');
    } finally {
      setTogglingFlag(false);
    }
  };

  const executeContributeResearch = async () => {
    if (!analysis) return;
    setContributing(true);
    setActionError('');
    try {
      const c = await contributeAnalysisForResearch(analysis.id);
      setContributedId(c.id);
      setPendingModal(null);
    } catch (err) {
      setActionError(err.message || 'Unable to contribute image for research.');
      setPendingModal(null);
    } finally {
      setContributing(false);
    }
  };

  const executeApproveBackup = async () => {
    if (!analysis) return;
    setQueueingBackup(true);
    setActionError('');
    try {
      await queueRecordForSync(analysis.id, true, false);
      setBackupQueued(true);
      setPendingModal(null);
      if (onHybridChange) onHybridChange();
    } catch (err) {
      setActionError(err.message || 'Unable to queue backup.');
      setPendingModal(null);
    } finally {
      setQueueingBackup(false);
    }
  };

  const handleDownloadPdf = async () => {
    if (!analysis || downloadingPdf) return;
    setDownloadingPdf(true);
    setActionError('');
    try {
      await downloadAnalysisReport(analysis.id, i18n.language);
    } catch (err) {
      setActionError(err.message || 'Unable to download PDF report.');
    } finally {
      setDownloadingPdf(false);
    }
  };

  const executeDelete = async () => {
    if (!analysis) return;
    setDeleting(true);
    setActionError('');
    try {
      await deleteAnalysis(analysis.id);
      if (onHybridChange) onHybridChange();
      navigate('/history');
    } catch (err) {
      setActionError(err.message || 'Delete failed.');
      setPendingModal(null);
      setDeleting(false);
    }
  };

  if (loading) {
    return (
      <div className="med-card p-10 text-center text-sm font-semibold text-slate-600">
        {t('results.loading', { id })}
      </div>
    );
  }

  if (error || !analysis) {
    return (
      <div className="med-card border-red-200 bg-red-50 p-6 space-y-3 text-red-800">
        <p className="font-bold">{t('results.unavailable')}</p>
        <p className="text-sm">{error}</p>
        <Link to="/history" className="btn-secondary text-xs">
          {t('results.backToHistory')}
        </Link>
      </div>
    );
  }

  const quality = analysis.quality_assessment || {};
  const hasQualityIssues =
    analysis.unsuitable_flag ||
    analysis.image_quality_status !== 'good' ||
    (quality.warnings && quality.warnings.length > 0);

  const highRiskClass =
    ['mel', 'bcc', 'akiec', 'scc', 'ack', 'kaposi_sarcoma', 'mycosis_fungoides', 'stevens_johnson_syndrome', 'cellulitis'].includes(
      analysis.predicted_category
    ) || ['emergency', 'high'].includes(analysis.urgency);
  const isEmergency = analysis.urgency === 'emergency';
  const predStatus =
    analysis.prediction_status ||
    (analysis.predicted_category === 'normal_skin'
      ? 'NORMAL'
      : analysis.predicted_category === 'inconclusive' || analysis.unsuitable_flag
        ? 'INCONCLUSIVE'
        : 'POSSIBLE LESION');
  const isNotSkin = Boolean(
    analysis.ood_assessment?.is_unrelated_non_skin ||
    analysis.ood_assessment?.non_skin_detected ||
    (analysis.warning_message || '').toLowerCase().includes('not a skin image')
  );

  // Underlying ML prediction & numerical probabilities remain 100% unchanged;
  // display labels, simple disease names, symptoms & explanations localize to all 14 languages.
  const isNonEn = Boolean(i18n.language && !String(i18n.language).toLowerCase().startsWith('en'));
  const locPrimary =
    isNonEn && (analysis.simple_name || analysis.predicted_category_name)
      ? {
          name: analysis.simple_name || analysis.predicted_category_name,
          group: analysis.clinical_group,
          desc: analysis.description,
          triage: analysis.triage_note,
        }
      : getLocalizedCategory(analysis.predicted_category, {
          name: analysis.simple_name || analysis.predicted_category_name,
          group: analysis.clinical_group,
          desc: analysis.description,
          triage: analysis.triage_note,
        });

  const isSafeExternalUrl = (raw) => {
    if (typeof raw !== 'string') return false;
    try {
      const parsed = new URL(raw);
      return parsed.protocol === 'https:' || parsed.protocol === 'http:';
    } catch {
      return false;
    }
  };

  const formatSourceLabel = (rawUrl) => {
    try {
      const host = new URL(rawUrl).hostname.replace(/^www\./, '');
      if (host.includes('medlineplus')) return 'MedlinePlus (NIH)';
      if (host.includes('pubmed')) return 'PubMed (NIH)';
      if (host.includes('clinicaltables.nlm.nih.gov')) return 'NIH Clinical Tables';
      if (host.includes('nlm.nih.gov') || host.includes('nih.gov')) return 'NIH';
      if (host.includes('wikipedia.org')) return 'Wikipedia';
      return host;
    } catch {
      return t('results.referenceFallback');
    }
  };

  const diagProfile = analysis.diagnosis_profile || analysis;
  const pickArray = (top, nested) =>
    Array.isArray(top) && top.length > 0 ? top : Array.isArray(nested) ? nested : [];
  const possibleCauses = pickArray(analysis.possible_causes, diagProfile?.possible_causes);
  const diagnosticMethods = pickArray(
    analysis.diagnostic_methods_used_by_doctors,
    diagProfile?.diagnostic_methods_used_by_doctors
  );
  const differentialDiagnoses = pickArray(
    analysis.differential_diagnoses,
    diagProfile?.differential_diagnoses
  );
  const selfCarePrevention = pickArray(
    analysis.self_care_and_prevention,
    diagProfile?.self_care_and_prevention
  );
  const urgentCareSigns = pickArray(
    analysis.when_to_seek_urgent_care,
    diagProfile?.when_to_seek_urgent_care
  );
  const commonBodySites = analysis.common_body_sites || diagProfile?.common_body_sites || '';
  const contagiousStatus = analysis.contagious_status || diagProfile?.contagious_status || '';
  const icd10Codes =
    Array.isArray(diagProfile?.icd10_codes) && diagProfile.icd10_codes.length > 0
      ? diagProfile.icd10_codes
      : Array.isArray(analysis.icd10_codes)
        ? analysis.icd10_codes
        : [];
  const referenceSources = (() => {
    const seen = new Set();
    const out = [];
    const liveList =
      Array.isArray(diagProfile?.live_sources) && diagProfile.live_sources.length > 0
        ? diagProfile.live_sources
        : Array.isArray(analysis.live_sources)
          ? analysis.live_sources
          : [];
    for (const s of liveList) {
      const url = typeof s === 'string' ? s : s?.url;
      if (url && isSafeExternalUrl(url) && !seen.has(url)) {
        seen.add(url);
        out.push({
          url,
          label: (typeof s === 'object' && (s?.source || s?.title)) || formatSourceLabel(url),
        });
      }
    }
    const urlList =
      Array.isArray(diagProfile?.source_urls) && diagProfile.source_urls.length > 0
        ? diagProfile.source_urls
        : Array.isArray(analysis.source_urls)
          ? analysis.source_urls
          : [];
    for (const url of urlList) {
      if (isSafeExternalUrl(url) && !seen.has(url)) {
        seen.add(url);
        out.push({ url, label: formatSourceLabel(url) });
      }
    }
    return out.slice(0, 6);
  })();

  return (
    <div className="space-y-6">
      {/* Top Action Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <Link to="/history" className="btn-secondary px-3 py-2 text-xs shrink-0">
            <ArrowLeft className="h-4 w-4 shrink-0 rtl:rotate-180" />
            <span>{t('results.historyBtn')}</span>
          </Link>
          <div className="min-w-0">
            <h1 className="text-xl sm:text-2xl font-extrabold text-navy-900 break-words">
              {t('results.title', { id: analysis.id })}
            </h1>
            <p className="text-xs text-slate-500">
              <span dir="ltr" className="bidi-isolate">{new Date(analysis.analysis_date).toLocaleString()}</span> • {t('results.offlineAnalysis')}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 no-print">
          <button
            type="button"
            disabled={togglingFlag}
            onClick={handleToggleUnsuitable}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition-all ${
              analysis.unsuitable_flag
                ? 'border-red-300 bg-red-50 text-red-700 hover:bg-red-100'
                : 'border-slate-300 bg-white text-slate-700 hover:bg-amber-50 hover:border-amber-300'
            }`}
          >
            <Flag className="h-3.5 w-3.5" />
            {analysis.unsuitable_flag
              ? t('results.flaggedUnsuitable')
              : t('results.flagUnsuitable')}
          </button>

          <button
            type="button"
            disabled={contributing || Boolean(contributedId)}
            onClick={() => setPendingModal('research')}
            className="btn-secondary px-3 py-2 text-xs"
          >
            {contributedId
              ? t('results.researchShared', { id: contributedId })
              : t('results.contributeResearch')}
          </button>

          <button
            type="button"
            disabled={queueingBackup || backupQueued}
            onClick={() => setPendingModal('backup')}
            className="btn-secondary px-3 py-2 text-xs"
          >
            <CloudUpload className="h-3.5 w-3.5 text-medical-600" />
            {backupQueued ? t('results.backupQueued') : t('results.approveBackup')}
          </button>

          <Link
            to={`/assistant?analysisId=${analysis.id}`}
            className="btn-secondary px-3 py-2 text-xs"
          >
            <Bot className="h-4 w-4 text-medical-600" />
            {t('results.askAssistant')}
          </Link>

          <button
            type="button"
            onClick={() => window.print()}
            className="btn-secondary px-3 py-2 text-xs"
          >
            <Printer className="h-4 w-4 text-navy-800" />
            {t('results.printReport')}
          </button>

          <button
            type="button"
            disabled={downloadingPdf}
            onClick={handleDownloadPdf}
            className="btn-medical px-3.5 py-2 text-xs"
          >
            <FileDown className="h-4 w-4" />
            {t('results.downloadPdf')}
          </button>

          <Link to="/analyze" className="btn-primary px-3.5 py-2 text-xs">
            <ScanSearch className="h-4 w-4" />
            {t('results.newScan')}
          </Link>

          <button
            type="button"
            disabled={deleting}
            onClick={() => setPendingModal('delete')}
            className="btn-danger px-2.5 py-2 text-xs"
            aria-label="Delete analysis record"
          >
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      </div>

      {actionError && (
        <div className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-semibold text-red-800 no-print">
          {actionError}
        </div>
      )}

      <MedicalDisclaimer />

      {/* Three-Outcome Screening Status Banner: NORMAL | POSSIBLE LESION | INCONCLUSIVE / NOT A SKIN IMAGE */}
      <div
        data-prediction-status={predStatus}
        className={`rounded-2xl border p-4 sm:p-5 space-y-2.5 ${
          predStatus === 'NORMAL'
            ? 'border-emerald-300 bg-emerald-50/95 text-emerald-950'
            : isNotSkin
              ? 'border-red-300 bg-red-50/95 text-red-950'
              : predStatus === 'INCONCLUSIVE'
                ? 'border-amber-300 bg-amber-50/95 text-amber-950'
                : highRiskClass
                  ? 'border-red-300 bg-red-50/90 text-red-950'
                  : 'border-medical-300 bg-medical-50/80 text-navy-900'
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <span
              className={`rounded-lg px-2.5 py-1 text-xs font-extrabold tracking-wide ${
                predStatus === 'NORMAL'
                  ? 'bg-emerald-700 text-white'
                  : isNotSkin
                    ? 'bg-red-700 text-white'
                    : predStatus === 'INCONCLUSIVE'
                      ? 'bg-amber-600 text-white'
                      : highRiskClass
                        ? 'bg-red-700 text-white'
                        : 'bg-navy-900 text-white'
              }`}
            >
              {predStatus === 'NORMAL'
                ? t('results.statusNormal')
                : isNotSkin
                  ? t('results.notSkinBadge')
                  : predStatus === 'INCONCLUSIVE'
                    ? t('results.statusInconclusive')
                    : t('results.statusPossibleLesion')}
            </span>
            <h2 className="text-sm sm:text-base font-extrabold leading-snug">
              {predStatus === 'NORMAL'
                ? t('results.outcomeNormalTitle')
                : isNotSkin
                  ? t('results.notSkinTitle')
                  : predStatus === 'INCONCLUSIVE'
                    ? t('results.outcomeInconclusiveTitle')
                    : locPrimary.name}
            </h2>
          </div>
          {predStatus === 'POSSIBLE LESION' && (
            <span dir="ltr" className="bidi-isolate text-xs sm:text-sm font-extrabold tabular-nums">
              {Number(analysis.confidence_percentage ?? 0).toFixed(2)}%
            </span>
          )}
        </div>
        <p className="text-xs sm:text-sm leading-relaxed">
          {predStatus === 'NORMAL'
            ? analysis.warning_message || t('results.outcomeNormalBody')
            : isNotSkin
              ? analysis.warning_message
              : predStatus === 'INCONCLUSIVE'
                ? analysis.warning_message || t('results.outcomeInconclusiveBody')
                : analysis.warning_message}
        </p>
        {predStatus === 'INCONCLUSIVE' && !isNotSkin && analysis.warning_message && (
          <p className="text-xs font-semibold leading-relaxed opacity-90">
            {analysis.warning_message}
          </p>
        )}
        {predStatus === 'INCONCLUSIVE' && (
          <div className="pt-1 no-print">
            <Link to="/analyze" className="btn-primary px-4 py-2 text-xs">
              <ScanSearch className="h-4 w-4 shrink-0" />
              {isNotSkin ? t('results.uploadSkinPhotoBtn') : t('results.uploadAnotherBtn')}
            </Link>
          </div>
        )}
      </div>

      {hasQualityIssues && !isNotSkin && (
        <div
          className={`rounded-2xl border p-4 space-y-2 ${
            analysis.unsuitable_flag || analysis.image_quality_status === 'unsuitable'
              ? 'border-red-300 bg-red-50 text-red-900'
              : 'border-amber-300 bg-amber-50 text-amber-950'
          }`}
        >
          <div className="flex items-center gap-2 font-bold text-sm">
            <AlertTriangle className="h-4.5 w-4.5 shrink-0" />
            <span>
              {analysis.unsuitable_flag || analysis.image_quality_status === 'unsuitable'
                ? t('results.unsuitableAlertTitle')
                : t('results.warningAlertTitle')}
            </span>
          </div>
          <ul className="list-disc ps-5 text-xs space-y-1">
            {(quality.warnings || []).map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
            {analysis.unsuitable_flag && <li>{t('results.unsuitableAlertNote')}</li>}
          </ul>
        </div>
      )}

      {/* Visual Comparison: Uploaded Image + Grad-CAM Heatmap (hide fake Grad-CAM on non-skin uploads) */}
      <div className={`grid gap-6 ${isNotSkin ? 'lg:grid-cols-1 max-w-xl' : 'lg:grid-cols-2'}`}>
        <div className="med-card overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
            <div className="flex items-center gap-2">
              <Eye className="h-4.5 w-4.5 text-medical-600" />
              <h2 className="text-sm font-bold text-navy-900">
                {isNotSkin ? t('results.uploadedNotSkin') : t('results.uploadedImage')}
              </h2>
            </div>
            <QualityBadge
              status={analysis.image_quality_status}
              unsuitable={analysis.unsuitable_flag}
            />
          </div>
          <div className="bg-navy-950 p-6 flex items-center justify-center min-h-[220px]">
            {analysis.image_url ? (
              <img
                src={getMediaUrl(analysis.image_url)}
                alt={t('results.uploadedImage')}
                className="max-h-[340px] w-auto rounded-xl object-contain"
              />
            ) : (
              <div className="max-w-xs text-center space-y-2">
                <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <p className="text-xs font-bold text-slate-100">
                  {t('results.zeroRetentionTitle')}
                </p>
                <p className="text-[11px] leading-relaxed text-slate-400">
                  {t('results.zeroRetentionBody')}
                </p>
              </div>
            )}
          </div>
          {quality.metrics && Object.keys(quality.metrics).length > 0 && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 border-t border-slate-200 bg-slate-50 px-4 py-3 text-center text-[11px]">
              <div className="min-w-0">
                <p className="text-slate-500">{t('results.resolution')}</p>
                <p dir="ltr" className="font-bold text-navy-900 bidi-isolate tabular-nums">
                  {quality.metrics.width}×{quality.metrics.height}
                </p>
              </div>
              <div className="min-w-0">
                <p className="text-slate-500">{t('results.sharpness')}</p>
                <p dir="ltr" className="font-bold text-navy-900 bidi-isolate tabular-nums">
                  {quality.metrics.sharpness_laplacian_var}
                </p>
              </div>
              <div className="min-w-0">
                <p className="text-slate-500">{t('results.brightness')}</p>
                <p dir="ltr" className="font-bold text-navy-900 bidi-isolate tabular-nums">
                  {quality.metrics.brightness_mean}/255
                </p>
              </div>
              <div className="min-w-0">
                <p className="text-slate-500">{t('results.contrast')}</p>
                <p dir="ltr" className="font-bold text-navy-900 bidi-isolate tabular-nums">
                  {quality.metrics.contrast_std}
                </p>
              </div>
            </div>
          )}
        </div>

        {!isNotSkin && (
          <div className="med-card overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div className="flex items-center gap-2">
                <Layers className="h-4.5 w-4.5 text-medical-600" />
                <h2 className="text-sm font-bold text-navy-900">{t('results.heatmapTitle')}</h2>
              </div>
              <span className="rounded-full bg-medical-100 px-2.5 py-0.5 text-[11px] font-bold text-medical-700">
                {t('results.explainableAi')}
              </span>
            </div>
            <div className="bg-navy-950 p-6 flex items-center justify-center min-h-[220px]">
              {analysis.gradcam_url ? (
                <img
                  src={getMediaUrl(analysis.gradcam_url)}
                  alt={t('results.heatmapTitle')}
                  className="max-h-[340px] w-auto rounded-xl object-contain"
                />
              ) : (
                <div className="max-w-xs text-center space-y-2">
                  <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-slate-600/40 bg-slate-800/60 text-teal-400">
                    <Layers className="h-5 w-5" />
                  </div>
                  <p className="text-xs font-bold text-slate-100">
                    {t('results.privacyHeatmapTitle')}
                  </p>
                  <p className="text-[11px] leading-relaxed text-slate-400">
                    {t('results.privacyHeatmapBody')}
                  </p>
                </div>
              )}
            </div>
            <div className="border-t border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
              <strong className="text-navy-900">{t('results.heatmapGuideLabel')}</strong>{' '}
              {t('results.heatmapGuideText')}
            </div>
          </div>
        )}
      </div>

      {/* Primary Prediction + Top-Three Predictions (ONLY show disease names & confidence for POSSIBLE LESION) */}
      {predStatus === 'POSSIBLE LESION' ? (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="med-card p-6 lg:col-span-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                {t('results.topCategoryLabel')}
              </span>
              <div className="flex items-center gap-1.5">
                <span className="rounded-lg bg-navy-900 px-2 py-1 text-[10px] font-extrabold uppercase text-white">
                  {t('results.statusPossibleLesion')}
                </span>
                <span dir="ltr" className="bidi-isolate rounded-lg bg-navy-900 px-2.5 py-1 text-xs font-extrabold uppercase text-white">
                  {analysis.predicted_category}
                </span>
              </div>
            </div>

            <div>
              <h2 className="text-2xl font-extrabold text-navy-900 leading-tight">
                {locPrimary.name}
              </h2>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <p className="text-xs font-semibold text-medical-700">{locPrimary.group}</p>
                {icd10Codes.length > 0 && (
                  <span
                    dir="ltr"
                    className="bidi-isolate inline-flex items-center rounded-md border border-slate-200 bg-slate-100 px-2 py-0.5 text-[10.5px] font-bold tracking-wide text-slate-800 dark:border-[#2e3b36] dark:bg-[#1a221f] dark:text-[#d6e0dc]"
                  >
                    {t('results.icd10Label')}: {icd10Codes.slice(0, 3).join(', ')}
                  </span>
                )}
              </div>
            </div>

            <div className="rounded-2xl bg-medical-50 border border-medical-200 p-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="text-xs font-bold text-navy-800">
                  {t('results.calibratedConfidence')}
                </span>
                <span dir="ltr" className="text-2xl font-extrabold text-navy-900 tabular-nums bidi-isolate">
                  {Number(analysis.confidence_percentage ?? 0).toFixed(2)}%
                </span>
              </div>
              <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-white">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-navy-900 to-medical-500"
                  style={{ width: `${Math.min(100, Math.max(2, Number(analysis.confidence_percentage ?? 0)))}%` }}
                />
              </div>
              <p className="mt-2 text-[11px] text-slate-600">{t('results.confidenceNote')}</p>
            </div>

            {analysis.uncertainty && (
              <div
                className={`rounded-xl border p-3.5 text-xs leading-relaxed space-y-1 ${
                  analysis.uncertainty.is_uncertain
                    ? 'border-amber-300 bg-amber-50 text-amber-950'
                    : 'border-slate-200 bg-slate-50 text-slate-700'
                }`}
              >
                <div className="flex items-center justify-between font-bold">
                  <span>
                    {t('results.uncertaintyLabel')}{' '}
                    <span className="uppercase">{analysis.uncertainty.level}</span>
                  </span>
                </div>
                <p>{analysis.uncertainty.message}</p>
              </div>
            )}

            <div
              className={`rounded-xl border p-3.5 text-xs leading-relaxed ${
                highRiskClass
                  ? 'border-red-200 bg-red-50 text-red-900'
                  : 'border-slate-200 bg-slate-50 text-slate-700'
              }`}
            >
              <div className="flex items-center gap-1.5 font-bold mb-1">
                <ShieldAlert className="h-4 w-4 shrink-0" />
                {t('results.clinicalGuidance')}
              </div>
              <p>{locPrimary.triage}</p>
            </div>

            {(analysis.clinical_assessment_summary || locPrimary.desc) && (
              <p className="text-xs leading-relaxed text-slate-600">
                {analysis.clinical_assessment_summary || locPrimary.desc}
              </p>
            )}

            {/* Common Symptoms & Recommended Next Steps for the Predicted Condition (Localized in all 14 languages) */}
            {Array.isArray(analysis.symptoms) && analysis.symptoms.length > 0 && (
              <div className="rounded-xl border border-slate-200 bg-slate-50/90 p-3.5 space-y-1.5">
                <p className="text-xs font-extrabold text-navy-900">
                  {analysis.ui_labels?.common_symptoms || t('results.commonSymptomsFallback')}
                </p>
                <ul className="space-y-1 text-xs text-slate-700 leading-relaxed">
                  {analysis.symptoms.map((sym, idx) => (
                    <li key={idx} className="flex gap-2">
                      <span className="font-bold text-medical-600 shrink-0">•</span>
                      <span>{sym}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {Array.isArray(analysis.recommended_next_steps) && analysis.recommended_next_steps.length > 0 && (
              <div
                className={`rounded-xl border p-3.5 space-y-1.5 ${
                  isEmergency
                    ? 'border-red-300 bg-red-50 text-red-950'
                    : highRiskClass
                      ? 'border-amber-300 bg-amber-50/80 text-amber-950'
                      : 'border-emerald-200 bg-emerald-50/60 text-emerald-950'
                }`}
              >
                <p className="text-xs font-extrabold">
                  {isEmergency
                    ? analysis.ui_labels?.urgent_next_steps || t('results.urgentNextStepsFallback')
                    : analysis.ui_labels?.recommended_next_steps || t('results.recommendedNextStepsFallback')}
                </p>
                <ul className="space-y-1 text-xs leading-relaxed">
                  {analysis.recommended_next_steps.map((step, idx) => (
                    <li key={idx} className="flex gap-2">
                      <span className="font-bold shrink-0">•</span>
                      <span>{step}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Structured Offline Clinical Reference (Causes, Doctor Diagnostic Tests, Urgent Warning Signs) */}
            {(possibleCauses.length > 0 ||
              diagnosticMethods.length > 0 ||
              commonBodySites ||
              contagiousStatus ||
              differentialDiagnoses.length > 0 ||
              selfCarePrevention.length > 0 ||
              urgentCareSigns.length > 0) && (
              <div className="rounded-xl border border-slate-200 bg-white p-3.5 space-y-2.5 text-xs text-slate-700">
                {possibleCauses.length > 0 && (
                  <div>
                    <p className="font-extrabold text-navy-900 mb-1">
                      {analysis.ui_labels?.possible_causes || t('results.possibleCausesFallback')}
                    </p>
                    <ul className="space-y-1 leading-relaxed">
                      {possibleCauses.map((c, idx) => (
                        <li key={idx} className="flex gap-2">
                          <span className="font-bold text-medical-600 shrink-0">•</span>
                          <span>{c}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {diagnosticMethods.length > 0 && (
                  <div className={possibleCauses.length > 0 ? 'border-t border-slate-100 pt-2' : ''}>
                    <p className="font-extrabold text-navy-900 mb-1">
                      {analysis.ui_labels?.how_doctors_confirm || t('results.howDoctorsConfirmFallback')}
                    </p>
                    <ul className="space-y-1 leading-relaxed">
                      {diagnosticMethods.map((m, idx) => (
                        <li key={idx} className="flex gap-2">
                          <span className="font-bold text-navy-700 shrink-0">•</span>
                          <span>{m}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {(commonBodySites || contagiousStatus) && (
                  <div className="border-t border-slate-100 pt-2 grid gap-2 sm:grid-cols-2">
                    {commonBodySites && (
                      <div className="rounded-lg bg-slate-50 p-2.5">
                        <p className="font-extrabold text-navy-900 mb-0.5">{t('results.typicalBodySites')}</p>
                        <p className="text-slate-600 leading-relaxed">{commonBodySites}</p>
                      </div>
                    )}
                    {contagiousStatus && (
                      <div className="rounded-lg bg-slate-50 p-2.5">
                        <p className="font-extrabold text-navy-900 mb-0.5">{t('results.contagiousness')}</p>
                        <p className="text-slate-600 leading-relaxed">{contagiousStatus}</p>
                      </div>
                    )}
                  </div>
                )}
                {differentialDiagnoses.length > 0 && (
                  <div className="border-t border-slate-100 pt-2">
                    <p className="font-extrabold text-navy-900 mb-1">
                      {t('results.similarConditions')}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {differentialDiagnoses.map((d, idx) => (
                        <span
                          key={idx}
                          className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-semibold text-navy-900"
                        >
                          {d}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
                {selfCarePrevention.length > 0 && (
                  <div className="border-t border-slate-100 pt-2">
                    <p className="font-extrabold text-emerald-900 mb-1">
                      {t('results.selfCarePrevention')}
                    </p>
                    <ul className="space-y-1 leading-relaxed text-emerald-950">
                      {selfCarePrevention.map((tip, idx) => (
                        <li key={idx} className="flex gap-2">
                          <span className="font-bold text-emerald-600 shrink-0">•</span>
                          <span>{tip}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {urgentCareSigns.length > 0 && (
                  <div className="border-t border-slate-100 pt-2 text-red-900">
                    <p className="font-extrabold mb-1">
                      {analysis.ui_labels?.urgent_warning_signs || t('results.urgentWarningSignsFallback')}
                    </p>
                    <ul className="space-y-1 leading-relaxed">
                      {urgentCareSigns.map((w, idx) => (
                        <li key={idx} className="flex gap-2">
                          <span className="font-bold text-red-600 shrink-0">•</span>
                          <span>{w}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {(referenceSources.length > 0 || icd10Codes.length > 0) && (
                  <div className="border-t border-slate-100 pt-2.5 space-y-2">
                    {referenceSources.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="font-extrabold text-navy-900">{t('results.clinicalReferences')}</p>
                        <div className="flex flex-wrap gap-1.5">
                          {referenceSources.map((src) => (
                            <a
                              key={src.url}
                              href={src.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex max-w-full items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-semibold text-medical-700 hover:border-medical-300 hover:bg-medical-50 dark:border-[#2c3934] dark:bg-[#171f1c] dark:text-[#7ee2b8] dark:hover:bg-[#1f2b26] transition-colors"
                            >
                              <span className="truncate max-w-[180px]">{src.label}</span>
                              <ExternalLink className="h-3 w-3 shrink-0" />
                            </a>
                          ))}
                        </div>
                      </div>
                    )}
                    <Link
                      to="/knowledge"
                      className="inline-flex items-center gap-1.5 text-[11.5px] font-bold text-medical-700 hover:text-navy-900 dark:text-[#7ee2b8] dark:hover:text-white transition-colors"
                    >
                      <BookOpen className="h-3.5 w-3.5 shrink-0" />
                      {t('results.browseFullLibrary')}
                    </Link>
                  </div>
                )}
              </div>
            )}

            {!(
              possibleCauses.length > 0 ||
              diagnosticMethods.length > 0 ||
              commonBodySites ||
              contagiousStatus ||
              differentialDiagnoses.length > 0 ||
              selfCarePrevention.length > 0 ||
              urgentCareSigns.length > 0
            ) && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  {referenceSources.slice(0, 3).map((src) => (
                    <a
                      key={src.url}
                      href={src.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[10.5px] font-semibold text-medical-700 hover:border-medical-300 dark:border-[#2c3934] dark:bg-[#171f1c] dark:text-[#7ee2b8]"
                    >
                      <span className="truncate max-w-[140px]">{src.label}</span>
                      <ExternalLink className="h-2.5 w-2.5 shrink-0" />
                    </a>
                  ))}
                </div>
                <Link
                  to="/knowledge"
                  className="inline-flex items-center gap-1 text-[11.5px] font-bold text-medical-700 hover:text-navy-900 dark:text-[#7ee2b8] dark:hover:text-white"
                >
                  <BookOpen className="h-3.5 w-3.5 shrink-0" />
                  {t('results.skinDiseaseLibrary')}
                </Link>
              </div>
            )}
          </div>

          <div className="med-card p-6 lg:col-span-7 space-y-4">
            <div>
              <h2 className="text-base font-bold text-navy-900">{t('results.topThreeTitle')}</h2>
              <p className="text-xs text-slate-500">{t('results.topThreeSub')}</p>
            </div>

            <div className="space-y-3">
              {(analysis.top_predictions || []).map((p, idx) => {
                const loc =
                  i18n.language && i18n.language !== 'en' && p.category_name
                    ? { name: p.category_name, group: p.clinical_group }
                    : getLocalizedCategory(p.category, {
                        name: p.category_name,
                        group: p.clinical_group,
                      });
                return (
                  <ConfidenceBar
                    key={p.category}
                    rank={idx + 1}
                    label={loc.name}
                    code={p.category}
                    clinicalGroup={loc.group}
                    percentage={p.percentage}
                    highlight={idx === 0}
                  />
                );
              })}
            </div>

            {analysis.all_predictions && analysis.all_predictions.length > 3 && (
              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => setShowAllClasses((v) => !v)}
                  className="inline-flex items-center gap-1.5 text-xs font-bold text-medical-600 hover:text-medical-700"
                >
                  {showAllClasses ? (
                    <>
                      <ChevronUp className="h-4 w-4" />
                      {t('results.hideRemaining')}
                    </>
                  ) : (
                    <>
                      <ChevronDown className="h-4 w-4" />
                      {t('results.showAll', { count: analysis.all_predictions.length })}
                    </>
                  )}
                </button>

                {showAllClasses && (
                  <div className="mt-3 max-h-[420px] overflow-y-auto pe-1 space-y-2.5">
                    {analysis.all_predictions.slice(3).map((p, idx) => {
                      const loc =
                        i18n.language && i18n.language !== 'en' && p.category_name
                          ? { name: p.category_name, group: p.clinical_group }
                          : getLocalizedCategory(p.category, {
                              name: p.category_name,
                              group: p.clinical_group,
                            });
                      return (
                        <ConfidenceBar
                          key={p.category}
                          rank={idx + 4}
                          label={loc.name}
                          code={p.category}
                          clinicalGroup={loc.group}
                          percentage={p.percentage}
                        />
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      ) : predStatus === 'NORMAL' ? (
        <div
          className="med-card p-6 space-y-4 border-emerald-200 bg-emerald-50/40"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1">
              <span
                className={`inline-flex rounded-lg px-2.5 py-1 text-xs font-extrabold ${
                  predStatus === 'NORMAL'
                    ? 'bg-emerald-700 text-white'
                    : 'bg-amber-600 text-white'
                }`}
              >
                {predStatus === 'NORMAL'
                  ? t('results.statusNormal')
                  : t('results.statusInconclusive')}
              </span>
              <h2 className="text-xl sm:text-2xl font-extrabold text-navy-900 leading-tight pt-1">
                {predStatus === 'NORMAL'
                  ? t('results.outcomeNormalTitle')
                  : t('results.outcomeInconclusiveTitle')}
              </h2>
            </div>
            <Link to="/analyze" className="btn-primary px-4 py-2.5 text-xs no-print">
              <ScanSearch className="h-4 w-4 shrink-0" />
              {predStatus === 'INCONCLUSIVE' ? t('results.uploadAnotherBtn') : t('results.newScan')}
            </Link>
          </div>
          <p className="text-xs sm:text-sm leading-relaxed text-slate-700">
            {predStatus === 'NORMAL'
              ? analysis.clinical_assessment_summary || analysis.warning_message || t('results.outcomeNormalBody')
              : analysis.warning_message || t('results.outcomeInconclusiveBody')}
          </p>
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 text-xs leading-relaxed text-slate-700">
            <div className="flex items-center gap-1.5 font-bold text-navy-900 mb-1">
              <ShieldAlert className="h-4 w-4 shrink-0 text-medical-600" />
              {t('results.clinicalGuidance')}
            </div>
            <p>{locPrimary.triage}</p>
          </div>
        </div>
      ) : null}

      {/* Recommendations & Precautions (dynamic per-image observations & next steps) */}
      {!isNotSkin && (
      <div className="grid gap-5 lg:grid-cols-3">
        <div className="med-card p-5 space-y-2.5">
          <div className="flex items-center gap-2 text-navy-900">
            <ClipboardCheck className="h-4.5 w-4.5 text-medical-600" />
            <h2 className="text-sm font-bold">{t('results.observationsTitle')}</h2>
          </div>
          <ul className="space-y-2 text-xs text-slate-600 leading-relaxed">
            {Array.isArray(analysis.general_observations) && analysis.general_observations.length > 0 ? (
              analysis.general_observations.slice(0, 4).map((obs, idx) => (
                <li key={idx} className="flex gap-2">
                  <span className="font-bold text-medical-600 shrink-0">•</span>
                  <span>{obs}</span>
                </li>
              ))
            ) : (
              <>
                <li className="flex gap-2">
                  <span className="font-bold text-medical-600">•</span>
                  <span>
                    {predStatus === 'POSSIBLE LESION' ? (
                      <>
                        {locPrimary.name} ({(analysis.predicted_category || '').toUpperCase()}) —{' '}
                        <span dir="ltr" className="bidi-isolate">{Number(analysis.confidence_percentage ?? 0).toFixed(2)}%</span>
                      </>
                    ) : predStatus === 'NORMAL' ? (
                      t('results.outcomeNormalTitle')
                    ) : (
                      t('results.outcomeInconclusiveTitle')
                    )}
                  </span>
                </li>
                <li className="flex gap-2">
                  <span className="font-bold text-medical-600">•</span>
                  <span>{t('results.heatmapGuideText')}</span>
                </li>
              </>
            )}
          </ul>
        </div>

        <div className="med-card p-5 space-y-2.5">
          <div className="flex items-center gap-2 text-navy-900">
            <HeartPulse className="h-4.5 w-4.5 text-emerald-600" />
            <h2 className="text-sm font-bold">{t('results.recommendationsTitle')}</h2>
          </div>
          <ul className="space-y-2 text-xs text-slate-600 leading-relaxed">
            {Array.isArray(analysis.educational_recommendations) &&
            analysis.educational_recommendations.length > 0
              ? analysis.educational_recommendations.slice(0, 4).map((rec, idx) => (
                  <li key={idx} className="flex gap-2">
                    <span className="font-bold text-emerald-600 shrink-0">•</span>
                    <span>{rec}</span>
                  </li>
                ))
              : ['rec1', 'rec2', 'rec3'].map((k) => (
                  <li key={k} className="flex gap-2">
                    <span className="font-bold text-emerald-600">•</span>
                    <span>{t(`pdf.${k}`)}</span>
                  </li>
                ))}
          </ul>
        </div>

        <div className="med-card border-amber-200/80 bg-amber-50/40 p-5 space-y-2.5">
          <div className="flex items-center gap-2 text-amber-950">
            <ShieldAlert className="h-4.5 w-4.5 text-amber-700" />
            <h2 className="text-sm font-bold">{t('results.precautionsTitle')}</h2>
          </div>
          <ul className="space-y-2 text-xs text-amber-950/90 leading-relaxed">
            <li className="flex gap-2">
              <span className="font-bold text-amber-700">•</span>
              <span>{t(highRiskClass ? 'pdf.prec1High' : 'pdf.prec1Std')}</span>
            </li>
            <li className="flex gap-2">
              <span className="font-bold text-amber-700">•</span>
              <span>{t('pdf.prec2')}</span>
            </li>
            <li className="flex gap-2">
              <span className="font-bold text-amber-700">•</span>
              <span>{t('pdf.prec3')}</span>
            </li>
          </ul>
        </div>
      </div>
      )}

      {/* Clinical SBAR Visit Summary & Dermatologist Prep Card */}
      {!isNotSkin && analysis.sbar_summary && (
        <div className="med-card p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-navy-900">
              <Stethoscope className="h-5 w-5 text-medical-600 shrink-0" />
              <div>
                <h2 className="text-base font-bold">{t('results.sbarTitle')}</h2>
                <p className="text-[11px] text-slate-500">
                  {t('results.sbarSubtitle')}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2 no-print">
              <Link to="/history?tab=bodymap" className="btn-secondary px-3 py-1.5 text-xs">
                <MapPin className="h-3.5 w-3.5 text-medical-600" />
                {t('results.trackBodyMap')}
              </Link>
              <a
                href="https://www.google.com/maps/search/dermatologist+near+me"
                target="_blank"
                rel="noopener noreferrer"
                className="btn-medical px-3 py-1.5 text-xs"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                {t('results.findDermatologist')}
              </a>
            </div>
          </div>

          {analysis.sbar_summary.red_flag_alert && (
            <div className="flex items-start gap-2.5 rounded-xl border border-red-300 bg-red-50 px-4 py-3 text-xs font-semibold text-red-900">
              <ShieldAlert className="h-4.5 w-4.5 shrink-0 mt-0.5" />
              <span>{analysis.sbar_summary.red_flag_alert}</span>
            </div>
          )}

          {analysis.clinical_intake && Object.keys(analysis.clinical_intake).length > 0 && (
            <div className="flex flex-wrap gap-1.5 text-[11px]">
              {analysis.clinical_intake.body_region && (
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-semibold text-slate-700 capitalize">
                  {t('results.areaLabel')} {String(analysis.clinical_intake.body_region).replace(/_/g, ' ')}
                </span>
              )}
              {analysis.clinical_intake.duration && (
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-semibold text-slate-700">
                  {t('results.durationLabel')} {analysis.clinical_intake.duration}
                </span>
              )}
              {Array.isArray(analysis.clinical_intake.symptoms) &&
                analysis.clinical_intake.symptoms.map((sym) => (
                  <span key={sym} className="rounded-full border border-medical-200 bg-medical-50 px-2.5 py-0.5 font-semibold text-medical-700">
                    {sym}
                  </span>
                ))}
              {analysis.clinical_intake.recent_change && (
                <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-900 capitalize">
                  {t('results.trendLabel')} {analysis.clinical_intake.recent_change}
                </span>
              )}
              {analysis.clinical_intake.fitzpatrick_type && (
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-semibold text-slate-700">
                  {t('results.fitzpatrickLabel')} {analysis.clinical_intake.fitzpatrick_type}
                </span>
              )}
              {analysis.clinical_intake.diameter_mm != null && (
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-semibold text-slate-700 tabular-nums">
                  ~{analysis.clinical_intake.diameter_mm} mm
                </span>
              )}
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            {[
              { code: 'S', title: t('results.sbarSituation'), text: analysis.sbar_summary.situation },
              { code: 'B', title: t('results.sbarBackground'), text: analysis.sbar_summary.background },
              { code: 'A', title: t('results.sbarAssessment'), text: analysis.sbar_summary.assessment },
              { code: 'R', title: t('results.sbarRecommendation'), text: analysis.sbar_summary.recommendation },
            ].map((row) => (
              <div key={row.code} className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 space-y-1">
                <p className="text-[11px] font-bold uppercase tracking-wide text-medical-700">
                  {row.code} — {row.title}
                </p>
                <p className="text-xs leading-relaxed text-slate-700">{row.text}</p>
              </div>
            ))}
          </div>

          {Array.isArray(analysis.doctor_questions) && analysis.doctor_questions.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-2">
              <p className="text-xs font-bold text-navy-900">{t('results.doctorQuestionsTitle')}</p>
              <ol className="list-decimal ps-5 space-y-1 text-xs text-slate-700 leading-relaxed">
                {analysis.doctor_questions.map((q, idx) => (
                  <li key={idx}>{q}</li>
                ))}
              </ol>
            </div>
          )}
        </div>
      )}

      {/* Model Limitations Card */}
      <div className="med-card p-6 space-y-3">
        <div className="flex items-center gap-2 text-navy-900">
          <Info className="h-4.5 w-4.5 text-medical-600" />
          <h2 className="text-base font-bold">{t('results.limitationsTitle')}</h2>
        </div>
        <ul className="grid gap-2 sm:grid-cols-3 text-xs text-slate-600 leading-relaxed">
          {['lim1', 'lim2', 'lim3'].map((k) => (
            <li key={k} className="flex gap-2 rounded-xl bg-slate-50 p-3 border border-slate-100 min-w-0">
              <span className="font-bold text-medical-600 shrink-0">•</span>
              <span className="break-words">{t(`pdf.${k}`)}</span>
            </li>
          ))}
        </ul>
      </div>

      <ConfirmModal
        open={pendingModal === 'research'}
        title={t('results.contributeResearch')}
        message={t('results.researchConfirm')}
        confirmLabel={t('results.contributeResearch')}
        busy={contributing}
        onConfirm={executeContributeResearch}
        onCancel={() => setPendingModal(null)}
      />

      <ConfirmModal
        open={pendingModal === 'backup'}
        title={t('results.approveBackup')}
        message={t('results.backupConfirm')}
        confirmLabel={t('results.approveBackup')}
        busy={queueingBackup}
        onConfirm={executeApproveBackup}
        onCancel={() => setPendingModal(null)}
      />

      <ConfirmModal
        open={pendingModal === 'delete'}
        title={t('results.deleteModalTitle')}
        message={t('results.deleteModalConfirm', { id: analysis.id })}
        confirmLabel={t('results.deleteBtn')}
        danger
        busy={deleting}
        onConfirm={executeDelete}
        onCancel={() => setPendingModal(null)}
      />
    </div>
  );
}
