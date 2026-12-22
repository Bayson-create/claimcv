import { useEffect, useRef, useState } from "react";
import { api, type Profile } from "./api";
import { useText } from "./i18n";
import { Confirm, Pending, Receipt, hasStash, pick, useDates, useErrorText, useLoad, useStash } from "./ui";

const EXAMPLE = `name: Your Name
email: you@example.com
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
        zh: 把结账错误减少了 31%。
`;

export function Evidence({ focus }: { focus?: string }) {
  const { t, lang } = useText();
  const dates = useDates();
  const { data, setData, error, reload } = useLoad(api.profile, "profile");
  const [source, setSource] = useState(() => hasStash("evidence"));
  useEffect(() => {
    const slip = focus && data ? document.getElementById(focus) : null;
    slip?.scrollIntoView({ block: "center" });
    slip?.classList.add("found");
  }, [focus, data]);
  if (!data) return <Pending error={error} retry={reload} />;
  const { profile } = data;
  const editing = source || data.version === 0;
  return (
    <div className="page">
      <div className="title-row">
        <div>
          <h1>{t("evidence")}</h1>
          {data.version > 0 && (
            <p className="summary">{[profile.name, t("years", { value: data.years }), t("facts", { value: data.facts })].filter(Boolean).map((part) => <span key={part}>{part}</span>)}</p>
          )}
        </div>
        {data.version > 0 && !editing && <button className="button" onClick={() => setSource(true)}>{t("edit")}</button>}
      </div>
      {editing ? <Source data={data} onClose={() => setSource(false)} onSaved={(saved) => { setData(saved); setSource(false); }} /> : profile.items.map((item) => (
        <section key={item.id} className="item">
          <div className="item-head">
            <h2>{pick(item.title, lang)}</h2>
            <p>{[pick(item.org, lang), dates(item)].filter(Boolean).join(" · ")}</p>
            {item.skills.length > 0 && <p className="skills">{item.skills.join(lang === "zh" ? "、" : ", ")}</p>}
          </div>
          <div className="receipts">
            {item.facts.map((_, i) => <Receipt key={i} item={item} fact={i} reference={`${item.id}.${i + 1}`} lang={lang} short />)}
          </div>
        </section>
      ))}
    </div>
  );
}

function Source({ data, onSaved, onClose }: { data: Profile; onSaved: (profile: Profile) => void; onClose: () => void }) {
  const { t } = useText();
  const describe = useErrorText();
  const stash = useStash("evidence", data.source);
  const [error, setError] = useState<unknown>(null);
  const [leaving, setLeaving] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const save = () => api.saveProfile(stash.text, data.version).then((saved) => { stash.clear(); onSaved(saved); }, setError);
  const load = async (picked: File | undefined) => {
    if (picked) await api.importResume(await picked.text()).then((result) => { setError(null); stash.change(result.source); }, setError);
    if (file.current) file.current.value = "";
  };
  return (
    <form className="source" onSubmit={(event) => { event.preventDefault(); void save(); }}>
      {data.version === 0 && (
        <div className="row">
          <button type="button" className="button" onClick={() => stash.change(EXAMPLE)}>{t("insert_example")}</button>
          <button type="button" className="button" onClick={() => file.current?.click()}>{t("import_resume")}</button>
          <input ref={file} type="file" accept=".json,application/json" hidden onChange={(event) => void load(event.target.files?.[0])} />
        </div>
      )}
      <textarea aria-label={t("evidence")} spellCheck={false} value={stash.text} onChange={(event) => stash.change(event.target.value)} />
      <footer>
        <span role="status">{error !== null ? <span className="error">{describe(error)}</span> : stash.dirty ? t("unsaved") : ""}</span>
        <div className="row">
          {data.version > 0 && <button type="button" className="button" onClick={() => (stash.dirty ? setLeaving(true) : onClose())}>{t("cancel")}</button>}
          <button className="button primary" disabled={!stash.dirty}>{t("save")}</button>
        </div>
      </footer>
      {leaving && <Confirm title={t("discard_question")} action={t("discard")} no={t("keep_editing")} onNo={() => setLeaving(false)} onYes={() => { stash.clear(); onClose(); }} />}
    </form>
  );
}
