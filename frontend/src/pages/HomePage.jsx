import React, { useState } from 'react';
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
      {/* 1. CLEAN CLINICAL HERO SECTION */}
      <section className="relative overflow-hidden rounded-3xl border border-slate-200/90 bg-white dark:bg-[#111513] dark:border-[#242e2a] p-5 sm:p-10 lg:p-12 shadow-sm animate-fade-up">
        <div className="relative grid gap-8 lg:gap-10 lg:grid-cols-12 lg:items-center">
          <div className="min-w-0 lg:col-span-6 space-y-5 sm:space-y-6">
            <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 min-w-0">
              <div className="inline-flex max-w-full items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 dark:bg-[#171d1a] dark:border-[#2a3430] px-3 py-1.5">
                <img src={logoImg} alt="DermaScan AI Logo" className="h-6 w-6 shrink-0 rounded-md" />
                <span className="text-sm font-bold tracking-tight text-navy-900 whitespace-nowrap" dir="ltr">
                  DermaScan <span className="text-medical-700">AI</span>
                </span>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 dark:bg-[#171d1a] dark:border-[#2a3430] px-3 py-1 text-[11px] font-semibold text-slate-700 tracking-wide">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-700 shrink-0" />
                100 Skin Conditions • Private Screening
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
              <h1 className="text-3xl sm:text-5xl lg:text-[48px] font-bold tracking-[-0.025em] text-navy-900 leading-[1.1] break-words">
                {t('home.heroHeadingPart1')}{' '}
                <span className="text-medical-700 dark:text-emerald-400">
                  {t('home.heroHeadingPart2')}
                </span>
              </h1>
              <p className="text-sm sm:text-lg font-medium text-slate-700 dark:text-slate-200 leading-snug break-words">
                {t('home.heroSubtitle')}
              </p>
              <p className="text-xs sm:text-sm leading-relaxed text-slate-600 break-words max-w-xl">
                {t('home.heroDesc')}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link
                to="/analyze"
                className="btn-primary max-w-full px-6 py-3 text-sm sm:text-base font-semibold text-center"
              >
                <ScanSearch className="h-4.5 w-4.5 shrink-0" />
                <span className="break-words">{t('home.ctaStart')}</span>
                <ArrowRight className="h-4 w-4 shrink-0 rtl:rotate-180" />
              </Link>
              <Link
                to="/knowledge"
                className="btn-secondary max-w-full px-5 py-3 text-sm sm:text-base font-semibold text-center"
              >
                <BookOpen className="h-4 w-4 shrink-0 text-medical-700" />
                <span className="break-words">Skin Disease Library</span>
              </Link>
              <a
                href="#how-it-works"
                className="inline-flex items-center gap-1 px-2 py-2 text-xs sm:text-sm font-semibold text-medical-700 hover:text-navy-900"
              >
                <span>{t('home.ctaHowItWorks')}</span>
                <ChevronRight className="h-4 w-4 shrink-0 rtl:rotate-180" />
              </a>
            </div>

            {/* Static Clinical Scale Strip */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2">
              {[
                { val: '100', lbl: 'Clinical Guides' },
                { val: '14', lbl: 'Native Languages' },
                { val: '0', lbl: 'Photos Stored' },
                { val: '82.0%', lbl: 'HAM10000 Verified' },
              ].map((m) => (
                <div
                  key={m.lbl}
                  className="rounded-xl border border-slate-200/90 bg-slate-50/70 dark:bg-[#161c19] dark:border-[#242e2a] px-3 py-2.5"
                >
                  <p className="text-lg sm:text-xl font-bold text-navy-900 leading-none tabular-nums">
                    {m.val}
                  </p>
                  <p className="mt-1 text-[10.5px] font-medium text-slate-600 truncate">{m.lbl}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="min-w-0 lg:col-span-6">
            <HeroMedicalIllustration health={health} />
          </div>
        </div>
      </section>

      {/* 1.5 CALM STATIC 14-LANGUAGE SCRIPT STRIP */}
      <section
        aria-label="Supported Languages"
        className="rounded-2xl border border-slate-200/90 bg-white dark:bg-[#111513] dark:border-[#242e2a] px-4 py-3.5 sm:px-5 shadow-sm"
      >
        <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 sm:gap-4">
          <span className="inline-flex shrink-0 items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            <Globe className="h-3.5 w-3.5 text-medical-700 shrink-0" />
            Available in 14 languages
          </span>
          <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5">
            {LANGUAGE_SCRIPTS.map((langName) => (
              <span
                key={langName}
                className="text-xs sm:text-[13px] font-medium text-navy-900 whitespace-nowrap"
              >
                {langName}
              </span>
            ))}
          </div>
        </div>
      </section>

      {/* Live 3-State Hybrid Status Bar */}
      <OfflineIndicator
        health={health}
        isBrowserOnline={isBrowserOnline}
        pendingSyncCount={pendingSyncCount}
      />

      {/* 1.8 CLINICAL CAPABILITIES BENTO GRID */}
      <section className="space-y-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1.5 max-w-2xl">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 dark:bg-[#171d1a] dark:border-[#2a3430] px-3 py-1 text-xs font-semibold text-slate-700">
              Clinical Screening &amp; Tracking
            </span>
            <h2 className="text-2xl sm:text-3xl font-bold tracking-[-0.02em] text-navy-900">
              Designed for clear, private skin checks
            </h2>
          </div>
          <Link to="/analyze" className="btn-primary text-xs px-4 py-2.5">
            <ScanSearch className="h-4 w-4" />
            Try Live Screening
          </Link>
        </div>

        <div className="grid gap-4 md:grid-cols-6">
          {/* Card 1: Wide — Dual-Mode Screening + Cultural-Marking Guard */}
          <Link
            to="/analyze"
            className="bento-spotlight med-card md:col-span-4 p-6 sm:p-7 flex flex-col justify-between gap-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-navy-900 dark:bg-[#181f1c] dark:border-[#2a3430]">
                <ShieldCheck className="h-5 w-5 text-medical-700" />
              </div>
              <span className="rounded-full bg-emerald-50 border border-emerald-200 px-3 py-1 text-[11px] font-semibold text-emerald-900">
                Cultural-Marking Guard Active
              </span>
            </div>
            <div className="space-y-2">
              <h3 className="text-lg sm:text-xl font-bold tracking-tight text-navy-900">
                Dual-Mode Skin Screening With False-Alert Protection
              </h3>
              <p className="text-xs sm:text-sm leading-relaxed text-slate-600 max-w-2xl">
                Combines 65 Clinical + 7 HAM10000 EfficientNet-B0 checkpoints, Stage-1 Normal-Skin consensus,
                and vision verification — automatically recognizing harmless cultural/surface markings
                (chandanam, tilak, vibhuti, kumkum, haldi) so healthy skin never triggers alarming alerts.
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-medical-700">
              Start a 6 mm Guided Scan
              <ArrowRight className="h-4 w-4 rtl:rotate-180" />
            </span>
          </Link>

          {/* Card 2: Tall — Zero-Retention Body Map */}
          <Link
            to="/history?tab=bodymap"
            className="bento-spotlight med-card md:col-span-2 md:row-span-2 p-6 flex flex-col justify-between gap-5"
          >
            <div className="space-y-4">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-800 dark:bg-[#16231d] dark:border-[#263f34]">
                <MapPin className="h-5 w-5" />
              </div>
              <div className="space-y-2">
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[10.5px] font-semibold text-slate-700">
                  Zero-Retention Privacy
                </span>
                <h3 className="text-lg font-bold tracking-tight text-navy-900">
                  Interactive Body Map &amp; Evolution Tracker
                </h3>
                <p className="text-xs sm:text-sm leading-relaxed text-slate-600">
                  Pin front or back body coordinates, track ABCDE flags, diameter (mm), and 14-day recheck
                  reminders over time — with zero raw skin photos ever stored on any server.
                </p>
              </div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50/80 dark:bg-[#171d1a] dark:border-[#26302c] p-3.5 space-y-2 text-[11px] font-medium text-navy-900">
              <div className="flex items-center justify-between">
                <span className="text-slate-600">Stored Raw Photos</span>
                <span className="font-bold text-emerald-700 tabular-nums">0 MB</span>
              </div>
              <div className="flex items-center justify-between border-t border-slate-200/70 pt-2">
                <span className="text-slate-600">ABCDE Pin Tracking</span>
                <span className="font-bold text-navy-900">Front &amp; Back</span>
              </div>
            </div>
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-medical-700">
              Open Body Map
              <ArrowRight className="h-4 w-4 rtl:rotate-180" />
            </span>
          </Link>

          {/* Card 3: 100-Condition Clinical Encyclopedia */}
          <Link
            to="/knowledge"
            className="bento-spotlight med-card md:col-span-2 p-6 flex flex-col justify-between gap-4"
          >
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-medical-700 dark:bg-[#181f1c] dark:border-[#2a3430]">
              <BookOpen className="h-5 w-5" />
            </div>
            <div className="space-y-1.5">
              <h3 className="text-base sm:text-lg font-bold text-navy-900">
                Skin Disease Encyclopedia
              </h3>
              <p className="text-xs leading-relaxed text-slate-600">
                Searchable library with ICD-10-CM codes, symptoms, doctor tests, differentials,
                and live NIH / MedlinePlus clinical updates.
              </p>
            </div>
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-medical-700">
              Browse Encyclopedia
              <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" />
            </span>
          </Link>

          {/* Card 4: Voice-First 14-Language Assistant */}
          <Link
            to="/assistant"
            className="bento-spotlight med-card md:col-span-2 p-6 flex flex-col justify-between gap-4"
          >
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-medical-700 dark:bg-[#181f1c] dark:border-[#2a3430]">
              <Mic className="h-5 w-5" />
            </div>
            <div className="space-y-1.5">
              <h3 className="text-base sm:text-lg font-bold text-navy-900">
                DermaScan Chitti — Voice &amp; Document Assistant
              </h3>
              <p className="text-xs leading-relaxed text-slate-600">
                Speak, type, or upload photos, PDFs &amp; documents in English + 13 Indian languages with
                read-aloud replies grounded in all 100 clinical profiles.
              </p>
            </div>
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-medical-700">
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
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-medical-700 dark:bg-[#181f1c] dark:border-[#2a3430]">
                <FileCheck2 className="h-5 w-5" />
              </div>
              <div className="space-y-1">
                <h3 className="text-base sm:text-lg font-bold text-navy-900">
                  Doctor-Ready SBAR Visit Summaries &amp; Multilingual PDF Reports
                </h3>
                <p className="text-xs sm:text-sm text-slate-600">
                  Every scan generates a structured S·B·A·R brief, 5 questions for your dermatologist,
                  differential diagnoses, and a clean paginated PDF in 14 languages.
                </p>
              </div>
            </div>
            <span className="btn-secondary shrink-0 text-xs font-semibold">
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
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-medical-700 dark:bg-[#181f1c] dark:border-[#2a3430]">
                <Eye className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-navy-900">{t('home.pillar1Title')}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">{t('home.pillar1Desc')}</p>
              </div>
            </div>

            <div className="med-card-hover p-5 flex items-start gap-3.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-medical-700 dark:bg-[#181f1c] dark:border-[#2a3430]">
                <Cpu className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-navy-900">{t('home.pillar2Title')}</h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">{t('home.pillar2Desc')}</p>
              </div>
            </div>

            <div className="med-card-hover p-5 flex items-start gap-3.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-700 dark:bg-[#16231d] dark:border-[#263f34]">
                <Cloud className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-navy-900">{t('home.pillar3Title')}</h3>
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
                className="med-card-hover p-6 space-y-3"
              >
                <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-medical-700 dark:bg-[#181f1c] dark:border-[#2a3430]">
                  <Icon className="h-5 w-5" />
                </div>
                <h3 className="text-base font-bold text-navy-900">{feat.title}</h3>
                <p className="text-xs sm:text-sm leading-relaxed text-slate-600">{feat.desc}</p>
              </div>
            );
          })}
        </div>
      </section>

      {/* 4. HOW DERMASCAN AI WORKS (INTERACTIVE 6-STEP JOURNEY) */}
      <section
        id="how-it-works"
        className="scroll-mt-24 rounded-3xl border border-slate-200/90 bg-white dark:bg-[#111513] dark:border-[#242e2a] p-6 sm:p-8 shadow-sm space-y-6"
      >
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1.5">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-100 dark:bg-[#181f1c] dark:border-[#2a3430] px-3 py-1 text-xs font-semibold text-slate-700">
              {t('home.howTag')}
            </span>
            <h2 className="text-2xl sm:text-3xl font-bold tracking-tight text-navy-900">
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
                className={`step-journey-card relative text-start rounded-2xl border p-5 transition-colors duration-150 ${
                  isSelected
                    ? 'border-navy-900 bg-navy-900 text-white shadow-sm dark:border-[#2e6b54] dark:bg-[#14251f] dark:text-[#eceeed]'
                    : 'border-slate-200 bg-slate-50/80 text-navy-900 hover:border-slate-300 hover:bg-slate-100/70 dark:border-[#26302c] dark:bg-[#151a18] dark:text-[#eceeed] dark:hover:border-[#36443e] dark:hover:bg-[#1b221f]'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`rounded-md px-2 py-0.5 text-[10px] font-bold tracking-wider ${
                      isSelected
                        ? 'bg-white/15 text-white dark:bg-[#1d3a2f] dark:text-[#7ee2b8]'
                        : 'bg-slate-200 text-slate-700 dark:bg-[#222a27] dark:text-[#b4c2bc]'
                    }`}
                  >
                    {item.step}
                  </span>
                  <div
                    className={`flex h-9 w-9 items-center justify-center rounded-xl ${
                      isSelected
                        ? 'bg-white/15 text-white dark:bg-[#1d3a2f] dark:text-[#7ee2b8]'
                        : 'bg-white border border-slate-200 text-navy-900 dark:bg-[#101412] dark:border-[#2a3430] dark:text-[#eceeed]'
                    }`}
                  >
                    <Icon className="h-4.5 w-4.5" />
                  </div>
                </div>

                <h3
                  className={`mt-3 text-sm font-bold ${
                    isSelected
                      ? 'text-white dark:text-[#eceeed]'
                      : 'text-navy-900 dark:text-[#eceeed]'
                  }`}
                >
                  {item.title}
                </h3>
                <p
                  className={`mt-1 text-xs leading-relaxed ${
                    isSelected
                      ? 'text-slate-200 dark:text-[#c2d1cb]'
                      : 'text-slate-600 dark:text-[#a2b0aa]'
                  }`}
                >
                  {item.shortDesc}
                </p>

                {idx < steps.length - 1 && (
                  <span
                    className={`mt-3 inline-flex items-center gap-1 text-[10px] font-semibold ${
                      isSelected
                        ? 'text-slate-200 dark:text-[#7ee2b8]'
                        : 'text-medical-700 dark:text-[#5ec49e]'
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
        <div className="rounded-2xl border border-slate-200 bg-slate-50 dark:bg-[#121715] dark:border-[#242e2a] p-6 sm:p-8 flex flex-wrap items-center justify-between gap-5">
          <div className="space-y-1.5 max-w-xl">
            <h2 className="text-xl sm:text-2xl font-bold text-navy-900">{t('home.ctaTitle')}</h2>
            <p className="text-xs sm:text-sm text-slate-600">{t('home.ctaDesc')}</p>
          </div>
          <div className="flex flex-wrap gap-3">
            <Link
              to="/analyze"
              className="btn-primary px-5 py-3 text-sm font-semibold"
            >
              <ScanSearch className="h-4.5 w-4.5" />
              {t('home.ctaStart')}
            </Link>
            <Link
              to="/knowledge"
              className="btn-secondary px-4 py-3 text-sm font-semibold"
            >
              <BookOpen className="h-4 w-4 text-medical-700" />
              Skin Disease Library
            </Link>
            <Link
              to="/about"
              className="btn-secondary px-4 py-3 text-sm font-semibold"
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
