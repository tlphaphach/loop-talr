import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import en from "./en.json";
import vi from "./vi.json";
import { getPreferences, setPreference } from "../api/client";
import type { Language } from "../types";

const DICTIONARIES: Record<Language, typeof en> = { en, vi };
const STORAGE_KEY = "looptalr_lang";

interface I18nContextValue {
  lang: Language;
  setLang: (lang: Language) => void;
  t: (path: string) => string;
}

const I18nContext = createContext<I18nContextValue | null>(null);

function resolvePath(obj: Record<string, unknown>, path: string): string {
  const parts = path.split(".");
  let curr: unknown = obj;
  for (const part of parts) {
    if (curr && typeof curr === "object" && part in curr) {
      curr = (curr as Record<string, unknown>)[part];
    } else {
      return path;
    }
  }
  return typeof curr === "string" ? curr : path;
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Language>(() => {
    const saved = localStorage.getItem(STORAGE_KEY);
    return saved === "en" || saved === "vi" ? saved : "vi";
  });

  useEffect(() => {
    let active = true;
    getPreferences()
      .then((prefs) => {
        if (!active) return;
        const remote = prefs.ui_language;
        if (remote === "en" || remote === "vi") {
          setLangState(remote);
          localStorage.setItem(STORAGE_KEY, remote);
        }
      })
      .catch(() => {
        // Offline/startup tolerance: keep localStorage language
      });
    return () => {
      active = false;
    };
  }, []);

  const setLang = useCallback((next: Language) => {
    setLangState(next);
    localStorage.setItem(STORAGE_KEY, next);
    setPreference("ui_language", next).catch(() => {
      // Ignore if backend temporarily unavailable
    });
  }, []);

  const t = useCallback(
    (path: string) => {
      return resolvePath(DICTIONARIES[lang] as unknown as Record<string, unknown>, path);
    },
    [lang]
  );

  return <I18nContext.Provider value={{ lang, setLang, t }}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    throw new Error("useI18n must be used within I18nProvider");
  }
  return ctx;
}
