import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  MapPin,
  Plus,
  Trash2,
  ScanSearch,
  CalendarClock,
  ShieldCheck,
  TrendingUp,
  CheckCircle2,
  X,
} from 'lucide-react';
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import {
  fetchBodySpots,
  createBodySpot,
  updateBodySpot,
  deleteBodySpot,
} from '../services/api';

const ABCDE_ITEMS = [
  { key: 'A', label: 'Asymmetry' },
  { key: 'B', label: 'Border Irregular' },
  { key: 'C', label: 'Color Variation' },
  { key: 'D', label: 'Diameter > 6 mm' },
  { key: 'E', label: 'Evolving / Changing' },
];

function inferBodyRegion(side, xPct, yPct) {
  if (yPct < 20) return 'face_scalp';
  if (yPct < 26) return 'neck';
  if (yPct < 54) {
    if (xPct < 36) return side === 'front' ? 'right_arm_hand' : 'left_arm_hand';
    if (xPct > 64) return side === 'front' ? 'left_arm_hand' : 'right_arm_hand';
    return side === 'front' ? 'chest_torso' : 'back';
  }
  return xPct < 50 ? 'right_leg_foot' : 'left_leg_foot';
}

function getPinTone(spot) {
  if (spot.latest_scan?.prediction_status === 'POSSIBLE LESION') {
    return 'bg-red-600 border-red-200';
  }
  if (spot.is_due_for_recheck) {
    return 'bg-amber-500 border-amber-200';
  }
  return 'bg-emerald-600 border-emerald-200';
}

