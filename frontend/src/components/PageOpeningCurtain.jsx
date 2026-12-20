import React from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { useTranslation } from 'react-i18next';
import {
  Home,
  LayoutDashboard,
  ScanSearch,
  BookOpen,
  Bot,
  History,
  Info,
  UserCircle2,
  FileText,
  Cpu,
  ShieldCheck,
} from 'lucide-react';
import logoImg from '../assets/logo.png';

function getRouteMeta(pathname, t) {
  if (pathname === '/' || pathname === '') {
    return {
      title: t('nav.home') || 'Home',
      subtitle: 'DermaScan AI Clinical Platform',
      icon: Home,
      accent: 'from-sky-400 via-cyan-400 to-teal-300',
      glow: 'rgba(56, 189, 248, 0.32)',
    };
  }
  if (pathname.startsWith('/knowledge')) {
    return {
      title: t('nav.knowledge') || 'Knowledge',
      subtitle: 'Dermatology Reference & Clinical Encyclopedia',
      icon: BookOpen,
      accent: 'from-cyan-400 via-sky-400 to-indigo-400',
      glow: 'rgba(14, 165, 233, 0.34)',
    };
  }
  if (pathname.startsWith('/analyze')) {
    return {
      title: t('nav.analyze') || 'Analyze',
      subtitle: 'AI Vision Skin Screening Studio',
      icon: ScanSearch,
      accent: 'from-cyan-300 via-teal-400 to-sky-500',
      glow: 'rgba(6, 182, 212, 0.36)',
    };
  }
  if (pathname.startsWith('/dashboard')) {
    return {
      title: t('nav.dashboard') || 'Dashboard',
      subtitle: 'Clinical Overview & Online Sync',
      icon: LayoutDashboard,
      accent: 'from-sky-400 via-blue-400 to-cyan-300',
      glow: 'rgba(56, 189, 248, 0.32)',
    };
  }
  if (pathname.startsWith('/assistant')) {
    return {
      title: t('nav.assistant') || 'AI Assistant',
      subtitle: 'Dermatology Triage & Skin Care Advisor',
      icon: Bot,
      accent: 'from-teal-300 via-cyan-400 to-sky-400',
      glow: 'rgba(20, 184, 166, 0.34)',
    };
  }
  if (pathname.startsWith('/history')) {
    return {
      title: t('nav.history') || 'History',
      subtitle: 'Saved Screening Timeline & Reports',
      icon: History,
      accent: 'from-sky-400 via-cyan-300 to-emerald-300',
      glow: 'rgba(14, 165, 233, 0.32)',
    };
  }
  if (pathname.startsWith('/auth')) {
    return {
      title: t('nav.account') || 'Account',
      subtitle: 'Secure Email OTP & Profile Workspace',
      icon: UserCircle2,
      accent: 'from-cyan-400 via-sky-400 to-blue-400',
      glow: 'rgba(56, 189, 248, 0.32)',
    };
  }
  if (pathname.startsWith('/results')) {
    return {
      title: 'Clinical Report',
      subtitle: 'Grad-CAM Attention & Triage Summary',
      icon: FileText,
      accent: 'from-emerald-300 via-cyan-400 to-sky-400',
      glow: 'rgba(16, 185, 129, 0.32)',
    };
  }
  if (pathname.startsWith('/mlops')) {
    return {
      title: 'MLOps Console',
      subtitle: 'AI Model Telemetry & Evaluation',
      icon: Cpu,
      accent: 'from-indigo-400 via-sky-400 to-cyan-300',
      glow: 'rgba(99, 102, 241, 0.32)',
    };
  }
  if (pathname.startsWith('/about')) {
    return {
      title: t('nav.about') || 'About',
      subtitle: 'Clinical Architecture & Safety Framework',
      icon: Info,
      accent: 'from-sky-400 via-cyan-400 to-teal-300',
      glow: 'rgba(56, 189, 248, 0.3)',
    };
  }
  return {
    title: 'DermaScan AI',
    subtitle: 'Loading Clinical View',
    icon: ShieldCheck,
    accent: 'from-sky-400 via-cyan-400 to-teal-300',
    glow: 'rgba(56, 189, 248, 0.32)',
  };
}

/**
 * Full-screen cinematic biometric-scanner opening visual played when navigating
 * between sections of DermaScan AI (e.g., Knowledge, Analyze, Assistant, etc.).
 */
