import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AnimatePresence, motion } from 'framer-motion';
import { Globe, Check, ChevronDown } from 'lucide-react';
import { LANGUAGES, getLanguageMeta, switchLanguage } from '../i18n';

export default function LanguageSelector({ compact = false }) {
  const { i18n, t } = useTranslation();
  const [open, setOpen] = useState(false);
  const containerRef = useRef(null);

  const current = getLanguageMeta(i18n.language);

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    const handleEsc = (e) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleEsc);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleEsc);
    };
  }, []);

  const handleSelect = (code) => {
    switchLanguage(code);
    setOpen(false);
  };

  return (
    <div ref={containerRef} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={t('nav.selectLanguage')}
        className="inline-flex h-9 items-center justify-center gap-1 sm:gap-1.5 rounded-xl border border-slate-200 bg-slate-50/90 dark:bg-[#171c1a] dark:border-[#2a332f] px-2 sm:px-2.5 text-xs font-semibold leading-normal text-navy-900 hover:border-slate-300 hover:bg-slate-100 dark:hover:bg-[#1f2623] transition-colors whitespace-nowrap"
      >
        <Globe className="h-3.5 w-3.5 text-medical-600 shrink-0" />
        <span
          lang={current.code}
          className={compact ? 'max-w-[54px] sm:max-w-[78px] truncate' : 'max-w-[112px] truncate'}
        >
          {current.nativeName}
        </span>
        <ChevronDown
          className={`h-3 w-3 shrink-0 text-slate-500 transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            role="listbox"
            data-lenis-prevent
            aria-label={t('nav.selectLanguage')}
            initial={{ opacity: 0, y: -8, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -6, scale: 0.96 }}
            transition={{ type: 'spring', stiffness: 460, damping: 32 }}
            className="fixed inset-x-3 top-16 mx-auto w-auto max-w-sm sm:absolute sm:inset-auto sm:end-0 sm:top-auto sm:mx-0 sm:mt-2 sm:w-64 max-h-[75vh] overflow-y-auto rounded-2xl border border-slate-200 bg-white p-1.5 shadow-xl z-50 origin-top sm:origin-top-right"
          >
            <div className="px-2.5 py-2 border-b border-slate-100 mb-1 flex items-center justify-between gap-2">
              <span className="text-[11px] font-extrabold text-navy-900 truncate">
                {t('nav.selectLanguage')}
              </span>
              <span className="shrink-0 rounded-md bg-medical-100 px-1.5 py-0.5 text-[10px] font-bold text-medical-700 bidi-isolate">
                14
              </span>
            </div>
            <div className="grid gap-0.5">
              {LANGUAGES.map((lang) => {
                const active = lang.code === current.code;
                return (
                  <button
                    key={lang.code}
                    type="button"
                    role="option"
                    aria-selected={active}
                    onClick={() => handleSelect(lang.code)}
                    className={`flex min-h-[38px] w-full items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 text-start text-xs leading-normal transition-colors ${
                      active
                        ? 'bg-navy-900 text-white font-bold'
                        : 'text-slate-700 hover:bg-medical-50 hover:text-navy-900 font-medium'
                    }`}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        lang={lang.code}
                        dir={lang.dir}
                        className="text-[13px] leading-snug truncate"
                      >
                        {lang.nativeName}
                      </span>
                      {lang.code !== 'en' && (
                        <span
                          dir="ltr"
                          className={`text-[10px] shrink-0 ${
                            active ? 'text-cyan-200' : 'text-slate-400'
                          }`}
                        >
                          {lang.englishName}
                        </span>
                      )}
                    </div>
                    {active && <Check className="h-3.5 w-3.5 shrink-0 text-cyan-300" />}
                  </button>
                );
              })}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
