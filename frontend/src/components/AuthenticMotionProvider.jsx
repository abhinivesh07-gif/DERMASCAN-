import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from 'react';
import { useLocation } from 'react-router-dom';
import Lenis from 'lenis';
import { AnimatePresence, MotionConfig, motion } from 'framer-motion';
import { ArrowUp } from 'lucide-react';

const SmoothScrollContext = createContext({
  scrollTo: () => {},
  scrollToTop: () => {},
  triggerHaptic: () => {},
});

export function useSmoothScroll() {
  return useContext(SmoothScrollContext);
}

const INTERACTIVE_SELECTOR = [
  'button:not(:disabled)',
  'a[href]',
  '[role="button"]',
  '.btn-primary',
  '.btn-medical',
  '.btn-secondary',
  '.btn-danger',
  '.btn-danger-solid',
  '.header-nav-link',
  '.tactile-target',
].join(',');

/**
 * Safely check whether a DOM node (or any ancestor inside the document)
 * is an independently scrollable container so Lenis hands off native
 * momentum scrolling to chat lists, dropdowns, modals, and textareas.
 */
function hasScrollableParent(node) {
  let el = node instanceof Element ? node : node?.parentElement;
  while (el && el !== document.body && el !== document.documentElement) {
    if (el.hasAttribute('data-lenis-prevent')) {
      if (el.scrollHeight > el.clientHeight + 2 || el.scrollWidth > el.clientWidth + 2) {
        return true;
      }
    }
    const tag = el.tagName;
    if (tag === 'TEXTAREA' || tag === 'SELECT') return true;
    const style = window.getComputedStyle(el);
    const overflowY = style.overflowY;
    if (
      (overflowY === 'auto' || overflowY === 'scroll') &&
      el.scrollHeight > el.clientHeight + 2
    ) {
      return true;
    }
    el = el.parentElement;
  }
  return false;
}

/**
 * Trigger a subtle physical micro-haptic pulse on touch devices that support
 * the Web Vibration API (e.g., Android Chrome/Edge). Silently no-ops on desktop.
 */
export function triggerHaptic(pattern = 8) {
  try {
    if (
      typeof navigator !== 'undefined' &&
      typeof navigator.vibrate === 'function' &&
      window.matchMedia?.('(pointer: coarse)').matches
    ) {
      navigator.vibrate(pattern);
    }
  } catch {
    // ignore unsupported environments
  }
}

