import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Camera,
  RefreshCw,
  X,
  AlertCircle,
  Aperture,
  RotateCcw,
  CheckCircle2,
  UploadCloud,
  SwitchCamera,
  Loader2,
  Sun,
  Focus,
  AlertTriangle,
} from 'lucide-react';
import {
  evaluateImageElement,
  evaluateLiveVideoFrame,
} from '../utils/imageQualityCoach';

const CAMERA_INIT_TIMEOUT_MS = 12000;

function classifyCameraError(err) {
  if (!err) return 'hardwareUnavailable';
  const name = err.name || '';
  const msg = (err.message || '').toLowerCase();

  if (name === 'TimeoutError' || msg.includes('timeout')) {
    return 'timeout';
  }
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
    return 'permissionDenied';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
    return 'noCamera';
  }
  if (name === 'NotReadableError' || name === 'TrackStartError' || msg.includes('in use')) {
    return 'inUse';
  }
  if (name === 'SecurityError' || name === 'TypeError') {
    return 'browserUnsupported';
  }
  if (name === 'OverconstrainedError' || name === 'ConstraintNotSatisfiedError' || name === 'AbortError') {
    return 'hardwareUnavailable';
  }
  return 'hardwareUnavailable';
}

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      const err = new Error('Camera initialization timed out');
      err.name = 'TimeoutError';
      reject(err);
    }, ms);
    promise
      .then((val) => {
        clearTimeout(timer);
        resolve(val);
      })
      .catch((err) => {
        clearTimeout(timer);
        reject(err);
      });
  });
}

