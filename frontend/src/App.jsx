import React, { Suspense, lazy, useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { motion } from 'framer-motion';
import Layout from './components/Layout';
import AuthenticMotionProvider from './components/AuthenticMotionProvider';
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

  return (
    <motion.div
      key={location.pathname}
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.26, ease: [0.22, 1, 0.36, 1] }}
      className="will-change-transform"
    >
      <Routes location={location}>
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
