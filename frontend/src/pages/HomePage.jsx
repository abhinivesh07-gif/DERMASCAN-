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
      {/* 1. PREMIUM HERO SECTION */}
      <section className="relative overflow-hidden rounded-[28px] border border-medical-200/80 bg-gradient-to-br from-white via-medical-50/75 to-[#dbeeff] dark:from-[#0a1428] dark:via-[#0d1c38] dark:to-[#082640] p-5 sm:p-10 lg:p-12 shadow-card animate-fade-up">
        <div className="pointer-events-none absolute -top-24 -end-24 h-72 w-72 rounded-full bg-cyan-300/20 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 -start-24 h-72 w-72 rounded-full bg-medical-400/15 blur-3xl" />

        <div className="relative grid gap-8 lg:gap-10 lg:grid-cols-12 lg:items-center">
          <div className="min-w-0 lg:col-span-6 space-y-5 sm:space-y-6">
            <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 min-w-0">
              <div className="inline-flex max-w-full items-center gap-2 rounded-2xl border border-slate-200/90 bg-white/90 px-3 py-2 shadow-sm">
                <img src={logoImg} alt="DermaScan AI Logo" className="h-7 w-7 shrink-0 rounded-lg shadow-sm ring-1 ring-cyan-400/30" />
                <span className="text-sm font-extrabold tracking-tight text-navy-900 whitespace-nowrap" dir="ltr">
                  DermaScan <span className="text-medical-600">AI</span>
                </span>
              </div>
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
              <h1 className="text-2xl sm:text-4xl lg:text-[42px] font-black tracking-tight text-navy-900 leading-[1.2] break-words">
                {t('home.heroHeadingPart1')}{' '}
                <span className="bg-gradient-to-r from-navy-900 via-medical-600 to-cyan-500 dark:from-cyan-300 dark:via-sky-400 dark:to-teal-300 bg-clip-text text-transparent">
                  {t('home.heroHeadingPart2')}
                </span>
              </h1>
              <p className="text-sm sm:text-lg font-semibold text-navy-800/90 dark:text-sky-100 leading-snug break-words">
                {t('home.heroSubtitle')}
              </p>
              <p className="text-xs sm:text-sm leading-relaxed text-slate-600 break-words">
                {t('home.heroDesc')}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {[
                { icon: Cloud, text: t('home.badgeOffline') },
                { icon: Cpu, text: t('home.badgeLocal') },
                { icon: Lock, text: t('home.badgePrivacy') },
                { icon: Globe, text: t('home.badgeLanguages') },
              ].map(({ icon: Icon, text }) => (
                <span
                  key={text}
                  className="glass-panel inline-flex max-w-full items-center gap-1.5 rounded-full border border-medical-200/90 px-3 py-1.5 text-xs font-bold text-navy-900 shadow-sm"
                >
                  <Icon className="h-3.5 w-3.5 shrink-0 text-medical-600" />
                  <span className="truncate">{text}</span>
                </span>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link
                to="/analyze"
                className="btn-primary max-w-full px-5 sm:px-6 py-3 sm:py-3.5 text-xs sm:text-base shadow-md hover:-translate-y-0.5 text-center"
              >
                <ScanSearch className="h-4.5 w-4.5 sm:h-5 sm:w-5 text-cyan-300 shrink-0" />
                <span className="break-words">{t('home.ctaStart')}</span>
                <ArrowRight className="h-4 w-4 shrink-0 rtl:rotate-180" />
              </Link>
              <a
                href="#how-it-works"
                className="btn-secondary max-w-full px-4 sm:px-5 py-3 sm:py-3.5 text-xs sm:text-base hover:-translate-y-0.5 text-center"
              >
                <span className="break-words">{t('home.ctaHowItWorks')}</span>
                <ChevronRight className="h-4 w-4 shrink-0 text-medical-600 rtl:rotate-180" />
              </a>
            </div>
          </div>

          <div className="min-w-0 lg:col-span-6">
            <HeroMedicalIllustration health={health} />
          </div>
        </div>
      </section>

      {/* Live 3-State Hybrid Status Bar */}
      <OfflineIndicator
        health={health}
        isBrowserOnline={isBrowserOnline}
        pendingSyncCount={pendingSyncCount}
      />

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
