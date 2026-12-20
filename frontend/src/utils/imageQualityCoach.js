/**
 * Client-side Photo Quality & Lighting Coach (Pre-Scan Computer Vision Check).
 *
 * Runs 100% locally in the browser on an offscreen HTML5 Canvas (<30ms) with
 * zero network overhead and Fitzpatrick I–VI skin-tone-fair lighting thresholds.
 *
 * Metrics evaluated:
 *  1. Sharpness / Focus (central 3x3 Laplacian variance + Sobel gradient energy)
 *  2. Lighting & Glare (skin-tone-fair luminance, highlight glare, shadow clip, quadrant uniformity)
 *  3. Framing & Skin Presence (central YCbCr skin-region coverage + aspect ratio)
 *  4. Resolution (natural image pixel dimensions)
 */

function clamp(v, min, max) {
  return Math.max(min, Math.min(max, v));
}

/**
 * Broad Fitzpatrick I–VI skin-tone detector in YCbCr + RGB space.
 * Intentionally inclusive across very fair to very deep skin tones,
 * as well as erythematous (red/inflamed) or hyperpigmented lesions.
 */
function isSkinLikePixel(r, g, b) {
  const cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b;
  const cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b;
  const y = 0.299 * r + 0.587 * g + 0.114 * b;

  // Classic broad YCbCr skin locus extended for deep tones & red/inflamed skin
  const ycbcrSkin = y >= 24 && cb >= 72 && cb <= 134 && cr >= 128 && cr <= 185;
  // Secondary RGB warmth rule (excludes pure neutral gray/blue/green backgrounds)
  const maxC = Math.max(r, g, b);
  const minC = Math.min(r, g, b);
  const rgbWarm = r >= g * 0.92 && r >= b * 0.95 && maxC - minC >= 8 && maxC > 30;
  return ycbcrSkin && rgbWarm;
}

/**
 * Core pixel-buffer analyzer shared by both uploaded images and live camera frames.
 *
 * @param {ImageData} imageData - RGBA pixel buffer (e.g. 192x192 or 128x128)
 * @param {number} naturalWidth - Original full-resolution image width
 * @param {number} naturalHeight - Original full-resolution image height
 * @returns {object} Structured quality assessment with overall score, status, metrics, and tips
 */
