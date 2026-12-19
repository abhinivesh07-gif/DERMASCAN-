import React, { useState } from 'react';
import { ChevronDown, ChevronUp, ClipboardList, MapPin, ShieldAlert } from 'lucide-react';

const BODY_REGIONS = [
  { value: '', label: 'Select body area (optional)' },
  { value: 'face_scalp', label: 'Face / Scalp' },
  { value: 'neck', label: 'Neck' },
  { value: 'chest_torso', label: 'Chest / Torso' },
  { value: 'back', label: 'Back' },
  { value: 'left_arm_hand', label: 'Left Arm / Hand' },
  { value: 'right_arm_hand', label: 'Right Arm / Hand' },
  { value: 'left_leg_foot', label: 'Left Leg / Foot' },
  { value: 'right_leg_foot', label: 'Right Leg / Foot' },
  { value: 'other', label: 'Other Area' },
];

const DURATIONS = ['< 1 week', '1–4 weeks', '1–6 months', '> 6 months'];

const SYMPTOMS = [
  'Itching',
  'Pain / Tenderness',
  'Bleeding / Oozing',
  'Spreading / Growing',
  'Fever / Warmth',
];

const FITZPATRICK_OPTIONS = ['I', 'II', 'III', 'IV', 'V', 'VI'];

export default function ClinicalIntakePanel({ value, onChange, spots = [] }) {
  const [expanded, setExpanded] = useState(Boolean(value?.lesion_spot_id));

  const data = value || {};
  const selectedSymptoms = Array.isArray(data.symptoms) ? data.symptoms : [];

  const update = (patch) => {
    onChange({ ...data, ...patch });
  };

  const toggleSymptom = (sym) => {
    const exists = selectedSymptoms.includes(sym);
    const next = exists
      ? selectedSymptoms.filter((s) => s !== sym)
      : [...selectedSymptoms, sym];
    update({ symptoms: next });
  };

  const filledCount =
    (data.body_region ? 1 : 0) +
    (data.duration ? 1 : 0) +
    (selectedSymptoms.length > 0 ? 1 : 0) +
    (data.recent_change ? 1 : 0) +
    (data.lesion_spot_id ? 1 : 0);

  const hasRedFlag =
    selectedSymptoms.includes('Bleeding / Oozing') ||
    selectedSymptoms.includes('Fever / Warmth') ||
    (data.diameter_mm && Number(data.diameter_mm) >= 6);

  return (
    <div className="med-card overflow-hidden">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-start hover:bg-slate-50 transition-colors"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-medical-100 text-medical-700">
            <ClipboardList className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <p className="text-xs sm:text-sm font-bold text-navy-900">
              4-Tap Clinical Symptom Intake
              <span className="ms-2 rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                Optional • {filledCount > 0 ? `${filledCount} added` : 'Improves triage'}
              </span>
            </p>
            <p className="text-[11px] text-slate-500 truncate">
              Add body area, duration, symptoms &amp; size to personalize screening and SBAR doctor summary.
            </p>
          </div>
        </div>
        {expanded ? (
          <ChevronUp className="h-4 w-4 shrink-0 text-slate-500" />
        ) : (
          <ChevronDown className="h-4 w-4 shrink-0 text-slate-500" />
        )}
      </button>

      {expanded && (
        <div className="border-t border-slate-200 p-4 space-y-4">
          {spots.length > 0 && (
            <div className="space-y-1.5">
              <label className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-slate-600">
                <MapPin className="h-3.5 w-3.5 text-medical-600" />
                Link to Body Map Spot (Zero-Retention Tracking)
              </label>
              <select
                value={data.lesion_spot_id || ''}
                onChange={(e) => {
                  const sid = e.target.value ? Number(e.target.value) : null;
                  const match = spots.find((s) => s.id === sid);
                  update({
                    lesion_spot_id: sid,
                    ...(match
                      ? {
                          body_region: match.body_region || data.body_region || '',
                          fitzpatrick_type: match.fitzpatrick_type || data.fitzpatrick_type || '',
                          diameter_mm:
                            match.diameter_mm != null ? String(match.diameter_mm) : data.diameter_mm || '',
                        }
                      : {}),
                  });
                }}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900 focus:border-medical-500 focus:outline-none"
              >
                <option value="">No linked spot — standalone scan</option>
                {spots.map((spot) => (
                  <option key={spot.id} value={spot.id}>
                    {spot.label} ({String(spot.body_region || 'other').replace(/_/g, ' ')})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-600">
                1. Body Area
              </label>
              <select
                value={data.body_region || ''}
                onChange={(e) => update({ body_region: e.target.value })}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900 focus:border-medical-500 focus:outline-none"
              >
                {BODY_REGIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-600">
                2. Duration
              </label>
              <div className="flex flex-wrap gap-1.5">
                {DURATIONS.map((dur) => {
                  const active = data.duration === dur;
                  return (
                    <button
                      key={dur}
                      type="button"
                      onClick={() => update({ duration: active ? '' : dur })}
                      className={`rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold transition-colors ${
                        active
                          ? 'border-medical-500 bg-medical-600 text-white'
                          : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      {dur}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="space-y-1.5">
            <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-600">
              3. Symptoms (Select any)
            </label>
            <div className="flex flex-wrap gap-1.5">
              {SYMPTOMS.map((sym) => {
                const active = selectedSymptoms.includes(sym);
                return (
                  <button
                    key={sym}
                    type="button"
                    onClick={() => toggleSymptom(sym)}
                    className={`rounded-full border px-3 py-1 text-[11px] font-semibold transition-colors ${
                      active
                        ? 'border-medical-500 bg-medical-600 text-white'
                        : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                    }`}
                  >
                    {sym}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1.5">
              <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-600">
                4. Recent Change
              </label>
              <div className="flex gap-1.5">
                {[
                  { value: 'stable', label: 'Stable' },
                  { value: 'changing', label: 'Changing' },
                ].map((opt) => {
                  const active = data.recent_change === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => update({ recent_change: active ? '' : opt.value })}
                      className={`flex-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold transition-colors ${
                        active
                          ? opt.value === 'changing'
                            ? 'border-amber-500 bg-amber-100 text-amber-900'
                            : 'border-emerald-500 bg-emerald-100 text-emerald-900'
                          : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-600">
                Skin Tone (Fitzpatrick)
              </label>
              <select
                value={data.fitzpatrick_type || ''}
                onChange={(e) => update({ fitzpatrick_type: e.target.value })}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900 focus:border-medical-500 focus:outline-none"
              >
                <option value="">Optional (I–VI)</option>
                {FITZPATRICK_OPTIONS.map((t) => (
                  <option key={t} value={t}>
                    Type {t}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-600">
                Est. Size (mm)
              </label>
              <input
                type="number"
                min="0.5"
                max="200"
                step="0.5"
                value={data.diameter_mm || ''}
                onChange={(e) => update({ diameter_mm: e.target.value })}
                placeholder="e.g. 5"
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900 tabular-nums focus:border-medical-500 focus:outline-none"
              />
            </div>
          </div>

          {hasRedFlag && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] text-amber-950">
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
              <span>
                You noted bleeding/oozing, fever/warmth, or size &ge; 6 mm. Your SBAR visit summary will highlight this for prompt dermatologist review.
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
