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
} from 'lucide-react';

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
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const mountedRef = useRef(true);

  const [devices, setDevices] = useState([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState('');
  const [facingMode, setFacingMode] = useState('environment');
  const [retryTick, setRetryTick] = useState(0);

  const [status, setStatus] = useState('initializing'); // 'initializing' | 'live' | 'captured' | 'error'
  const [errorCode, setErrorCode] = useState('');
  const [capturedUrl, setCapturedUrl] = useState('');
  const [capturedFile, setCapturedFile] = useState(null);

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
    // Progressive constraint fallbacks for desktop webcams & mobile cameras
    const candidates = [];
    if (deviceId) {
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
        const videoInputs = await refreshDevices();
        const activeTrack = stream.getVideoTracks()[0];
        const activeSettings = activeTrack?.getSettings?.() || {};
        if (activeSettings.deviceId && !selectedDeviceId && videoInputs.length > 0 && mountedRef.current) {
          setSelectedDeviceId(activeSettings.deviceId);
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

  const handleCapturePhoto = () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas || status !== 'live') return;

    const w = video.videoWidth || 1280;
    const h = video.videoHeight || 720;
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, w, h);

    canvas.toBlob(
      (blob) => {
        if (!blob || !mountedRef.current) return;
        const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
        const file = new File([blob], `dermascan-camera-${timestamp}.png`, {
          type: 'image/png',
        });
        if (capturedUrl) URL.revokeObjectURL(capturedUrl);
        const preview = URL.createObjectURL(blob);
        stopStream();
        setCapturedFile(file);
        setCapturedUrl(preview);
        setStatus('captured');
      },
      'image/png',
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

  const handleFlipCamera = () => {
    if (devices.length > 1) {
      const idx = devices.findIndex((d) => d.deviceId === selectedDeviceId);
      const next = devices[(idx + 1) % devices.length];
      setSelectedDeviceId(next.deviceId);
    } else {
      setSelectedDeviceId('');
      setFacingMode((m) => (m === 'environment' ? 'user' : 'environment'));
    }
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
            <div className="relative overflow-hidden rounded-2xl bg-navy-950 aspect-[4/3] max-h-[380px] mx-auto border border-slate-200">
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className="h-full w-full object-cover"
              />
              {/* Framing reticle */}
              {status === 'live' && (
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                  <div className="h-48 w-48 rounded-full border-2 border-dashed border-cyan-300/85 shadow-[0_0_0_9999px_rgba(7,23,44,0.28)]" />
                  <span className="mt-3 rounded-full bg-navy-950/75 px-3 py-1 text-[11px] font-semibold text-cyan-100">
                    {t('camera.frameHint')}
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
            <div className="relative overflow-hidden rounded-2xl bg-navy-950 aspect-[4/3] max-h-[380px] mx-auto border border-emerald-300">
              <img
                src={capturedUrl}
                alt={t('camera.capturedAlt')}
                className="h-full w-full object-contain"
              />
              <span className="absolute top-3 start-3 inline-flex items-center gap-1.5 rounded-full bg-emerald-600/95 px-3 py-1 text-xs font-bold text-white shadow">
                <CheckCircle2 className="h-3.5 w-3.5" />
                {t('camera.photoCaptured')}
              </span>
            </div>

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