export default function CameraCapture({ onCapture, onClose, onFallbackUpload }) {
  const { t } = useTranslation();
  const videoRef = useRef(null);
  const reticleRef = useRef(null);
  const canvasRef = useRef(null);
  const coachCanvasRef = useRef(null);
  const streamRef = useRef(null);
  const mountedRef = useRef(true);

  const [devices, setDevices] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState('');
  const [facingMode, setFacingMode] = useState('environment'); // 'environment' (rear) | 'user' (front)
  const [activeFacing, setActiveFacing] = useState('environment');
  const [retryTick, setRetryTick] = useState(0);

  const [status, setStatus] = useState('initializing'); // 'initializing' | 'live' | 'captured' | 'error'
  const [errorCode, setErrorCode] = useState('');
  const [capturedUrl, setCapturedUrl] = useState('');
  const [capturedFile, setCapturedFile] = useState(null);
  const [liveQuality, setLiveQuality] = useState(null);
  const [capturedQuality, setCapturedQuality] = useState(null);
  const [showScaleGuide, setShowScaleGuide] = useState(true);

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => {
        try {
          track.stop();
        } catch {
          // ignore track stop error
        }
      });
      streamRef.current = null;
    }
    if (videoRef.current) {
      try {
        videoRef.current.pause();
        videoRef.current.srcObject = null;
      } catch {
        // ignore
      }
    }
  }, []);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return [];
    try {
      const list = await navigator.mediaDevices.enumerateDevices();
      const videoInputs = list.filter((d) => d.kind === 'videoinput');
      if (mountedRef.current) {
        setDevices(videoInputs);
      }
      return videoInputs;
    } catch {
      return [];
    }
  }, []);

  const acquireCameraStream = useCallback(async (deviceId, facing) => {
    // Progressive high-resolution constraint fallbacks for mobile rear/front & desktop webcams
    const candidates = [];
    if (deviceId) {
      candidates.push({
        video: {
          deviceId: { exact: deviceId },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
        audio: false,
      });
      candidates.push({
        video: {
          deviceId: { exact: deviceId },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      });
      candidates.push({
        video: { deviceId: { ideal: deviceId } },
        audio: false,
      });
    } else {
      // Try exact facingMode first so Rear/Front switching always picks the requested mobile lens
      candidates.push({
        video: {
          facingMode: { exact: facing },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
        audio: false,
      });
      candidates.push({
        video: {
          facingMode: { exact: facing },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      });
      candidates.push({
        video: {
          facingMode: { ideal: facing },
          width: { ideal: 1280 },
          height: { ideal: 720 },
        },
        audio: false,
      });
      candidates.push({
        video: { facingMode: facing },
        audio: false,
      });
    }
    candidates.push({ video: true, audio: false });

    let lastErr = null;
    for (const constraints of candidates) {
      try {
        const stream = await withTimeout(
          navigator.mediaDevices.getUserMedia(constraints),
          CAMERA_INIT_TIMEOUT_MS
        );
        return stream;
      } catch (err) {
        lastErr = err;
        // Stop retrying if permission was denied, no hardware exists, or camera is busy
        if (
          ['NotAllowedError', 'PermissionDeniedError', 'NotFoundError', 'DevicesNotFoundError', 'NotReadableError', 'TrackStartError', 'SecurityError', 'TimeoutError'].includes(
            err?.name
          )
        ) {
          throw err;
        }
      }
    }
    throw lastErr || new Error('Unable to open camera');
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopStream();
    };
  }, [stopStream]);

  useEffect(() => {
    return () => {
      if (capturedUrl) URL.revokeObjectURL(capturedUrl);
    };
  }, [capturedUrl]);

  useEffect(() => {
    let cancelled = false;

    if (status === 'captured') return undefined;

    async function initCamera() {
      setErrorCode('');
      setStatus('initializing');
      stopStream();

      if (
        typeof window === 'undefined' ||
        !navigator.mediaDevices ||
        typeof navigator.mediaDevices.getUserMedia !== 'function'
      ) {
        if (!cancelled && mountedRef.current) {
          setErrorCode('browserUnsupported');
          setStatus('error');
        }
        return;
      }

      try {
        const stream = await acquireCameraStream(selectedDeviceId, facingMode);
        if (cancelled || !mountedRef.current) {
          stream.getTracks().forEach((tr) => tr.stop());
          return;
        }

        streamRef.current = stream;

        // Enumerate devices now that permission is granted so labels appear
        await refreshDevices();
        const activeTrack = stream.getVideoTracks()[0];
        const activeSettings = activeTrack?.getSettings?.() || {};
        if (mountedRef.current) {
          if (activeSettings.facingMode === 'user' || activeSettings.facingMode === 'environment') {
            setActiveFacing(activeSettings.facingMode);
          } else {
            setActiveFacing(facingMode);
          }
        }
        // Enable continuous autofocus on mobile cameras when supported for sharper skin focus
        try {
          const caps = activeTrack?.getCapabilities?.();
          if (caps && Array.isArray(caps.focusMode) && caps.focusMode.includes('continuous')) {
            await activeTrack.applyConstraints({ advanced: [{ focusMode: 'continuous' }] });
          }
        } catch {
          // ignore if browser/device does not support focusMode constraint
        }

        const video = videoRef.current;
        if (video) {
          video.srcObject = stream;
          await withTimeout(
            new Promise((resolve, reject) => {
              const onLoaded = () => {
                video.removeEventListener('loadedmetadata', onLoaded);
                video.removeEventListener('error', onErr);
                video
                  .play()
                  .then(resolve)
                  .catch(reject);
              };
              const onErr = () => {
                video.removeEventListener('loadedmetadata', onLoaded);
                video.removeEventListener('error', onErr);
                reject(new Error('Video playback failed'));
              };
              if (video.readyState >= 1) {
                onLoaded();
              } else {
                video.addEventListener('loadedmetadata', onLoaded);
                video.addEventListener('error', onErr);
              }
            }),
            CAMERA_INIT_TIMEOUT_MS
          );
        }

        if (!cancelled && mountedRef.current) {
          setStatus('live');
        }
      } catch (err) {
        stopStream();
        if (!cancelled && mountedRef.current) {
          setErrorCode(classifyCameraError(err));
          setStatus('error');
        }
      }
    }

    initCamera();

    return () => {
      cancelled = true;
      stopStream();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedDeviceId, facingMode, retryTick]);

  // Live Lighting & Focus Coach HUD polling (lightweight 128x128 offscreen sample every 450ms)
  useEffect(() => {
    if (status !== 'live') {
      setLiveQuality(null);
      return undefined;
    }
    if (!coachCanvasRef.current) {
      coachCanvasRef.current = document.createElement('canvas');
    }
    const tick = () => {
      if (!mountedRef.current || !videoRef.current) return;
      try {
        const res = evaluateLiveVideoFrame(videoRef.current, coachCanvasRef.current);
        if (res && mountedRef.current) {
          setLiveQuality(res);
        }
      } catch {
        // ignore transient frame read errors while stream initializes
      }
    };
    const initialTimer = window.setTimeout(tick, 250);
    const interval = window.setInterval(tick, 450);
    return () => {
      window.clearTimeout(initialTimer);
      window.clearInterval(interval);
    };
  }, [status]);

  // Evaluate captured snapshot quality for immediate Retake vs Confirm guidance
  useEffect(() => {
    if (status !== 'captured' || !capturedUrl) {
      setCapturedQuality(null);
      return undefined;
    }
    let cancelled = false;
    const img = new Image();
    img.onload = () => {
      if (cancelled) return;
      try {
        setCapturedQuality(evaluateImageElement(img));
      } catch {
        setCapturedQuality(null);
      }
    };
    img.src = capturedUrl;
    return () => {
      cancelled = true;
    };
  }, [status, capturedUrl]);

  const handleCapturePhoto = () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || status !== 'live') return;

    const vw = video.videoWidth || 1280;
    const vh = video.videoHeight || 720;

    // Crop ONLY the centered capture frame visible inside the guide box (excludes room background!)
    let sx = 0;
    let sy = 0;
    let sw = vw;
    let sh = vh;

    const reticleEl = reticleRef.current;
    if (reticleEl) {
      const vRect = video.getBoundingClientRect();
      const rRect = reticleEl.getBoundingClientRect();
      if (vRect.width > 0 && vRect.height > 0 && rRect.width > 0 && rRect.height > 0) {
        const coverScale = Math.max(vRect.width / vw, vRect.height / vh);
        const drawnW = vw * coverScale;
        const drawnH = vh * coverScale;
        const offsetX = (vRect.width - drawnW) / 2;
        const offsetY = (vRect.height - drawnH) / 2;

        const rx = rRect.left - vRect.left;
        const ry = rRect.top - vRect.top;

        const candSx = Math.max(0, Math.round((rx - offsetX) / coverScale));
        const candSy = Math.max(0, Math.round((ry - offsetY) / coverScale));
        const candSw = Math.min(vw - candSx, Math.round(rRect.width / coverScale));
        const candSh = Math.min(vh - candSy, Math.round(rRect.height / coverScale));
        if (candSw >= 64 && candSh >= 64) {
          sx = candSx;
          sy = candSy;
          sw = candSw;
          sh = candSh;
        }
      }
    }

    // Fallback to centered 65% square if DOM measurement wasn't available
    if (sw === vw && sh === vh) {
      const side = Math.max(64, Math.round(Math.min(vw, vh) * 0.65));
      sx = Math.round((vw - side) / 2);
      sy = Math.round((vh - side) / 2);
      sw = side;
      sh = side;
    }

    // Preserve native clarity (at least 512x512 for sharp skin texture)
    const outW = Math.max(sw, 512);
    const outH = Math.max(sh, 512);
    canvas.width = outW;
    canvas.height = outH;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(video, sx, sy, sw, sh, 0, 0, outW, outH);

    canvas.toBlob(
      (blob) => {
        if (!blob || !mountedRef.current) return;
        const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
        const file = new File([blob], `dermascan-camera-${timestamp}.jpg`, {
          type: 'image/jpeg',
        });
        if (capturedUrl) URL.revokeObjectURL(capturedUrl);
        const preview = URL.createObjectURL(blob);
        stopStream();
        setCapturedFile(file);
        setCapturedUrl(preview);
        setStatus('captured');
      },
      'image/jpeg',
      0.95
    );
  };

  const handleRetake = () => {
    if (capturedUrl) URL.revokeObjectURL(capturedUrl);
    setCapturedUrl('');
    setCapturedFile(null);
    setStatus('initializing');
    setRetryTick((n) => n + 1);
  };

  const handleConfirm = () => {
    if (!capturedFile) return;
    stopStream();
    onCapture(capturedFile);
  };

  const handleSelectFacing = (targetFacing) => {
    setSelectedDeviceId('');
    setFacingMode(targetFacing);
    setRetryTick((n) => n + 1);
  };

  const handleFlipCamera = () => {
    const nextFacing = facingMode === 'environment' ? 'user' : 'environment';
    // Match labeled front/back device if multiple devices exist and user is on desktop/mobile
    if (devices.length > 1) {
      const keywords = nextFacing === 'user' ? ['front', 'user', 'facetime', 'selfie'] : ['back', 'rear', 'environment'];
      const match = devices.find((d) =>
        keywords.some((kw) => (d.label || '').toLowerCase().includes(kw))
      );
      if (match) {
        setSelectedDeviceId(match.deviceId);
        setFacingMode(nextFacing);
        return;
      }
    }
    handleSelectFacing(nextFacing);
  };

  const handleClose = () => {
    stopStream();
    onClose();
  };

  const errorTitle = errorCode
    ? t(`camera.errors.${errorCode}.title`, { defaultValue: t('camera.unavailableTitle') })
    : t('camera.unavailableTitle');
  const errorDesc = errorCode
    ? t(`camera.errors.${errorCode}.desc`, { defaultValue: '' })
    : '';
  const errorFix = errorCode
    ? t(`camera.errors.${errorCode}.fix`, { defaultValue: '' })
    : '';

  return (
    <div className="med-card overflow-hidden border-medical-300">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-navy-900 px-4 py-3 text-white">
        <div className="flex items-center gap-2">
          <Camera className="h-4.5 w-4.5 text-cyan-300" />
          <span className="text-sm font-semibold">{t('camera.title')}</span>
        </div>
        <div className="flex items-center gap-2">
          {devices.length > 1 && status === 'live' && (
            <select
              aria-label={t('camera.selectCamera')}
              value={selectedDeviceId}
              onChange={(e) => setSelectedDeviceId(e.target.value)}
              className="rounded-lg border border-white/20 bg-navy-800 px-2.5 py-1 text-xs font-medium text-white focus:outline-none focus:ring-1 focus:ring-cyan-300 max-w-[190px]"
            >
              {devices.map((d, i) => (
                <option key={d.deviceId || i} value={d.deviceId}>
                  {d.label || `${t('camera.cameraLabel')} ${i + 1}`}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={handleClose}
            className="rounded-lg p-1 text-slate-300 hover:bg-white/10 hover:text-white"
            aria-label={t('camera.close')}
          >
            <X className="h-4.5 w-4.5" />
          </button>
        </div>
      </div>

      <div className="p-4 space-y-4">
        {/* Error View with Actionable Troubleshooting & Upload Fallback */}
        {status === 'error' && (
          <div className="rounded-2xl border border-red-200 bg-red-50/90 p-5 space-y-4 text-red-900">
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
              <div className="space-y-1.5">
                <p className="text-sm font-extrabold">{errorTitle}</p>
                {errorDesc && <p className="text-xs leading-relaxed text-red-800">{errorDesc}</p>}
                {errorFix && (
                  <div className="mt-2 rounded-xl border border-red-200 bg-white/80 p-3 text-xs text-slate-700 leading-relaxed">
                    <strong className="text-navy-900">{t('camera.howToFix')}: </strong>
                    {errorFix}
                  </div>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5 pt-1">
              <button
                type="button"
                onClick={() => setRetryTick((n) => n + 1)}
                className="btn-primary px-4 py-2 text-xs"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                {t('camera.retryCamera')}
              </button>
              {onFallbackUpload && (
                <button
                  type="button"
                  onClick={() => {
                    stopStream();
                    onClose();
                    onFallbackUpload();
                  }}
                  className="btn-medical px-4 py-2 text-xs"
                >
                  <UploadCloud className="h-3.5 w-3.5" />
                  {t('camera.uploadFallback')}
                </button>
              )}
              <button
                type="button"
                onClick={handleClose}
                className="btn-secondary px-4 py-2 text-xs"
              >
                {t('camera.cancel')}
              </button>
            </div>
          </div>
        )}

        {/* Live Video Stream View */}
        {(status === 'initializing' || status === 'live') && (
          <div className="space-y-4">
            {/* Front / Rear Camera Switcher Bar */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
              <div className="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={status !== 'live'}
                  onClick={() => handleSelectFacing('environment')}
                  className={`rounded-lg px-2.5 py-1 text-xs font-bold transition-colors ${
                    facingMode === 'environment'
                      ? 'bg-navy-900 text-white shadow-sm'
                      : 'bg-white text-slate-700 border border-slate-200 hover:bg-slate-100'
                  }`}
                >
                  Rear Camera
                </button>
                <button
                  type="button"
                  disabled={status !== 'live'}
                  onClick={() => handleSelectFacing('user')}
                  className={`rounded-lg px-2.5 py-1 text-xs font-bold transition-colors ${
                    facingMode === 'user'
                      ? 'bg-navy-900 text-white shadow-sm'
                      : 'bg-white text-slate-700 border border-slate-200 hover:bg-slate-100'
                  }`}
                >
                  Front Camera
                </button>
              </div>
              <button
                type="button"
                onClick={() => setShowScaleGuide((v) => !v)}
                className={`rounded-lg border px-2.5 py-1 text-[11px] font-bold transition-colors ${
                  showScaleGuide
                    ? 'border-emerald-500/60 bg-emerald-50 text-emerald-800'
                    : 'border-slate-300 bg-white text-slate-600'
                }`}
              >
                6 mm ABCDE Guide: {showScaleGuide ? 'On' : 'Off'}
              </button>
              <span className="text-[11px] font-semibold text-medical-700">
                Center frame only • Auto-cropped for accuracy
              </span>
            </div>

            <div className="relative overflow-hidden rounded-2xl bg-navy-950 aspect-square sm:aspect-[4/3] max-h-[380px] mx-auto border border-slate-200">
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className={`h-full w-full object-cover ${activeFacing === 'user' ? 'scale-x-[-1]' : ''}`}
              />
              {/* Centered square capture reticle: ONLY this centered box is captured */}
              {status === 'live' && (
                <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                  {/* Real-time Live Lighting & Focus Coach Pills */}
                  {liveQuality?.metrics && (
                    <div className="absolute top-2.5 inset-x-3 flex flex-wrap items-center justify-center gap-1.5">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold backdrop-blur-md shadow ${
                          liveQuality.metrics.lighting?.status === 'pass'
                            ? 'bg-emerald-950/80 text-emerald-200 border border-emerald-400/40'
                            : liveQuality.metrics.lighting?.status === 'warn'
                            ? 'bg-amber-950/85 text-amber-200 border border-amber-400/40'
                            : 'bg-red-950/85 text-red-200 border border-red-400/50'
                        }`}
                      >
                        <Sun className="h-3 w-3 shrink-0" />
                        {liveQuality.metrics.lighting?.label}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold backdrop-blur-md shadow ${
                          liveQuality.metrics.sharpness?.status === 'pass'
                            ? 'bg-emerald-950/80 text-emerald-200 border border-emerald-400/40'
                            : liveQuality.metrics.sharpness?.status === 'warn'
                            ? 'bg-amber-950/85 text-amber-200 border border-amber-400/40'
                            : 'bg-red-950/85 text-red-200 border border-red-400/50'
                        }`}
                      >
                        <Focus className="h-3 w-3 shrink-0" />
                        {liveQuality.metrics.sharpness?.label}
                      </span>
                    </div>
                  )}

                  <div
                    ref={reticleRef}
                    className={`h-48 w-48 sm:h-60 sm:w-60 rounded-2xl border-2 transition-colors duration-300 shadow-[0_0_0_9999px_rgba(7,23,44,0.62)] relative ${
                      liveQuality?.grade === 'excellent'
                        ? 'border-emerald-400'
                        : liveQuality?.grade === 'poor'
                        ? 'border-red-400'
                        : liveQuality?.grade === 'fair'
                        ? 'border-amber-400'
                        : 'border-cyan-300'
                    }`}
                  >
                    <span className="absolute -top-1 -start-1 h-5 w-5 border-t-4 border-s-4 border-white rounded-tl-lg" />
                    <span className="absolute -top-1 -end-1 h-5 w-5 border-t-4 border-e-4 border-white rounded-tr-lg" />
                    <span className="absolute -bottom-1 -start-1 h-5 w-5 border-b-4 border-s-4 border-white rounded-bl-lg" />
                    <span className="absolute -bottom-1 -end-1 h-5 w-5 border-b-4 border-e-4 border-white rounded-br-lg" />
                    {showScaleGuide && (
                      <>
                        <span className="absolute top-1.5 inset-x-0 text-center text-[9px] font-bold tracking-[0.22em] text-white/85 pointer-events-none">
                          A • B • C • D • E
                        </span>
                        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-1">
                          <span className="h-10 w-10 rounded-full border border-dashed border-emerald-300/90 shadow-sm" />
                          <span className="rounded bg-black/55 px-1.5 py-0.5 text-[8.5px] font-semibold text-emerald-200 tabular-nums">
                            6 mm ref • 10–15 cm
                          </span>
                        </div>
                      </>
                    )}
                  </div>
                  <span className="absolute bottom-2.5 max-w-[92%] truncate rounded-full bg-navy-950/85 px-3 py-1 text-[11px] font-semibold text-cyan-100 shadow">
                    {liveQuality?.grade === 'excellent'
                      ? 'Great lighting & sharp focus — ready to capture'
                      : liveQuality?.tips?.[0] ||
                        'Place skin inside the centered box — only this center area is captured'}
                  </span>
                </div>
              )}
              {status === 'initializing' && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-2.5 bg-navy-950/80 text-xs font-semibold text-cyan-100">
                  <Loader2 className="h-7 w-7 animate-spin text-cyan-300" />
                  <span>{t('camera.initializing')}</span>
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                onClick={handleFlipCamera}
                disabled={status !== 'live'}
                className="btn-secondary text-xs"
              >
                <SwitchCamera className="h-4 w-4 text-medical-600" />
                {facingMode === 'environment'
                  ? t('camera.switchToFront')
                  : t('camera.switchToRear')}
              </button>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleClose}
                  className="btn-secondary text-xs"
                >
                  {t('camera.cancel')}
                </button>
                <button
                  type="button"
                  disabled={status !== 'live'}
                  onClick={handleCapturePhoto}
                  className="btn-medical"
                >
                  <Aperture className="h-4 w-4" />
                  {t('camera.capturePhoto')}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Captured Photo Review (Retake or Confirm) */}
        {status === 'captured' && capturedUrl && (
          <div className="space-y-4">
            <div
              className={`relative overflow-hidden rounded-2xl bg-navy-950 aspect-square max-w-[340px] mx-auto border-2 ${
                capturedQuality?.grade === 'poor'
                  ? 'border-red-400'
                  : capturedQuality?.grade === 'fair'
                  ? 'border-amber-400'
                  : 'border-emerald-400'
              }`}
            >
              <img
                src={capturedUrl}
                alt={t('camera.capturedAlt')}
                className="h-full w-full object-cover"
              />
              <span
                className={`absolute top-3 start-3 inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold text-white shadow ${
                  capturedQuality?.grade === 'poor'
                    ? 'bg-red-600/95'
                    : capturedQuality?.grade === 'fair'
                    ? 'bg-amber-600/95'
                    : 'bg-emerald-600/95'
                }`}
              >
                {capturedQuality?.grade === 'poor' ? (
                  <AlertTriangle className="h-3.5 w-3.5" />
                ) : (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                )}
                {capturedQuality
                  ? `Quality ${capturedQuality.score}/100 • ${
                      capturedQuality.grade === 'excellent'
                        ? 'Ready'
                        : capturedQuality.grade === 'fair'
                        ? 'Usable'
                        : 'Retake Advised'
                    }`
                  : 'Centered Skin Captured'}
              </span>
            </div>

            {capturedQuality?.tips?.length > 0 && (
              <div className="mx-auto max-w-md rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
                <p className="font-bold">Photo Coach Tip:</p>
                <p className="mt-0.5 leading-relaxed">{capturedQuality.tips[0]}</p>
              </div>
            )}

            <p className="text-xs text-slate-600 text-center">
              {t('camera.reviewPrompt')}
            </p>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <button
                type="button"
                onClick={handleRetake}
                className="btn-secondary text-xs"
              >
                <RotateCcw className="h-4 w-4 text-medical-600" />
                {t('camera.retakePhoto')}
              </button>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleClose}
                  className="btn-secondary text-xs"
                >
                  {t('camera.cancel')}
                </button>
                <button
                  type="button"
                  onClick={handleConfirm}
                  className="btn-primary text-xs"
                >
                  <CheckCircle2 className="h-4 w-4 text-cyan-300" />
                  {t('camera.confirmAndUse')}
                </button>
              </div>
            </div>
          </div>
        )}

        <canvas ref={canvasRef} className="hidden" />
      </div>
    </div>
  );
}