export function analyzeImageDataQuality(imageData, naturalWidth, naturalHeight) {
  const { data, width: w, height: h } = imageData;
  const totalPixels = w * h;
  if (!totalPixels || w < 16 || h < 16) {
    return {
      score: 0,
      grade: 'poor',
      headline: 'Unable to inspect image',
      ready: false,
      metrics: {},
      tips: ['Please select or capture a valid photo.'],
    };
  }

  // 1. Build grayscale luminance array + lighting stats + central skin ratio
  const lum = new Float32Array(totalPixels);
  const hist = new Uint32Array(256);

  let sumLum = 0;
  let shadowClip = 0;
  let highlightClip = 0;

  // Quadrant luminance sums for uneven-lighting detection
  const quadSum = [0, 0, 0, 0];
  const quadCnt = [0, 0, 0, 0];

  const halfW = w >> 1;
  const halfH = h >> 1;

  // Central 60% box for skin-presence & focus measurement
  const cx0 = Math.floor(w * 0.2);
  const cx1 = Math.ceil(w * 0.8);
  const cy0 = Math.floor(h * 0.2);
  const cy1 = Math.ceil(h * 0.8);
  let centerPixels = 0;
  let centerSkinPixels = 0;

  for (let y = 0; y < h; y++) {
    const rowOff = y * w;
    const isBottom = y >= halfH ? 2 : 0;
    const inCenterY = y >= cy0 && y < cy1;

    for (let x = 0; x < w; x++) {
      const idx = rowOff + x;
      const p = idx << 2;
      const r = data[p];
      const g = data[p + 1];
      const b = data[p + 2];

      const l = 0.2126 * r + 0.7152 * g + 0.0722 * b;
      lum[idx] = l;
      sumLum += l;

      const bucket = clamp(Math.round(l), 0, 255);
      hist[bucket]++;

      if (l < 16) shadowClip++;
      if (l > 246) highlightClip++;

      const q = isBottom + (x >= halfW ? 1 : 0);
      quadSum[q] += l;
      quadCnt[q]++;

      if (inCenterY && x >= cx0 && x < cx1) {
        centerPixels++;
        if (isSkinLikePixel(r, g, b)) {
          centerSkinPixels++;
        }
      }
    }
  }

  const meanLum = sumLum / totalPixels;
  const shadowRatio = shadowClip / totalPixels;
  const highlightRatio = highlightClip / totalPixels;

  // Compute 5th and 95th percentile luminance from histogram
  let cum = 0;
  let p05 = 0;
  let p95 = 255;
  const t05 = totalPixels * 0.05;
  const t95 = totalPixels * 0.95;
  let found05 = false;
  for (let i = 0; i < 256; i++) {
    cum += hist[i];
    if (!found05 && cum >= t05) {
      p05 = i;
      found05 = true;
    }
    if (cum >= t95) {
      p95 = i;
      break;
    }
  }

  const qMeans = quadSum.map((s, i) => (quadCnt[i] > 0 ? s / quadCnt[i] : meanLum));
  const lightingSpread = Math.max(...qMeans) - Math.min(...qMeans);
  const dynamicRange = p95 - p05;
  const centerSkinRatio = centerPixels > 0 ? centerSkinPixels / centerPixels : 0;

  // 2. Sharpness / Focus inside central 80% region (3x3 Laplacian variance + Sobel energy)
  const fx0 = Math.max(1, Math.floor(w * 0.1));
  const fx1 = Math.min(w - 1, Math.ceil(w * 0.9));
  const fy0 = Math.max(1, Math.floor(h * 0.1));
  const fy1 = Math.min(h - 1, Math.ceil(h * 0.9));

  let lapSum = 0;
  let lapSqSum = 0;
  let gradSum = 0;
  let focusCount = 0;

  for (let y = fy0; y < fy1; y++) {
    const rowOff = y * w;
    for (let x = fx0; x < fx1; x++) {
      const idx = rowOff + x;
      const c = lum[idx];
      const up = lum[idx - w];
      const dn = lum[idx + w];
      const lt = lum[idx - 1];
      const rt = lum[idx + 1];

      const lap = up + dn + lt + rt - 4 * c;
      lapSum += lap;
      lapSqSum += lap * lap;

      const gx = rt - lt;
      const gy = dn - up;
      gradSum += Math.sqrt(gx * gx + gy * gy);
      focusCount++;
    }
  }

  const lapMean = focusCount > 0 ? lapSum / focusCount : 0;
  const lapVar = focusCount > 0 ? Math.max(0, lapSqSum / focusCount - lapMean * lapMean) : 0;
  const meanGrad = focusCount > 0 ? gradSum / focusCount : 0;

  // Combined sharpness score (0..100): smooth clear skin has modest Laplacian but steady fine gradient
  const focusRaw = lapVar * 0.72 + meanGrad * meanGrad * 0.45;
  let sharpnessStatus = 'pass';
  let sharpnessLabel = 'Crisp Focus';
  let sharpnessScore = clamp(Math.round(35 + Math.log1p(focusRaw) * 14), 0, 100);
  let sharpnessTip = '';

  if (focusRaw < 16 || (lapVar < 12 && meanGrad < 3.5)) {
    sharpnessStatus = 'fail';
    sharpnessLabel = 'Blurry / Out of Focus';
    sharpnessScore = clamp(Math.round(focusRaw * 2.2), 10, 44);
    sharpnessTip =
      'Photo looks blurry or out of focus — steady your hand, hold 15–20 cm away, and tap the screen to focus on the skin.';
  } else if (focusRaw < 42 || (lapVar < 28 && meanGrad < 6.0)) {
    sharpnessStatus = 'warn';
    sharpnessLabel = 'Slightly Soft';
    sharpnessScore = clamp(Math.round(52 + (focusRaw - 16) * 0.85), 52, 76);
    sharpnessTip =
      'Focus is slightly soft — holding the camera steadier or moving slightly closer will reveal clearer skin detail.';
  } else {
    sharpnessScore = clamp(Math.round(80 + Math.min(20, Math.log1p(focusRaw - 42) * 5.2)), 80, 100);
  }

  // 3. Lighting & Exposure evaluation (fair across Fitzpatrick I–VI)
  let lightingStatus = 'pass';
  let lightingLabel = 'Balanced Lighting';
  let lightingScore = 94;
  let lightingTip = '';

  const isVeryDark = meanLum < 36 || (meanLum < 50 && p95 < 88) || shadowRatio > 0.45;
  const isDim = !isVeryDark && (meanLum < 56 && p95 < 118);
  const isOverexposed = meanLum > 228 || highlightRatio > 0.22;
  const isHarshGlare = !isOverexposed && highlightRatio > 0.11;
  const isUneven = lightingSpread > 88 && dynamicRange > 135;

  if (isVeryDark) {
    lightingStatus = 'fail';
    lightingLabel = 'Too Dark';
    lightingScore = clamp(Math.round((meanLum / 45) * 45), 12, 44);
    lightingTip =
      'Lighting is too dark — move near natural daylight or turn on a bright overhead room light.';
  } else if (isOverexposed) {
    lightingStatus = 'fail';
    lightingLabel = 'Overexposed / Glare';
    lightingScore = clamp(Math.round(45 - highlightRatio * 80), 15, 45);
    lightingTip =
      'Strong flash glare is washing out skin texture — turn off camera flash and use soft, indirect daylight.';
  } else if (isDim) {
    lightingStatus = 'warn';
    lightingLabel = 'Slightly Dim';
    lightingScore = 68;
    lightingTip =
      'Photo is a little dim — facing a window or brighter indoor light will help the AI read subtle color tones.';
  } else if (isHarshGlare) {
    lightingStatus = 'warn';
    lightingLabel = 'Mild Surface Glare';
    lightingScore = 72;
    lightingTip =
      'Mild reflection detected — tilt the phone slightly away from direct overhead lights or flash.';
  } else if (isUneven) {
    lightingStatus = 'warn';
    lightingLabel = 'Uneven Shadows';
    lightingScore = 74;
    lightingTip =
      'Heavy shadow across part of the frame — reposition so light falls evenly across the skin area.';
  } else {
    lightingScore = clamp(Math.round(96 - Math.max(0, lightingSpread - 35) * 0.22), 82, 98);
  }

  // 4. Resolution evaluation
  const minDim = Math.min(naturalWidth || w, naturalHeight || h);
  const maxDim = Math.max(naturalWidth || w, naturalHeight || h);
  const aspectRatio = maxDim / Math.max(1, minDim);

  let resolutionStatus = 'pass';
  let resolutionLabel = `${naturalWidth || w} × ${naturalHeight || h}px`;
  let resolutionScore = 96;
  let resolutionTip = '';

  if (minDim < 160) {
    resolutionStatus = 'fail';
    resolutionScore = 34;
    resolutionTip = `Image resolution (${naturalWidth}×${naturalHeight}px) is very small — upload an original photo or capture closer.`;
  } else if (minDim < 320) {
    resolutionStatus = 'warn';
    resolutionScore = 70;
    resolutionTip = `Moderate resolution (${naturalWidth}×${naturalHeight}px) — a higher-resolution photo (512px+) gives finer clinical detail.`;
  } else {
    resolutionScore = minDim >= 640 ? 98 : 88;
  }

  // 5. Framing & Skin Presence Verification (catches wallpapers, scenery, posters & non-skin photos)
  let framingStatus = 'pass';
  let framingLabel = 'Well-Centered';
  let framingScore = 92;
  let framingTip = '';
  let isNonSkin = false;

  if (centerSkinRatio < 0.08) {
    isNonSkin = true;
    framingStatus = 'fail';
    framingLabel = 'No Skin Area Detected';
    framingScore = 12;
    framingTip =
      'No worries! This looks like a wallpaper, landscape, graphic, or non-skin photo rather than a close-up of human skin. Please upload or take a clear close-up photo of the skin area you would like to check.';
  } else if (aspectRatio > 2.45) {
    framingStatus = 'warn';
    framingLabel = 'Wide / Far Frame';
    framingScore = 64;
    framingTip =
      'Very wide aspect ratio — crop closer so the skin area fills the center of the photo.';
  } else if (centerSkinRatio < 0.16) {
    framingStatus = 'warn';
    framingLabel = 'Center Skin Area';
    framingScore = 58;
    framingTip =
      'Little skin tone detected in the center — move closer so the target skin area fills most of the frame.';
  } else if (centerSkinRatio < 0.28) {
    framingStatus = 'warn';
    framingLabel = 'Move Slightly Closer';
    framingScore = 74;
    framingTip =
      'Skin fills only part of the center — moving slightly closer reduces background distraction.';
  } else {
    framingScore = clamp(Math.round(84 + Math.min(14, centerSkinRatio * 18)), 84, 98);
  }

  // 6. Weighted Overall Score (Sharpness & Lighting carry the most clinical weight;
  // non-skin photos are capped so wallpapers never show "Ready for AI Scan")
  const rawOverall = clamp(
    Math.round(
      sharpnessScore * 0.36 +
        lightingScore * 0.34 +
        framingScore * 0.18 +
        resolutionScore * 0.12
    ),
    0,
    100
  );
  const overall = isNonSkin ? Math.min(rawOverall, 24) : rawOverall;

  const hasFail =
    isNonSkin ||
    sharpnessStatus === 'fail' ||
    lightingStatus === 'fail' ||
    resolutionStatus === 'fail';

  let grade = 'excellent';
  let headline = 'Good Lighting & Focus — Checking Skin Region…';
  if (isNonSkin) {
    grade = 'poor';
    headline = 'No Skin Area Detected — Please Upload a Skin Photo';
  } else if (hasFail || overall < 58) {
    grade = 'poor';
    headline = 'Quick Retake Suggested for Best Accuracy';
  } else if (overall < 80) {
    grade = 'fair';
    headline = 'Usable Photo — Quick Tip to Boost Accuracy';
  }

  const tips = isNonSkin
    ? [framingTip]
    : [sharpnessTip, lightingTip, framingTip, resolutionTip].filter(Boolean);

  return {
    score: overall,
    grade, // 'excellent' | 'fair' | 'poor'
    headline,
    isNonSkin,
    ready: grade !== 'poor',
    metrics: {
      sharpness: {
        status: sharpnessStatus,
        label: sharpnessLabel,
        score: sharpnessScore,
        raw: Number(focusRaw.toFixed(1)),
      },
      lighting: {
        status: lightingStatus,
        label: lightingLabel,
        score: lightingScore,
        meanLuminance: Math.round(meanLum),
      },
      framing: {
        status: framingStatus,
        label: framingLabel,
        score: framingScore,
        skinCoveragePct: Math.round(centerSkinRatio * 100),
      },
      resolution: {
        status: resolutionStatus,
        label: resolutionLabel,
        score: resolutionScore,
      },
    },
    tips,
  };
}

