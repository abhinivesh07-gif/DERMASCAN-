import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  LogIn,
  UserPlus,
  KeyRound,
  LogOut,
  ShieldCheck,
  CheckCircle2,
  AlertCircle,
  UserCircle2,
  Mail,
  RefreshCw,
  BadgeCheck,
  Settings,
  Lock,
  Download,
  Trash2,
  Save,
  AlertTriangle,
} from 'lucide-react';
import {
  authLogin,
  authRegister,
  authLogout,
  authForgotPassword,
  authResetPassword,
  fetchOtpConfig,
  sendAuthOtp,
  verifyAuthOtp,
  authUpdateProfile,
  authChangePassword,
  authExportMyData,
  authDeleteMyAccount,
  fetchFirebaseConfig,
  authGoogleSignIn,
  authLinkGoogle,
  authUnlinkGoogle,
} from '../services/api';
import {
  consumeGoogleRedirectResult,
  signInWithGoogleFirebase,
  signOutFirebaseIfLoaded,
} from '../services/firebaseAuth';
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Badge,
} from '../components/ui/primitives';

interface AuthUser {
  id: number;
  username: string;
  email: string;
  email_verified?: boolean;
  google_linked?: boolean;
  google_email?: string | null;
  auth_provider?: string;
}

function GoogleIcon() {
  return (
    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.27-4.74 3.27-8.1Z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23Z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62Z"
      />
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53Z"
      />
    </svg>
  );
}

interface AuthPageProps {
  currentUser: AuthUser | null;
  onUserChange: (user: any) => void;
}

type AuthTab = 'login' | 'otp' | 'register' | 'forgot' | 'reset';
type OtpPurpose = 'login' | 'verify';
type SettingsTab = 'profile' | 'security' | 'privacy';

function formatCountdown(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
}

