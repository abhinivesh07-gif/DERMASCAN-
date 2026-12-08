import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { motion } from 'framer-motion';
import Layout from './components/Layout';
import AuthenticMotionProvider from './components/AuthenticMotionProvider';
import PageOpeningCurtain from './components/PageOpeningCurtain';
import HomePage from './pages/HomePage';
import { authMe, fetchHealth, fetchHybridStatus } from './services/api';

const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const AnalyzePage = lazy(() => import('./pages/AnalyzePage'));
const ResultsPage = lazy(() => import('./pages/ResultsPage'));
const HistoryPage = lazy(() => import('./pages/HistoryPage'));
const AboutPage = lazy(() => import('./pages/AboutPage'));
const AssistantPage = lazy(() => import('./pages/AssistantPage'));
const AuthPage = lazy(() => import('./pages/AuthPage'));
const MlopsPage = lazy(() => import('./pages/MlopsPage'));
const KnowledgePage = lazy(() => import('./pages/KnowledgePage'));

function AnimatedRoutes({
  health,
  isBrowserOnline,
  pendingSyncCount,
  currentUser,
  hybridStatus,
  refreshHybridStatus,
  setCurrentUser,
}) {
  const location = useLocation();
  const [displayedLocation, setDisplayedLocation] = useState(location);
  const [curtainState, setCurtainState] = useState({
    visible: false,
    pathname: location.pathname,
  });
  const prevPathRef = useRef(location.pathname);

  useEffect(() => {
    // Only trigger cinematic opening visual when switching between distinct pages
    if (location.pathname === prevPathRef.current) {
      setDisplayedLocation(location);
      return;
    }

    prevPathRef.current = location.pathname;

    const prefersReducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

    if (prefersReducedMotion) {
      setDisplayedLocation(location);
      return;
    }

    // Phase 1: Immediately show biometric opening visual curtain
    setCurtainState({ visible: true, pathname: location.pathname });

    // Phase 2: Mount the destination page seamlessly behind the frosted curtain
    const swapTimer = window.setTimeout(() => {
      setDisplayedLocation(location);
    }, 280);

    // Phase 3: Dissolve curtain to smoothly reveal the opened page
    const revealTimer = window.setTimeout(() => {
      setCurtainState((prev) => ({ ...prev, visible: false }));
    }, 620);

    return () => {
      window.clearTimeout(swapTimer);
      window.clearTimeout(revealTimer);
    };
  }, [location]);

  return (
    <>
      <PageOpeningCurtain
        visible={curtainState.visible}
        pathname={curtainState.pathname}
      />

      <motion.div
        key={displayedLocation.pathname}
        initial={{ opacity: 0, y: 20, scale: 0.988 }}
        animate={{
          opacity: curtainState.visible ? 0.35 : 1,
          y: curtainState.visible ? 10 : 0,
          scale: curtainState.visible ? 0.992 : 1,
        }}
        transition={{ duration: 0.44, ease: [0.22, 1, 0.36, 1] }}
        className="will-change-transform"
      >
        <Routes location={displayedLocation}>
          <Route
            path="/"
            element={
              <HomePage
                health={health}
                isBrowserOnline={isBrowserOnline}
                pendingSyncCount={pendingSyncCount}
              />
            }
          />
          <Route
            path="/dashboard"
            element={
              <DashboardPage
                health={health}
                currentUser={currentUser}
                isBrowserOnline={isBrowserOnline}
                hybridStatus={hybridStatus}
                onHybridChange={refreshHybridStatus}
              />
            }
          />
          <Route path="/analyze" element={<AnalyzePage health={health} />} />
          <Route path="/knowledge" element={<KnowledgePage />} />
          <Route
            path="/results/:id"
            element={<ResultsPage onHybridChange={refreshHybridStatus} />}
          />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/mlops" element={<MlopsPage />} />
          <Route
            path="/auth"
            element={
              <AuthPage
                currentUser={currentUser}
                onUserChange={(u) => setCurrentUser(u)}
              />
            }
          />
          <Route path="/about" element={<AboutPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </motion.div>
    </>
  );
}

export default function App() {
  const [health, setHealth] = useState(null);
  const [hybridStatus, setHybridStatus] = useState(null);
  const [currentUser, setCurrentUser] = useState(null);
  const [isBrowserOnline, setIsBrowserOnline] = useState(
    typeof navigator !== 'undefined' ? navigator.onLine : true
  );

  const refreshHybridStatus = useCallback(async () => {
    try {
      const data = await fetchHybridStatus();
      setHybridStatus(data);
    } catch {
      // keep existing status when offline/restarting
    }
  }, []);

  useEffect(() => {
    let active = true;
    const checkHealth = async () => {
      try {
        const data = await fetchHealth();
        if (active) setHealth(data);
      } catch {
        if (active) setHealth(null);
      }
      try {
        const hData = await fetchHybridStatus();
        if (active) setHybridStatus(hData);
      } catch {
        // non-blocking
      }
    };

    const loadUser = async () => {
      try {
        const user = await authMe();
        if (active) setCurrentUser(user);
      } catch {
        if (active) setCurrentUser(null);
      }
    };

    checkHealth();
    loadUser();
    const timer = setInterval(checkHealth, 30000);

    const handleOnline = () => {
      setIsBrowserOnline(true);
      refreshHybridStatus();
    };
    const handleOffline = () => setIsBrowserOnline(false);
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);

    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, [refreshHybridStatus]);

  const pendingSyncCount = hybridStatus?.pending_sync_count || 0;

  return (
    <BrowserRouter>
      <AuthenticMotionProvider>
        <Layout
          health={health}
          isBrowserOnline={isBrowserOnline}
          pendingSyncCount={pendingSyncCount}
          currentUser={currentUser}
        >
          <Suspense
            fallback={
              <div className="med-card p-10 text-center text-sm font-semibold text-slate-500">
                Loading...
              </div>
            }
          >
            <AnimatedRoutes
              health={health}
              isBrowserOnline={isBrowserOnline}
              pendingSyncCount={pendingSyncCount}
              currentUser={currentUser}
              hybridStatus={hybridStatus}
              refreshHybridStatus={refreshHybridStatus}
              setCurrentUser={setCurrentUser}
            />
          </Suspense>
        </Layout>
      </AuthenticMotionProvider>
    </BrowserRouter>
  );
}