/**
 * Inspect an already-loaded HTMLImageElement on a fast 192x192 offscreen canvas.
 */
export function evaluateImageElement(imgEl) {
  if (!imgEl || !imgEl.naturalWidth || !imgEl.naturalHeight) return null;
  const sampleSize = 192;
  const canvas = document.createElement('canvas');
  canvas.width = sampleSize;
  canvas.height = sampleSize;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) return null;

  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'medium';
  ctx.drawImage(imgEl, 0, 0, sampleSize, sampleSize);

  const imageData = ctx.getImageData(0, 0, sampleSize, sampleSize);
  return analyzeImageDataQuality(imageData, imgEl.naturalWidth, imgEl.naturalHeight);
}

/**
 * Inspect the centered crop region of a live HTMLVideoElement using a tiny reusable
 * offscreen canvas (128x128) for smooth real-time camera coaching with zero stutter.
 */
export function evaluateLiveVideoFrame(videoEl, scratchCanvas) {
  if (
    !videoEl ||
    videoEl.readyState < 2 ||
    !videoEl.videoWidth ||
    !videoEl.videoHeight
  ) {
    return null;
  }
  const vw = videoEl.videoWidth;
  const vh = videoEl.videoHeight;
  const side = Math.max(64, Math.round(Math.min(vw, vh) * 0.62));
  const sx = Math.round((vw - side) / 2);
  const sy = Math.round((vh - side) / 2);

  const sampleSize = 128;
  const canvas = scratchCanvas || document.createElement('canvas');
  if (canvas.width !== sampleSize) canvas.width = sampleSize;
  if (canvas.height !== sampleSize) canvas.height = sampleSize;

  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) return null;

  ctx.drawImage(videoEl, sx, sy, side, side, 0, 0, sampleSize, sampleSize);
  const imageData = ctx.getImageData(0, 0, sampleSize, sampleSize);
  return analyzeImageDataQuality(imageData, side, side);
}
