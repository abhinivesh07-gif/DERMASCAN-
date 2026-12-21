/**
 * Lazy-loaded Firebase Google Sign-In helper.
 *
 * Uses dynamic `import()` so the main bundle remains tiny and Firebase only
 * loads when configured and invoked. Handles desktop popups AND automatic
 * redirect fallback for mobile browsers / standalone PWAs.
 */

const INTENT_KEY = 'dermascan_google_intent';

let _firebaseApp = null;
let _firebaseAuth = null;
let _firebaseAuthMod = null;

function shouldPreferRedirect() {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') return false;
  const isStandalone =
    window.matchMedia?.('(display-mode: standalone)').matches ||
    window.navigator.standalone === true;
  if (isStandalone) return true;
  const ua = navigator.userAgent || '';
  return /iPad|iPhone|iPod/i.test(ua);
}

async function getFirebaseAuthInstance(cfg) {
  if (!cfg?.enabled || !cfg.apiKey || !cfg.authDomain || !cfg.projectId) {
    throw new Error('Google Sign-In is not configured on this server yet.');
  }
  const [{ initializeApp, getApps }, authMod] = await Promise.all([
    import('firebase/app'),
    import('firebase/auth'),
  ]);
  if (!_firebaseApp) {
    const existing = getApps();
    _firebaseApp =
      existing.length > 0
        ? existing[0]
        : initializeApp({
            apiKey: cfg.apiKey,
            authDomain: cfg.authDomain,
            projectId: cfg.projectId,
            appId: cfg.appId || undefined,
          });
  }
  if (!_firebaseAuth) {
    _firebaseAuth = authMod.getAuth(_firebaseApp);
  }
  _firebaseAuthMod = authMod;
  return { auth: _firebaseAuth, authMod };
}

export async function signInWithGoogleFirebase(cfg, mode = 'signin') {
  const { auth, authMod } = await getFirebaseAuthInstance(cfg);
  const provider = new authMod.GoogleAuthProvider();
  provider.setCustomParameters({ prompt: 'select_account' });

  if (shouldPreferRedirect()) {
    try {
      sessionStorage.setItem(INTENT_KEY, mode);
    } catch {
      // ignore storage restriction
    }
    await authMod.signInWithRedirect(auth, provider);
    return { redirected: true };
  }

  try {
    const cred = await authMod.signInWithPopup(auth, provider);
    const idToken = await cred.user.getIdToken(true);
    return { idToken, redirected: false };
  } catch (err) {
    const code = err?.code || '';
    if (code === 'auth/popup-closed-by-user' || code === 'auth/cancelled-popup-request') {
      const cancelErr = new Error('Google sign-in was cancelled.');
      cancelErr.cancelled = true;
      throw cancelErr;
    }
    if (
      code === 'auth/popup-blocked' ||
      code === 'auth/operation-not-supported-in-this-environment'
    ) {
      try {
        sessionStorage.setItem(INTENT_KEY, mode);
      } catch {
        // ignore storage restriction
      }
      await authMod.signInWithRedirect(auth, provider);
      return { redirected: true };
    }
    throw new Error(err?.message || 'Google sign-in failed. Please try again.');
  }
}

export async function consumeGoogleRedirectResult(cfg) {
  if (!cfg?.enabled) return null;
  let intent = '';
  try {
    intent = sessionStorage.getItem(INTENT_KEY) || '';
  } catch {
    return null;
  }
  if (!intent) return null;
  try {
    const { auth, authMod } = await getFirebaseAuthInstance(cfg);
    const res = await authMod.getRedirectResult(auth);
    try {
      sessionStorage.removeItem(INTENT_KEY);
    } catch {
      // ignore
    }
    if (!res?.user) return null;
    const idToken = await res.user.getIdToken(true);
    return { idToken, intent };
  } catch (err) {
    try {
      sessionStorage.removeItem(INTENT_KEY);
    } catch {
      // ignore
    }
    throw new Error(err?.message || 'Google redirect sign-in failed.');
  }
}

export async function signOutFirebaseIfLoaded() {
  try {
    if (_firebaseAuth && _firebaseAuthMod?.signOut) {
      await _firebaseAuthMod.signOut(_firebaseAuth);
    }
  } catch {
    // non-fatal
  }
}
