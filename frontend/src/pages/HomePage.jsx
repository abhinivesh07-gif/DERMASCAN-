import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  ScanSearch,
  ArrowRight,
  Cloud,
  Lock,
  Cpu,
  Eye,
  Globe,
  FileDown,
  Upload,
  SlidersHorizontal,
  ShieldCheck,
  Layers,
  Microscope,
  AlertTriangle,
  BookOpen,
  LayoutDashboard,
  ChevronRight,
  ChevronDown,
  HelpCircle,
  MapPin,
  Mic,
  FileCheck2,
  Sparkles,
} from 'lucide-react';
import logoImg from '../assets/logo.png';
import OfflineIndicator from '../components/OfflineIndicator';
import MedicalDisclaimer from '../components/MedicalDisclaimer';
import {
  HeroMedicalIllustration,
  LesionSchematicIcon,
} from '../components/HomeIllustrations';

const FEATURE_ICONS = [Cpu, Cloud, Lock, Eye, Globe, FileDown];
const STEP_ICONS = [Upload, SlidersHorizontal, ShieldCheck, Cpu, Layers, FileDown];
const HAM_CODES = [
  { code: 'mel', abbr: 'MEL', priority: true },
  { code: 'nv', abbr: 'NV', priority: false },
  { code: 'bcc', abbr: 'BCC', priority: true },
  { code: 'akiec', abbr: 'AKIEC', priority: true },
  { code: 'bkl', abbr: 'BKL', priority: false },
  { code: 'df', abbr: 'DF', priority: false },
  { code: 'vasc', abbr: 'VASC', priority: false },
];

const LANGUAGE_SCRIPTS = [
  'English',
  'தமிழ்',
  'हिन्दी',
  'తెలుగు',
  'മലയാളം',
  'ಕನ್ನಡ',
  'বাংলা',
  'मराठी',
  'ગુજરાતી',
  'ਪੰਜਾਬੀ',
  'ଓଡ଼ିଆ',
  'অসমীয়া',
  'اردو',
  'कॉशुर',
];

function NumberTicker({ value, suffix = '', decimals = 0 }) {
  const [display, setDisplay] = useState(value);

  useEffect(() => {
    if (typeof window === 'undefined') return undefined;
    const reduced =
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced || value === 0) {
      setDisplay(value);
      return undefined;
    }
    let rafId = 0;
    const duration = 900;
    const start = performance.now();
    const tick = (now) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplay(value * eased);
      if (progress < 1) {
        rafId = requestAnimationFrame(tick);
      } else {
        setDisplay(value);
      }
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [value]);

  const formatted = decimals > 0 ? display.toFixed(decimals) : Math.round(display).toString();
  return (
    <span className="tabular-nums">
      {formatted}
      {suffix}
    </span>
  );
}

