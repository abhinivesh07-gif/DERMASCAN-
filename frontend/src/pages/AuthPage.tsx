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
  Globe,
  Mail,
  RefreshCw,
  BadgeCheck,
} from 'lucide-react';
import LanguageSelector from '../components/LanguageSelector';
import {
  authLogin,
  authRegister,
  authLogout,
  authForgotPassword,
  authResetPassword,
  fetchOtpConfig,
  sendAuthOtp,
  verifyAuthOtp,
} from '../services/api';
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
}

interface AuthPageProps {
  currentUser: AuthUser | null;
  onUserChange: (user: any) => void;
}

type AuthTab = 'login' | 'otp' | 'register' | 'forgot' | 'reset';
type OtpPurpose = 'login' | 'verify';

function formatCountdown(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
}

export default function AuthPage({ currentUser, onUserChange }: AuthPageProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [tab, setTab] = useState<AuthTab>('login');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Standard password auth fields
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');

  // Email OTP state
  const [otpPurpose, setOtpPurpose] = useState<OtpPurpose>('login');
  const [otpDestination, setOtpDestination] = useState('');
  const [otpUsername, setOtpUsername] = useState('');
  const [otpStep, setOtpStep] = useState<'request' | 'verify'>('request');
  const [otpDigits, setOtpDigits] = useState<string[]>(['', '', '', '', '', '']);
  const [otpMaskedDest, setOtpMaskedDest] = useState('');
  const [otpConfig, setOtpConfig] = useState<{ email_smtp_configured?: boolean } | null>(null);
  const [otpExpiresIn, setOtpExpiresIn] = useState<number>(0);
  const [otpCooldown, setOtpCooldown] = useState<number>(0);
  const otpInputsRef = useRef<Array<HTMLInputElement | null>>([]);

  useEffect(() => {
    fetchOtpConfig()
      .then((cfg) => setOtpConfig(cfg))
      .catch(() => {});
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
      onUserChange(session.user);
      navigate('/dashboard');
    } catch (err: any) {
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
      onUserChange(session.user);
      navigate('/dashboard');
    } catch (err: any) {
      setError(err.message || 'Registration failed.');
    } finally {
      setLoading(false);
    }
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
      setOtpDestination(res.destination || dest);
      setOtpMaskedDest(res.masked_destination || dest);
      setOtpExpiresIn(res.expires_in_seconds || 300);
      setOtpCooldown(res.cooldown_seconds || 20);
      setOtpDigits(['', '', '', '', '', '']);
      setOtpStep('verify');
      setNotice(res.message || 'A 6-digit OTP has been sent to your email inbox.');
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
      });
      onUserChange(res.user);
      setNotice(res.message || 'Email verified successfully!');
      if (otpPurpose === 'verify') {
        setOtpStep('request');
        setOtpDigits(['', '', '', '', '', '']);
      } else {
        navigate('/dashboard');
      }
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
      const res = await authForgotPassword(email);
      setNotice(res.message);
      if (res.offline_reset_token) {
        setResetToken(res.offline_reset_token);
        setTab('reset');
      }
    } catch (err: any) {
      setError(err.message || 'Could not initiate password reset.');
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
      const res = await authResetPassword({
        reset_token: resetToken,
        new_password: newPassword,
      });
      setNotice(res.message);
      setPassword('');
      setNewPassword('');
      setResetToken('');
      setTab('login');
    } catch (err: any) {
      setError(err.message || 'Password reset failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    setLoading(true);
    await authLogout();
    onUserChange(null);
    setNotice('Logged out safely.');
    setLoading(false);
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

      {isCustomAuthenticated && currentUser && (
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
                    setTab('otp');
                    resetOtpFlow('verify', currentUser.email || '');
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

      <Card>
        <CardHeader>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 rounded-xl bg-slate-100 p-1">
            {[
              { key: 'login', label: t('auth.tabLogin'), icon: LogIn },
              { key: 'otp', label: 'Email OTP', icon: Mail },
              { key: 'register', label: t('auth.tabRegister'), icon: UserPlus },
              { key: 'forgot', label: 'Reset', icon: KeyRound },
            ].map(({ key, label, icon: Icon }) => {
              const active = tab === key || (key === 'forgot' && tab === 'reset');
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => {
                    setTab(key as AuthTab);
                    setError('');
                    setNotice('');
                    if (key === 'otp') {
                      setOtpPurpose('login');
                    }
                  }}
                  className={`flex min-w-0 items-center justify-center gap-1.5 rounded-lg px-2 py-2 text-xs font-bold leading-snug text-center transition-all ${
                    active ? 'bg-navy-900 text-white shadow-sm' : 'text-slate-600 hover:text-navy-900'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate">{label}</span>
                </button>
              );
            })}
          </div>
          <CardTitle className="pt-3">
            {tab === 'login' && t('auth.loginHeading')}
            {tab === 'otp' &&
              (otpPurpose === 'verify'
                ? 'Verify Your Email Address'
                : 'Sign In with Email OTP')}
            {tab === 'register' && t('auth.registerHeading')}
            {tab === 'forgot' && t('auth.forgotHeading')}
            {tab === 'reset' && t('auth.resetHeading')}
          </CardTitle>
          <CardDescription>
            {tab === 'login' && t('auth.loginDesc')}
            {tab === 'otp' &&
              'Receive a real 6-digit verification code directly in your email inbox and enter it below to access your account.'}
            {tab === 'register' && t('auth.registerDesc')}
            {tab === 'forgot' && t('auth.forgotDesc')}
            {tab === 'reset' && t('auth.resetDesc')}
          </CardDescription>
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

          {tab === 'login' && (
            <form onSubmit={handleLogin} className="space-y-3.5">
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">
                  {t('auth.usernameOrEmail')}
                </label>
                <Input
                  type="text"
                  required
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
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <Button type="submit" className="w-full" disabled={loading}>
                <LogIn className="h-4 w-4" />
                {t('auth.signInBtn')}
              </Button>
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => {
                    setTab('otp');
                    resetOtpFlow('login', '');
                  }}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-navy-800 hover:text-medical-700"
                >
                  <Mail className="h-3.5 w-3.5 text-medical-600" />
                  Sign in with Email OTP
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setTab('forgot');
                    setError('');
                  }}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-medical-600 hover:text-medical-700"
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
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <Button type="submit" variant="medical" className="w-full" disabled={loading}>
                <UserPlus className="h-4 w-4" />
                {t('auth.createBtn')}
              </Button>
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
              <button
                type="button"
                onClick={() => setTab('reset')}
                className="w-full text-center text-xs font-semibold text-medical-600 hover:text-medical-700"
              >
                {t('auth.haveTokenLink')}
              </button>
            </form>
          )}

          {tab === 'reset' && (
            <form onSubmit={handleReset} className="space-y-3.5">
              <div className="space-y-1">
                <label className="text-xs font-bold text-navy-900">{t('auth.resetToken')}</label>
                <Input
                  type="text"
                  required
                  value={resetToken}
                  onChange={(e) => setResetToken(e.target.value)}
                />
              </div>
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
            </form>
          )}
        </CardContent>
      </Card>

      {/* Language & Display Preferences */}
      <Card>
        <CardContent className="flex flex-wrap items-center justify-between gap-4 p-5">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-medical-50 text-medical-600 border border-medical-200">
              <Globe className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-bold text-navy-900">{t('nav.selectLanguage')}</p>
              <p className="text-xs text-slate-500">{t('nav.tagline')}</p>
            </div>
          </div>
          <LanguageSelector />
        </CardContent>
      </Card>
    </div>
  );
}
