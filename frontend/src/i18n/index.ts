import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

// Only English is bundled eagerly; the 13 Indian languages lazy-load on demand
// (cuts initial entry JS bundle from ~876 KB down to ~130 KB while keeping 100% offline PWA caching).
import en from '../locales/en.json';

export const LANGUAGE_STORAGE_KEY = 'dermascan_language';

export type ScriptGroup = 'latin' | 'dravidian' | 'indic' | 'arabic';

export interface LanguageOption {
  code: string;
  nativeName: string;
  englishName: string;
  dir: 'ltr' | 'rtl';
  script: ScriptGroup;
}

export const LANGUAGES: LanguageOption[] = [
  { code: 'en', nativeName: 'English', englishName: 'English', dir: 'ltr', script: 'latin' },
  { code: 'ta', nativeName: 'தமிழ்', englishName: 'Tamil', dir: 'ltr', script: 'dravidian' },
  { code: 'hi', nativeName: 'हिन्दी', englishName: 'Hindi', dir: 'ltr', script: 'indic' },
  { code: 'te', nativeName: 'తెలుగు', englishName: 'Telugu', dir: 'ltr', script: 'dravidian' },
  { code: 'ml', nativeName: 'മലയാളം', englishName: 'Malayalam', dir: 'ltr', script: 'dravidian' },
  { code: 'kn', nativeName: 'ಕನ್ನಡ', englishName: 'Kannada', dir: 'ltr', script: 'dravidian' },
  { code: 'bn', nativeName: 'বাংলা', englishName: 'Bengali', dir: 'ltr', script: 'indic' },
  { code: 'mr', nativeName: 'मराठी', englishName: 'Marathi', dir: 'ltr', script: 'indic' },
  { code: 'gu', nativeName: 'ગુજરાતી', englishName: 'Gujarati', dir: 'ltr', script: 'indic' },
  { code: 'pa', nativeName: 'ਪੰਜਾਬੀ', englishName: 'Punjabi', dir: 'ltr', script: 'indic' },
  { code: 'or', nativeName: 'ଓଡ଼ିଆ', englishName: 'Odia', dir: 'ltr', script: 'indic' },
  { code: 'as', nativeName: 'অসমীয়া', englishName: 'Assamese', dir: 'ltr', script: 'indic' },
  { code: 'ur', nativeName: 'اردو', englishName: 'Urdu', dir: 'ltr', script: 'arabic' },
  { code: 'ks', nativeName: 'कॉशुर', englishName: 'Kashmiri', dir: 'ltr', script: 'indic' },
];

const SUPPORTED_CODES = new Set(LANGUAGES.map((l) => l.code));

const LOCALE_LOADERS: Record<string, () => Promise<{ default: Record<string, any> }>> = {
  ta: () => import('../locales/ta.json'),
  hi: () => import('../locales/hi.json'),
  te: () => import('../locales/te.json'),
  ml: () => import('../locales/ml.json'),
  kn: () => import('../locales/kn.json'),
  bn: () => import('../locales/bn.json'),
  mr: () => import('../locales/mr.json'),
  gu: () => import('../locales/gu.json'),
  pa: () => import('../locales/pa.json'),
  or: () => import('../locales/or.json'),
  as: () => import('../locales/as.json'),
  ur: () => import('../locales/ur.json'),
  ks: () => import('../locales/ks.json'),
};

export const RTL_LANGUAGES = new Set(
  LANGUAGES.filter((l) => l.dir === 'rtl').map((l) => l.code)
);

export function getLanguageMeta(code?: string): LanguageOption {
  const target = code || i18n.language || 'en';
  return LANGUAGES.find((l) => l.code === target) || LANGUAGES[0];
}

export function getDirection(code?: string): 'ltr' | 'rtl' {
  return getLanguageMeta(code).dir;
}

export function isRtlLanguage(code?: string): boolean {
  return getDirection(code) === 'rtl';
}

export function applyDocumentLanguage(code: string) {
  if (typeof document === 'undefined') return;
  const meta = getLanguageMeta(code);
  document.documentElement.lang = meta.code;
  document.documentElement.dir = meta.dir;
  document.documentElement.dataset.script = meta.script;
  if (document.body) {
    document.body.dir = meta.dir;
  }
}

export async function ensureLocaleLoaded(code: string): Promise<void> {
  const norm = (code || 'en').toLowerCase().split('-')[0];
  if (norm === 'en' || i18n.hasResourceBundle(norm, 'translation')) return;
  const loader = LOCALE_LOADERS[norm];
  if (loader) {
    const mod = await loader();
    i18n.addResourceBundle(norm, 'translation', mod.default, true, true);
  }
}

export async function switchLanguage(code: string): Promise<void> {
  const norm = SUPPORTED_CODES.has(code) ? code : 'en';
  await ensureLocaleLoaded(norm);
  await i18n.changeLanguage(norm);
  applyDocumentLanguage(norm);
}

function getInitialLanguage(): string {
  try {
    const saved = localStorage.getItem(LANGUAGE_STORAGE_KEY);
    if (saved && SUPPORTED_CODES.has(saved)) {
      return saved;
    }
  } catch {
    // ignore storage errors
  }
  return 'en';
}

const initialLng = getInitialLanguage();

i18n.use(initReactI18next).init({
  resources: { en: { translation: en } },
  lng: 'en',
  fallbackLng: 'en',
  interpolation: {
    escapeValue: false,
  },
  react: {
    useSuspense: false,
  },
});

if (initialLng !== 'en') {
  switchLanguage(initialLng).catch(() => {});
} else {
  applyDocumentLanguage('en');
}

i18n.on('languageChanged', (lng) => {
  applyDocumentLanguage(lng);
  try {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, lng);
  } catch {
    // ignore storage errors
  }
});

/**
 * Helper to resolve translated category name/group/desc/triage while keeping
 * the underlying ML model prediction code & numerical probability untouched.
 */
export function getLocalizedCategory(
  code: string,
  fallback: { name?: string; group?: string; desc?: string; triage?: string } = {}
) {
  const key = (code || '').toLowerCase();
  const hasCat = i18n.exists(`categories.${key}.name`);
  if (!hasCat) {
    return {
      name: fallback.name || code,
      group: fallback.group || '',
      desc: fallback.desc || '',
      triage: fallback.triage || '',
    };
  }
  return {
    name: i18n.t(`categories.${key}.name`, { defaultValue: fallback.name || code }),
    group: i18n.t(`categories.${key}.group`, { defaultValue: fallback.group || '' }),
    desc: i18n.t(`categories.${key}.desc`, { defaultValue: fallback.desc || '' }),
    triage: i18n.t(`categories.${key}.triage`, { defaultValue: fallback.triage || '' }),
  };
}

export default i18n;
