import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Search,
  ShieldAlert,
  ScanSearch,
  CheckCircle2,
  AlertTriangle,
  Cloud,
  BookOpen,
  X,
  Stethoscope,
  ShieldCheck,
  MessageSquare,
  RefreshCw,
  Loader2,
  ExternalLink,
  Database,
  Globe,
  Clock,
  ChevronDown,
} from 'lucide-react';
import {
  fetchKnowledgeCentre,
  assessConditionInput,
  fetchDiseaseCatalog,
  fetchDiseaseDetail,
  refreshDiseaseLive,
} from '../services/api';
import { getLocalizedCategory } from '../i18n';
import { Card, CardContent, CardHeader, CardTitle, CardDescription, Badge, Input } from '../components/ui/primitives';
import MedicalDisclaimer from '../components/MedicalDisclaimer';

const PAGE_LIMIT = 30;

const GROUP_PILLS = [
  { id: 'all', key: 'knowledge.groups.all' },
  { id: 'inflammatory', key: 'knowledge.groups.inflammatory' },
  { id: 'infection', key: 'knowledge.groups.infection' },
  { id: 'high_risk', key: 'knowledge.groups.high_risk' },
  { id: 'pigment_hair', key: 'knowledge.groups.pigment_hair' },
  { id: 'autoimmune', key: 'knowledge.groups.autoimmune' },
] as const;

const TIER_PILLS = [
  { id: 'all', key: 'knowledge.tiers.all' },
  { id: 'clinical', key: 'knowledge.tiers.clinical' },
  { id: 'dermoscopic', key: 'knowledge.tiers.dermoscopic' },
  { id: 'reference', key: 'knowledge.tiers.reference' },
  { id: 'catalog', key: 'knowledge.tiers.catalog' },
] as const;

type GroupFilter = (typeof GROUP_PILLS)[number]['id'];
type TierFilter = (typeof TIER_PILLS)[number]['id'];

