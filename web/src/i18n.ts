import en from "../../src/claimcv/locales/en.json";
import zh from "../../src/claimcv/locales/zh.json";
import { createContext, useContext } from "react";

export type Lang = "en" | "zh";
type Messages = typeof en;
// Typed as the English file, so a missing Chinese key fails the build.
const catalogues: Record<Lang, Messages> = { en, zh };
type Section = keyof Messages;
type Values = Record<string, string | number>;

export function translate<S extends Section>(lang: Lang, section: S, key: keyof Messages[S], values: Values = {}) {
  let text = String(catalogues[lang][section][key] ?? String(key));
  for (const [name, value] of Object.entries(values)) text = text.replaceAll(`{${name}}`, String(value));
  return text;
}

export function initialLang(): Lang {
  const saved = localStorage.getItem("claimcv.lang");
  if (saved === "en" || saved === "zh") return saved;
  return navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en";
}

export const LangContext = createContext<Lang>("en");

export function useText() {
  const lang = useContext(LangContext);
  return {
    lang,
    t: (key: keyof Messages["ui"], values?: Values) => translate(lang, "ui", key, values),
    m: <S extends Section>(section: S, key: keyof Messages[S], values?: Values) =>
      translate(lang, section, key, values),
  };
}
export type { Messages };
