import { useEffect, useState } from "react";
import { api, type Profile } from "./api";
import { useText } from "./i18n";
import { Pending, Receipt, pick, useDates, useErrorText, useLoad } from "./ui";

const EXAMPLE = `name: Your Name
items:
  - id: acme
    kind: work
    title: { en: Backend Engineer, zh: 后端工程师 }
    org: { en: Acme, zh: Acme }
    start: 2022-03
    end: present
    skills: [Python, PostgreSQL]
    facts:
      - en: Reduced checkout errors by 31%.
        zh: 把结账错误减少了 31%。`;

export function Evidence() {
  const { t, lang } = useText();
  const dates = useDates();
  const { data, setData, error, reload } = useLoad(api.profile, "profile");
  const [source, setSource] = useState(false);
  if (!data) return <Pending error={error} retry={reload} />;
  const { profile } = data;
  const editing = source || data.version === 0;
  return (
    <div className="page">
      <div className="title-row">
        <div>
          <h1>{t("evidence")}</h1>
          {data.version > 0 && (
            <p className="summary">{[profile.name, t("years", { value: data.years }), t("facts", { value: data.facts })].filter(Boolean).join(" · ")}</p>
          )}
        </div>
        {data.version > 0 && (
          <div className="segments" role="group" aria-label={t("evidence")}>
            <button aria-pressed={!editing} onClick={() => setSource(false)}>{t("view_list")}</button>
            <button aria-pressed={editing} onClick={() => setSource(true)}>{t("view_source")}</button>
          </div>
        )}
      </div>
      {editing ? <Source data={data} onSaved={(saved) => { setData(saved); setSource(false); }} /> : profile.items.map((item) => (
        <section key={item.id} className="item">
          <div className="item-head">
            <h2>{pick(item.title, lang)}</h2>
            <p>{[pick(item.org, lang), dates(item)].filter(Boolean).join(" · ")}</p>
            {item.skills.length > 0 && <p className="skills">{item.skills.join(lang === "zh" ? "、" : ", ")}</p>}
          </div>
          <div className="receipts">
            {item.facts.map((_, i) => <Receipt key={i} item={item} fact={i} reference={`${item.id}.${i + 1}`} lang={lang} />)}
          </div>
        </section>
      ))}
    </div>
  );
}

function Source({ data, onSaved }: { data: Profile; onSaved: (profile: Profile) => void }) {
  const { t } = useText();
  const describe = useErrorText();
  const [text, setText] = useState(data.source);
  const [error, setError] = useState<unknown>(null);
  const dirty = text !== data.source;
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [dirty]);
  return (
    <form className="source" onSubmit={(event) => { event.preventDefault(); api.saveProfile(text, data.version).then(onSaved, setError); }}>
      <textarea aria-label={t("view_source")} spellCheck={false} value={text} placeholder={EXAMPLE} onChange={(event) => setText(event.target.value)} />
      <footer>
        <span role="status">{error !== null ? <span className="error">{describe(error)}</span> : dirty ? t("unsaved") : ""}</span>
        <button className="button primary" disabled={!dirty}>{t("save")}</button>
      </footer>
    </form>
  );
}
