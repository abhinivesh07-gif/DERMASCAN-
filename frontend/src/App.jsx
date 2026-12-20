import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { motion } from 'framer-motion';
import Layout from './components/Layout';
import AuthenticMotionProvider from './components/AuthenticMotionProvider';
import PageOpeningCurtain from './components/PageOpeningCurtain';
import HomePage from './pages/HomePage';
import { authMe, clearAuthStorage, fetchHealth, fetchHybridStatus } from './services/api';

const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const AnalyzePage = lazy(() => import('./pages/AnalyzePage'));
const ResultsPage = lazy(() => import('./pages/ResultsPage'));
const HistoryPage = lazy(() => import('./pages/HistoryPage'));
const AboutPage = lazy(() => import('./pages/AboutPage'));
const AssistantPage = lazy(() => import('./pages/AssistantPage'));
const AuthPage = lazy(() => import('./pages/AuthPage'));
const MlopsPage = lazy(() => import('./pages/MlopsPage'));
const KnowledgePage = lazy(() => import('./pages/KnowledgePage'));
const PrivacyPage = lazy(() => import('./pages/PrivacyPage'));

class RouteErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      message: error?.message || 'Unexpected rendering error.',
    };
  }

  componentDidCatch(error) {
    console.error('RouteErrorBoundary caught:', error);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="med-card mx-auto max-w-lg p-6 space-y-4 text-center">
          <p className="text-base font-bold text-navy-900">
            Something went wrong while displaying this page.
          </p>
          {this.state.message && (
            <p className="text-xs text-slate-500 break-words">{this.state.message}</p>
          )}
          <div className="flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="btn-primary px-4 py-2 text-xs"
            >
              Reload Page
            </button>
            <a href="/history" className="btn-secondary px-4 py-2 text-xs">
              Go to History
            </a>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

function AnimatedRoutes({
  health,
  isBrowserOnline,
  pendingSyncCount,
  currentUser,
  isAuthenticated,
  authChecked,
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
      setCurtainState((prev) => (prev.visible ? { ...prev, visible: false } : prev));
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
    }, 580);

    // Phase 3: Dissolve curtain to smoothly reveal the opened page
    const revealTimer = window.setTimeout(() => {
      setCurtainState((prev) => ({ ...prev, visible: false }));
    }, 1180);

    return () => {
      window.clearTimeout(swapTimer);
      window.clearTimeout(revealTimer);
    };
  }, [location]);

  if (!authChecked) {
    return (
      <div className="med-card mx-auto max-w-md p-10 text-center text-sm font-medium text-slate-500">
        Checking session…
      </div>
    );
  }

  const requireAuth = (element) =>
    isAuthenticated ? element : <Navigate to="/auth" replace />;

  return (
    <>
      <PageOpeningCurtain
        visible={curtainState.visible}
        pathname={curtainState.pathname}
      />

      <motion.div
        key={displayedLocation.pathname}
        initial={{ opacity: 0, y: 14 }}
        animate={{
          opacity: curtainState.visible ? 0.25 : 1,
          y: curtainState.visible ? 8 : 0,
        }}
        transition={{ duration: 0.42, ease: [0.22, 1, 0.36, 1] }}
        className="will-change-transform"
      >
        <Routes location={displayedLocation}>
          <Route
            path="/"
            element={requireAuth(
              <HomePage
                health={health}
                isBrowserOnline={isBrowserOnline}
                pendingSyncCount={pendingSyncCount}
              />
            )}
          />
          <Route
            path="/dashboard"
            element={requireAuth(
              <DashboardPage
                health={health}
                currentUser={currentUser}
                isBrowserOnline={isBrowserOnline}
                hybridStatus={hybridStatus}
                onHybridChange={refreshHybridStatus}
              />
            )}
          />
          <Route path="/analyze" element={requireAuth(<AnalyzePage health={health} />)} />
          <Route path="/knowledge" element={requireAuth(<KnowledgePage />)} />
          <Route
            path="/results/:id"
            element={requireAuth(<ResultsPage onHybridChange={refreshHybridStatus} />)}
          />
          <Route path="/history" element={requireAuth(<HistoryPage />)} />
          <Route path="/assistant" element={requireAuth(<AssistantPage />)} />
          <Route path="/mlops" element={requireAuth(<MlopsPage />)} />
          <Route
            path="/auth"
            element={
              <AuthPage
                currentUser={currentUser}
                onUserChange={(u) => setCurrentUser(u)}
              />
            }
          />
          <Route path="/about" element={requireAuth(<AboutPage />)} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="*" element={<Navigate to={isAuthenticated ? '/' : '/auth'} replace />} />
        </Routes>
      </motion.div>
    </>
  );
}

export default function App() {
  const [health, setHealth] = useState(null);
  const [hybridStatus, setHybridStatus] = useState(null);
  const [currentUser, setCurrentUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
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
        const token = typeof window !== 'undefined' ? localStorage.getItem('dermascan_token') : null;
        if (!token) {
          if (active) setCurrentUser(null);
          return;
        }
        const user = await authMe();
        if (active) setCurrentUser(user);
      } catch {
        clearAuthStorage();
        if (active) setCurrentUser(null);
      } finally {
        if (active) setAuthChecked(true);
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
  const isAuthenticated =
    Boolean(typeof window !== 'undefined' && localStorage.getItem('dermascan_token')) &&
    Boolean(currentUser) &&
    currentUser.username !== 'local_user';

  return (
    <BrowserRouter>
      <AuthenticMotionProvider>
        <Layout
          health={health}
          isBrowserOnline={isBrowserOnline}
          pendingSyncCount={pendingSyncCount}
          currentUser={isAuthenticated ? currentUser : null}
        >
          <RouteErrorBoundary>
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
                isAuthenticated={isAuthenticated}
                authChecked={authChecked}
                hybridStatus={hybridStatus}
                refreshHybridStatus={refreshHybridStatus}
                setCurrentUser={setCurrentUser}
              />
            </Suspense>
          </RouteErrorBoundary>
        </Layout>
      </AuthenticMotionProvider>
    </BrowserRouter>
  );
}
