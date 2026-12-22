import "@fontsource-variable/source-serif-4/index.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/latin-500.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import "./app.css";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Boards } from "./Boards";
import { Evidence } from "./Evidence";
import { LangContext, initialLang, translate, type Lang } from "./i18n";
import { JobPage } from "./JobPage";
import { Jobs } from "./Jobs";
import { Icon } from "./ui";

type Theme = "light" | "dark";

function initialTheme(): Theme {
  const saved = localStorage.getItem("claimcv.theme");
  if (saved === "light" || saved === "dark") return saved;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}
document.documentElement.dataset.theme = initialTheme();

function useRoute(): string {
  const [route, setRoute] = useState(location.hash.slice(1) || "/");
  useEffect(() => {
    const update = () => {
      setRoute(location.hash.slice(1) || "/");
      scrollTo(0, 0);
    };
    addEventListener("hashchange", update);
    return () => removeEventListener("hashchange", update);
  }, []);
  return route;
}

function App() {
  const route = useRoute();
  const [lang, setLang] = useState<Lang>(initialLang);
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const t = (key: Parameters<typeof translate<"ui">>[2]) => translate(lang, "ui", key);

  useEffect(() => {
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  }, [lang]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const switchLang = () => {
    const next = lang === "en" ? "zh" : "en";
    localStorage.setItem("claimcv.lang", next);
    setLang(next);
  };
  const switchTheme = () => {
    const next = theme === "light" ? "dark" : "light";
    localStorage.setItem("claimcv.theme", next);
    setTheme(next);
  };

  const job = /^\/jobs\/(\d+)$/.exec(route);
  const pages = [
    { href: "#/", label: t("jobs"), active: route === "/" || job !== null },
    { href: "#/evidence", label: t("evidence"), active: route.startsWith("/evidence") },
    { href: "#/boards", label: t("boards"), active: route === "/boards" },
  ];
  return (
    <LangContext value={lang}>
      <header className="top"><div>
        <a className="brand" href="#/"><img src="/icon.svg" alt="" width="24" height="24" />ClaimCV</a>
        <nav>
          {pages.map((page) => (
            <a key={page.href} href={page.href} aria-current={page.active ? "page" : undefined}>{page.label}</a>
          ))}
        </nav>
        <div className="tools">
          <button className="button quiet" lang={lang === "en" ? "zh-CN" : "en"} onClick={switchLang}>{t("language")}</button>
          <button className="button quiet square" onClick={switchTheme} aria-label={t(theme === "light" ? "to_dark" : "to_light")}>
            <Icon name={theme === "light" ? "moon" : "sun"} />
          </button>
        </div>
      </div></header>
      <main>
        {job ? <JobPage key={job[1]} id={Number(job[1])} />
          : route.startsWith("/evidence") ? <Evidence focus={route.split("/")[2]} />
          : route === "/boards" ? <Boards />
          : <Jobs />}
      </main>
    </LangContext>
  );
}

// The fonts come from this machine. Waiting for them keeps the letter from re-wrapping after it appears.
const fonts = ['400 1em "Source Serif 4 Variable"', '400 1em "IBM Plex Sans"', '600 1em "IBM Plex Sans"', '400 1em "IBM Plex Mono"'];
const ready = Promise.all(fonts.map((font) => document.fonts.load(font)));
const limit = new Promise((resolve) => setTimeout(resolve, 600));
void Promise.race([ready, limit]).catch(() => undefined).then(() => {
  createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
});