export default function PageOpeningCurtain({ visible, pathname }) {
  const { t } = useTranslation();
  const meta = getRouteMeta(pathname, t);
  const Icon = meta.icon;

  return (
    <AnimatePresence>
      {visible && (
        <motion.div
          key={`curtain-${pathname}`}
          role="status"
          aria-live="polite"
          aria-label={`Opening ${meta.title}`}
          data-page-opening-curtain="true"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0, scale: 1.035 }}
          transition={{ duration: 0.38, ease: [0.22, 1, 0.36, 1] }}
          className="page-opening-curtain fixed inset-0 z-[70] flex items-center justify-center px-6 pointer-events-none select-none no-print"
        >
          {/* Ambient radial glow */}
          <motion.div
            initial={{ scale: 0.65, opacity: 0 }}
            animate={{ scale: 1.18, opacity: 1 }}
            exit={{ scale: 1.38, opacity: 0 }}
            transition={{ duration: 0.95, ease: [0.16, 1, 0.3, 1] }}
            className="pointer-events-none absolute h-80 w-80 rounded-full blur-3xl"
            style={{
              background: `radial-gradient(circle, ${meta.glow} 0%, transparent 70%)`,
            }}
          />

          {/* Center Biometric Scanner Opening Card */}
          <motion.div
            initial={{ opacity: 0, scale: 0.88, y: 20 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 1.04, y: -14 }}
            transition={{ duration: 0.48, ease: [0.22, 1, 0.36, 1] }}
            className="relative flex flex-col items-center text-center max-w-sm w-full"
          >
            {/* Diagnostic Scanner Reticle + Expanding Pulse Rings */}
            <div className="relative flex h-28 w-28 items-center justify-center mb-5">
              {/* Outer expanding pulse ring */}
              <motion.span
                initial={{ scale: 0.72, opacity: 0.8 }}
                animate={{ scale: 1.55, opacity: 0 }}
                transition={{ duration: 1.15, ease: [0.16, 1, 0.3, 1] }}
                className="absolute inset-0 rounded-[30px] border border-cyan-400/70"
              />

              {/* Rotating subtle dashed telemetry ring */}
              <motion.span
                initial={{ rotate: -25, scale: 0.85, opacity: 0 }}
                animate={{ rotate: 65, scale: 1.14, opacity: 0.68 }}
                transition={{ duration: 1.25, ease: [0.22, 1, 0.36, 1] }}
                className="absolute -inset-2 rounded-full border border-dashed border-sky-400/45"
              />

              {/* Four scanner corner brackets */}
              <motion.div
                initial={{ scale: 1.24, opacity: 0 }}
                animate={{ scale: 1, opacity: 1 }}
                transition={{ duration: 0.52, ease: [0.22, 1, 0.36, 1] }}
                className="absolute inset-0"
              >
                <span className="absolute top-0 start-0 h-5 w-5 rounded-tl-xl border-t-[2.5px] border-s-[2.5px] border-cyan-400" />
                <span className="absolute top-0 end-0 h-5 w-5 rounded-tr-xl border-t-[2.5px] border-e-[2.5px] border-cyan-400" />
                <span className="absolute bottom-0 start-0 h-5 w-5 rounded-bl-xl border-b-[2.5px] border-s-[2.5px] border-cyan-400" />
                <span className="absolute bottom-0 end-0 h-5 w-5 rounded-br-xl border-b-[2.5px] border-e-[2.5px] border-cyan-400" />
              </motion.div>

              {/* Frosted obsidian / ice glass lens medallion */}
              <div className="page-opening-medallion relative flex h-20 w-20 items-center justify-center overflow-hidden rounded-2xl shadow-2xl">
                {/* Sweeping horizontal laser scan line */}
                <motion.div
                  initial={{ y: '-140%', opacity: 0.9 }}
                  animate={{ y: '185%', opacity: 0.9 }}
                  transition={{ duration: 1.05, ease: 'easeInOut' }}
                  className="pointer-events-none absolute inset-x-0 h-6 bg-gradient-to-b from-transparent via-cyan-300/45 to-transparent"
                />
                <motion.div
                  initial={{ scale: 0.72, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  transition={{
                    delay: 0.14,
                    duration: 0.42,
                    ease: [0.22, 1, 0.36, 1],
                  }}
                >
                  <Icon className="h-9 w-9 text-cyan-400 drop-shadow-[0_0_14px_rgba(56,189,248,0.6)]" />
                </motion.div>
              </div>
            </div>

            {/* Brand micro-pill */}
            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.12, duration: 0.38, ease: [0.22, 1, 0.36, 1] }}
              className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-cyan-400/30 bg-cyan-500/10 px-3 py-1"
            >
              <img
                src={logoImg}
                alt=""
                className="h-4 w-4 rounded-[5px] ring-1 ring-cyan-400/40"
              />
              <span
                className="text-[10.5px] font-bold tracking-[0.14em] uppercase text-cyan-400"
                dir="ltr"
              >
                DermaScan AI
              </span>
            </motion.div>

            {/* Destination Page Title */}
            <motion.h2
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.18, duration: 0.44, ease: [0.22, 1, 0.36, 1] }}
              className="page-opening-title text-2xl sm:text-3xl font-black tracking-tight"
            >
              {meta.title}
            </motion.h2>

            {/* Subtitle */}
            <motion.p
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.26, duration: 0.44, ease: [0.22, 1, 0.36, 1] }}
              className="page-opening-subtitle mt-1 text-xs sm:text-sm font-medium"
            >
              {meta.subtitle}
            </motion.p>

            {/* Smooth Glowing Opening Progress Bar */}
            <div className="mt-5 h-1.5 w-52 overflow-hidden rounded-full bg-slate-500/20">
              <motion.div
                initial={{ scaleX: 0 }}
                animate={{ scaleX: 1 }}
                transition={{ duration: 1.08, ease: [0.25, 0.85, 0.35, 1] }}
                className={`h-full w-full origin-left rounded-full bg-gradient-to-r ${meta.accent} shadow-[0_0_12px_rgba(56,189,248,0.8)]`}
              />
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