export default function AuthenticMotionProvider({ children }) {
  const location = useLocation();
  const lenisRef = useRef(null);
  const progressBarRef = useRef(null);
  const [showBackToTop, setShowBackToTop] = useState(false);

  // 1. Initialize Lenis inertial smooth scrolling engine
  useEffect(() => {
    const prefersReducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

    const root = document.documentElement;
    let rafId = 0;

    const updateScrollUI = (scrollY, limit) => {
      const maxScroll = Math.max(limit || 0, 1);
      const progress = Math.min(1, Math.max(0, scrollY / maxScroll));
      if (progressBarRef.current) {
        progressBarRef.current.style.transform = `scaleX(${progress})`;
        progressBarRef.current.style.opacity = scrollY > 12 ? '1' : '0';
      }
      root.dataset.scrolled = scrollY > 14 ? 'true' : 'false';
      setShowBackToTop((prev) => {
        const next = scrollY > 360;
        return prev === next ? prev : next;
      });
    };

    if (prefersReducedMotion) {
      const onNativeScroll = () => {
        const limit =
          document.documentElement.scrollHeight - window.innerHeight;
        updateScrollUI(window.scrollY, limit);
      };
      window.addEventListener('scroll', onNativeScroll, { passive: true });
      onNativeScroll();
      return () => window.removeEventListener('scroll', onNativeScroll);
    }

    const lenis = new Lenis({
      duration: 1.05,
      easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
      orientation: 'vertical',
      gestureOrientation: 'vertical',
      smoothWheel: true,
      wheelMultiplier: 0.95,
      syncTouch: false,
      syncTouchLerp: 0.085,
      touchInertiaExponent: 1.65,
      touchMultiplier: 1.35,
      infinite: false,
      autoResize: true,
      prevent: (node) => hasScrollableParent(node),
    });

    lenisRef.current = lenis;
    root.classList.add('lenis-smooth-active');

    lenis.on('scroll', ({ scroll, limit, direction }) => {
      updateScrollUI(scroll, limit);
      if (direction === 1) root.dataset.scrollDir = 'down';
      else if (direction === -1) root.dataset.scrollDir = 'up';
    });

    const raf = (time) => {
      lenis.raf(time);
      rafId = requestAnimationFrame(raf);
    };
    rafId = requestAnimationFrame(raf);

    return () => {
      cancelAnimationFrame(rafId);
      lenis.destroy();
      lenisRef.current = null;
      root.classList.remove('lenis-smooth-active');
    };
  }, []);

  // 2. Smoothly settle scroll to top on route navigation
  useEffect(() => {
    if (location.hash) {
      const target = document.querySelector(location.hash);
      if (target) {
        if (lenisRef.current) {
          lenisRef.current.scrollTo(target, { offset: -80, duration: 0.85 });
        } else {
          target.scrollIntoView({ behavior: 'smooth' });
        }
        return;
      }
    }
    if (lenisRef.current) {
      lenisRef.current.scrollTo(0, { immediate: true });
    } else {
      window.scrollTo(0, 0);
    }
  }, [location.pathname, location.hash]);

  // 3. Global Tactile Touch Physics: instant press compression, pointer-origin ripple,
  //    mobile micro-haptics, and desktop glass specular light tracking.
  useEffect(() => {
    const prefersReducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

    let pressedEl = null;

    const clearPressed = () => {
      if (pressedEl) {
        pressedEl.removeAttribute('data-pressed');
        pressedEl = null;
      }
    };

    const spawnRipple = (el, clientX, clientY) => {
      if (prefersReducedMotion) return;
      if (el.hasAttribute('data-no-ripple')) return;

      const rect = el.getBoundingClientRect();
      if (rect.width < 16 || rect.height < 16) return;

      // Only clip ripple inside elements whose computed overflow won't break dropdown menus
      const style = window.getComputedStyle(el);
      if (style.position === 'static') {
        el.classList.add('tactile-ripple-host');
      } else {
        el.classList.add('tactile-ripple-clip');
      }

      const size = Math.max(rect.width, rect.height) * 1.45;
      const x = clientX - rect.left - size / 2;
      const y = clientY - rect.top - size / 2;

      const ripple = document.createElement('span');
      ripple.className = 'touch-ripple-wave';
      ripple.style.width = `${size}px`;
      ripple.style.height = `${size}px`;
      ripple.style.left = `${x}px`;
      ripple.style.top = `${y}px`;
      el.appendChild(ripple);

      window.setTimeout(() => {
        ripple.remove();
      }, 540);
    };

    const onPointerDown = (e) => {
      if (e.button !== undefined && e.button !== 0 && e.pointerType === 'mouse') {
        return;
      }
      const target = e.target instanceof Element
        ? e.target.closest(INTERACTIVE_SELECTOR)
        : null;
      if (!target) return;

      clearPressed();
      pressedEl = target;
      target.setAttribute('data-pressed', 'true');

      if (e.pointerType === 'touch') {
        triggerHaptic(8);
      }

      spawnRipple(target, e.clientX, e.clientY);
    };

    // Specular cursor sheen tracking on interactive hover cards (desktop fine pointer only)
    let sheenFrame = 0;
    let lastSheenEvent = null;
    const isFinePointer = window.matchMedia?.('(pointer: fine)').matches;

    const onPointerMove = (e) => {
      if (!isFinePointer || prefersReducedMotion) return;
      lastSheenEvent = e;
      if (sheenFrame) return;
      sheenFrame = requestAnimationFrame(() => {
        sheenFrame = 0;
        const ev = lastSheenEvent;
        if (!ev || !(ev.target instanceof Element)) return;
        const card = ev.target.closest('.med-card-hover');
        if (!card) return;
        const rect = card.getBoundingClientRect();
        card.style.setProperty('--mx', `${ev.clientX - rect.left}px`);
        card.style.setProperty('--my', `${ev.clientY - rect.top}px`);
      });
    };

    document.addEventListener('pointerdown', onPointerDown, { passive: true });
    document.addEventListener('pointerup', clearPressed, { passive: true });
    document.addEventListener('pointercancel', clearPressed, { passive: true });
    window.addEventListener('blur', clearPressed, { passive: true });
    if (isFinePointer) {
      document.addEventListener('pointermove', onPointerMove, { passive: true });
    }

    return () => {
      clearPressed();
      if (sheenFrame) cancelAnimationFrame(sheenFrame);
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('pointerup', clearPressed);
      document.removeEventListener('pointercancel', clearPressed);
      window.removeEventListener('blur', clearPressed);
      if (isFinePointer) {
        document.removeEventListener('pointermove', onPointerMove);
      }
    };
  }, []);

  const scrollTo = useCallback((target, options = {}) => {
    if (lenisRef.current) {
      lenisRef.current.scrollTo(target, { duration: 1.0, ...options });
    } else if (typeof target === 'number') {
      window.scrollTo({ top: target, behavior: 'smooth' });
    } else if (target instanceof Element) {
      target.scrollIntoView({ behavior: 'smooth' });
    }
  }, []);

  const scrollToTop = useCallback(() => {
    triggerHaptic(10);
    scrollTo(0, { duration: 1.05 });
  }, [scrollTo]);

  return (
    <MotionConfig reducedMotion="user">
      <SmoothScrollContext.Provider
        value={{ scrollTo, scrollToTop, triggerHaptic }}
      >
        {/* Luminous GPU-composited scroll progress hairline */}
        <div
          aria-hidden="true"
          className="fixed inset-x-0 top-0 z-50 h-[2.5px] pointer-events-none"
        >
          <div
            ref={progressBarRef}
            className="h-full w-full origin-left bg-gradient-to-r from-emerald-500 via-teal-400 to-emerald-300 transition-opacity duration-300"
            style={{ transform: 'scaleX(0)', opacity: 0 }}
          />
        </div>

        {children}

        {/* Floating magnetic Back-to-Top pill (positioned cleanly above mobile dock) */}
        <AnimatePresence>
          {showBackToTop && !location.pathname.startsWith('/assistant') && (
            <motion.button
              type="button"
              onClick={scrollToTop}
              initial={{ opacity: 0, scale: 0.72, y: 18 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.78, y: 14 }}
              transition={{ type: 'spring', stiffness: 420, damping: 28 }}
              whileHover={{ scale: 1.08, y: -2 }}
              whileTap={{ scale: 0.92 }}
              aria-label="Scroll back to top"
              title="Back to top"
              className="fixed bottom-[76px] md:bottom-6 end-3 sm:end-6 z-40 inline-flex h-9 w-9 md:h-11 md:w-11 items-center justify-center rounded-2xl border border-slate-300 dark:border-[var(--sage-7)] bg-navy-900/90 dark:bg-[var(--sage-3)] text-white dark:text-[var(--sage-12)] opacity-90 hover:opacity-100 shadow-lg backdrop-blur-md hover:border-medical-400 focus:outline-none focus:ring-2 focus:ring-emerald-400 no-print"
            >
              <ArrowUp className="h-4 w-4 md:h-5 md:w-5" />
            </motion.button>
          )}
        </AnimatePresence>
      </SmoothScrollContext.Provider>
    </MotionConfig>
  );
}
