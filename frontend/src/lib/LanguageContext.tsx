import { createContext, useContext, useState } from "react";
import type { ReactNode } from "react";
import { translations } from "./i18n";
import type { Lang, Translations } from "./i18n";

interface LanguageCtx {
  lang: Lang;
  t: Translations;
  toggle: () => void;
}

const LANG_KEY = "fuelwatch:lang";

const LanguageContext = createContext<LanguageCtx>({
  lang: "en",
  t: translations["en"],
  toggle: () => {},
});

function initialLang(): Lang {
  const stored = localStorage.getItem(LANG_KEY);
  return stored === "ar" || stored === "en" ? stored : "en";
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>(initialLang);

  function toggle() {
    setLang((l) => {
      const next = l === "en" ? "ar" : "en";
      localStorage.setItem(LANG_KEY, next);
      return next;
    });
  }

  return (
    <LanguageContext.Provider value={{ lang, t: translations[lang] as Translations, toggle }}>
      <div dir={lang === "ar" ? "rtl" : "ltr"} lang={lang}>
        {children}
      </div>
    </LanguageContext.Provider>
  );
}

export const useLanguage = () => useContext(LanguageContext);