export default function HomePage({ health, isBrowserOnline, pendingSyncCount = 0 }) {
  const { t } = useTranslation();
  const [activeStep, setActiveStep] = useState(0);
  const [openFaq, setOpenFaq] = useState(0);

  const features = t('home.features', { returnObjects: true }) || [];
  const steps = t('home.steps', { returnObjects: true }) || [];
  const faqs = t('home.faqs', { returnObjects: true }) || [];

  const currentStep = steps[activeStep] || steps[0] || { step: '', title: '', detail: '' };

  return (
    <div className="space-y-14 pb-6">
      {/* 1. BOLD EDITORIAL FLAGSHIP HERO SECTION */}
      <section className="relative overflow-hidden rounded-[28px] border border-medical-200/80 bg-gradient-to-br from-white via-medical-50/75 to-[#dbeeff] dark:from-[#0f1311] dark:via-[#121916] dark:to-[#0d221c] p-5 sm:p-10 lg:p-12 shadow-card animate-fade-up">
        <div className="pointer-events-none absolute -top-24 -end-24 h-72 w-72 rounded-full bg-cyan-300/20 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 -start-24 h-72 w-72 rounded-full bg-medical-400/15 blur-3xl" />

        <div className="relative grid gap-8 lg:gap-10 lg:grid-cols-12 lg:items-center">
          <div className="min-w-0 lg:col-span-6 space-y-5 sm:space-y-6">
            <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 min-w-0">
              <div className="inline-flex max-w-full items-center gap-2 rounded-2xl border border-slate-200/90 bg-white/90 px-3 py-1.5 shadow-sm">
                <img src={logoImg} alt="DermaScan AI Logo" className="h-7 w-7 shrink-0 rounded-lg shadow-sm ring-1 ring-cyan-400/30" />
                <span className="text-sm font-extrabold tracking-tight text-navy-900 whitespace-nowrap" dir="ltr">
                  DermaScan <span className="text-medical-600">AI</span>
                </span>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-300/70 bg-emerald-50/80 px-3 py-1 text-[11px] font-extrabold text-emerald-900 tracking-wide">
                <Sparkles className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                TRL-5 Validated • 100 Conditions
              </span>
              <div className="max-w-full min-w-0">
                <OfflineIndicator
                  health={health}
                  isBrowserOnline={isBrowserOnline}
                  pendingSyncCount={pendingSyncCount}
                  compact
                />
              </div>
            </div>

            <div className="space-y-3.5 min-w-0">
              <h1 className="text-3xl sm:text-5xl lg:text-[52px] font-black tracking-[-0.03em] text-navy-900 leading-[1.08] break-words">
                {t('home.heroHeadingPart1')}{' '}
                <span className="bg-gradient-to-r from-navy-900 via-medical-600 to-cyan-500 dark:from-emerald-300 dark:via-teal-300 dark:to-cyan-300 bg-clip-text text-transparent">
                  {t('home.heroHeadingPart2')}
                </span>
              </h1>
              <p className="text-sm sm:text-lg font-bold text-navy-800/90 dark:text-sky-100 leading-snug break-words">
                {t('home.heroSubtitle')}
              </p>
              <p className="text-xs sm:text-sm leading-relaxed text-slate-600 break-words max-w-xl">
                {t('home.heroDesc')}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link
                to="/analyze"
                className="btn-primary max-w-full px-6 py-3.5 text-sm sm:text-base font-extrabold shadow-lg hover:-translate-y-0.5 text-center"
              >
                <ScanSearch className="h-5 w-5 text-cyan-200 shrink-0" />
                <span className="break-words">{t('home.ctaStart')}</span>
                <ArrowRight className="h-4 w-4 shrink-0 rtl:rotate-180" />
              </Link>
              <Link
                to="/knowledge"
                className="btn-secondary max-w-full px-5 py-3.5 text-sm sm:text-base font-bold hover:-translate-y-0.5 text-center"
              >
                <BookOpen className="h-4 w-4 shrink-0 text-medical-600" />
                <span className="break-words">Explore 100 Conditions</span>
              </Link>
              <a
                href="#how-it-works"
                className="inline-flex items-center gap-1 px-2 py-2 text-xs sm:text-sm font-bold text-medical-700 hover:text-navy-900"
              >
                <span>{t('home.ctaHowItWorks')}</span>
                <ChevronRight className="h-4 w-4 shrink-0 rtl:rotate-180" />
              </a>
            </div>

            {/* Animated Hero Trust & Scale Strip */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2">
              {[
                { val: 100, suffix: '', decimals: 0, lbl: 'Clinical Guides' },
                { val: 14, suffix: '', decimals: 0, lbl: 'Native Languages' },
                { val: 0, suffix: '', decimals: 0, lbl: 'Photos Stored' },
                { val: 82.0, suffix: '%', decimals: 1, lbl: 'HAM10000 Verified' },
              ].map((m) => (
                <div
                  key={m.lbl}
                  className="rounded-2xl border border-slate-200/80 bg-white/80 px-3 py-2.5 backdrop-blur-sm"
                >
                  <p className="text-lg sm:text-xl font-black text-navy-900 leading-none">
                    <NumberTicker value={m.val} suffix={m.suffix} decimals={m.decimals} />
                  </p>
                  <p className="mt-1 text-[10.5px] font-semibold text-slate-600 truncate">{m.lbl}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="min-w-0 lg:col-span-6">
            <HeroMedicalIllustration health={health} />
          </div>
        </div>
      </section>

      {/* 1.5 INFINITE 14-LANGUAGE NATIVE SCRIPT MARQUEE RIBBON */}
      <section
        aria-label="Supported Languages"
        className="marquee-track overflow-hidden rounded-2xl border border-slate-200/80 bg-white/90 py-3 shadow-sm"
      >
        <div className="animate-marquee items-center gap-6 px-4">
          {[...LANGUAGE_SCRIPTS, ...LANGUAGE_SCRIPTS].map((langName, idx) => (
            <span
              key={`${langName}-${idx}`}
              className="inline-flex shrink-0 items-center gap-2 text-xs sm:text-sm font-bold text-navy-900 whitespace-nowrap"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-medical-500" />
              <span>{langName}</span>
            </span>
          ))}
        </div>
      </section>

      {/* Live 3-State Hybrid Status Bar */}
      <OfflineIndicator
        health={health}
        isBrowserOnline={isBrowserOnline}
        pendingSyncCount={pendingSyncCount}
      />

      {/* 1.8 FLAGSHIP ASYMMETRIC BENTO GRID */}
      <section className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1.5 max-w-2xl">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-medical-100 px-3 py-1 text-xs font-extrabold text-medical-700">
              <Sparkles className="h-3.5 w-3.5" />
              Built for Real-World Clinical Trust
            </span>
            <h2 className="text-2xl sm:text-4xl font-black tracking-[-0.02em] text-navy-900">
              Engineered Like a Clinical Instrument
            </h2>
          </div>
          <Link to="/analyze" className="btn-primary text-xs px-4 py-2.5">
            <ScanSearch className="h-4 w-4" />
            Try Live Screening
          </Link>
        </div>

        <div className="grid gap-4 md:grid-cols-6">
          {/* Card 1: Wide — Dual-Mode AI + Cultural-Marking Guard */}
          <Link
            to="/analyze"
            className="bento-spotlight med-card md:col-span-4 p-6 sm:p-7 flex flex-col justify-between gap-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-navy-900 text-cyan-300 shadow-sm">
                <ShieldCheck className="h-6 w-6" />
              </div>
              <span className="rounded-full bg-emerald-50 border border-emerald-200 px-3 py-1 text-[11px] font-extrabold text-emerald-900">
                Cultural-Marking Guard Active
              </span>
            </div>
            <div className="space-y-2">
              <h3 className="text-lg sm:text-2xl font-black tracking-tight text-navy-900">
                Dual-Mode Vision AI With Anti-False-Alert Safety
              </h3>
              <p className="text-xs sm:text-sm leading-relaxed text-slate-600 max-w-2xl">
                Combines 65 Clinical + 7 HAM10000 EfficientNet-B0 checkpoints, Stage-1 Normal-Skin consensus,
                and Gemini 3.x vision verification — automatically recognizing harmless cultural/surface markings
                (chandanam, tilak, vibhuti, kumkum, haldi) so healthy skin never triggers alarming alerts.
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 text-xs font-extrabold text-medical-700">
              Start a 6 mm Guided Scan
              <ArrowRight className="h-4 w-4 rtl:rotate-180" />
            </span>
          </Link>

          {/* Card 2: Tall — Zero-Retention Body Map */}
          <Link
            to="/history?tab=bodymap"
            className="bento-spotlight med-card md:col-span-2 md:row-span-2 p-6 flex flex-col justify-between gap-5 bg-gradient-to-b from-white to-medical-50/70 dark:from-[#121614] dark:to-[#0f221d]"
          >
            <div className="space-y-4">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-700 text-white shadow-sm">
                <MapPin className="h-6 w-6" />
              </div>
              <div className="space-y-2">
                <span className="rounded-full bg-medical-100 px-2.5 py-0.5 text-[10.5px] font-extrabold text-medical-700">
                  Zero-Retention Privacy
                </span>
                <h3 className="text-lg sm:text-xl font-black tracking-tight text-navy-900">
                  Interactive Body Map &amp; Evolution Tracker
                </h3>
                <p className="text-xs sm:text-sm leading-relaxed text-slate-600">
                  Pin front or back body coordinates, track ABCDE flags, diameter (mm), and 14-day recheck
                  reminders over time — with zero raw skin photos ever stored on any server.
                </p>
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200/80 bg-white/85 p-3.5 space-y-2 text-[11px] font-semibold text-navy-900">
              <div className="flex items-center justify-between">
                <span>Stored Raw Photos</span>
                <span className="font-black text-emerald-700 tabular-nums">0 MB</span>
              </div>
              <div className="flex items-center justify-between border-t border-slate-100 pt-2">
                <span>ABCDE Pin Tracking</span>
                <span className="font-black text-medical-700">Front &amp; Back</span>
              </div>
            </div>
            <span className="inline-flex items-center gap-1.5 text-xs font-extrabold text-medical-700">
              Open Body Map
              <ArrowRight className="h-4 w-4 rtl:rotate-180" />
            </span>
          </Link>

          {/* Card 3: 100-Condition Clinical Encyclopedia */}
          <Link
            to="/knowledge"
            className="bento-spotlight med-card md:col-span-2 p-6 flex flex-col justify-between gap-4"
          >
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-medical-600 text-white shadow-sm">
              <BookOpen className="h-5 w-5" />
            </div>
            <div className="space-y-1.5">
              <h3 className="text-base sm:text-lg font-black text-navy-900">
                100-Condition Encyclopedia
              </h3>
              <p className="text-xs leading-relaxed text-slate-600">
                72 AI-trained classes + 28 clinical reference guides with causes, doctor tests, differentials,
                and 85+ Indian lay synonyms.
              </p>
            </div>
            <span className="inline-flex items-center gap-1 text-xs font-extrabold text-medical-700">
              Browse Encyclopedia
              <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" />
            </span>
          </Link>

          {/* Card 4: Voice-First 14-Language Assistant */}
          <Link
            to="/assistant"
            className="bento-spotlight med-card md:col-span-2 p-6 flex flex-col justify-between gap-4"
          >
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-navy-900 text-emerald-300 shadow-sm">
              <Mic className="h-5 w-5" />
            </div>
            <div className="space-y-1.5">
              <h3 className="text-base sm:text-lg font-black text-navy-900">
                DermaScan Chitti — Voice &amp; File AI
              </h3>
              <p className="text-xs leading-relaxed text-slate-600">
                Speak, type, or upload photos, PDFs &amp; documents in English + 13 Indian languages with
                read-aloud replies grounded in all 100 clinical profiles.
              </p>
            </div>
            <span className="inline-flex items-center gap-1 text-xs font-extrabold text-medical-700">
              Ask DermaScan Chitti
              <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" />
            </span>
          </Link>

          {/* Card 5: Full-Width Doctor-Ready SBAR & PDF */}
          <Link
            to="/dashboard"
            className="bento-spotlight med-card md:col-span-6 p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
          >
            <div className="flex items-start sm:items-center gap-4">
              <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-navy-900 to-medical-600 text-white shadow-sm">
                <FileCheck2 className="h-6 w-6" />
              </div>
              <div className="space-y-1">
                <h3 className="text-base sm:text-lg font-black text-navy-900">
                  Doctor-Ready SBAR Visit Summaries &amp; Multilingual PDF Reports
                </h3>
                <p className="text-xs sm:text-sm text-slate-600">
                  Every scan generates a structured S·B·A·R brief, 5 questions for your dermatologist,
                  differential diagnoses, and a clean paginated PDF in 14 languages.
                </p>
              </div>
            </div>
            <span className="btn-secondary shrink-0 text-xs font-extrabold">
              Open Dashboard
              <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" />
            </span>
          </Link>
        </div>
      </section>

      {/* 2. ABOUT DERMASCAN AI */}
      <section className="space-y-6">
        <div className="max-w-3xl space-y-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-medical-100 px-3 py-1 text-xs font-bold text-medical-700">
            <Microscope className="h-3.5 w-3.5" />
            {t('home.aboutTag')}
          </span>
          <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-navy-900">
            {t('home.aboutTitle')}
          </h2>
          <p className="text-sm leading-relaxed text-slate-600">{t('home.aboutSubtitle')}</p>
        </div>

        <div className="grid gap-5 lg:grid-cols-12">
          <div className="med-card p-6 sm:p-7 lg:col-span-7 space-y-4">
            <h3 className="text-lg font-extrabold text-navy-900">{t('home.whyCreatedTitle')}</h3>
            <p className="text-sm leading-relaxed text-slate-600">{t('home.whyCreatedP1')}</p>
            <p className="text-sm leading-relaxed text-slate-600">{t('home.whyCreatedP2')}</p>
            <div className="grid gap-3 pt-2 sm:grid-cols-3">
              {[
                { val: '10,015', lbl: t('home.stat1Lbl') },
                { val: '82.0%', lbl: t('home.stat2Lbl') },
                { val: '14', lbl: t('home.stat3Lbl') },
              ].map((stat) => (
                <div
                  key={stat.lbl}
                  className="rounded-xl border border-medical-100 bg-medical-50/70 p-3.5"
                >
                  <p className="text-xl font-black text-navy-900 tabular-nums">{stat.val}</p>
                  <p className="mt-0.5 text-[11px] font-semibold text-slate-600">{stat.lbl}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-5 grid gap-4">
            <div className="med-card-hover p-5 flex items-start gap-3.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-navy-900 text-cyan-300">
                <Eye className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-extrabold text-navy-900">{t('home.pillar1Title')}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">{t('home.pillar1Desc')}</p>
              </div>
            </div>

            <div className="med-card-hover p-5 flex items-start gap-3.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-medical-600 text-white">
                <Cpu className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-extrabold text-navy-900">{t('home.pillar2Title')}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">{t('home.pillar2Desc')}</p>
              </div>
            </div>

            <div className="med-card-hover p-5 flex items-start gap-3.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white">
                <Cloud className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-extrabold text-navy-900">{t('home.pillar3Title')}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">{t('home.pillar3Desc')}</p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 3. WHY CHOOSE DERMASCAN AI? (6 FEATURE CARDS) */}
      <section className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1.5">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-medical-100 px-3 py-1 text-xs font-bold text-medical-700">
              {t('home.whyChooseTag')}
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-navy-900">
              {t('home.whyChooseTitle')}
            </h2>
          </div>
          <Link to="/dashboard" className="btn-secondary text-xs">
            <LayoutDashboard className="h-4 w-4 text-medical-600" />
            {t('home.openDashboard')}
          </Link>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {features.map((feat, idx) => {
            const Icon = FEATURE_ICONS[idx % FEATURE_ICONS.length];
            return (
              <div
                key={idx}
                className="med-card-hover group p-6 space-y-3.5 hover:-translate-y-1"
              >
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-navy-900 to-medical-600 text-cyan-200 shadow-sm transition-transform duration-200 group-hover:scale-105">
                  <Icon className="h-5 w-5" />
                </div>
                <h3 className="text-base font-extrabold text-navy-900">{feat.title}</h3>
                <p className="text-xs sm:text-sm leading-relaxed text-slate-600">{feat.desc}</p>
              </div>
            );
          })}
        </div>
      </section>

      {/* 4. HOW DERMASCAN AI WORKS (INTERACTIVE 6-STEP JOURNEY) */}
      <section
        id="how-it-works"
        className="scroll-mt-24 rounded-[26px] border border-medical-200/80 bg-gradient-to-b from-white to-medical-50/60 dark:from-[#0c162b] dark:to-[#0a1b34] p-6 sm:p-8 shadow-card space-y-6"
      >
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1.5">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-navy-900 px-3 py-1 text-xs font-bold text-cyan-300">
              {t('home.howTag')}
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-navy-900">
              {t('home.howTitle')}
            </h2>
            <p className="text-sm text-slate-600">{t('home.howSubtitle')}</p>
          </div>
          <Link to="/analyze" className="btn-medical text-xs">
            <span>{t('home.startAnalysisBtn')}</span>
            <ArrowRight className="h-3.5 w-3.5 shrink-0 rtl:rotate-180" />
          </Link>
        </div>

        <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
          {steps.map((item, idx) => {
            const Icon = STEP_ICONS[idx % STEP_ICONS.length];
            const isSelected = activeStep === idx;
            return (
              <button
                key={idx}
                type="button"
                onClick={() => setActiveStep(idx)}
                className={`relative text-start rounded-2xl border p-5 transition-all duration-200 ${
                  isSelected
                    ? 'border-medical-500 bg-navy-900 text-white shadow-lg -translate-y-0.5'
                    : 'border-slate-200 bg-white text-navy-900 hover:border-medical-300 hover:bg-medical-50/40'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`rounded-lg px-2 py-0.5 text-[10px] font-extrabold tracking-wider ${
                      isSelected
                        ? 'bg-cyan-400/20 text-cyan-200'
                        : 'bg-medical-100 text-medical-700'
                    }`}
                  >
                    {item.step}
                  </span>
                  <div
                    className={`flex h-9 w-9 items-center justify-center rounded-xl ${
                      isSelected ? 'bg-medical-600 text-white' : 'bg-slate-100 text-navy-900'
                    }`}
                  >
                    <Icon className="h-4.5 w-4.5" />
                  </div>
                </div>

                <h3 className="mt-3 text-sm font-extrabold">{item.title}</h3>
                <p
                  className={`mt-1 text-xs leading-relaxed ${
                    isSelected ? 'text-medical-100' : 'text-slate-600'
                  }`}
                >
                  {item.shortDesc}
                </p>

                {idx < steps.length - 1 && (
                  <span
                    className={`mt-3 inline-flex items-center gap-1 text-[10px] font-bold ${
                      isSelected ? 'text-cyan-300' : 'text-medical-600'
                    }`}
                  >
                    {t('home.nextLabel')}: {steps[idx + 1].title}
                    <ArrowRight className="h-3 w-3 shrink-0 rtl:rotate-180" />
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="rounded-2xl border border-medical-200 bg-white p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1">
            <p className="text-xs font-extrabold uppercase tracking-wider text-medical-700">
              {currentStep.step} — {currentStep.title}
            </p>
            <p className="text-sm text-slate-700 leading-relaxed">{currentStep.detail}</p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveStep((s) => (s === 0 ? steps.length - 1 : s - 1))}
              className="btn-secondary px-3 py-1.5 text-xs"
            >
              {t('home.prevBtn')}
            </button>
            <button
              type="button"
              onClick={() => setActiveStep((s) => (s + 1) % Math.max(steps.length, 1))}
              className="btn-primary px-3 py-1.5 text-xs"
            >
              {t('home.nextStepBtn')}
            </button>
          </div>
        </div>
      </section>

      {/* 5. SUPPORTED SKIN LESION CATEGORIES (7 HAM10000 GRID) */}
      <section className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1.5 max-w-3xl">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-medical-100 px-3 py-1 text-xs font-bold text-medical-700">
              {t('home.categoriesTag')}
            </span>
            <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-navy-900">
              {t('home.categoriesTitle')}
            </h2>
            <p className="text-sm text-slate-600">{t('home.categoriesSubtitle')}</p>
          </div>
          <Link to="/knowledge" className="btn-secondary text-xs">
            <BookOpen className="h-4 w-4 text-medical-600" />
            {t('home.openKnowledge')}
          </Link>
        </div>

        <div className="rounded-2xl border border-amber-300 bg-amber-50/90 p-4 flex items-start gap-3 text-amber-950">
          <AlertTriangle className="h-5 w-5 shrink-0 text-amber-700 mt-0.5" />
          <div className="text-xs sm:text-sm leading-relaxed">
            <strong className="font-extrabold">{t('home.scopeNoticeTitle')}</strong>{' '}
            {t('home.scopeNoticeBody')}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {HAM_CODES.map((cat) => (
            <div
              key={cat.code}
              className="med-card-hover p-5 flex flex-col justify-between space-y-3.5"
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <LesionSchematicIcon code={cat.code} />
                  <div className="flex flex-col items-end gap-1">
                    <span className="rounded-lg bg-navy-900 px-2.5 py-1 text-[11px] font-extrabold tracking-wider text-white">
                      {cat.abbr}
                    </span>
                    {cat.priority && (
                      <span className="rounded-full bg-red-50 border border-red-200 px-2 py-0.5 text-[10px] font-bold text-red-700">
                        {t('home.priorityReview')}
                      </span>
                    )}
                  </div>
                </div>
                <div>
                  <h3 className="text-sm font-extrabold text-navy-900 leading-snug">
                    {t(`categories.${cat.code}.name`)}
                  </h3>
                  <p className="text-[11px] font-semibold text-medical-700 mt-0.5">
                    {t(`categories.${cat.code}.group`)}
                  </p>
                </div>
                <p className="text-xs leading-relaxed text-slate-600">
                  {t(`categories.${cat.code}.desc`)}
                </p>
              </div>
              <p className="text-[10px] font-medium text-slate-400 border-t border-slate-100 pt-2">
                {t('home.schematicFooter')}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* 6. FREQUENTLY ASKED QUESTIONS (LOCALIZED IN ALL 14 LANGUAGES) */}
      <section className="space-y-5">
        <div className="space-y-1.5">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-medical-100 px-3 py-1 text-xs font-bold text-medical-700">
            <HelpCircle className="h-3.5 w-3.5" />
            {t('home.faqTag')}
          </span>
          <h2 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-navy-900">
            {t('home.faqTitle')}
          </h2>
        </div>

        <div className="grid gap-3">
          {faqs.map((item, idx) => {
            const isOpen = openFaq === idx;
            return (
              <div key={idx} className="med-card overflow-hidden">
                <button
                  type="button"
                  onClick={() => setOpenFaq(isOpen ? -1 : idx)}
                  className="flex w-full items-center justify-between gap-4 px-5 py-4 text-start"
                >
                  <span className="text-sm font-extrabold text-navy-900">{item.q}</span>
                  <ChevronDown
                    className={`h-4 w-4 shrink-0 text-medical-600 transition-transform ${
                      isOpen ? 'rotate-180' : ''
                    }`}
                  />
                </button>
                {isOpen && (
                  <div className="border-t border-slate-100 bg-slate-50/70 px-5 py-3.5 text-xs sm:text-sm leading-relaxed text-slate-600">
                    {item.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Bottom CTA + Mandatory Medical Disclaimer */}
      <section className="space-y-5">
        <div className="rounded-[24px] bg-gradient-to-r from-navy-900 via-navy-800 to-medical-700 p-6 sm:p-8 text-white shadow-lg flex flex-wrap items-center justify-between gap-5">
          <div className="space-y-1.5 max-w-xl">
            <h2 className="text-xl sm:text-2xl font-extrabold">{t('home.ctaTitle')}</h2>
            <p className="text-xs sm:text-sm text-medical-100">{t('home.ctaDesc')}</p>
          </div>
          <div className="flex flex-wrap gap-3">
            <Link
              to="/analyze"
              className="inline-flex items-center gap-2 rounded-xl bg-cyan-400 px-5 py-3 text-sm font-extrabold text-navy-950 shadow hover:bg-cyan-300 transition-colors"
            >
              <ScanSearch className="h-4.5 w-4.5" />
              {t('home.ctaStart')}
            </Link>
            <Link
              to="/about"
              className="inline-flex items-center gap-2 rounded-xl border border-white/25 bg-white/10 px-4 py-3 text-sm font-bold text-white hover:bg-white/20 transition-colors"
            >
              {t('home.ctaAbout')}
            </Link>
          </div>
        </div>

        <MedicalDisclaimer />
      </section>
    </div>
  );
}