export default function BodyMapTracker() {
  const [spots, setSpots] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [side, setSide] = useState('front');
  const [selectedId, setSelectedId] = useState(null);
  const [draftPin, setDraftPin] = useState(null);
  const [saving, setSaving] = useState(false);

  const [form, setForm] = useState({
    label: '',
    diameter_mm: '',
    fitzpatrick_type: '',
    next_check_date: '',
    notes: '',
  });

  const loadSpots = async (selectId = null) => {
    setLoading(true);
    setError('');
    try {
      const res = await fetchBodySpots();
      const list = res.items || [];
      setSpots(list);
      if (selectId) {
        setSelectedId(selectId);
      } else if (list.length > 0 && !selectedId) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      setError(err.message || 'Unable to load Body Map spots.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSpots();
  }, []);

  const selectedSpot = spots.find((s) => s.id === selectedId) || null;
  const visibleSpots = spots.filter((s) => s.side === side);

  const handleDiagramClick = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const xPct = Math.round(((e.clientX - rect.left) / rect.width) * 1000) / 10;
    const yPct = Math.round(((e.clientY - rect.top) / rect.height) * 1000) / 10;
    const region = inferBodyRegion(side, xPct, yPct);
    setDraftPin({ side, x_pct: xPct, y_pct: yPct, body_region: region });
    setForm({
      label: '',
      diameter_mm: '',
      fitzpatrick_type: '',
      next_check_date: '',
      notes: '',
    });
  };

  const handleCreateSpot = async (e) => {
    e.preventDefault();
    if (!draftPin || !form.label.trim()) return;
    setSaving(true);
    setError('');
    try {
      const created = await createBodySpot({
        label: form.label.trim(),
        body_region: draftPin.body_region,
        side: draftPin.side,
        x_pct: draftPin.x_pct,
        y_pct: draftPin.y_pct,
        diameter_mm: form.diameter_mm ? Number(form.diameter_mm) : null,
        fitzpatrick_type: form.fitzpatrick_type || null,
        next_check_date: form.next_check_date || null,
        notes: form.notes || null,
      });
      setDraftPin(null);
      await loadSpots(created.id);
    } catch (err) {
      setError(err.message || 'Failed to save Body Map pin.');
    } finally {
      setSaving(false);
    }
  };

  const handleToggleAbcde = async (spot, key) => {
    const nextFlags = {
      ...(spot.abcde_flags || { A: false, B: false, C: false, D: false, E: false }),
      [key]: !(spot.abcde_flags || {})[key],
    };
    try {
      const updated = await updateBodySpot(spot.id, { abcde_flags: nextFlags });
      setSpots((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
    } catch (err) {
      setError(err.message || 'Failed to update ABCDE flags.');
    }
  };

  const handleDeleteSpot = async (spotId) => {
    try {
      await deleteBodySpot(spotId);
      setSpots((prev) => prev.filter((s) => s.id !== spotId));
      if (selectedId === spotId) setSelectedId(null);
    } catch (err) {
      setError(err.message || 'Failed to delete spot.');
    }
  };

  const chartData = (selectedSpot?.timeline || []).map((t, idx) => ({
    label: t.analysis_date ? new Date(t.analysis_date).toLocaleDateString() : `#${idx + 1}`,
    confidence: t.confidence_percentage,
    diameter: t.diameter_mm != null ? Number(t.diameter_mm) : null,
  }));

  return (
    <div className="space-y-5">
      <div className="med-card flex flex-wrap items-center justify-between gap-3 border-emerald-200 bg-emerald-50/60 px-4 py-3">
        <div className="flex items-center gap-2.5 text-xs text-emerald-950">
          <ShieldCheck className="h-4.5 w-4.5 shrink-0 text-emerald-700" />
          <span>
            <strong>Zero-Retention Evolution Tracking:</strong> Only coordinates, measurements (mm), ABCDE flags, and screening summaries are stored — never raw photos.
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          {['front', 'back'].map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => {
                setSide(v);
                setDraftPin(null);
              }}
              className={`rounded-lg px-3 py-1.5 text-xs font-bold capitalize transition-colors ${
                side === v ? 'bg-navy-900 text-white' : 'bg-white border border-slate-300 text-slate-700'
              }`}
            >
              {v} View
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="med-card border-red-200 bg-red-50 px-4 py-3 text-xs font-semibold text-red-700">
          {error}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Interactive Body Silhouette */}
        <div className="med-card p-5 lg:col-span-5 flex flex-col items-center space-y-3">
          <div className="w-full flex items-center justify-between">
            <h2 className="text-sm font-bold text-navy-900 capitalize">
              {side} Body Map ({visibleSpots.length} {visibleSpots.length === 1 ? 'pin' : 'pins'})
            </h2>
            <span className="text-[11px] text-slate-500">Tap diagram to add pin</span>
          </div>

          <div
            role="button"
            tabIndex={0}
            aria-label={`Interactive ${side} body map`}
            onClick={handleDiagramClick}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                setDraftPin({ side, x_pct: 50, y_pct: 36, body_region: side === 'front' ? 'chest_torso' : 'back' });
              }
            }}
            className="relative w-full max-w-[260px] aspect-[260/500] cursor-crosshair rounded-2xl border border-slate-200 bg-slate-50 select-none overflow-hidden"
          >
            <svg viewBox="0 0 260 500" className="h-full w-full pointer-events-none" fill="none">
              {/* Head */}
              <circle cx="130" cy="52" r="28" stroke="currentColor" strokeWidth="2.5" className="text-slate-400" />
              {/* Neck */}
              <rect x="118" y="80" width="24" height="22" rx="6" stroke="currentColor" strokeWidth="2" className="text-slate-400" />
              {/* Torso */}
              <path
                d="M84 106 Q130 96 176 106 L172 246 Q130 260 88 246 Z"
                stroke="currentColor"
                strokeWidth="2.5"
                className="text-slate-400"
              />
              {/* Left Arm */}
              <path
                d="M84 110 L52 214 L42 268 Q46 280 58 272 L74 222 L92 150"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinejoin="round"
                className="text-slate-400"
              />
              {/* Right Arm */}
              <path
                d="M176 110 L208 214 L218 268 Q214 280 202 272 L186 222 L168 150"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinejoin="round"
                className="text-slate-400"
              />
              {/* Left Leg */}
              <path
                d="M90 250 L82 372 L78 468 Q94 480 110 470 L118 370 L126 266"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinejoin="round"
                className="text-slate-400"
              />
              {/* Right Leg */}
              <path
                d="M170 250 L178 372 L182 468 Q166 480 150 470 L142 370 L134 266"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinejoin="round"
                className="text-slate-400"
              />
              {/* Subtle midline guide */}
              <line x1="130" y1="106" x2="130" y2="250" stroke="currentColor" strokeDasharray="4 4" strokeWidth="1" className="text-slate-400/50" />
              <text x="130" y="182" textAnchor="middle" fill="currentColor" fontSize="11" className="text-slate-500 uppercase tracking-widest">
                {side}
              </text>
            </svg>

            {visibleSpots.map((spot) => {
              const active = spot.id === selectedId;
              return (
                <button
                  key={spot.id}
                  type="button"
                  title={spot.label}
                  onClick={(e) => {
                    e.stopPropagation();
                    setSelectedId(spot.id);
                    setDraftPin(null);
                  }}
                  style={{ left: `${spot.x_pct}%`, top: `${spot.y_pct}%` }}
                  className={`absolute -translate-x-1/2 -translate-y-1/2 h-4.5 w-4.5 rounded-full border-2 shadow-md transition-transform ${getPinTone(spot)} ${
                    active ? 'scale-125 ring-4 ring-medical-500/35' : 'hover:scale-110'
                  }`}
                />
              );
            })}

            {draftPin && (
              <span
                style={{ left: `${draftPin.x_pct}%`, top: `${draftPin.y_pct}%` }}
                className="absolute -translate-x-1/2 -translate-y-1/2 h-5 w-5 rounded-full border-2 border-white bg-medical-600 shadow-lg ring-4 ring-medical-400/40 pointer-events-none"
              />
            )}
          </div>

          <div className="flex flex-wrap justify-center gap-3 text-[11px] text-slate-500">
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" /> Tracked
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-500" /> Due for Recheck
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-red-600" /> Possible Lesion
            </span>
          </div>
        </div>

        {/* Pin Creation Form or Selected Spot Details */}
        <div className="lg:col-span-7 space-y-5 min-w-0">
          {draftPin ? (
            <form onSubmit={handleCreateSpot} className="med-card p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-navy-900 flex items-center gap-2">
                  <Plus className="h-4 w-4 text-medical-600" />
                  Add New Body Map Pin ({draftPin.side}, {draftPin.body_region.replace(/_/g, ' ')})
                </h3>
                <button
                  type="button"
                  onClick={() => setDraftPin(null)}
                  className="rounded-lg p-1 text-slate-500 hover:bg-slate-100"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1 sm:col-span-2">
                  <label className="text-[11px] font-bold text-slate-600">Spot Label *</label>
                  <input
                    required
                    type="text"
                    value={form.label}
                    onChange={(e) => setForm((f) => ({ ...f, label: e.target.value }))}
                    placeholder="e.g. Left forearm mole #1"
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-bold text-slate-600">Est. Diameter (mm)</label>
                  <input
                    type="number"
                    min="0.5"
                    max="200"
                    step="0.5"
                    value={form.diameter_mm}
                    onChange={(e) => setForm((f) => ({ ...f, diameter_mm: e.target.value }))}
                    placeholder="e.g. 4.5"
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900 tabular-nums"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-bold text-slate-600">Fitzpatrick Tone</label>
                  <select
                    value={form.fitzpatrick_type}
                    onChange={(e) => setForm((f) => ({ ...f, fitzpatrick_type: e.target.value }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
                  >
                    <option value="">Optional (I–VI)</option>
                    {['I', 'II', 'III', 'IV', 'V', 'VI'].map((ft) => (
                      <option key={ft} value={ft}>Type {ft}</option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-bold text-slate-600">Next Recheck Date</label>
                  <input
                    type="date"
                    value={form.next_check_date}
                    onChange={(e) => setForm((f) => ({ ...f, next_check_date: e.target.value }))}
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-bold text-slate-600">Notes</label>
                  <input
                    type="text"
                    value={form.notes}
                    onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))}
                    placeholder="Optional color/texture note"
                    className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
                  />
                </div>
              </div>
              <div className="flex items-center justify-end gap-2">
                <button type="button" onClick={() => setDraftPin(null)} className="btn-secondary px-3 py-2 text-xs">
                  Cancel
                </button>
                <button type="submit" disabled={saving || !form.label.trim()} className="btn-medical px-4 py-2 text-xs">
                  <MapPin className="h-3.5 w-3.5" />
                  {saving ? 'Saving…' : 'Save Pin'}
                </button>
              </div>
            </form>
          ) : selectedSpot ? (
            <div className="med-card p-5 space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <h3 className="text-base font-bold text-navy-900 flex items-center gap-2">
                    <MapPin className="h-4 w-4 text-medical-600" />
                    {selectedSpot.label}
                  </h3>
                  <p className="text-xs text-slate-500 capitalize">
                    {selectedSpot.side} • {String(selectedSpot.body_region || '').replace(/_/g, ' ')}
                    {selectedSpot.diameter_mm != null && ` • ~${selectedSpot.diameter_mm} mm`}
                    {selectedSpot.fitzpatrick_type && ` • Fitzpatrick ${selectedSpot.fitzpatrick_type}`}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Link to={`/analyze?spotId=${selectedSpot.id}`} className="btn-medical px-3 py-1.5 text-xs">
                    <ScanSearch className="h-3.5 w-3.5" />
                    New Scan for This Spot
                  </Link>
                  <button
                    type="button"
                    onClick={() => handleDeleteSpot(selectedSpot.id)}
                    className="btn-danger px-2.5 py-1.5 text-xs"
                    aria-label="Delete spot"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-semibold ${
                    selectedSpot.is_due_for_recheck
                      ? 'bg-amber-100 text-amber-900 border border-amber-300'
                      : 'bg-slate-100 text-slate-700 border border-slate-200'
                  }`}
                >
                  <CalendarClock className="h-3.5 w-3.5" />
                  {selectedSpot.is_due_for_recheck ? 'Due for Recheck: ' : 'Next Recheck: '}
                  {selectedSpot.next_check_date || 'Not set'}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 border border-slate-200 px-2.5 py-1 font-semibold text-slate-700 tabular-nums">
                  {selectedSpot.scan_count} linked {selectedSpot.scan_count === 1 ? 'scan' : 'scans'}
                </span>
              </div>

              {selectedSpot.notes && (
                <p className="rounded-xl bg-slate-50 border border-slate-200 px-3 py-2 text-xs text-slate-700">
                  {selectedSpot.notes}
                </p>
              )}

              {/* ABCDE Self-Check Flags */}
              <div className="space-y-2">
                <p className="text-[11px] font-bold uppercase tracking-wide text-slate-600">
                  ABCDE Evolution Self-Check
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {ABCDE_ITEMS.map(({ key, label }) => {
                    const active = Boolean(selectedSpot.abcde_flags?.[key]);
                    return (
                      <button
                        key={key}
                        type="button"
                        onClick={() => handleToggleAbcde(selectedSpot, key)}
                        className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition-colors ${
                          active
                            ? 'border-red-400 bg-red-50 text-red-800'
                            : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                        }`}
                      >
                        <CheckCircle2 className={`h-3 w-3 ${active ? 'opacity-100' : 'opacity-30'}`} />
                        <span>{key}: {label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Evolution Trend Chart */}
              <div className="space-y-2 pt-2 border-t border-slate-200">
                <p className="text-xs font-bold text-navy-900 flex items-center gap-1.5">
                  <TrendingUp className="h-4 w-4 text-medical-600" />
                  Evolution Trend (Confidence % &amp; Size mm)
                </p>
                {chartData.length > 0 ? (
                  <div className="h-48 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={chartData}>
                        <CartesianGrid strokeDasharray="3 3" />
                        <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                        <YAxis tick={{ fontSize: 11 }} domain={[0, 100]} />
                        <Tooltip />
                        <Line type="monotone" dataKey="confidence" name="Confidence %" stroke="#29a383" strokeWidth={2} dot={{ r: 4 }} />
                        {chartData.some((d) => d.diameter != null) && (
                          <Line type="monotone" dataKey="diameter" name="Size (mm)" stroke="#ffc53d" strokeWidth={2} dot={{ r: 4 }} />
                        )}
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <p className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs text-slate-500">
                    No scans linked to this pin yet. Click <strong>New Scan for This Spot</strong> above to start tracking its evolution privately.
                  </p>
                )}
              </div>
            </div>
          ) : (
            <div className="med-card p-8 text-center space-y-2 text-slate-500">
              <MapPin className="h-7 w-7 mx-auto text-slate-400" />
              <p className="text-sm font-bold text-navy-900">
                {loading ? 'Loading your Body Map…' : 'Tap anywhere on the Body Map to drop your first pin'}
              </p>
              <p className="text-xs">
                Track moles, rashes, or spots across visits using only coordinates, measurements, and ABCDE notes — zero photos saved.
              </p>
            </div>
          )}

          {/* Pin List */}
          {spots.length > 0 && (
            <div className="med-card p-4 space-y-2">
              <p className="text-xs font-bold text-navy-900">All Tracked Spots ({spots.length})</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {spots.map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => {
                      setSelectedId(s.id);
                      setSide(s.side);
                      setDraftPin(null);
                    }}
                    className={`flex items-center justify-between gap-2 rounded-xl border px-3 py-2 text-start text-xs transition-colors ${
                      s.id === selectedId
                        ? 'border-medical-500 bg-medical-50'
                        : 'border-slate-200 bg-white hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${getPinTone(s).split(' ')[0]}`} />
                      <span className="font-semibold text-navy-900 truncate">{s.label}</span>
                    </div>
                    <span className="text-[11px] text-slate-500 shrink-0 tabular-nums">
                      {s.scan_count} scans
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
