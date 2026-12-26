import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  UploadCloud,
  Camera,
  ScanSearch,
  AlertCircle,
  CheckCircle2,
  X,
  Image as ImageIcon,
  Info,
  BookOpen,
  ArrowRight,
} from 'lucide-react';
import { analyzeImage, deleteAnalysis, fetchBodySpots, precheckSkinPhoto } from '../services/api';
import CameraCapture from '../components/CameraCapture';
import MedicalDisclaimer from '../components/MedicalDisclaimer';
import PhotoQualityCoach from '../components/PhotoQualityCoach';
import ClinicalIntakePanel from '../components/ClinicalIntakePanel';
import { evaluateImageElement } from '../utils/imageQualityCoach';

const ALLOWED_TYPES = ['image/jpeg', 'image/jpg', 'image/png', 'image/webp'];
const MAX_MB = 10;

export default function AnalyzePage({ health }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialSpotId = Number(searchParams.get('spotId') || '0') || null;
  const fileInputRef = useRef(null);
  const loadIdRef = useRef(0);

  const [selectedFile, setSelectedFile] = useState(null);
  const [analysisMode, setAnalysisMode] = useState('clinical');
  const [researchConsent, setResearchConsent] = useState(false);
  const [previewUrl, setPreviewUrl] = useState('');
  const [imgMeta, setImgMeta] = useState(null);
  const [qualityReport, setQualityReport] = useState(null);
  const [showCamera, setShowCamera] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [spots, setSpots] = useState([]);
  const [clinicalIntake, setClinicalIntake] = useState(
    initialSpotId ? { lesion_spot_id: initialSpotId } : {}
  );

  useEffect(() => {
    let active = true;
    fetchBodySpots()
      .then((res) => {
        if (!active) return;
        const list = res.items || [];
        setSpots(list);
        if (initialSpotId) {
          const match = list.find((s) => s.id === initialSpotId);
          if (match) {
            setClinicalIntake((prev) => ({
              ...prev,
              lesion_spot_id: match.id,
              body_region: prev.body_region || match.body_region || '',
              fitzpatrick_type: prev.fitzpatrick_type || match.fitzpatrick_type || '',
              diameter_mm: prev.diameter_mm || (match.diameter_mm != null ? String(match.diameter_mm) : ''),
            }));
          }
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [initialSpotId]);

  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState('');
  const [errorType, setErrorType] = useState('general');

  const clearSelection = () => {
    loadIdRef.current += 1;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(null);
    setPreviewUrl('');
    setImgMeta(null);
    setQualityReport(null);
    setError('');
    setErrorType('general');
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const applyNonSkinState = (baseReport, msg) => {
    const cleanMsg =
      msg ||
      'No human skin detected in this photo. It appears to show a non-skin surface, wall, object, or background rather than a close-up of human skin. Please upload or capture a clear close-up of the skin area you want to check.';
    setQualityReport((prev) => {
      const base = baseReport || prev || { metrics: {} };
      return {
        ...base,
        score: 0,
        grade: 'poor',
        isNonSkin: true,
        skinVerified: false,
        verifyingSkin: false,
        ready: false,
        headline: 'No Human Skin Detected — Please Upload a Skin Photo',
        metrics: {
          ...(base.metrics || {}),
          framing: {
            ...((base.metrics && base.metrics.framing) || {}),
            status: 'fail',
            label: 'No Skin Region Detected',
            score: 0,
            skinCoveragePct: 0,
          },
        },
        tips: [cleanMsg],
      };
    });
    setErrorType('non_skin');
    setError(cleanMsg);
  };

  const handleFileSelected = (file) => {
    setError('');
    setErrorType('general');
    setQualityReport(null);
    if (!file) return;

    const ext = file.name.split('.').pop()?.toLowerCase() || '';
    if (!ALLOWED_TYPES.includes(file.type) && !['jpg', 'jpeg', 'png', 'webp'].includes(ext)) {
      setError(`${t('analyze.invalidImageMsg')} ${t('analyze.errUnsupported')}`);
      return;
    }

    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`${t('analyze.invalidImageMsg')} ${t('analyze.errTooLarge', { max: MAX_MB })}`);
      return;
    }

    const thisLoadId = ++loadIdRef.current;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    const url = URL.createObjectURL(file);
    setSelectedFile(file);
    setPreviewUrl(url);
    setShowCamera(false);

    const img = new Image();
    img.onload = () => {
      if (thisLoadId !== loadIdRef.current) return;
      setImgMeta({
        width: img.naturalWidth || img.width,
        height: img.naturalHeight || img.height,
        sizeKb: (file.size / 1024).toFixed(1),
      });
      let baseReport = null;
      try {
        baseReport = evaluateImageElement(img);
        if (thisLoadId === loadIdRef.current && baseReport) {
          if (baseReport.isNonSkin) {
            applyNonSkinState(baseReport, baseReport.tips?.[0]);
            return;
          }
          setQualityReport({ ...baseReport, verifyingSkin: true, skinVerified: false });
        }
      } catch {
        if (thisLoadId === loadIdRef.current) {
          setQualityReport(null);
        }
      }

      // Immediately run fast Stage-1 neural skin-region verification so beige walls/objects
      // NEVER show "Excellent — Ready for AI Scan".
      precheckSkinPhoto(file)
        .then((pc) => {
          if (thisLoadId !== loadIdRef.current || !pc) return;
          if (pc.is_non_skin) {
            applyNonSkinState(baseReport, pc.message);
            return;
          }
          if (pc.quality_status === 'unsuitable') {
            const tips =
              Array.isArray(pc.quality_warnings) && pc.quality_warnings.length > 0
                ? pc.quality_warnings
                : [pc.message || 'Please retake under brighter, sharper lighting.'];
            setQualityReport((prev) => {
              const base = baseReport || prev || { score: 30, metrics: {} };
              return {
                ...base,
                score: Math.min(Number(base.score ?? 30), 32),
                grade: 'poor',
                isNonSkin: false,
                skinVerified: false,
                verifyingSkin: false,
                ready: false,
                headline: 'Photo Quality Insufficient — Retake Recommended',
                tips,
              };
            });
            setErrorType('quality');
            setError(tips[0]);
            return;
          }
          setQualityReport((prev) => {
            const base = baseReport || prev;
            if (!base) return null;
            return {
              ...base,
              verifyingSkin: false,
              skinVerified: true,
              isNonSkin: false,
              headline:
                base.grade === 'excellent'
                  ? 'Skin Region Verified — Ready for AI Scan'
                  : base.headline,
            };
          });
        })
        .catch(() => {
          if (thisLoadId !== loadIdRef.current) return;
          setQualityReport((prev) => {
            const base = baseReport || prev;
            if (!base) return null;
            return {
              ...base,
              verifyingSkin: false,
              headline:
                base.grade === 'excellent'
                  ? 'Optical Check Passed — Tap Analyze to Verify Skin'
                  : base.headline,
            };
          });
        });
    };
    img.onerror = () => {
      if (thisLoadId !== loadIdRef.current) return;
      setError(`${t('analyze.invalidImageMsg')} ${t('analyze.errDecode')}`);
      clearSelection();
    };
    img.src = url;
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer?.files?.[0];
    if (file) handleFileSelected(file);
  };

  const handleAnalyze = async () => {
    if (!selectedFile) return;
    if (qualityReport?.isNonSkin) {
      setErrorType('non_skin');
      setError(
        qualityReport.tips?.[0] ||
          'No human skin detected in this photo. Please upload or capture a clear close-up of the skin area you want to check.'
      );
      return;
    }
    setAnalyzing(true);
    setError('');
    setErrorType('general');
    try {
      const hasIntake =
        clinicalIntake &&
        Object.values(clinicalIntake).some((v) =>
          Array.isArray(v) ? v.length > 0 : v !== '' && v !== null && v !== undefined
        );
      const result = await analyzeImage(
        selectedFile,
        analysisMode,
        researchConsent,
        i18n.language || 'en',
        hasIntake ? clinicalIntake : null
      );
      const warnLower = (result?.warning_message || '').toLowerCase();
      const isNonSkin = Boolean(
        result?.ood_assessment?.is_unrelated_non_skin ||
        result?.ood_assessment?.non_skin_detected ||
        warnLower.includes('not a skin image') ||
        warnLower.includes('no skin area detected') ||
        warnLower.includes('no human skin detected')
      );
      if (isNonSkin) {
        if (result?.id) {
          deleteAnalysis(result.id).catch(() => {});
        }
        applyNonSkinState(
          null,
          result.warning_message ||
            'No human skin detected in this photo. Please upload or capture a clear, well-lit close-up of the skin area you would like to check.'
        );
        return;
      }
      if (result?.unsuitable_flag || result?.image_quality_status === 'unsuitable') {
        const qWarns = result?.quality_assessment?.warnings || [];
        const qMsg = qWarns[0] || result?.warning_message || 'Photo quality is insufficient for reliable analysis.';
        setQualityReport((prev) =>
          prev
            ? {
                ...prev,
                score: Math.min(Number(prev.score ?? 30), 32),
                grade: 'poor',
                isNonSkin: false,
                verifyingSkin: false,
                ready: false,
                headline: 'Photo Quality Insufficient — Retake Recommended',
                tips: qWarns.length > 0 ? qWarns : [qMsg],
              }
            : prev
        );
        setErrorType('quality');
        setError(qMsg);
        return;
      }
      navigate(`/results/${result.id}`, { state: { analysis: result } });
    } catch (err) {
      const msg = err.message || '';
      const isInvalid =
        msg.toLowerCase().includes('unsupported') ||
        msg.toLowerCase().includes('decoded') ||
        msg.toLowerCase().includes('empty') ||
        msg.toLowerCase().includes('valid');
      setError(isInvalid ? `${t('analyze.invalidImageMsg')} ${msg}` : msg || t('analyze.errFailed'));
    } finally {
      setAnalyzing(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-extrabold text-navy-900">{t('analyze.title')}</h1>
        <p className="text-sm text-slate-600">{t('analyze.subtitle')}</p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-8 min-w-0">
          {/* Dual-Mode Offline AI Engine Selector */}
          <div className="med-card p-4 space-y-2.5">
            <p className="text-xs font-bold uppercase tracking-wider text-slate-500">
              {t('analyze.selectModeLabel')}
            </p>
            <div className="grid gap-2.5 sm:grid-cols-2">
              <button
                type="button"
                disabled={analyzing}
                onClick={() => setAnalysisMode('dermoscopic')}
                className={`rounded-xl border p-3 text-start transition-all ${
                  analysisMode === 'dermoscopic'
                    ? 'border-navy-900 bg-navy-900 text-white shadow-sm'
                    : 'border-slate-200 bg-slate-50 text-navy-900 hover:border-medical-300'
                }`}
              >
                <p className="text-xs font-extrabold">{t('analyze.dermoscopicTitle')}</p>
                <p
                  className={`mt-0.5 text-[11px] ${
                    analysisMode === 'dermoscopic' ? 'text-medical-200' : 'text-slate-500'
                  }`}
                >
                  {t('analyze.dermoscopicDesc')}
                </p>
              </button>
              <button
                type="button"
                disabled={analyzing}
                onClick={() => setAnalysisMode('clinical')}
                className={`rounded-xl border p-3 text-start transition-all ${
                  analysisMode === 'clinical'
                    ? 'border-medical-600 bg-medical-600 text-white shadow-sm'
                    : 'border-slate-200 bg-slate-50 text-navy-900 hover:border-medical-300'
                }`}
              >
                <p className="text-xs font-extrabold">{t('analyze.clinicalTitle')}</p>
                <p
                  className={`mt-0.5 text-[11px] ${
                    analysisMode === 'clinical' ? 'text-medical-100' : 'text-slate-500'
                  }`}
                >
                  {t('analyze.clinicalDesc')}
                </p>
              </button>
            </div>
          </div>

          {/* Action Mode Switcher */}
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                setShowCamera(false);
                fileInputRef.current?.click();
              }}
              className="btn-secondary"
              disabled={analyzing}
            >
              <UploadCloud className="h-4.5 w-4.5 text-medical-600" />
              {t('analyze.browseBtn')}
            </button>
            <button
              type="button"
              onClick={() => setShowCamera((s) => !s)}
              className="btn-secondary"
              disabled={analyzing}
            >
              <Camera className="h-4.5 w-4.5 text-medical-600" />
              {showCamera ? t('analyze.hideCameraBtn') : t('analyze.useCameraBtn')}
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
              className="hidden"
              onChange={(e) => handleFileSelected(e.target.files?.[0])}
            />
          </div>

          {/* Live Camera Capture with Retake, Device Selector & Fallback Upload */}
          {showCamera && (
            <CameraCapture
              onCapture={(file) => handleFileSelected(file)}
              onClose={() => setShowCamera(false)}
              onFallbackUpload={() => fileInputRef.current?.click()}
            />
          )}

          {/* Clear, Non-Contradictory Photo Guidance Banner */}
          {error && (
            <div
              className={`flex items-start gap-3 rounded-2xl border p-4 text-sm text-navy-900 ${
                errorType === 'non_skin'
                  ? 'border-red-300 bg-red-50/90 dark:border-red-900/70 dark:bg-red-950/35'
                  : errorType === 'quality'
                  ? 'border-amber-300 bg-amber-50/80 dark:border-amber-900/70 dark:bg-amber-950/30'
                  : 'border-medical-200 bg-medical-50/70'
              }`}
            >
              {errorType === 'non_skin' ? (
                <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600 dark:text-red-400" />
              ) : (
                <Info className="mt-0.5 h-5 w-5 shrink-0 text-medical-600" />
              )}
              <div className="space-y-1">
                <p className="font-bold">
                  {errorType === 'non_skin' || error.toLowerCase().includes('no human skin') || error.toLowerCase().includes('no skin area')
                    ? 'No Human Skin Detected'
                    : errorType === 'quality'
                    ? 'Photo Quality Needs Improvement'
                    : 'Friendly Photo Check'}
                </p>
                <p className="text-xs leading-relaxed text-slate-700 dark:text-slate-200">{error}</p>
              </div>
            </div>
          )}

          {/* Upload Dropzone OR Image Preview */}
          {!selectedFile ? (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
              onClick={() => fileInputRef.current?.click()}
              className={`med-card cursor-pointer border-2 border-dashed p-10 text-center transition-all ${
                dragActive
                  ? 'border-medical-500 bg-medical-50/70'
                  : 'border-slate-300 hover:border-medical-400 hover:bg-medical-50/30'
              }`}
            >
              <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-2xl bg-medical-100 text-medical-600">
                <UploadCloud className="h-8 w-8" />
              </div>
              <p className="mt-4 text-base font-bold text-navy-900">{t('analyze.dropTitle')}</p>
              <p className="mt-1 text-sm text-slate-500">{t('analyze.dropSubtitle')}</p>
              <div className="mt-4 inline-flex flex-wrap items-center justify-center gap-2 text-xs text-slate-500">
                <span dir="ltr" className="bidi-isolate rounded-lg bg-slate-100 px-2.5 py-1 font-semibold">
                  JPG / JPEG / PNG / WEBP
                </span>
                <span dir="ltr" className="bidi-isolate rounded-lg bg-slate-100 px-2.5 py-1 font-semibold">
                  Max {MAX_MB} MB
                </span>
                <span className="rounded-lg bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-700">
                  {t('analyze.processedOffline')}
                </span>
              </div>
            </div>
          ) : (
            <div className="med-card overflow-hidden">
              <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-5 py-3">
                <div className="flex items-center gap-2 min-w-0">
                  <ImageIcon className="h-4 w-4 text-medical-600 shrink-0" />
                  <span className="truncate text-sm font-bold text-navy-900">
                    {selectedFile.name}
                  </span>
                </div>
                {!analyzing && (
                  <button
                    type="button"
                    onClick={clearSelection}
                    className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200 hover:text-navy-900"
                    aria-label="Remove selected image"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>

              <div className="p-5 space-y-4">
                <div className="relative mx-auto max-h-[380px] max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-navy-950">
                  <img
                    src={previewUrl}
                    alt="Selected skin image preview"
                    className="mx-auto max-h-[380px] w-full object-contain"
                  />
                  {analyzing && (
                    <div className="absolute inset-0 bg-navy-950/55 flex flex-col items-center justify-center p-6 text-white text-center">
                      <div className="pointer-events-none absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-transparent via-medical-400 to-transparent shadow-[0_0_16px_#38b3f6] animate-scan-line" />
                      <div className="h-12 w-12 rounded-full border-4 border-medical-300/30 border-t-medical-400 animate-spin" />
                      <p className="mt-4 text-sm font-bold tracking-wide">
                        {t('analyze.analyzingTitle')}
                      </p>
                      <p className="mt-1 text-xs text-medical-200">{t('analyze.analyzingSub')}</p>
                    </div>
                  )}
                </div>

                {imgMeta && (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 px-4 py-2.5 text-xs text-slate-600">
                    <span>
                      {t('analyze.dimensions')}{' '}
                      <strong dir="ltr" className="text-navy-900 bidi-isolate">
                        {imgMeta.width} × {imgMeta.height}px
                      </strong>
                    </span>
                    <span>
                      {t('analyze.fileSize')}{' '}
                      <strong dir="ltr" className="text-navy-900 bidi-isolate">{imgMeta.sizeKb} KB</strong>
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 font-semibold ${
                        qualityReport?.isNonSkin || qualityReport?.grade === 'poor'
                          ? 'text-red-700 dark:text-red-400'
                          : qualityReport?.verifyingSkin
                          ? 'text-slate-600 dark:text-slate-300'
                          : qualityReport?.grade === 'fair'
                          ? 'text-amber-800 dark:text-amber-400'
                          : 'text-emerald-700 dark:text-emerald-400'
                      }`}
                    >
                      {qualityReport?.isNonSkin || qualityReport?.grade === 'poor' ? (
                        <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                      ) : (
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                      )}
                      {qualityReport?.isNonSkin
                        ? 'No Skin Detected'
                        : qualityReport?.verifyingSkin
                        ? 'Verifying Skin…'
                        : qualityReport
                        ? `Quality ${qualityReport.score}/100`
                        : t('analyze.readyQualityCheck')}
                    </span>
                  </div>
                )}

                {qualityReport && (
                  <PhotoQualityCoach
                    quality={qualityReport}
                    disabled={analyzing}
                    onRetakeCamera={() => {
                      clearSelection();
                      setShowCamera(true);
                    }}
                    onChooseAnother={() => fileInputRef.current?.click()}
                  />
                )}

                <ClinicalIntakePanel
                  value={clinicalIntake}
                  onChange={setClinicalIntake}
                  spots={spots}
                />

                <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50/50 p-3.5 text-xs leading-relaxed text-slate-700">
                  <Info className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                  <span>
                    <strong className="text-navy-900">Zero-Retention Photo Privacy:</strong>{' '}
                    Your uploaded photo is analyzed strictly in memory and immediately discarded — it is never saved to your account or shown to anyone.
                  </span>
                </div>

                <div className="flex flex-wrap items-center justify-end gap-3 pt-1">
                  <button
                    type="button"
                    disabled={analyzing}
                    onClick={clearSelection}
                    className="btn-secondary"
                  >
                    {t('analyze.chooseDifferent')}
                  </button>
                  <button
                    type="button"
                    disabled={
                      analyzing ||
                      qualityReport?.isNonSkin ||
                      qualityReport?.verifyingSkin ||
                      (health && !health.model_loaded)
                    }
                    onClick={handleAnalyze}
                    className="btn-primary px-6 py-3 text-sm disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    <ScanSearch className="h-4.5 w-4.5" />
                    {analyzing
                      ? t('analyze.analyzingBtn')
                      : qualityReport?.verifyingSkin
                      ? 'Verifying Skin…'
                      : qualityReport?.isNonSkin
                      ? 'Upload a Skin Photo'
                      : t('analyze.analyzeBtn')}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Right Sidebar: Image Quality Guidelines */}
        <div className="space-y-5 lg:col-span-4 min-w-0">
          <div className="med-card p-5 space-y-4">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4.5 w-4.5 text-medical-600 shrink-0" />
              <h2 className="text-sm font-bold text-navy-900">{t('analyze.guidelinesTitle')}</h2>
            </div>
            <ul className="space-y-2.5 text-xs text-slate-600 leading-relaxed">
              {[1, 2, 3, 4].map((num) => (
                <li key={num} className="flex gap-2">
                  <span dir="ltr" className="font-bold text-medical-600 shrink-0 bidi-isolate">{num}.</span>
                  <span className="min-w-0 break-words">{t(`analyze.guideline${num}`)}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="med-card border-medical-200 bg-medical-50/50 p-5 space-y-2.5">
            <div className="flex items-center gap-2 text-navy-900">
              <Info className="h-4.5 w-4.5 text-medical-600" />
              <h2 className="text-sm font-bold">{t('analyze.modeReminderTitle')}</h2>
            </div>
            <p className="text-xs leading-relaxed text-slate-700">{t('analyze.modeReminderBody')}</p>
          </div>

          <Link
            to="/knowledge"
            className="med-card block p-5 space-y-2 border-slate-200 hover:border-medical-300 dark:border-[#26302c] dark:hover:border-[#3c6e59] transition-colors group"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-navy-900">
                <BookOpen className="h-4.5 w-4.5 text-medical-600 shrink-0" />
                <h2 className="text-sm font-bold">Skin Disease Library</h2>
              </div>
              <ArrowRight className="h-4 w-4 text-slate-400 group-hover:text-medical-600 transition-colors shrink-0 rtl:rotate-180" />
            </div>
            <p className="text-xs leading-relaxed text-slate-600">
              Search skin conditions with ICD-10-CM codes, symptoms, doctor diagnostic tests, and live NIH/PubMed clinical updates.
            </p>
          </Link>
        </div>
      </div>

      <MedicalDisclaimer compact />
    </div>
  );
}