export default function AuthPage({ currentUser, onUserChange }: AuthPageProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  // Clean authentic flow: first-time visitors see Register first; returning / logged-out users see Sign In (username + password)
  const [tab, setTab] = useState<AuthTab>(() =>
    typeof window !== 'undefined' && localStorage.getItem('dermascan_has_account') === '1'
      ? 'login'
      : 'register'
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Standard password auth fields
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [resetCode, setResetCode] = useState('');
  const [resetEmail, setResetEmail] = useState('');
  const [newPassword, setNewPassword] = useState('');

  // Post-login verification consent -> OTP confirmation state
  const [pendingVerifyUser, setPendingVerifyUser] = useState<AuthUser | null>(null);
  const [verifyStage, setVerifyStage] = useState<'none' | 'consent' | 'otp'>('none');

  // Email OTP state
  const [otpPurpose, setOtpPurpose] = useState<OtpPurpose>('verify');
  const [otpDestination, setOtpDestination] = useState('');
  const [otpUsername, setOtpUsername] = useState('');
  const [otpStep, setOtpStep] = useState<'request' | 'verify'>('request');
  const [otpDigits, setOtpDigits] = useState<string[]>(['', '', '', '', '', '']);
  const [otpMaskedDest, setOtpMaskedDest] = useState('');
  const [otpChallengeId, setOtpChallengeId] = useState<number | null>(null);
  const [otpConfig, setOtpConfig] = useState<{
    email_smtp_configured?: boolean;
    email_delivery_mode?: string;
  } | null>(null);
  const [otpExpiresIn, setOtpExpiresIn] = useState<number>(0);
  const [otpCooldown, setOtpCooldown] = useState<number>(0);
  const otpInputsRef = useRef<Array<HTMLInputElement | null>>([]);

  // Account Settings & Privacy Controls state (for signed-in users)
  const [settingsTab, setSettingsTab] = useState<SettingsTab>('profile');
  const [settingsLoading, setSettingsLoading] = useState(false);
  const [settingsError, setSettingsError] = useState('');
  const [settingsNotice, setSettingsNotice] = useState('');

  const [editUsername, setEditUsername] = useState(currentUser?.username || '');
  const [editEmail, setEditEmail] = useState(currentUser?.email || '');

  const [currentPw, setCurrentPw] = useState('');
  const [changeNewPw, setChangeNewPw] = useState('');
  const [confirmNewPw, setConfirmNewPw] = useState('');
  const [otpFirstPassword, setOtpFirstPassword] = useState(false);

  const [deleteConfirmText, setDeleteConfirmText] = useState('');

  // Optional Firebase Google Sign-In state
  const [firebaseConfig, setFirebaseConfig] = useState<{
    enabled?: boolean;
    apiKey?: string;
    authDomain?: string;
    projectId?: string;
    appId?: string;
  } | null>(null);
  const [googleLoading, setGoogleLoading] = useState(false);

  useEffect(() => {
    if (currentUser && currentUser.username !== 'local_user') {
      setEditUsername(currentUser.username || '');
      setEditEmail(currentUser.email || '');
    }
  }, [currentUser?.id, currentUser?.username, currentUser?.email]);

  useEffect(() => {
    fetchOtpConfig()
      .then((cfg) => setOtpConfig(cfg))
      .catch(() => {});

    let active = true;
    fetchFirebaseConfig()
      .then(async (cfg) => {
        if (!active) return;
        setFirebaseConfig(cfg);
        if (!cfg?.enabled) return;
        try {
          const redir = await consumeGoogleRedirectResult(cfg);
          if (!active || !redir?.idToken) return;
          if (redir.intent === 'link') {
            setSettingsLoading(true);
            const res = await authLinkGoogle(redir.idToken);
            onUserChange(res.user);
            setSettingsNotice(res.message || 'Google account linked successfully!');
          } else {
            setGoogleLoading(true);
            const session = await authGoogleSignIn(redir.idToken);
            if (typeof window !== 'undefined') localStorage.setItem('dermascan_has_account', '1');
            onUserChange(session.user);
            setPendingVerifyUser(null);
            setVerifyStage('none');
            navigate('/dashboard');
          }
        } catch (err: any) {
          if (active) setError(err.message || 'Google sign-in failed.');
        } finally {
          if (active) {
            setGoogleLoading(false);
            setSettingsLoading(false);
          }
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const isCustomAuthenticated =
    Boolean(localStorage.getItem('dermascan_token')) &&
    currentUser &&
    currentUser.username !== 'local_user';

  useEffect(() => {
    if (otpExpiresIn <= 0 && otpCooldown <= 0) return undefined;
    const timer = window.setInterval(() => {
      setOtpExpiresIn((s) => (s > 0 ? s - 1 : 0));
      setOtpCooldown((s) => (s > 0 ? s - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [otpExpiresIn > 0, otpCooldown > 0]);

  const resetOtpFlow = (nextPurpose: OtpPurpose = 'login', prefillDest = '') => {
    setOtpPurpose(nextPurpose);
    setOtpDestination(prefillDest);
    setOtpStep('request');
    setOtpDigits(['', '', '', '', '', '']);
    setOtpMaskedDest('');
    setOtpExpiresIn(0);
    setOtpCooldown(0);
    setError('');
    setNotice('');
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const session = await authLogin({ username, password });
      if (typeof window !== 'undefined') localStorage.setItem('dermascan_has_account', '1');
      onUserChange(session.user);
      setPendingVerifyUser(session.user);
      setOtpPurpose('verify');
      setOtpDestination(session.user.email || '');
      setVerifyStage('consent');
    } catch (err: any) {
      onUserChange(null);
      setPendingVerifyUser(null);
      setVerifyStage('none');
      setError(err.message || 'Login failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const session = await authRegister({ username, email, password });
      if (typeof window !== 'undefined') localStorage.setItem('dermascan_has_account', '1');
      onUserChange(session.user);
      setPendingVerifyUser(session.user);
      setOtpPurpose('verify');
      setOtpDestination(session.user.email || '');
      setVerifyStage('consent');
    } catch (err: any) {
      setError(err.message || 'Registration failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleAgreeToVerify = async () => {
    const dest = (pendingVerifyUser?.email || currentUser?.email || otpDestination || '').trim();
    if (!dest) {
      setError('No email address is linked to this account.');
      return;
    }
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const res = await sendAuthOtp({ destination: dest, purpose: 'verify' });
      const wasResend = verifyStage === 'otp';
      setOtpPurpose('verify');
      setOtpChallengeId(res.challenge_id ?? null);
      setOtpDestination(res.destination || dest);
      setOtpMaskedDest(res.masked_destination || dest);
      setOtpExpiresIn(res.expires_in_seconds || 300);
      setOtpCooldown(res.cooldown_seconds || 20);
      setOtpDigits(['', '', '', '', '', '']);
      setOtpStep('verify');
      setVerifyStage('otp');
      setNotice(
        wasResend
          ? 'A new 6-digit OTP has been sent. Any previous OTP is now invalid — enter only the latest code.'
          : res.message || 'A 6-digit OTP has been sent to your email inbox.'
      );
      window.setTimeout(() => otpInputsRef.current[0]?.focus(), 80);
    } catch (err: any) {
      setError(err.message || 'Failed to send Email OTP.');
    } finally {
      setLoading(false);
    }
  };

  const handleSkipVerification = () => {
    setPendingVerifyUser(null);
    setVerifyStage('none');
    setError('');
    setNotice('');
    navigate('/dashboard');
  };

  const handleSendOtp = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const dest = otpDestination.trim();
    if (!dest) {
      setError('Please enter your email address.');
      return;
    }
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const res = await sendAuthOtp({ destination: dest, purpose: otpPurpose });
      const wasResend = otpStep === 'verify';
      setOtpChallengeId(res.challenge_id ?? null);
      setOtpDestination(res.destination || dest);
      setOtpMaskedDest(res.masked_destination || dest);
      setOtpExpiresIn(res.expires_in_seconds || 300);
      setOtpCooldown(res.cooldown_seconds || 20);
      setOtpDigits(['', '', '', '', '', '']);
      setOtpStep('verify');
      setNotice(
        wasResend
          ? 'A new 6-digit OTP has been sent. Any previous OTP is now invalid — enter only the latest code.'
          : res.message || 'A 6-digit OTP has been sent to your email inbox.'
      );
      window.setTimeout(() => otpInputsRef.current[0]?.focus(), 80);
    } catch (err: any) {
      setError(err.message || 'Failed to send Email OTP.');
    } finally {
      setLoading(false);
    }
  };

  const handleOtpDigitChange = (idx: number, rawVal: string) => {
    const cleaned = rawVal.replace(/\D/g, '');
    if (!cleaned) {
      const next = [...otpDigits];
      next[idx] = '';
      setOtpDigits(next);
      return;
    }
    if (cleaned.length > 1) {
      const chars = cleaned.slice(0, 6).split('');
      const next = ['', '', '', '', '', ''];
      chars.forEach((ch, i) => {
        next[i] = ch;
      });
      setOtpDigits(next);
      otpInputsRef.current[Math.min(5, chars.length)]?.focus();
      return;
    }
    const next = [...otpDigits];
    next[idx] = cleaned;
    setOtpDigits(next);
    if (idx < 5) {
      otpInputsRef.current[idx + 1]?.focus();
    }
  };

  const handleOtpKeyDown = (idx: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' && !otpDigits[idx] && idx > 0) {
      otpInputsRef.current[idx - 1]?.focus();
    } else if (e.key === 'ArrowLeft' && idx > 0) {
      otpInputsRef.current[idx - 1]?.focus();
    } else if (e.key === 'ArrowRight' && idx < 5) {
      otpInputsRef.current[idx + 1]?.focus();
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    const code = otpDigits.join('');
    if (code.length !== 6) {
      setError('Please enter all 6 digits of your Email OTP code.');
      return;
    }
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const res = await verifyAuthOtp({
        destination: otpDestination,
        code,
        purpose: otpPurpose,
        username: otpPurpose === 'login' ? otpUsername : '',
        challenge_id: otpChallengeId,
      });
      onUserChange(res.user);
      setNotice(res.message || 'Email verified successfully!');
      setPendingVerifyUser(null);
      setVerifyStage('none');
      setOtpStep('request');
      setOtpChallengeId(null);
      setOtpDigits(['', '', '', '', '', '']);
      navigate('/dashboard');
    } catch (err: any) {
      setError(err.message || 'OTP verification failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleForgot = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const res = await authForgotPassword(email.trim());
      setNotice(res.message);
      if (res.offline_reset_token) {
        setResetToken(res.offline_reset_token);
        setTab('reset');
      } else if (res.delivery === 'email_otp') {
        setResetToken('');
        setResetCode('');
        setResetEmail(email.trim());
        setTab('reset');
      }
    } catch (err: any) {
      setError(err.message || 'Could not initiate password reset.');
    } finally {
      setLoading(false);
    }
  };

  const handleResendResetCode = async () => {
    const dest = (resetEmail || email).trim();
    if (!dest) {
      setError('Enter your registered email first.');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await authForgotPassword(dest);
      setNotice(res.message);
    } catch (err: any) {
      setError(err.message || 'Could not resend the reset code.');
    } finally {
      setLoading(false);
    }
  };

  const handleReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    setNotice('');
    try {
      const res = await authResetPassword(
        resetToken
          ? { reset_token: resetToken, new_password: newPassword }
          : {
              email: (resetEmail || email).trim(),
              code: resetCode.replace(/\D/g, ''),
              new_password: newPassword,
            }
      );
      setNotice(res.message);
      setPassword('');
      setNewPassword('');
      setResetToken('');
      setResetCode('');
      setTab('login');
    } catch (err: any) {
      setError(err.message || 'Password reset failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleSignIn = async () => {
    if (!firebaseConfig?.enabled) return;
    setGoogleLoading(true);
    setError('');
    setNotice('');
    try {
      const res = await signInWithGoogleFirebase(firebaseConfig, 'signin');
      if (res?.redirected || !res?.idToken) return;
      const session = await authGoogleSignIn(res.idToken);
      if (typeof window !== 'undefined') localStorage.setItem('dermascan_has_account', '1');
      onUserChange(session.user);
      setPendingVerifyUser(null);
      setVerifyStage('none');
      navigate('/dashboard');
    } catch (err: any) {
      if (!err?.cancelled) {
        setError(err.message || 'Google sign-in failed.');
      }
    } finally {
      setGoogleLoading(false);
    }
  };

  const handleLinkGoogle = async () => {
    if (!firebaseConfig?.enabled) return;
    setSettingsLoading(true);
    setSettingsError('');
    setSettingsNotice('');
    try {
      const res = await signInWithGoogleFirebase(firebaseConfig, 'link');
      if (res?.redirected || !res?.idToken) return;
      const linked = await authLinkGoogle(res.idToken);
      onUserChange(linked.user);
      setSettingsNotice(linked.message || 'Google account linked successfully!');
    } catch (err: any) {
      if (!err?.cancelled) {
        setSettingsError(err.message || 'Could not link Google account.');
      }
    } finally {
      setSettingsLoading(false);
    }
  };

  const handleUnlinkGoogle = async () => {
    setSettingsLoading(true);
    setSettingsError('');
    setSettingsNotice('');
    try {
      const res = await authUnlinkGoogle();
      onUserChange(res.user);
      setSettingsNotice(res.message || 'Google account unlinked.');
    } catch (err: any) {
      setSettingsError(err.message || 'Could not unlink Google account.');
    } finally {
      setSettingsLoading(false);
    }
  };

  const handleLogout = async () => {
    setLoading(true);
    await signOutFirebaseIfLoaded();
    await authLogout();
    if (typeof window !== 'undefined') {
      localStorage.setItem('dermascan_has_account', '1');
    }
    onUserChange(null);
    setPendingVerifyUser(null);
    setVerifyStage('none');
    setTab('login');
    setSettingsError('');
    setSettingsNotice('');
    setDeleteConfirmText('');
    setNotice('Logged out safely. Sign in with your username and password below.');
    setLoading(false);
  };

  const handleUpdateProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSettingsLoading(true);
    setSettingsError('');
    setSettingsNotice('');
    try {
      const res = await authUpdateProfile({
        username: editUsername.trim(),
        email: editEmail.trim(),
      });
      if (res?.user) {
        onUserChange(res.user);
      }
      setSettingsNotice(res?.message || 'Profile updated successfully.');
    } catch (err: any) {
      setSettingsError(err.message || 'Could not update profile.');
    } finally {
      setSettingsLoading(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setSettingsError('');
    setSettingsNotice('');
    if (changeNewPw.length < 6) {
      setSettingsError('New password must be at least 6 characters.');
      return;
    }
    if (changeNewPw !== confirmNewPw) {
      setSettingsError('New password and confirmation do not match.');
      return;
    }
    setSettingsLoading(true);
    try {
      const res = await authChangePassword({
        current_password: otpFirstPassword ? '' : currentPw,
        new_password: changeNewPw,
        otp_first_password: otpFirstPassword,
      });
      setCurrentPw('');
      setChangeNewPw('');
      setConfirmNewPw('');
      setOtpFirstPassword(false);
      setSettingsNotice(res?.message || 'Your password has been updated securely.');
    } catch (err: any) {
      setSettingsError(err.message || 'Could not change password.');
    } finally {
      setSettingsLoading(false);
    }
  };

  const handleExportMyData = async () => {
    setSettingsLoading(true);
    setSettingsError('');
    setSettingsNotice('');
    try {
      const { data, filename } = await authExportMyData();
      const blob = new Blob([JSON.stringify(data, null, 2)], {
        type: 'application/json;charset=utf-8',
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1500);

      const scanCount = data?.summary?.total_analyses ?? 0;
      const chatCount = data?.summary?.total_conversations ?? 0;
      setSettingsNotice(
        `Downloaded ${filename} (${scanCount} scan record${scanCount === 1 ? '' : 's'} & ${chatCount} saved chat${chatCount === 1 ? '' : 's'}).`
      );
    } catch (err: any) {
      setSettingsError(err.message || 'Could not export your data.');
    } finally {
      setSettingsLoading(false);
    }
  };

  const handleDeleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setSettingsError('');
    setSettingsNotice('');
    if (deleteConfirmText.trim().toUpperCase() !== 'DELETE') {
      setSettingsError('Please type DELETE in all caps to confirm permanent account deletion.');
      return;
    }
    setSettingsLoading(true);
    try {
      const res = await authDeleteMyAccount(deleteConfirmText.trim());
      onUserChange(null);
      setDeleteConfirmText('');
      setNotice(
        res?.message || 'Your account, scan history, and saved chats have been permanently deleted.'
      );
    } catch (err: any) {
      setSettingsError(err.message || 'Could not delete account.');
    } finally {
      setSettingsLoading(false);
    }
  };

  return (
    <div className="mx-auto max-w-lg space-y-6 py-4">
      <div className="text-center space-y-2">
        <Badge variant="medical" className="mx-auto">
          <ShieldCheck className="h-3.5 w-3.5" />
          {t('auth.badge')}
        </Badge>
        <h1 className="text-2xl font-extrabold text-navy-900">{t('auth.title')}</h1>
        <p className="text-sm text-slate-600">{t('auth.subtitle')}</p>
      </div>

      {/* Post-Login Verification Consent & OTP Confirmation Flow */}
      {verifyStage !== 'none' && pendingVerifyUser && (
        <Card data-testid="verification-consent-card" className="border-slate-200">
          <CardHeader className="space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-navy-900">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <CardTitle className="text-base truncate">
                    {verifyStage === 'consent'
                      ? 'Account Verification Choice'
                      : 'Enter 6-Digit Email OTP'}
                  </CardTitle>
                  <CardDescription className="truncate">
                    Signed in as <strong>{pendingVerifyUser.username}</strong> ({pendingVerifyUser.email})
                  </CardDescription>
                </div>
              </div>
              {pendingVerifyUser.email_verified ? (
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-[11px] font-bold text-emerald-800">
                  <BadgeCheck className="h-3.5 w-3.5" />
                  Verified
                </span>
              ) : (
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 text-[11px] font-bold text-amber-900">
                  <AlertCircle className="h-3.5 w-3.5" />
                  Not Verified
                </span>
              )}
            </div>
          </CardHeader>

          <CardContent className="space-y-4">
            {error && (
              <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-600" />
                <span>{error}</span>
              </div>
            )}

            {notice && (
              <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
                <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5 text-emerald-600" />
                <span>{notice}</span>
              </div>
            )}

            {verifyStage === 'consent' ? (
              <div className="space-y-4">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-1.5 text-xs text-slate-600">
                  <p className="font-bold text-navy-900 text-sm">
                    {pendingVerifyUser.email_verified
                      ? 'Your email is already verified. Would you like to re-verify via OTP now?'
                      : 'Do you agree to verify your account via Email OTP?'}
                  </p>
                  <p className="leading-relaxed">
                    If you agree, we will send a 6-digit verification code to{' '}
                    <strong className="text-navy-900">{pendingVerifyUser.email}</strong> and show the OTP confirmation screen. Otherwise, you can continue to DermaScan AI without verifying right now.
                  </p>
                </div>

                <div className="flex flex-col gap-2.5">
                  <Button
                    type="button"
                    variant="medical"
                    className="w-full"
                    disabled={loading}
                    onClick={handleAgreeToVerify}
                  >
                    <Mail className="h-4 w-4" />
                    {loading
                      ? 'Sending 6-Digit Email OTP…'
                      : 'Yes, I Agree — Send Email OTP'}
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full"
                    disabled={loading}
                    onClick={handleSkipVerification}
                  >
                    {pendingVerifyUser.email_verified
                      ? 'Continue to Dashboard'
                      : 'No, Continue Without Verifying'}
                  </Button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleVerifyOtp} className="space-y-4">
                <div className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                  <span className="text-slate-600 truncate">
                    Code sent to <strong className="text-navy-900">{otpMaskedDest}</strong>
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setVerifyStage('consent');
                      setError('');
                    }}
                    className="shrink-0 font-bold text-medical-600 hover:text-medical-700"
                  >
                    Back
                  </button>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <label className="font-bold text-navy-900">Enter 6-Digit Confirmation Code</label>
                    <span
                      className={`font-mono text-[11px] font-bold ${
                        otpExpiresIn > 30 ? 'text-slate-600' : 'text-red-600'
                      }`}
                    >
                      {otpExpiresIn > 0
                        ? `Expires in ${formatCountdown(otpExpiresIn)}`
                        : 'OTP Expired'}
                    </span>
                  </div>
                  <div className="grid grid-cols-6 gap-2" dir="ltr">
                    {otpDigits.map((digit, idx) => (
                      <input
                        key={idx}
                        ref={(el) => {
                          otpInputsRef.current[idx] = el;
                        }}
                        type="text"
                        inputMode="numeric"
                        autoComplete={idx === 0 ? 'one-time-code' : 'off'}
                        maxLength={6}
                        value={digit}
                        onChange={(e) => handleOtpDigitChange(idx, e.target.value)}
                        onKeyDown={(e) => handleOtpKeyDown(idx, e)}
                        aria-label={`OTP digit ${idx + 1}`}
                        className="h-12 w-full rounded-xl border border-slate-300 bg-white text-center font-mono text-lg font-extrabold text-navy-900 focus:border-medical-500 focus:ring-2 focus:ring-medical-200 focus:outline-none"
                      />
                    ))}
                  </div>
                </div>

                <Button
                  type="submit"
                  variant="medical"
                  className="w-full"
                  disabled={loading || otpDigits.join('').length !== 6}
                >
                  <CheckCircle2 className="h-4 w-4" />
                  {loading ? 'Confirming OTP…' : 'Confirm OTP & Enter App'}
                </Button>

                <div className="flex items-center justify-between text-xs pt-1">
                  <button
                    type="button"
                    onClick={handleSkipVerification}
                    className="font-semibold text-slate-500 hover:text-navy-900"
                  >
                    Skip for now
                  </button>
                  <button
                    type="button"
                    disabled={loading || otpCooldown > 0}
                    onClick={handleAgreeToVerify}
                    className="inline-flex items-center gap-1 font-bold text-medical-600 hover:text-medical-700 disabled:opacity-50"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    {otpCooldown > 0 ? `Resend in ${otpCooldown}s` : 'Resend OTP'}
                  </button>
                </div>
              </form>
            )}
          </CardContent>
        </Card>
      )}

      {verifyStage === 'none' && isCustomAuthenticated && currentUser && (
        <Card className="border-emerald-200 bg-emerald-50/40">
          <CardContent className="space-y-3 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-navy-900 text-medical-300">
                  <UserCircle2 className="h-6 w-6" />
                </div>
                <div className="min-w-0">
                  <p className="text-sm font-bold text-navy-900 truncate">{currentUser.username}</p>
                  <p className="text-xs text-slate-600 truncate">{currentUser.email}</p>
                </div>
              </div>
              <Button variant="destructive" size="sm" onClick={handleLogout} disabled={loading}>
                <LogOut className="h-4 w-4 rtl:rotate-180" />
                {t('auth.logout')}
              </Button>
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-emerald-200/70 pt-2.5 text-[11px]">
              {currentUser.email_verified ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 font-bold text-emerald-800">
                  <BadgeCheck className="h-3.5 w-3.5" />
                  Email Verified
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    setPendingVerifyUser(currentUser);
                    setOtpPurpose('verify');
                    setOtpDestination(currentUser.email || '');
                    setVerifyStage('consent');
                    setError('');
                    setNotice('');
                  }}
                  className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 font-bold text-amber-900 hover:bg-amber-100"
                >
                  <Mail className="h-3.5 w-3.5" />
                  Verify Email via OTP
                </button>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Account Settings & Privacy Controls (Signed-In Users) */}
      {verifyStage === 'none' && isCustomAuthenticated && currentUser && (
        <Card data-testid="account-settings-card">
          <CardHeader className="pb-3">
            <div className="flex items-center gap-2">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-medical-50 text-medical-600 border border-medical-200">
                <Settings className="h-4.5 w-4.5" />
              </div>
              <div>
                <CardTitle className="text-base">Account Settings &amp; Privacy Controls</CardTitle>
                <CardDescription>
                  Update your display name, change password, download all your data, or permanently delete your account.
                </CardDescription>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-3 gap-1.5 rounded-xl bg-slate-100 p-1">
              {[
                { key: 'profile', label: 'Profile', icon: UserCircle2 },
                { key: 'security', label: 'Password', icon: Lock },
                { key: 'privacy', label: 'Privacy & Data', icon: ShieldCheck },
              ].map(({ key, label, icon: Icon }) => {
                const active = settingsTab === key;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => {
                      setSettingsTab(key as SettingsTab);
                      setSettingsError('');
                      setSettingsNotice('');
                    }}
                    className={`flex min-w-0 items-center justify-center gap-1.5 rounded-lg px-2 py-2 text-xs font-bold transition-all ${
                      active ? 'bg-navy-900 text-white shadow-sm' : 'text-slate-600 hover:text-navy-900'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0" />
                    <span className="truncate">{label}</span>
                  </button>
                );
              })}
            </div>
          </CardHeader>

          <CardContent className="space-y-4">
            {settingsError && (
              <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-600" />
                <span>{settingsError}</span>
              </div>
            )}

            {settingsNotice && (
              <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
                <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5 text-emerald-600" />
                <span>{settingsNotice}</span>
              </div>
            )}

            {/* 1. Edit Profile Tab */}
            {settingsTab === 'profile' && (
              <form onSubmit={handleUpdateProfile} className="space-y-3.5">
                <div className="space-y-1">
                  <label className="text-xs font-bold text-navy-900">Display Name / Username</label>
                  <Input
                    type="text"
                    required
                    minLength={3}
                    maxLength={64}
                    value={editUsername}
                    onChange={(e) => setEditUsername(e.target.value)}
                    placeholder="Your display name"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-bold text-navy-900">Email Address</label>
                  <Input
                    type="email"
                    required
                    value={editEmail}
                    onChange={(e) => setEditEmail(e.target.value)}
                    placeholder="you@example.com"
                  />
                  <p className="text-[11px] text-slate-500">
                    Changing your email resets verification status until you confirm the new address via Email OTP.
                  </p>
                </div>
                <Button type="submit" variant="medical" className="w-full" disabled={settingsLoading}>
                  <Save className="h-4 w-4" />
                  {settingsLoading ? 'Saving Profile…' : 'Save Profile Changes'}
                </Button>

                {firebaseConfig?.enabled && (
                  <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/80 dark:bg-[#141917] dark:border-[#26302b] p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <GoogleIcon />
                        <div className="min-w-0">
                          <p className="text-xs font-bold text-navy-900">Google Account</p>
                          <p className="text-[11px] text-slate-500 truncate">
                            {currentUser.google_linked
                              ? currentUser.google_email || 'Connected for one-tap sign-in'
                              : 'Optionally link your Google account for faster sign-in'}
                          </p>
                        </div>
                      </div>
                      {currentUser.google_linked ? (
                        <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-bold text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300">
                          <CheckCircle2 className="h-3 w-3" />
                          Connected
                        </span>
                      ) : null}
                    </div>
                    {currentUser.google_linked ? (
                      <Button
                        type="button"
                        variant="secondary"
                        className="w-full"
                        disabled={settingsLoading}
                        onClick={handleUnlinkGoogle}
                      >
                        Unlink Google Account
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="secondary"
                        className="w-full"
                        disabled={settingsLoading}
                        onClick={handleLinkGoogle}
                      >
                        <GoogleIcon />
                        {settingsLoading ? 'Connecting…' : 'Link Google Account (Optional)'}
                      </Button>
                    )}
                  </div>
                )}
              </form>
            )}

            {/* 2. Change Password Tab */}
            {settingsTab === 'security' && (
              <form onSubmit={handleChangePassword} className="space-y-3.5">
                {currentUser.email_verified && (
                  <label className="flex items-start gap-2.5 rounded-xl border border-medical-200 bg-medical-50/50 p-3 text-xs text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={otpFirstPassword}
                      onChange={(e) => setOtpFirstPassword(e.target.checked)}
                      className="mt-0.5 h-4 w-4 rounded border-slate-300 text-medical-600"
                    />
                    <span>
                      I signed up via <strong>Email OTP</strong> or <strong>Google</strong> and haven&apos;t set a password yet
                    </span>
                  </label>
                )}

                {!otpFirstPassword && (
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-navy-900">Current Password</label>
                    <Input
                      type="password"
                      required
                      placeholder="Enter current password"
                      value={currentPw}
                      onChange={(e) => setCurrentPw(e.target.value)}
                    />
                  </div>
                )}

                <div className="space-y-1">
                  <label className="text-xs font-bold text-navy-900">New Password</label>
                  <Input
                    type="password"
                    required
                    minLength={6}
                    placeholder="At least 6 characters"
                    value={changeNewPw}
                    onChange={(e) => setChangeNewPw(e.target.value)}
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-bold text-navy-900">Confirm New Password</label>
                  <Input
                    type="password"
                    required
                    minLength={6}
                    placeholder="Re-enter new password"
                    value={confirmNewPw}
                    onChange={(e) => setConfirmNewPw(e.target.value)}
                  />
                </div>

                <Button type="submit" className="w-full" disabled={settingsLoading}>
                  <KeyRound className="h-4 w-4" />
                  {settingsLoading ? 'Updating Password…' : 'Update Password'}
                </Button>
              </form>
            )}

            {/* 3. Privacy & Data Tab (Export JSON + Permanent Delete Account) */}
            {settingsTab === 'privacy' && (
              <div className="space-y-4">
                {/* Portable Data Export */}
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2.5">
                  <div className="flex items-start gap-2.5">
                    <Download className="h-4.5 w-4.5 text-medical-600 shrink-0 mt-0.5" />
                    <div className="space-y-1">
                      <p className="text-xs font-extrabold text-navy-900">
                        Download All My Data (JSON)
                      </p>
                      <p className="text-[11.5px] text-slate-600 leading-relaxed">
                        Export a complete portable copy of your profile details, all saved skin screening results &amp; probabilities, and your AI Assistant chat history.
                      </p>
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full"
                    onClick={handleExportMyData}
                    disabled={settingsLoading}
                  >
                    <Download className="h-4 w-4 text-medical-600" />
                    {settingsLoading ? 'Preparing Data Export…' : 'Download My Data (.json)'}
                  </Button>
                </div>

                {/* Danger Zone: Permanent Account Deletion */}
                <form
                  onSubmit={handleDeleteAccount}
                  className="rounded-xl border border-red-200 bg-red-50/90 p-4 space-y-3"
                >
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="h-4.5 w-4.5 text-red-600 shrink-0 mt-0.5" />
                    <div className="space-y-1">
                      <p className="text-xs font-extrabold text-red-900">
                        Danger Zone — Permanently Delete Account
                      </p>
                      <p className="text-[11.5px] text-red-800 leading-relaxed">
                        This action cannot be undone. Your account, all skin screening history, uploaded images, Grad-CAM heatmaps, and saved AI Assistant chats will be permanently erased.
                      </p>
                    </div>
                  </div>

                  <div className="space-y-1">
                    <label className="text-[11.5px] font-bold text-red-900">
                      Type <code className="font-mono font-extrabold">DELETE</code> to confirm
                    </label>
                    <Input
                      type="text"
                      value={deleteConfirmText}
                      onChange={(e) => setDeleteConfirmText(e.target.value)}
                      placeholder="Type DELETE"
                      aria-label="Type DELETE to confirm account deletion"
                    />
                  </div>

                  <Button
                    type="submit"
                    variant="destructive"
                    className="w-full"
                    disabled={
                      settingsLoading || deleteConfirmText.trim().toUpperCase() !== 'DELETE'
                    }
                  >
                    <Trash2 className="h-4 w-4" />
                    {settingsLoading
                      ? 'Deleting Account…'
                      : 'Permanently Delete Account & All Data'}
                  </Button>
                </form>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {verifyStage === 'none' && !isCustomAuthenticated && (
      <Card>
        <CardHeader className="space-y-1">
          <CardTitle>
            {tab === 'register' && t('auth.registerHeading')}
            {tab === 'login' && t('auth.loginHeading')}
            {tab === 'otp' &&
              (otpPurpose === 'verify'
                ? 'Verify Your Email Address'
                : 'Sign In with Email OTP')}
            {tab === 'forgot' && t('auth.forgotHeading')}
            {tab === 'reset' && t('auth.resetHeading')}
          </CardTitle>
          <CardDescription>
            {tab === 'register' && t('auth.registerDesc')}
            {tab === 'login' && t('auth.loginDesc')}
            {tab === 'otp' &&
              'Receive a real 6-digit verification code directly in your email inbox and enter it below to verify your account.'}
            {tab === 'forgot' && t('auth.forgotDesc')}
            {tab === 'reset' && t('auth.resetDesc')}
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-4">
          {(tab === 'login' || tab === 'register') && (
            <div className="grid grid-cols-2 gap-1 rounded-xl border border-slate-200 bg-slate-100 p-1">
              <button
                type="button"
                onClick={() => {
                  setTab('login');
                  setError('');
                  setNotice('');
                }}
                className={`rounded-lg py-2 text-xs font-bold transition-colors ${
                  tab === 'login'
                    ? 'bg-white text-navy-900 shadow-sm'
                    : 'text-slate-600 hover:text-navy-900'
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setTab('register');
                  setError('');
                  setNotice('');
                }}
                className={`rounded-lg py-2 text-xs font-bold transition-colors ${
                  tab === 'register'
                    ? 'bg-white text-navy-900 shadow-sm'
                    : 'text-slate-600 hover:text-navy-900'
                }`}
              >
                Create Account
              </button>
            </div>
          )}

          {error && (
            <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-600" />
              <span>{error}</span>
            </div>
          )}

          {notice && (
            <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
              <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5 text-emerald-600" />
              <span>{notice}</span>
            </div>
          )}

          {tab === 'login' && (
            <form onSubmit={handleLogin} className="space-y-3.5">
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">
                  {t('auth.usernameOrEmail')}
                </label>
                <Input
                  type="text"
                  required
                  autoComplete="username"
                  placeholder="user@example.com"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">{t('auth.password')}</label>
                <Input
                  type="password"
                  required
                  autoComplete="current-password"
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <Button type="submit" className="w-full" disabled={loading || googleLoading}>
                <LogIn className="h-4 w-4" />
                {t('auth.signInBtn')}
              </Button>
              {firebaseConfig?.enabled && (
                <>
                  <div className="relative flex items-center py-0.5">
                    <div className="flex-grow border-t border-slate-200 dark:border-[#26302b]" />
                    <span className="mx-3 shrink-0 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      or
                    </span>
                    <div className="flex-grow border-t border-slate-200 dark:border-[#26302b]" />
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full"
                    disabled={loading || googleLoading}
                    onClick={handleGoogleSignIn}
                  >
                    <GoogleIcon />
                    {googleLoading ? 'Opening Google…' : 'Continue with Google'}
                  </Button>
                </>
              )}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-200/80 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    setTab('register');
                    setError('');
                    setNotice('');
                  }}
                  className="font-semibold text-slate-600 hover:text-navy-900"
                >
                  New here? <span className="text-medical-600 font-bold">Create account</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setTab('forgot');
                    setError('');
                  }}
                  className="inline-flex items-center gap-1 font-semibold text-medical-600 hover:text-medical-700"
                >
                  <span>{t('auth.forgotLink')}</span>
                  <span className="inline-block rtl:rotate-180" aria-hidden="true">&rarr;</span>
                </button>
              </div>
            </form>
          )}

          {tab === 'otp' && (
            <div className="space-y-4">
              {otpStep === 'request' ? (
                <form onSubmit={handleSendOtp} className="space-y-3.5">
                  {!error && otpConfig && !otpConfig.email_smtp_configured && (
                    <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-[11.5px] text-amber-950 leading-relaxed">
                      <strong>Email SMTP Setup Required:</strong> Configure{' '}
                      <code className="font-mono">SMTP_HOST</code>,{' '}
                      <code className="font-mono">SMTP_USER</code>, and{' '}
                      <code className="font-mono">SMTP_PASSWORD</code> in{' '}
                      <code className="font-mono">.env</code> to deliver real OTP emails.
                    </div>
                  )}
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-navy-900">Email Address</label>
                    <Input
                      type="email"
                      required
                      placeholder="you@example.com"
                      value={otpDestination}
                      onChange={(e) => setOtpDestination(e.target.value)}
                    />
                  </div>

                  {otpPurpose === 'login' && (
                    <div className="space-y-1">
                      <label className="text-xs font-bold text-navy-900">
                        Username{' '}
                        <span className="font-normal text-slate-500">(optional — for first-time sign-in)</span>
                      </label>
                      <Input
                        type="text"
                        placeholder="e.g. abhinivesh"
                        value={otpUsername}
                        onChange={(e) => setOtpUsername(e.target.value)}
                      />
                    </div>
                  )}

                  <Button type="submit" variant="medical" className="w-full" disabled={loading}>
                    <Mail className="h-4 w-4" />
                    {loading ? 'Sending Email OTP…' : 'Send 6-Digit Email OTP'}
                  </Button>
                </form>
              ) : (
                <form onSubmit={handleVerifyOtp} className="space-y-4">
                  <div className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                    <span className="text-slate-600 truncate">
                      Check your email inbox (<strong className="text-navy-900">{otpMaskedDest}</strong>)
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setOtpStep('request');
                        setError('');
                      }}
                      className="shrink-0 font-bold text-medical-600 hover:text-medical-700"
                    >
                      Change
                    </button>
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <label className="font-bold text-navy-900">Enter 6-Digit OTP</label>
                      <span
                        className={`font-mono text-[11px] font-bold ${
                          otpExpiresIn > 30 ? 'text-slate-600' : 'text-red-600'
                        }`}
                      >
                        {otpExpiresIn > 0
                          ? `Expires in ${formatCountdown(otpExpiresIn)}`
                          : 'OTP Expired'}
                      </span>
                    </div>
                    <div className="grid grid-cols-6 gap-2" dir="ltr">
                      {otpDigits.map((digit, idx) => (
                        <input
                          key={idx}
                          ref={(el) => {
                            otpInputsRef.current[idx] = el;
                          }}
                          type="text"
                          inputMode="numeric"
                          autoComplete={idx === 0 ? 'one-time-code' : 'off'}
                          maxLength={6}
                          value={digit}
                          onChange={(e) => handleOtpDigitChange(idx, e.target.value)}
                          onKeyDown={(e) => handleOtpKeyDown(idx, e)}
                          aria-label={`OTP digit ${idx + 1}`}
                          className="h-12 w-full rounded-xl border border-slate-300 bg-white text-center font-mono text-lg font-extrabold text-navy-900 focus:border-medical-500 focus:ring-2 focus:ring-medical-200 focus:outline-none"
                        />
                      ))}
                    </div>
                  </div>

                  <Button
                    type="submit"
                    variant="medical"
                    className="w-full"
                    disabled={loading || otpDigits.join('').length !== 6}
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    {loading
                      ? 'Verifying…'
                      : otpPurpose === 'verify'
                        ? 'Verify Email Address'
                        : 'Verify OTP & Sign In'}
                  </Button>

                  <div className="flex items-center justify-between text-xs pt-1">
                    <span className="text-slate-500">Didn&apos;t receive the email?</span>
                    <button
                      type="button"
                      disabled={loading || otpCooldown > 0}
                      onClick={() => handleSendOtp()}
                      className="inline-flex items-center gap-1 font-bold text-medical-600 hover:text-medical-700 disabled:opacity-50"
                    >
                      <RefreshCw className="h-3.5 w-3.5" />
                      {otpCooldown > 0 ? `Resend in ${otpCooldown}s` : 'Resend OTP'}
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}

          {tab === 'register' && (
            <form onSubmit={handleRegister} className="space-y-3.5">
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">{t('auth.username')}</label>
                <Input
                  type="text"
                  required
                  minLength={3}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">{t('auth.email')}</label>
                <Input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">{t('auth.password')}</label>
                <Input
                  type="password"
                  required
                  autoComplete="new-password"
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <Button type="submit" variant="medical" className="w-full" disabled={loading || googleLoading}>
                <UserPlus className="h-4 w-4" />
                {t('auth.createBtn')}
              </Button>
              {firebaseConfig?.enabled && (
                <>
                  <div className="relative flex items-center py-0.5">
                    <div className="flex-grow border-t border-slate-200 dark:border-[#26302b]" />
                    <span className="mx-3 shrink-0 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      or
                    </span>
                    <div className="flex-grow border-t border-slate-200 dark:border-[#26302b]" />
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    className="w-full"
                    disabled={loading || googleLoading}
                    onClick={handleGoogleSignIn}
                  >
                    <GoogleIcon />
                    {googleLoading ? 'Opening Google…' : 'Continue with Google'}
                  </Button>
                </>
              )}
              <div className="pt-2 border-t border-slate-200/80 text-center text-xs">
                <button
                  type="button"
                  onClick={() => {
                    setTab('login');
                    setError('');
                    setNotice('');
                  }}
                  className="font-semibold text-slate-600 hover:text-navy-900"
                >
                  Already have an account?{' '}
                  <span className="font-bold text-medical-600">Sign in</span>
                </button>
              </div>
            </form>
          )}

          {tab === 'forgot' && (
            <form onSubmit={handleForgot} className="space-y-3.5">
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">
                  {t('auth.registeredEmail')}
                </label>
                <Input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
              <Button type="submit" className="w-full" disabled={loading}>
                <KeyRound className="h-4 w-4" />
                {t('auth.requestResetBtn')}
              </Button>
              <div className="flex items-center justify-between pt-2 border-t border-slate-200/80 text-xs">
                <button
                  type="button"
                  onClick={() => {
                    setTab('login');
                    setError('');
                  }}
                  className="font-semibold text-slate-600 hover:text-navy-900"
                >
                  &larr; Back to Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setResetEmail(email.trim());
                    setTab('reset');
                  }}
                  className="font-semibold text-medical-600 hover:text-medical-700"
                >
                  I already have a reset code
                </button>
              </div>
            </form>
          )}

          {tab === 'reset' && (
            <form onSubmit={handleReset} className="space-y-3.5">
              {resetToken ? (
                <div className="space-y-1">
                  <label className="text-xs font-bold text-navy-900">{t('auth.resetToken')}</label>
                  <Input
                    type="text"
                    required
                    value={resetToken}
                    onChange={(e) => setResetToken(e.target.value)}
                  />
                </div>
              ) : (
                <>
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-navy-900">{t('auth.registeredEmail')}</label>
                    <Input
                      type="email"
                      required
                      value={resetEmail || email}
                      onChange={(e) => setResetEmail(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-xs font-bold text-navy-900">6-Digit Reset Code (from your email)</label>
                    <Input
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      required
                      maxLength={6}
                      placeholder="123456"
                      value={resetCode}
                      onChange={(e) => setResetCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                    />
                  </div>
                </>
              )}
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">{t('auth.newPassword')}</label>
                <Input
                  type="password"
                  required
                  minLength={6}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
              </div>
              <Button type="submit" variant="medical" className="w-full" disabled={loading}>
                <CheckCircle2 className="h-4 w-4" />
                {t('auth.updatePassBtn')}
              </Button>
              {!resetToken && (
                <button
                  type="button"
                  onClick={handleResendResetCode}
                  disabled={loading}
                  className="w-full text-center text-xs font-semibold text-medical-600 hover:text-medical-700"
                >
                  Didn&apos;t get the code? Send it again
                </button>
              )}
            </form>
          )}
        </CardContent>
      </Card>
      )}
    </div>
  );
}