function isSafeExternalUrl(raw?: string): boolean {
  if (!raw || typeof raw !== 'string') return false;
  try {
    const parsed = new URL(raw);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

function formatDateTime(raw?: string | null): string {
  if (!raw) return '';
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

function formatGroupLabel(group: string | undefined, isEnglish: boolean, generalLabel: string): string {
  if (!group) return generalLabel;
  if (!isEnglish && /[^\x00-\x7F]/.test(String(group))) {
    return String(group);
  }
  return String(group)
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function getTierMeta(tierOrMode: string | undefined, t: (key: string) => string): {
  label: string;
  className: string;
} {
  const key = String(tierOrMode || 'catalog').toLowerCase();
  if (key === 'clinical') {
    return {
      label: t('knowledge.tierBadges.clinical'),
      className:
        'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-[#2a5443] dark:bg-[#13261f] dark:text-[#7ee2b8]',
    };
  }
  if (key === 'dermoscopic') {
    return {
      label: t('knowledge.tierBadges.dermoscopic'),
      className:
        'border-sky-200 bg-sky-50 text-sky-800 dark:border-[#28475a] dark:bg-[#122029] dark:text-[#8fd3f4]',
    };
  }
  if (key === 'reference') {
    return {
      label: t('knowledge.tierBadges.reference'),
      className:
        'border-slate-300 bg-slate-100 text-slate-800 dark:border-[#303d38] dark:bg-[#1b2320] dark:text-[#cdd8d3]',
    };
  }
  return {
    label: t('knowledge.tierBadges.catalog'),
    className:
      'border-slate-200 bg-slate-50 text-slate-700 dark:border-[#2a3631] dark:bg-[#171d1a] dark:text-[#b7c5bf]',
  };
}

function getUrgencyMeta(
  urgency: string | undefined,
  riskLevel: string | undefined,
  t: (key: string) => string
): {
  label: string;
  variant: 'danger' | 'warning' | 'medical' | 'outline';
  isHigh: boolean;
} {
  const u = String(urgency || '').toLowerCase();
  if (u === 'emergency' || u === 'high' || riskLevel === 'high') {
    return {
      label: u === 'emergency' ? t('knowledge.urgency.emergency') : t('knowledge.urgency.high'),
      variant: 'danger',
      isHigh: true,
    };
  }
  if (u === 'moderate' || u === 'soon') {
    return {
      label: t('knowledge.urgency.moderate'),
      variant: 'warning',
      isHigh: false,
    };
  }
  return {
    label: t('knowledge.urgency.routine'),
    variant: 'outline',
    isHigh: false,
  };
}

function formatSourceChipLabel(url: string, genericLabel = 'Source'): string {
  try {
    const host = new URL(url).hostname.replace(/^www\./, '');
    if (host.includes('medlineplus')) return 'MedlinePlus (NIH)';
    if (host.includes('pubmed')) return 'PubMed (NIH)';
    if (host.includes('clinicaltables.nlm.nih.gov')) return 'NIH Clinical Tables';
    if (host.includes('nlm.nih.gov') || host.includes('nih.gov')) return 'NIH';
    if (host.includes('wikipedia.org')) return 'Wikipedia';
    return host;
  } catch {
    return genericLabel;
  }
}

export default function KnowledgePage() {
  const { t, i18n } = useTranslation();

  // Base Knowledge Centre metadata (ABCDE guide, care tips, excluded conditions, offline fallback)
  const [data, setData] = useState<any>(null);
  const [baseLoading, setBaseLoading] = useState(true);
  const [baseError, setBaseError] = useState('');

  // Server-backed Disease Encyclopedia state
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [groupFilter, setGroupFilter] = useState<GroupFilter>('all');
  const [tierFilter, setTierFilter] = useState<TierFilter>('all');

  const [catalogItems, setCatalogItems] = useState<any[]>([]);
  const [catalogTotal, setCatalogTotal] = useState(0);
  const [overallCatalogTotal, setOverallCatalogTotal] = useState(0);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [catalogOfflineFallback, setCatalogOfflineFallback] = useState(false);
  const [catalogError, setCatalogError] = useState('');
  const catalogReqRef = useRef(0);

  // Condition Detail Modal state
  const [selectedCondition, setSelectedCondition] = useState<any>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState('');
  const [refreshingLive, setRefreshingLive] = useState(false);
  const [refreshError, setRefreshError] = useState('');
  const [refreshSuccess, setRefreshSuccess] = useState('');
  const detailReqRef = useRef(0);

  // Quick Symptom/Condition Assessment Tool
  const [assessQuery, setAssessQuery] = useState('');
  const [assessLoading, setAssessLoading] = useState(false);
  const [assessResult, setAssessResult] = useState<any>(null);

  // Debounce search input by 250ms
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  // Modal scroll lock & ESC handler
  useEffect(() => {
    if (!selectedCondition) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSelectedCondition(null);
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKey);
    };
  }, [selectedCondition]);

  // Load base knowledge centre (ABCDE guide, care tips, excluded conditions, offline fallback list)
  useEffect(() => {
    let active = true;
    fetchKnowledgeCentre(i18n.language || 'en')
      .then((res) => {
        if (!active) return;
        setData(res);
        setBaseError('');
        const knownTotal =
          Number(res?.total_catalog_diseases) ||
          Number(res?.expanded_catalog_count) ||
          Number(res?.total_supported_entries) ||
          0;
        if (knownTotal > 0) {
          setOverallCatalogTotal((prev) => Math.max(prev, knownTotal));
        }
      })
      .catch((err) => {
        if (active) setBaseError(err.message || t('knowledge.loadError'));
      })
      .finally(() => {
        if (active) setBaseLoading(false);
      });

    if (assessQuery.trim().length >= 2 && assessResult) {
      assessConditionInput(assessQuery.trim(), 3, i18n.language || 'en')
        .then((res) => {
          if (active) setAssessResult(res);
        })
        .catch(() => {});
    }
    return () => {
      active = false;
    };
  }, [i18n.language]);

  // Local fallback filter helper (used ONLY if /api/diseases is unreachable offline)
  const applyOfflineFallback = useCallback(
    (sourceConditions: any[], q: string, group: GroupFilter, tier: TierFilter) => {
      const ql = q.toLowerCase();
      const filtered = sourceConditions.filter((item: any) => {
        const itemTier = String(item.tier || item.mode || 'reference').toLowerCase();
        if (tier !== 'all' && itemTier !== tier) return false;

        if (group !== 'all') {
          const grp = `${item.clinical_group || ''} ${item.code || ''} ${item.name || ''}`.toLowerCase();
          if (
            group === 'high_risk' &&
            !(
              item.risk_level === 'high' ||
              item.urgency === 'emergency' ||
              item.urgency === 'high' ||
              /malignant|carcinoma|melanoma|sarcoma|lymphoma|stevens_johnson|actini|akiec|ack|bcc|scc/.test(grp)
            )
          ) {
            return false;
          }
          if (
            group === 'inflammatory' &&
            !/inflammatory|dermatitis|eczema|psoriasis|rosacea|lichen|urticaria|pityriasis|prurigo|lupus|papulosquamous|allergic|pilosebaceous|acne|hidradenitis/.test(grp)
          ) {
            return false;
          }
          if (
            group === 'infection' &&
            !/fungal|bacterial|viral|parasitic|mycosis|tinea|scabies|impetigo|cellulitis|folliculitis|boil|abscess|shingles|herpes|cold_sore|wart|molluscum|chickenpox|paronychia|nail_fungus|insect_bite/.test(grp)
          ) {
            return false;
          }
          if (
            group === 'pigment_hair' &&
            !/pigment|vitiligo|melasma|alopecia|hair|acanthosis|keloid|keratosis|milia|dermatofibroma|nevus|nev\b|bkl|nv\b|vasc/.test(grp)
          ) {
            return false;
          }
          if (group === 'autoimmune' && !/autoimmune|bullous|pemphig|lupus|vitiligo|alopecia_areata|scleroderma/.test(grp)) {
            return false;
          }
        }

        if (!ql) return true;
        const loc = getLocalizedCategory(item.code, { name: item.name, desc: item.description });
        return (
          (item.name || '').toLowerCase().includes(ql) ||
          (item.simple_name || '').toLowerCase().includes(ql) ||
          (item.short_name || '').toLowerCase().includes(ql) ||
          loc.name.toLowerCase().includes(ql) ||
          (item.code || '').toLowerCase().includes(ql) ||
          (item.clinical_group || '').toLowerCase().includes(ql) ||
          (item.description || '').toLowerCase().includes(ql) ||
          (Array.isArray(item.icd10_codes) &&
            item.icd10_codes.some((c: string) => c.toLowerCase().includes(ql))) ||
          (Array.isArray(item.symptoms) &&
            item.symptoms.some((s: string) => s.toLowerCase().includes(ql)))
        );
      });
      return filtered;
    },
    []
  );

  // Server-backed catalog query (initial load + filter/search/language changes)
  useEffect(() => {
    const reqId = ++catalogReqRef.current;
    setCatalogLoading(true);
    setCatalogError('');

    fetchDiseaseCatalog({
      q: debouncedSearch,
      group: groupFilter,
      tier: tierFilter,
      urgency: 'all',
      limit: PAGE_LIMIT,
      offset: 0,
      lang: i18n.language || 'en',
    })
      .then((res) => {
        if (reqId !== catalogReqRef.current) return;
        const items = Array.isArray(res?.items) ? res.items : [];
        const total = Number(res?.total ?? items.length);
        setCatalogItems(items);
        setCatalogTotal(total);
        setCatalogOfflineFallback(false);
        if (!debouncedSearch && groupFilter === 'all' && tierFilter === 'all' && total > 0) {
          setOverallCatalogTotal(total);
        }
      })
      .catch((err) => {
        if (reqId !== catalogReqRef.current) return;
        // Graceful offline fallback to /api/knowledge conditions
        if (Array.isArray(data?.conditions) && data.conditions.length > 0) {
          const fallbackItems = applyOfflineFallback(
            data.conditions,
            debouncedSearch,
            groupFilter,
            tierFilter
          );
          setCatalogItems(fallbackItems.slice(0, PAGE_LIMIT));
          setCatalogTotal(fallbackItems.length);
          setCatalogOfflineFallback(true);
          setCatalogError('');
        } else {
          setCatalogError(err?.message || t('knowledge.catalogLoadError'));
          setCatalogOfflineFallback(false);
        }
      })
      .finally(() => {
        if (reqId === catalogReqRef.current) {
          setCatalogLoading(false);
        }
      });
  }, [debouncedSearch, groupFilter, tierFilter, i18n.language, applyOfflineFallback, data?.conditions]);

  // Load More pagination
  const handleLoadMore = async () => {
    if (loadingMore || catalogItems.length >= catalogTotal) return;
    setLoadingMore(true);
    setCatalogError('');
    try {
      if (catalogOfflineFallback && Array.isArray(data?.conditions)) {
        const allMatches = applyOfflineFallback(
          data.conditions,
          debouncedSearch,
          groupFilter,
          tierFilter
        );
        setCatalogItems(allMatches.slice(0, catalogItems.length + PAGE_LIMIT));
        setCatalogTotal(allMatches.length);
        return;
      }

      const res = await fetchDiseaseCatalog({
        q: debouncedSearch,
        group: groupFilter,
        tier: tierFilter,
        urgency: 'all',
        limit: PAGE_LIMIT,
        offset: catalogItems.length,
        lang: i18n.language || 'en',
      });
      const nextItems = Array.isArray(res?.items) ? res.items : [];
      setCatalogItems((prev) => {
        const seen = new Set(prev.map((x) => x.code));
        const merged = [...prev];
        for (const item of nextItems) {
          if (item?.code && !seen.has(item.code)) {
            seen.add(item.code);
            merged.push(item);
          }
        }
        return merged;
      });
      if (res?.total != null) {
        setCatalogTotal(Number(res.total));
      }
    } catch (err: any) {
      setCatalogError(err?.message || t('knowledge.loadMoreError'));
    } finally {
      setLoadingMore(false);
    }
  };

  // Open detail modal with immediate preview + live server monograph fetch
  const openConditionDetail = (previewItem: any) => {
    const reqId = ++detailReqRef.current;
    setSelectedCondition(previewItem);
    setDetailError('');
    setRefreshError('');
    setRefreshSuccess('');
    setRefreshingLive(false);

    if (!previewItem?.code) {
      setDetailLoading(false);
      return;
    }

    setDetailLoading(true);
    fetchDiseaseDetail(previewItem.code, i18n.language || 'en', true)
      .then((fullDoc) => {
        if (reqId !== detailReqRef.current || !fullDoc) return;
        setSelectedCondition((prev: any) =>
          prev && prev.code === previewItem.code ? { ...prev, ...fullDoc } : prev
        );
        if (fullDoc.last_live_refresh_at) {
          setCatalogItems((prev) =>
            prev.map((item) =>
              item.code === previewItem.code
                ? { ...item, last_live_refresh_at: fullDoc.last_live_refresh_at }
                : item
            )
          );
        }
      })
      .catch((err) => {
        if (reqId !== detailReqRef.current) return;
        setDetailError(err?.message || t('knowledge.detailFallbackError'));
      })
      .finally(() => {
        if (reqId === detailReqRef.current) {
          setDetailLoading(false);
        }
      });
  };

  // Manual "Refresh Live" button handler
  const handleRefreshLive = async () => {
    if (!selectedCondition?.code || refreshingLive) return;
    const code = selectedCondition.code;
    const reqId = detailReqRef.current;
    setRefreshingLive(true);
    setRefreshError('');
    setRefreshSuccess('');
    try {
      const updated = await refreshDiseaseLive(code, i18n.language || 'en');
      if (reqId !== detailReqRef.current) return;
      setSelectedCondition((prev: any) =>
        prev && prev.code === code ? { ...prev, ...updated } : prev
      );
      setCatalogItems((prev) =>
        prev.map((item) =>
          item.code === code
            ? {
                ...item,
                last_live_refresh_at: updated?.last_live_refresh_at || updated?.refreshed_at,
              }
            : item
        )
      );
      const count = Number(updated?.live_sources_count ?? updated?.live_sources?.length ?? 0);
      setRefreshSuccess(
        count > 0
          ? t('knowledge.refreshSuccessCount', { count })
          : t('knowledge.refreshSuccessUpToDate')
      );
    } catch (err: any) {
      if (reqId !== detailReqRef.current) return;
      setRefreshError(err?.message || t('knowledge.refreshError'));
    } finally {
      if (reqId === detailReqRef.current) {
        setRefreshingLive(false);
      }
    }
  };

  const handleAssessSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assessQuery.trim() || assessLoading) return;
    setAssessLoading(true);
    try {
      const res = await assessConditionInput(assessQuery.trim(), 3, i18n.language || 'en');
      setAssessResult(res);
    } catch {
      setAssessResult(null);
    } finally {
      setAssessLoading(false);
    }
  };

  const hasMore = catalogItems.length < catalogTotal;
  const headerTotal = overallCatalogTotal || catalogTotal || data?.total_supported_entries || 0;

  const abcdeList = useMemo(() => {
    const localized = t('knowledge.abcde', { returnObjects: true }) as any[];
    if (Array.isArray(localized) && localized.length > 0) return localized;
    return Array.isArray(data?.abcde_guide) ? data.abcde_guide : [];
  }, [t, data?.abcde_guide]);

  const careTips = useMemo(() => {
    const localized = t('knowledge.careTips', { returnObjects: true }) as string[];
    if (Array.isArray(localized) && localized.length > 0) return localized;
    return Array.isArray(data?.general_care_tips) ? data.general_care_tips : [];
  }, [t, data?.general_care_tips]);

  if (baseLoading && catalogLoading && catalogItems.length === 0) {
    return (
      <div className="med-card p-10 flex flex-col items-center justify-center gap-3 text-center text-sm text-slate-500">
        <Loader2 className="h-5 w-5 animate-spin text-medical-600" />
        <span>{t('knowledge.title')}...</span>
      </div>
    );
  }

  if (baseError && !data && catalogItems.length === 0 && !catalogLoading) {
    return (
      <div className="med-card border-red-200 bg-red-50 p-6 text-sm text-red-700">
        {baseError || t('knowledge.unavailable')}
      </div>
    );
  }

  const isEnglish = !i18n.language || String(i18n.language).toLowerCase().startsWith('en');
  const selectedUrgency = selectedCondition
    ? getUrgencyMeta(selectedCondition.urgency, selectedCondition.risk_level, t)
    : null;
  const selectedTier = selectedCondition
    ? getTierMeta(selectedCondition.tier || selectedCondition.mode, t)
    : null;
  const selectedIcd10: string[] = Array.isArray(selectedCondition?.icd10_codes)
    ? selectedCondition.icd10_codes
    : [];
  const selectedLiveSources: any[] = Array.isArray(selectedCondition?.live_sources)
    ? selectedCondition.live_sources.filter((s: any) => isSafeExternalUrl(typeof s === 'string' ? s : s?.url))
    : [];
  const selectedRefUrls: string[] = Array.isArray(selectedCondition?.source_urls)
    ? selectedCondition.source_urls.filter((u: string) => isSafeExternalUrl(u))
    : [];
  const selectedLastRefreshed = formatDateTime(
    selectedCondition?.last_live_refresh_at || selectedCondition?.refreshed_at
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-extrabold text-navy-900">{t('knowledge.title')}</h1>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-[11px] font-bold text-emerald-800 dark:border-[#2a5443] dark:bg-[#13261f] dark:text-[#7ee2b8]">
              <Database className="h-3 w-3 shrink-0" />
              {headerTotal > 0
                ? t('knowledge.headerBadgeCount', { count: headerTotal })
                : t('knowledge.headerBadgeDefault')}
            </span>
            {catalogOfflineFallback && (
              <Badge variant="warning">
                <Cloud className="h-3 w-3" />
                {t('knowledge.offlineCacheBadge')}
              </Badge>
            )}
          </div>
          <p className="text-sm text-slate-600">
            {data
              ? t('knowledge.subtitle', {
                  derm: data.dermoscopic_count,
                  clin: data.clinical_count,
                })
              : t('knowledge.subtitleDefault')}
          </p>
        </div>
        <Link to="/analyze" className="btn-primary text-xs shrink-0">
          <ScanSearch className="h-4 w-4" />
          {t('knowledge.startOfflineBtn')}
        </Link>
      </div>

      {/* Instant Skin Disease & Symptom Clinical Assessment */}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>
              {data?.ui?.offline_assess_title || t('knowledge.assessTitleFallback')}
            </CardTitle>
            <Badge variant="success">
              <Cloud className="h-3 w-3" />
              {t('knowledge.offlineBadge')}
            </Badge>
          </div>
          <CardDescription>
            {data?.ui?.offline_assess_desc || t('knowledge.assessDescFallback')}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={handleAssessSubmit} className="flex flex-wrap items-center gap-2">
            <Input
              value={assessQuery}
              onChange={(e) => setAssessQuery(e.target.value)}
              placeholder={
                data?.ui?.offline_assess_placeholder || t('knowledge.assessPlaceholderFallback')
              }
              className="flex-1 min-w-[220px] text-xs sm:text-sm"
              disabled={assessLoading}
            />
            <button
              type="submit"
              disabled={assessLoading || assessQuery.trim().length < 2}
              className="btn-primary text-xs px-4 py-2.5 shrink-0"
            >
              {assessLoading ? '...' : data?.ui?.offline_assess_btn || t('knowledge.assessBtnFallback')}
            </button>
          </form>

          {assessResult && (
            <div className="space-y-3 pt-1">
              {assessResult.matches?.length > 0 ? (
                <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                  {assessResult.matches.map((m: any) => (
                    <div
                      key={m.code}
                      className="rounded-2xl border border-medical-200 bg-medical-50/40 p-4 space-y-2.5 text-xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="text-sm font-extrabold text-navy-900 break-words">
                            {m.simple_name || m.name}
                          </p>
                          <p className="text-[11px] font-semibold text-medical-700">{m.clinical_group}</p>
                        </div>
                        <Badge variant={m.urgency === 'emergency' || m.urgency === 'high' ? 'danger' : 'medical'}>
                          {getUrgencyMeta(m.urgency, m.risk_level, t).label}
                        </Badge>
                      </div>
                      <p className="text-slate-700 leading-relaxed">{m.description}</p>
                      <div>
                        <p className="font-bold text-navy-900">
                          {data?.ui?.common_symptoms || t('knowledge.commonSymptoms')}:
                        </p>
                        <ul className="mt-0.5 space-y-0.5 text-slate-600">
                          {(m.symptoms || []).slice(0, 3).map((s: string, i: number) => (
                            <li key={i}>• {s}</li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <p className="font-bold text-navy-900">
                          {data?.ui?.possible_causes || t('knowledge.possibleCauses')}:
                        </p>
                        <ul className="mt-0.5 space-y-0.5 text-slate-600">
                          {(m.possible_causes || []).slice(0, 2).map((c: string, i: number) => (
                            <li key={i}>• {c}</li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <p className="font-bold text-navy-900">
                          {data?.ui?.how_doctors_confirm || t('knowledge.howDoctorsDiagnose')}:
                        </p>
                        <ul className="mt-0.5 space-y-0.5 text-slate-600">
                          {(m.diagnostic_methods_used_by_doctors || []).slice(0, 2).map((d: string, i: number) => (
                            <li key={i}>• {d}</li>
                          ))}
                        </ul>
                      </div>
                      <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-2.5 text-[11px] text-amber-950">
                        <strong>{data?.ui?.recommended_next_steps || t('knowledge.nextStepsLabel')}:</strong>{' '}
                        {(m.recommended_next_steps || [])[0] || m.triage_note}
                      </div>
                      <button
                        type="button"
                        onClick={() => openConditionDetail(m)}
                        className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-medical-300 bg-white px-3 py-2 text-[11.5px] font-bold text-medical-700 hover:bg-medical-50 dark:border-[#2e5d4a] dark:bg-[#171f1c] dark:text-[#7ee2b8] dark:hover:bg-[#1d2b25] transition-colors"
                      >
                        <BookOpen className="h-3.5 w-3.5" />
                        {t('knowledge.fullMonographBtn')}
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-900">
                  {assessResult.uncertainty_note}
                </div>
              )}
              <p className="text-[11px] text-slate-500">{assessResult.uncertainty_note}</p>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Server-Backed Search & Filter Toolbar */}
      <Card>
        <CardContent className="space-y-3 p-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative w-full lg:flex-1 lg:min-w-[260px]">
              <Search className="pointer-events-none absolute start-3 top-3 h-4 w-4 text-slate-400" />
              <Input
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder={t('knowledge.catalogSearchPlaceholder')}
                className="ps-9 pe-9 text-xs sm:text-sm"
              />
              {searchInput && (
                <button
                  type="button"
                  onClick={() => setSearchInput('')}
                  aria-label={t('knowledge.clearSearchAria')}
                  className="absolute end-2.5 top-2.5 rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-navy-900"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            {/* Scope / Tier Pills */}
            <div className="flex flex-wrap items-center gap-1.5">
              {TIER_PILLS.map((pill) => {
                const active = tierFilter === pill.id;
                return (
                  <button
                    key={pill.id}
                    type="button"
                    onClick={() => setTierFilter(pill.id)}
                    className={`rounded-xl px-3 py-2 text-xs font-semibold transition-colors border ${
                      active
                        ? 'border-navy-900 bg-navy-900 text-white dark:border-[#eceeed] dark:bg-[#eceeed] dark:text-[#0d1110]'
                        : 'border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-[#2a3430] dark:bg-[#171d1a] dark:text-[#c7d2cd] dark:hover:bg-[#1f2824]'
                    }`}
                  >
                    {t(pill.key)}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Clinical Group Pills + Result Counter */}
          <div className="flex flex-wrap items-center gap-1.5 pt-2.5 border-t border-slate-100 dark:border-[#222c28]">
            {GROUP_PILLS.map((gf) => {
              const active = groupFilter === gf.id;
              return (
                <button
                  key={gf.id}
                  type="button"
                  onClick={() => setGroupFilter(gf.id)}
                  className={`rounded-lg px-2.5 py-1.5 text-[11px] font-bold transition-colors border ${
                    active
                      ? gf.id === 'high_risk'
                        ? 'border-red-300 bg-red-50 text-red-700 dark:border-[#6e2f38] dark:bg-[#2a1518] dark:text-[#ff9aa6]'
                        : 'border-medical-500 bg-medical-50 text-medical-700 dark:border-[#2e6b54] dark:bg-[#142820] dark:text-[#7ee2b8]'
                      : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50 dark:border-[#26302c] dark:bg-[#121715] dark:text-[#b2bfb9] dark:hover:bg-[#1b221f]'
                  }`}
                >
                  {t(gf.key)}
                </button>
              );
            })}

            <span className="ms-auto inline-flex items-center gap-1.5 text-[11.5px] font-semibold text-slate-600 dark:text-[#b7c4be] tabular-nums">
              {catalogLoading && <Loader2 className="h-3 w-3 animate-spin text-medical-600" />}
              {t('knowledge.showingCount', { shown: catalogItems.length, total: catalogTotal })}
            </span>
          </div>
        </CardContent>
      </Card>

      {catalogError && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-950 flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" />
          <span>{catalogError}</span>
        </div>
      )}

      {/* Encyclopedia Disease Cards */}
      {catalogLoading && catalogItems.length === 0 ? (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div
              key={idx}
              className="med-card p-5 space-y-3 animate-pulse"
              aria-hidden="true"
            >
              <div className="flex justify-between gap-2">
                <div className="h-5 w-24 rounded-full bg-slate-200 dark:bg-[#222b27]" />
                <div className="h-5 w-16 rounded-md bg-slate-200 dark:bg-[#222b27]" />
              </div>
              <div className="h-5 w-3/4 rounded-md bg-slate-200 dark:bg-[#222b27]" />
              <div className="h-3 w-1/3 rounded-md bg-slate-100 dark:bg-[#1a221f]" />
              <div className="space-y-1.5 pt-1">
                <div className="h-3 w-full rounded bg-slate-100 dark:bg-[#1a221f]" />
                <div className="h-3 w-5/6 rounded bg-slate-100 dark:bg-[#1a221f]" />
              </div>
            </div>
          ))}
        </div>
      ) : catalogItems.length === 0 ? (
        <Card>
          <CardContent className="p-8 text-center space-y-2">
            <Search className="h-6 w-6 mx-auto text-slate-400" />
            <p className="text-sm font-bold text-navy-900">{t('knowledge.noMatchesTitle')}</p>
            <p className="text-xs text-slate-500">{t('knowledge.noMatchesDesc')}</p>
            {(searchInput || groupFilter !== 'all' || tierFilter !== 'all') && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput('');
                  setGroupFilter('all');
                  setTierFilter('all');
                }}
                className="btn-secondary text-xs mt-2"
              >
                {t('knowledge.resetFiltersBtn')}
              </button>
            )}
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-5">
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {catalogItems.map((item: any) => {
              const loc = getLocalizedCategory(item.code, {
                name: item.name,
                group: item.clinical_group,
                desc: item.description,
              });
              const displayName =
                i18n.language !== 'en'
                  ? item.simple_name || item.name || loc.name
                  : item.name || loc.name;
              const tierMeta = getTierMeta(item.tier || item.mode, t);
              const urgencyMeta = getUrgencyMeta(item.urgency, item.risk_level, t);
              const firstIcd =
                Array.isArray(item.icd10_codes) && item.icd10_codes.length > 0
                  ? item.icd10_codes[0]
                  : '';
              const descText =
                i18n.language !== 'en'
                  ? item.description || loc.desc || ''
                  : item.description || loc.desc || '';

              return (
                <button
                  key={item.code}
                  type="button"
                  onClick={() => openConditionDetail(item)}
                  className="med-card group text-start flex flex-col justify-between p-5 space-y-3 hover:border-medical-300 dark:hover:border-[#39735b] transition-colors focus:outline-none focus:ring-2 focus:ring-medical-500/40"
                >
                  <div className="space-y-2.5 w-full min-w-0">
                    {/* Top Chips Row */}
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span
                        className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10.5px] font-bold ${tierMeta.className}`}
                      >
                        {tierMeta.label}
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {urgencyMeta.isHigh ? (
                          <Badge variant="danger">{urgencyMeta.label}</Badge>
                        ) : urgencyMeta.variant === 'warning' ? (
                          <Badge variant="warning">{urgencyMeta.label}</Badge>
                        ) : (
                          <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-semibold uppercase text-slate-600 dark:border-[#2a3430] dark:bg-[#171d1a] dark:text-[#aab8b2]">
                            {urgencyMeta.label}
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Title + Clinical Group + ICD-10-CM */}
                    <div className="space-y-1 min-w-0">
                      <h3 className="text-sm font-extrabold text-navy-900 group-hover:text-medical-700 dark:group-hover:text-[#7ee2b8] leading-snug break-words transition-colors">
                        {displayName}
                      </h3>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[10.5px] font-semibold text-slate-700 dark:bg-[#1c2421] dark:text-[#b8c6c0]">
                          {formatGroupLabel(item.clinical_group, isEnglish, t('knowledge.generalGroup'))}
                        </span>
                        {firstIcd && (
                          <span
                            dir="ltr"
                            className="bidi-isolate rounded-md border border-emerald-200/80 bg-emerald-50/80 px-2 py-0.5 text-[10.5px] font-bold text-emerald-800 dark:border-[#2a5443] dark:bg-[#13261f] dark:text-[#7ee2b8]"
                          >
                            {t('knowledge.icd10Label')}: {firstIcd}
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Concise Description */}
                    <p className="text-xs leading-relaxed text-slate-600 dark:text-[#aebcb6] line-clamp-3">
                      {descText || t('knowledge.cardDescFallback')}
                    </p>
                  </div>

                  {/* Card Footer */}
                  <div className="w-full pt-2.5 border-t border-slate-100 dark:border-[#222c28] flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold text-slate-500 dark:text-[#8fa099] truncate">
                      {!isEnglish
                        ? t('knowledge.verifiedMedicalSource')
                        : item.source_dataset || t('knowledge.catalogSourceDefault')}
                    </span>
                    <span className="inline-flex items-center gap-1 text-[11.5px] font-bold text-medical-700 dark:text-[#7ee2b8] shrink-0">
                      <BookOpen className="h-3.5 w-3.5" />
                      {t('knowledge.viewMonograph')}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Pagination Footer */}
          <div className="flex flex-col sm:flex-row items-center justify-between gap-3 rounded-2xl border border-slate-200/90 bg-white dark:border-[#26302c] dark:bg-[#121715] px-5 py-4">
            <p className="text-xs font-semibold text-slate-600 dark:text-[#b2bfb9] tabular-nums">
              {t('knowledge.showingCount', { shown: catalogItems.length, total: catalogTotal })}
            </p>
            {hasMore ? (
              <button
                type="button"
                onClick={handleLoadMore}
                disabled={loadingMore}
                className="btn-secondary px-5 py-2.5 text-xs font-bold"
              >
                {loadingMore ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    {t('knowledge.loadingNext', {
                      next: Math.min(PAGE_LIMIT, catalogTotal - catalogItems.length),
                    })}
                  </>
                ) : (
                  <>
                    <ChevronDown className="h-4 w-4" />
                    {t('knowledge.loadMoreBtn', {
                      next: Math.min(PAGE_LIMIT, catalogTotal - catalogItems.length),
                      remaining: catalogTotal - catalogItems.length,
                    })}
                  </>
                )}
              </button>
            ) : (
              <span className="text-xs font-semibold text-emerald-700 dark:text-[#7ee2b8]">
                {t('knowledge.allLoaded')}
              </span>
            )}
          </div>
        </div>
      )}

      {/* ABCDE Melanoma Guide */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-5 w-5 text-red-600" />
            <CardTitle>{t('knowledge.abcdeTitle')}</CardTitle>
          </div>
          <CardDescription>{t('knowledge.abcdeDesc')}</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
            {abcdeList.map((step: any) => (
              <div
                key={step.letter}
                className="min-w-0 rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 space-y-1.5"
              >
                <div className="flex items-center gap-2">
                  <span
                    dir="ltr"
                    className="bidi-isolate flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-xs font-extrabold text-white dark:bg-[#eceeed] dark:text-[#0d1110]"
                  >
                    {step.letter}
                  </span>
                  <span className="text-xs font-extrabold text-navy-900 break-words">{step.title}</span>
                </div>
                <p className="text-[11.5px] leading-relaxed text-slate-600 break-words">{step.detail}</p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* General Care & Explicitly Excluded Conditions */}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4.5 w-4.5 text-emerald-600" />
              <CardTitle className="text-sm">{t('knowledge.generalCareTitle')}</CardTitle>
            </div>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2 text-xs text-slate-600 leading-relaxed">
              {careTips.map((tip: string, i: number) => (
                <li key={i} className="flex gap-2">
                  <span className="font-bold text-emerald-600">•</span>
                  <span>{tip}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4.5 w-4.5 text-amber-600" />
              <CardTitle className="text-sm">{t('knowledge.excludedTitle')}</CardTitle>
            </div>
          </CardHeader>
          <CardContent className="space-y-2 text-xs text-slate-600 leading-relaxed">
            <p>{t('knowledge.excludedIntro')}</p>
            <ul className="space-y-1.5">
              {(data?.excluded_untrained_conditions || []).map((ex: string, i: number) => (
                <li key={i} className="flex gap-2">
                  <span className="font-bold text-amber-700">•</span>
                  <span>{ex}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>

      <MedicalDisclaimer />

      {/* Viewport-centered Clinical Condition Monograph Modal (Portal) */}
      {selectedCondition &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            className="fixed inset-0 z-[100] flex items-center justify-center bg-black/75 backdrop-blur-sm p-3 sm:p-6"
            role="dialog"
            aria-modal="true"
            aria-labelledby="condition-dossier-title"
            onClick={() => setSelectedCondition(null)}
          >
            <div
              className="w-full max-w-3xl max-h-[88vh] overflow-y-auto rounded-2xl border border-slate-200 bg-white dark:border-[#2c3833] dark:bg-[#111513] shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            >
              {/* Sticky Modal Header */}
              <div className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b border-slate-200 bg-white dark:border-[#26302c] dark:bg-[#111513] px-5 py-4">
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {selectedTier && (
                      <span
                        className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10.5px] font-bold ${selectedTier.className}`}
                      >
                        {selectedTier.label}
                      </span>
                    )}
                    <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[10.5px] font-semibold text-slate-700 dark:bg-[#1c2421] dark:text-[#c7d2cd]">
                      {formatGroupLabel(selectedCondition.clinical_group, isEnglish, t('knowledge.generalGroup'))}
                    </span>
                    {selectedUrgency && (
                      <Badge variant={selectedUrgency.variant}>{selectedUrgency.label}</Badge>
                    )}
                    <span
                      dir="ltr"
                      className="bidi-isolate rounded bg-slate-100 border border-slate-200 px-1.5 py-0.5 text-[10px] font-bold uppercase text-slate-800 dark:border-[#2e3b36] dark:bg-[#1a221f] dark:text-[#dce5e1]"
                    >
                      {selectedCondition.code}
                    </span>
                  </div>

                  <h2 id="condition-dossier-title" className="text-lg font-extrabold text-navy-900 leading-snug break-words">
                    {selectedCondition.simple_name || selectedCondition.name}
                  </h2>

                  {selectedIcd10.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                      <span className="text-[10.5px] font-bold text-slate-500 dark:text-[#98a8a1]">
                        {t('knowledge.icd10Label')}:
                      </span>
                      {selectedIcd10.map((code) => (
                        <span
                          key={code}
                          dir="ltr"
                          className="bidi-isolate rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10.5px] font-bold text-emerald-800 dark:border-[#2a5443] dark:bg-[#13261f] dark:text-[#7ee2b8]"
                        >
                          {code}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedCondition(null)}
                  aria-label={t('knowledge.closeMonographAria')}
                  className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-navy-900 dark:hover:bg-[#1d2522] dark:hover:text-white shrink-0"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>

              {/* Modal Body */}
              <div className="p-5 space-y-4 text-xs leading-relaxed text-slate-700 dark:text-[#c7d3ce]">
                {detailLoading && (
                  <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-[11.5px] font-medium text-slate-600 dark:border-[#2a3430] dark:bg-[#171d1a] dark:text-[#b4c2bc]">
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-medical-600 shrink-0" />
                    <span>{t('knowledge.detailLoading')}</span>
                  </div>
                )}

                {detailError && (
                  <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-[11.5px] text-amber-950">
                    {detailError}
                  </div>
                )}

                {/* Overview / Description */}
                <div className="space-y-1">
                  <p className="text-[11px] font-extrabold uppercase tracking-wide text-slate-500 dark:text-[#98a8a1]">
                    {t('knowledge.overviewHeading')}
                  </p>
                  <p className="text-sm leading-relaxed text-slate-700 dark:text-[#d5dfdb]">
                    {selectedCondition.clinical_assessment_summary || selectedCondition.description}
                  </p>
                </div>

                {/* Live Clinical Updates Box */}
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 dark:border-[#274b3d] dark:bg-[#11201a] p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="space-y-0.5">
                      <p className="font-extrabold text-emerald-950 dark:text-[#b8f3da] flex items-center gap-1.5 text-xs">
                        <Globe className="h-4 w-4 text-emerald-700 dark:text-[#5ec49e] shrink-0" />
                        {t('knowledge.liveUpdatesTitle')} (NIH / PubMed / Wikipedia)
                      </p>
                      <p className="text-[11px] text-slate-600 dark:text-[#98b4a8] flex items-center gap-1">
                        <Clock className="h-3 w-3 shrink-0" />
                        {selectedLastRefreshed
                          ? t('knowledge.lastRefreshed', { date: selectedLastRefreshed })
                          : t('knowledge.clickRefreshHint')}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={handleRefreshLive}
                      disabled={refreshingLive || !selectedCondition.code}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-300 bg-white px-3 py-1.5 text-[11.5px] font-bold text-emerald-800 hover:bg-emerald-50 disabled:opacity-60 disabled:cursor-not-allowed dark:border-[#2e6b54] dark:bg-[#172b23] dark:text-[#7ee2b8] dark:hover:bg-[#1e382e] transition-colors shrink-0"
                    >
                      <RefreshCw className={`h-3.5 w-3.5 ${refreshingLive ? 'animate-spin' : ''}`} />
                      {refreshingLive ? t('knowledge.refreshingBtn') : t('knowledge.refreshLiveBtn')}
                    </button>
                  </div>

                  {refreshError && (
                    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11px] font-medium text-red-800 dark:border-[#6e2f38] dark:bg-[#2a1518] dark:text-[#ffb4be]">
                      {refreshError}
                    </div>
                  )}

                  {refreshSuccess && !refreshError && (
                    <div className="rounded-lg border border-emerald-200 bg-white/80 px-3 py-1.5 text-[11px] font-semibold text-emerald-800 dark:border-[#285241] dark:bg-[#152820] dark:text-[#7ee2b8]">
                      {refreshSuccess}
                    </div>
                  )}

                  {selectedCondition.live_update_summary ? (
                    <p className="text-xs leading-relaxed text-slate-800 dark:text-[#d5e5de] whitespace-pre-line">
                      {selectedCondition.live_update_summary}
                    </p>
                  ) : !detailLoading ? (
                    <p className="text-[11.5px] text-slate-600 dark:text-[#9cb3a9]">
                      {t('knowledge.noLiveUpdates')}
                    </p>
                  ) : null}

                  {selectedLiveSources.length > 0 && (
                    <div className="space-y-1.5">
                      <p className="text-[11px] font-bold text-slate-700 dark:text-[#b7d6c8]">
                        {t('knowledge.liveSourcesCount', { count: selectedLiveSources.length })}
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {selectedLiveSources.map((src: any, idx: number) => {
                          const url = typeof src === 'string' ? src : src.url;
                          const label =
                            typeof src === 'object' && src.title
                              ? `${src.source ? `${src.source}: ` : ''}${src.title}`
                              : formatSourceChipLabel(url, t('knowledge.sourceGeneric'));
                          return (
                            <a
                              key={`${url}-${idx}`}
                              href={url}
                              target="_blank"
                              rel="noopener noreferrer"
                              title={typeof src === 'object' ? src.snippet || src.title : url}
                              className="inline-flex max-w-full items-center gap-1 rounded-lg border border-emerald-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-emerald-800 hover:border-emerald-400 hover:bg-emerald-50 dark:border-[#2c5c49] dark:bg-[#152720] dark:text-[#86e6bd] dark:hover:bg-[#1b3329] transition-colors"
                            >
                              <span className="truncate max-w-[260px]">{label}</span>
                              <ExternalLink className="h-3 w-3 shrink-0" />
                            </a>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>

                {/* Body Sites & Contagious Status */}
                {(selectedCondition.common_body_sites || selectedCondition.contagious_status) && (
                  <div className="grid gap-3 sm:grid-cols-2">
                    {selectedCondition.common_body_sites && (
                      <div className="rounded-xl border border-slate-200 bg-slate-50/80 dark:border-[#26302c] dark:bg-[#161c19] p-3.5 space-y-1">
                        <p className="font-extrabold text-navy-900">{t('knowledge.commonBodySites')}</p>
                        <p>{selectedCondition.common_body_sites}</p>
                      </div>
                    )}
                    {selectedCondition.contagious_status && (
                      <div className="rounded-xl border border-slate-200 bg-slate-50/80 dark:border-[#26302c] dark:bg-[#161c19] p-3.5 space-y-1">
                        <p className="font-extrabold text-navy-900">{t('knowledge.contagiousStatus')}</p>
                        <p>{selectedCondition.contagious_status}</p>
                      </div>
                    )}
                  </div>
                )}

                {/* Symptoms */}
                {Array.isArray(selectedCondition.symptoms) && selectedCondition.symptoms.length > 0 && (
                  <div className="rounded-xl border border-slate-200 bg-slate-50/80 dark:border-[#26302c] dark:bg-[#161c19] p-4 space-y-1.5">
                    <p className="font-extrabold text-navy-900 flex items-center gap-1.5">
                      <Stethoscope className="h-4 w-4 text-medical-600" />
                      {data?.ui?.common_symptoms || t('knowledge.commonSymptoms')}
                    </p>
                    <ul className="space-y-1">
                      {selectedCondition.symptoms.map((s: string, i: number) => (
                        <li key={i} className="flex gap-2">
                          <span className="font-bold text-medical-600 shrink-0">•</span>
                          <span>{s}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Possible Causes & How Doctors Diagnose It */}
                <div className="grid gap-3 sm:grid-cols-2">
                  {Array.isArray(selectedCondition.possible_causes) && selectedCondition.possible_causes.length > 0 && (
                    <div className="rounded-xl border border-slate-200 bg-white dark:border-[#26302c] dark:bg-[#141917] p-4 space-y-1.5">
                      <p className="font-extrabold text-navy-900">
                        {data?.ui?.possible_causes || t('knowledge.possibleCauses')}
                      </p>
                      <ul className="space-y-1">
                        {selectedCondition.possible_causes.map((c: string, i: number) => (
                          <li key={i} className="flex gap-2">
                            <span className="font-bold text-medical-600 shrink-0">•</span>
                            <span>{c}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {Array.isArray(selectedCondition.diagnostic_methods_used_by_doctors) &&
                    selectedCondition.diagnostic_methods_used_by_doctors.length > 0 && (
                      <div className="rounded-xl border border-slate-200 bg-white dark:border-[#26302c] dark:bg-[#141917] p-4 space-y-1.5">
                        <p className="font-extrabold text-navy-900">
                          {data?.ui?.how_doctors_confirm || t('knowledge.howDoctorsDiagnose')}
                        </p>
                        <ul className="space-y-1">
                          {selectedCondition.diagnostic_methods_used_by_doctors.map((d: string, i: number) => (
                            <li key={i} className="flex gap-2">
                              <span className="font-bold text-emerald-600 dark:text-[#5ec49e] shrink-0">•</span>
                              <span>{d}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                </div>

                {/* Similar Conditions (Differentials) */}
                {Array.isArray(selectedCondition.differential_diagnoses) &&
                  selectedCondition.differential_diagnoses.length > 0 && (
                    <div className="rounded-xl border border-slate-200 bg-slate-50/70 dark:border-[#26302c] dark:bg-[#161c19] p-4 space-y-2">
                      <p className="font-extrabold text-navy-900">
                        {t('knowledge.similarConditions')}
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {selectedCondition.differential_diagnoses.map((d: string, i: number) => (
                          <span
                            key={i}
                            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-navy-900 dark:border-[#2c3934] dark:bg-[#1d2522] dark:text-[#dce5e1]"
                          >
                            {d}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                {/* Self-Care & Prevention */}
                {Array.isArray(selectedCondition.self_care_and_prevention) &&
                  selectedCondition.self_care_and_prevention.length > 0 && (
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 dark:border-[#274b3d] dark:bg-[#12211b] p-4 space-y-1.5">
                      <p className="font-extrabold text-emerald-950 dark:text-[#b8f3da] flex items-center gap-1.5">
                        <ShieldCheck className="h-4 w-4 text-emerald-600 dark:text-[#5ec49e]" />
                        {t('knowledge.selfCarePrevention')}
                      </p>
                      <ul className="space-y-1 text-emerald-950 dark:text-[#cde8dc]">
                        {selectedCondition.self_care_and_prevention.map((tip: string, i: number) => (
                          <li key={i} className="flex gap-2">
                            <span className="font-bold text-emerald-600 dark:text-[#5ec49e] shrink-0">•</span>
                            <span>{tip}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                {/* Urgent Red Flags */}
                {Array.isArray(selectedCondition.when_to_seek_urgent_care) &&
                  selectedCondition.when_to_seek_urgent_care.length > 0 && (
                    <div className="rounded-xl border border-red-200 bg-red-50 dark:border-[#6e2f38] dark:bg-[#281316] p-4 space-y-1.5 text-red-950 dark:text-[#ffccd3]">
                      <p className="font-extrabold flex items-center gap-1.5">
                        <AlertTriangle className="h-4 w-4 text-red-600 dark:text-[#ff8596]" />
                        {data?.ui?.urgent_warning_signs || t('knowledge.urgentRedFlags')}
                      </p>
                      <ul className="space-y-1">
                        {selectedCondition.when_to_seek_urgent_care.map((w: string, i: number) => (
                          <li key={i} className="flex gap-2">
                            <span className="font-bold text-red-600 dark:text-[#ff8596] shrink-0">•</span>
                            <span>{w}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                {/* Source Attribution */}
                <div className="border-t border-slate-100 dark:border-[#222c28] pt-3 space-y-2 text-[11px] text-slate-500 dark:text-[#98a8a1]">
                  {selectedRefUrls.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-bold text-slate-600 dark:text-[#b7c5bf]">
                        {t('knowledge.referenceLinks')}
                      </span>
                      {selectedRefUrls.map((url) => (
                        <a
                          key={url}
                          href={url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 font-semibold text-medical-700 hover:border-medical-300 dark:border-[#2c3934] dark:bg-[#171f1c] dark:text-[#7ee2b8]"
                        >
                          {formatSourceChipLabel(url, t('knowledge.sourceGeneric'))}
                          <ExternalLink className="h-2.5 w-2.5 shrink-0" />
                        </a>
                      ))}
                    </div>
                  )}
                  <p>
                    {selectedCondition.tier === 'clinical' || selectedCondition.tier === 'dermoscopic'
                      ? `${t('knowledge.modalDisclaimerCore')} `
                      : `${t('knowledge.modalDisclaimerCatalog')} `}
                    {selectedCondition.medical_disclaimer || t('knowledge.modalDisclaimerFallback')}{' '}
                    {t('knowledge.clinicalSourceLabel')}{' '}
                    {!isEnglish
                      ? t('knowledge.verifiedMedicalSource')
                      : selectedCondition.source_dataset || 'NIH ICD-10-CM & MedlinePlus'}
                  </p>
                </div>
              </div>

              {/* Sticky Modal Footer */}
              <div className="sticky bottom-0 flex flex-wrap items-center justify-end gap-2 border-t border-slate-200 bg-white dark:border-[#26302c] dark:bg-[#111513] px-5 py-3.5">
                <Link
                  to="/assistant"
                  onClick={() => setSelectedCondition(null)}
                  className="btn-secondary px-4 py-2 text-xs"
                >
                  <MessageSquare className="h-3.5 w-3.5" />
                  {t('knowledge.askChittiBtn')}
                </Link>
                <Link
                  to="/analyze"
                  onClick={() => setSelectedCondition(null)}
                  className="btn-primary px-4 py-2 text-xs"
                >
                  <ScanSearch className="h-3.5 w-3.5" />
                  {t('knowledge.scanPhotoBtn')}
                </Link>
                <button
                  type="button"
                  onClick={() => setSelectedCondition(null)}
                  className="btn-secondary px-4 py-2 text-xs"
                >
                  {t('knowledge.closeBtn')}
                </button>
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
