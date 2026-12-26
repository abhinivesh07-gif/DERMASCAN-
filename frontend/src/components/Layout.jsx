import React, { useState } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Home,
  LayoutDashboard,
  ScanSearch,
  History,
  Info,
  Menu,
  X,
  Lock,
  Bot,
  UserCircle2,
  BookOpen,
  Sun,
  Moon,
  Download,
} from 'lucide-react';
import logoImg from '../assets/logo.png';
import OfflineIndicator from './OfflineIndicator';
import LanguageSelector from './LanguageSelector';
import AppInstallBanner, { useAppInstall } from './AppInstallBanner';

export default function Layout({
  children,
  health,
  isBrowserOnline,
  pendingSyncCount = 0,
  currentUser,
}) {
  const { t } = useTranslation();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const installState = useAppInstall();
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem('dermascan_theme') === 'light' ? 'light' : 'dark';
    } catch {
      return 'dark';
    }
  });

  const toggleTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    try {
      localStorage.setItem('dermascan_theme', next);
    } catch {
      // ignore storage restriction
    }
    const root = document.documentElement;
    if (next === 'dark') {
      root.classList.add('dark');
      root.setAttribute('data-theme', 'dark');
    } else {
      root.classList.remove('dark');
      root.setAttribute('data-theme', 'light');
    }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute('content', next === 'dark' ? '#060b16' : '#0b2545');
    }
  };

  const navItems = [
    { to: '/', label: t('nav.home'), icon: Home, end: true },
    { to: '/dashboard', label: t('nav.dashboard'), icon: LayoutDashboard },
    { to: '/analyze', label: t('nav.analyze'), icon: ScanSearch },
    { to: '/knowledge', label: t('nav.knowledge'), icon: BookOpen },
    { to: '/assistant', label: t('nav.assistant'), icon: Bot },
    { to: '/history', label: t('nav.history'), icon: History },
    { to: '/about', label: t('nav.about'), icon: Info },
  ];

  const mobileDockItems = [
    { to: '/', label: t('nav.home'), icon: Home, end: true },
    { to: '/analyze', label: t('nav.analyze'), icon: ScanSearch },
    { to: '/assistant', label: t('nav.assistant'), icon: Bot },
    { to: '/history', label: t('nav.history'), icon: History },
    { to: '/auth', label: t('nav.account'), icon: UserCircle2 },
  ];

  return (
    <div className="min-h-[100dvh] w-full max-w-full flex flex-col app-shell-bg overflow-x-clip">
      {/* Website "Download DermaScan App" Banner (auto-hidden when opened inside installed standalone app) */}
      <AppInstallBanner installState={installState} />

      {/* Top Navigation Header — fixed uniform height & safe-area fit across all phone models */}
      <header className="sticky top-0 z-40 border-b border-slate-200/90 bg-white/95 backdrop-blur app-header pt-[env(safe-area-inset-top)]">
        <div className="mx-auto flex h-[60px] sm:h-[66px] max-w-[1560px] items-center justify-between gap-1.5 sm:gap-2 px-2.5 sm:px-5 pl-[max(0.625rem,env(safe-area-inset-left))] pr-[max(0.625rem,env(safe-area-inset-right))]">
          {/* Start Zone: Brand Logo + Name */}
          <Link to="/" className="flex items-center gap-1.5 sm:gap-2 shrink-0 min-w-0 group">
            <img
              src={logoImg}
              alt="DermaScan AI"
              className="h-8 w-8 sm:h-9 sm:w-9 shrink-0 rounded-xl shadow-md ring-1 ring-cyan-400/30"
            />
            <div className="min-w-0 leading-tight">
              <div className="flex items-center gap-1 sm:gap-1.5" dir="ltr">
                <span className="text-[14px] sm:text-[15px] font-extrabold tracking-tight text-navy-900 whitespace-nowrap">
                  DermaScan
                </span>
                <span className="rounded-md bg-medical-100 px-1.5 py-0.5 text-[10px] sm:text-[10.5px] font-extrabold text-medical-700 leading-none">
                  AI
                </span>
              </div>
            </div>
          </Link>

          {/* Center Zone: Desktop Navigation (switches cleanly at xl=1280px so wide Indic labels never wrap or collide) */}
          <nav
            className="hidden xl:flex flex-1 min-w-0 overflow-hidden items-center justify-center gap-0.5 px-1"
            aria-label="Main Navigation"
          >
            {navItems.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `header-nav-link ${
                    isActive
                      ? 'bg-navy-900 text-white shadow-sm'
                      : 'text-slate-600 hover:bg-medical-50 hover:text-navy-900'
                  }`
                }
              >
                <Icon className="header-nav-icon h-3.5 w-3.5 shrink-0" />
                <span>{label}</span>
              </NavLink>
            ))}
          </nav>

          {/* End Zone: Theme Toggle + Language Selector + Online Status Pill + Account + Drawer Toggle */}
          <div className="flex items-center justify-end gap-1 sm:gap-1.5 shrink-0">
            <button
              type="button"
              onClick={toggleTheme}
              title={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
              aria-label={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-navy-900 hover:border-medical-300 hover:bg-medical-50 transition-colors"
            >
              {theme === 'dark' ? (
                <Sun className="h-4 w-4 text-amber-300" />
              ) : (
                <Moon className="h-4 w-4 text-medical-600" />
              )}
            </button>

            <LanguageSelector compact />

            <Link
              to="/dashboard"
              className="hidden sm:inline-flex shrink-0"
              title={t('dashboard.hybrid.title')}
            >
              <OfflineIndicator
                health={health}
                isBrowserOnline={isBrowserOnline}
                pendingSyncCount={pendingSyncCount}
                compact
                headerPill
              />
            </Link>

            <Link
              to="/auth"
              className="hidden md:inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-2.5 text-xs font-bold leading-normal text-navy-900 hover:border-medical-300 hover:bg-medical-50 transition-colors whitespace-nowrap"
              title={t('nav.account')}
            >
              <UserCircle2 className="h-4 w-4 text-medical-600 shrink-0" />
              <span className="max-w-[76px] truncate">
                {currentUser && currentUser.username !== 'local_user'
                  ? currentUser.username
                  : t('nav.account')}
              </span>
            </Link>

            <button
              type="button"
              onClick={() => setMobileOpen((o) => !o)}
              className="inline-flex xl:hidden h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-slate-200 bg-white text-navy-900 hover:bg-slate-100"
              aria-label="Toggle Menu"
              aria-expanded={mobileOpen}
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {/* Tablet / Mobile Navigation Drawer (spring-animated below 1280px) */}
        <AnimatePresence>
          {mobileOpen && (
            <motion.div
              initial={{ opacity: 0, y: -12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -10 }}
              transition={{ type: 'spring', stiffness: 380, damping: 30 }}
              className="border-t border-slate-200 bg-white px-4 py-3.5 xl:hidden space-y-3 shadow-lg"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-slate-100">
                <OfflineIndicator
                  health={health}
                  isBrowserOnline={isBrowserOnline}
                  pendingSyncCount={pendingSyncCount}
                  compact
                />
                <LanguageSelector />
              </div>
              <nav className="grid gap-1.5 sm:grid-cols-2">
                {navItems.map(({ to, label, icon: Icon, end }) => (
                  <NavLink
                    key={to}
                    to={to}
                    end={end}
                    onClick={() => setMobileOpen(false)}
                    className={({ isActive }) =>
                      `flex min-h-[44px] items-center gap-2.5 rounded-xl px-3.5 py-2 text-sm font-semibold leading-normal ${
                        isActive
                          ? 'bg-navy-900 text-white'
                          : 'text-slate-700 hover:bg-medical-50'
                      }`
                    }
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="truncate">{label}</span>
                  </NavLink>
                ))}
                <NavLink
                  to="/auth"
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    `flex min-h-[44px] items-center gap-2.5 rounded-xl px-3.5 py-2 text-sm font-semibold leading-normal ${
                      isActive
                        ? 'bg-navy-900 text-white'
                        : 'text-slate-700 hover:bg-medical-50'
                    }`
                  }
                >
                  <UserCircle2 className="h-4 w-4 shrink-0" />
                  <span className="truncate">
                    {currentUser && currentUser.username !== 'local_user'
                      ? `${t('nav.account')} (${currentUser.username})`
                      : t('nav.signInRegister')}
                  </span>
                </NavLink>
                {!installState.isStandalone && (
                  <button
                    type="button"
                    onClick={() => {
                      setMobileOpen(false);
                      installState.triggerInstall();
                    }}
                    className="flex min-h-[44px] items-center gap-2.5 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-sm font-semibold leading-normal text-navy-900 hover:bg-slate-100"
                  >
                    <Download className="h-4 w-4 shrink-0 text-emerald-700" />
                    <span className="truncate">{t('install.bannerTitle')}</span>
                  </button>
                )}
              </nav>
            </motion.div>
          )}
        </AnimatePresence>
      </header>

      {/* Main Content */}
      <main className="mx-auto w-full max-w-7xl flex-1 py-5 sm:py-6 pl-[max(0.875rem,env(safe-area-inset-left))] pr-[max(0.875rem,env(safe-area-inset-right))] pb-[calc(5.5rem+env(safe-area-inset-bottom))] md:pb-8 sm:px-6 lg:px-8">
        {children}
      </main>

      {/* Persistent Clinical Footer */}
      <footer className="mt-10 border-t border-slate-200 bg-white pb-20 md:pb-0">
        <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-5 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <div className="flex items-center gap-2 text-xs text-slate-600 leading-relaxed">
            <Lock className="h-3.5 w-3.5 text-medical-600 shrink-0" />
            <span>
              <strong>{t('nav.footerPrivacyLabel')}</strong> {t('nav.footerPrivacyText')}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
            <NavLink to="/privacy" className="font-semibold text-medical-700 hover:underline">
              {t('nav.privacyPolicy')}
            </NavLink>
            <span>•</span>
            <p>{t('nav.footerTitle')}</p>
          </div>
        </div>
      </footer>

      {/* Authentic Native-Style Touch Bottom Dock (Mobile / Touch viewports < md) */}
      <nav
        aria-label="Mobile Quick Navigation"
        className="mobile-touch-dock fixed inset-x-0 bottom-0 z-40 border-t border-slate-200/80 bg-white/90 backdrop-blur-xl md:hidden no-print"
      >
        <div className="mx-auto grid max-w-lg grid-cols-5 gap-1 px-2 pt-1.5 pb-[max(0.5rem,env(safe-area-inset-bottom))]">
          {mobileDockItems.map(({ to, label, icon: Icon, end }) => {
            const isActive = end
              ? location.pathname === to
              : location.pathname.startsWith(to);
            return (
              <NavLink
                key={to}
                to={to}
                end={end}
                onClick={() => setMobileOpen(false)}
                className={`relative flex min-h-[48px] flex-col items-center justify-center gap-0.5 rounded-2xl px-1 py-1 text-[10.5px] font-bold transition-colors ${
                  isActive
                    ? 'text-medical-700 dark:text-cyan-300'
                    : 'text-slate-500 hover:text-navy-900'
                }`}
              >
                {isActive && (
                  <motion.span
                    layoutId="mobileDockActivePill"
                    transition={{ type: 'spring', stiffness: 460, damping: 32 }}
                    className="absolute inset-0 rounded-2xl bg-medical-100/80 dark:bg-cyan-500/15 ring-1 ring-medical-300/60 dark:ring-cyan-400/30"
                  />
                )}
                <Icon className="relative z-10 h-5 w-5 shrink-0" />
                <span className="relative z-10 max-w-full truncate leading-tight">
                  {label}
                </span>
              </NavLink>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
