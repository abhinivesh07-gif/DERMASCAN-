import React, { useState } from 'react';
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
} from 'lucide-react';
import LanguageSelector from '../components/LanguageSelector';
import {
  authLogin,
  authRegister,
  authLogout,
  authForgotPassword,
  authResetPassword,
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

interface AuthPageProps {
  currentUser: { id: number; username: string; email: string } | null;
  onUserChange: (user: any) => void;
}

type AuthTab = 'login' | 'register' | 'forgot' | 'reset';

export default function AuthPage({ currentUser, onUserChange }: AuthPageProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [tab, setTab] = useState<AuthTab>('login');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');

  const isCustomAuthenticated =
    Boolean(localStorage.getItem('dermascan_token')) &&
    currentUser &&
    currentUser.username !== 'local_user';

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
          <CardContent className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-navy-900 text-medical-300">
                <UserCircle2 className="h-6 w-6" />
              </div>
              <div>
                <p className="text-sm font-bold text-navy-900">{currentUser.username}</p>
                <p className="text-xs text-slate-600">{currentUser.email}</p>
              </div>
            </div>
            <Button variant="destructive" size="sm" onClick={handleLogout} disabled={loading}>
              <LogOut className="h-4 w-4 rtl:rotate-180" />
              {t('auth.logout')}
            </Button>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-1.5 rounded-xl bg-slate-100 p-1">
            {[
              { key: 'login', label: t('auth.tabLogin'), icon: LogIn },
              { key: 'register', label: t('auth.tabRegister'), icon: UserPlus },
              { key: 'forgot', label: t('auth.tabForgot'), icon: KeyRound },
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
                  }}
                  className={`flex min-w-0 items-center justify-center gap-1.5 rounded-lg px-2.5 py-2 text-xs font-bold leading-snug text-center transition-all ${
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
            {tab === 'register' && t('auth.registerHeading')}
            {tab === 'forgot' && t('auth.forgotHeading')}
            {tab === 'reset' && t('auth.resetHeading')}
          </CardTitle>
          <CardDescription>
            {tab === 'login' && t('auth.loginDesc')}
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
              <button
                type="button"
                onClick={() => {
                  setTab('forgot');
                  setError('');
                }}
                className="w-full inline-flex items-center justify-center gap-1 text-center text-xs font-semibold text-medical-600 hover:text-medical-700"
              >
                <span>{t('auth.forgotLink')}</span>
                <span className="inline-block rtl:rotate-180" aria-hidden="true">&rarr;</span>
              </button>
            </form>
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

      {/* Language & Display Preferences (Settings) */}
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
