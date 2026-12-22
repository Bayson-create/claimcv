import { useEffect, useRef, useState } from "react";
import { api, ApiError, type Item, type Profile } from "./api";
import { FactForm } from "./FactForm";
import { ItemForm } from "./ItemForm";
import { useText } from "./i18n";
import { Confirm, Icon, Pending, Receipt, hasStash, pick, useDates, useErrorText, useLoad, useNotice, useStash } from "./ui";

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
  const [form, setForm] = useState<{ item: string; position?: number } | null>(null);
  const [entry, setEntry] = useState<Item | "new" | null>(null);
  const [failed, setFailed] = useState<unknown>(null);
  const describe = useErrorText();
  const file = useRef<HTMLInputElement>(null);
  const { setNotice, toast } = useNotice();
  useEffect(() => {
    const slip = focus && data ? document.getElementById(focus) : null;
    slip?.scrollIntoView({ block: "center" });
    slip?.classList.add("found");
  }, [focus, data]);
  if (!data) return <Pending error={error} retry={reload} />;
  const { profile } = data;
  const accept = (next: Profile) => { setData(next); setSource(false); setForm(null); setEntry(null); setFailed(null); setNotice(t("saved")); };
  const load = async (picked: File | undefined) => {
    if (picked) await api.importResume(await picked.text()).then((result) => api.saveProfile(result.source, data.version)).then(accept, setFailed);
    if (file.current) file.current.value = "";
  };
  return (
    <div className="page">
      <div className="title-row">
        <div>
          <h1>{t("evidence")}</h1>
          {data.version > 0 && (
            <p className="summary">{[profile.name, t("years", { value: data.years }), t("facts", { value: data.facts })].filter(Boolean).map((part) => <span key={part}>{part}</span>)}</p>
          )}
        </div>
        {!source && <div className="row"><button className="button" onClick={() => setSource(true)}>{t("source")}</button>
          {profile.items.length > 0 && <button className="button primary" onClick={() => setEntry("new")}><Icon name="plus" />{t("add_item")}</button>}</div>}
      </div>
      {!source && profile.items.length === 0 && (
        <div className="empty">
          <p>{t("no_evidence_yet")}</p>
          <div className="row">
            <button className="button primary" onClick={() => setEntry("new")}><Icon name="plus" />{t("add_item")}</button>
            {data.version === 0 && <button className="button" onClick={() => file.current?.click()}>{t("import_resume")}</button>}
            <input ref={file} type="file" accept=".json,application/json" hidden onChange={(event) => void load(event.target.files?.[0])} />
          </div>
          {failed !== null && <p className="error" role="alert">{describe(failed)}</p>}
        </div>
      )}
      {source ? <Source data={data} onClose={() => setSource(false)} onSaved={accept} /> : profile.items.map((item) => (
        <section key={item.id} className="item">
          <div className="item-head">
            <h2>{pick(item.title, lang)}<button className="button quiet square" aria-label={`${t("edit_item")} ${pick(item.title, lang)}`} onClick={() => setEntry(item)}><Icon name="pen" /></button></h2>
            <p>{[pick(item.org, lang), dates(item)].filter(Boolean).join(" · ")}</p>
            {item.skills.length > 0 && <p className="skills">{item.skills.join(lang === "zh" ? "、" : ", ")}</p>}
          </div>
          <div className="receipts">
            {item.facts.map((_, i) => <Receipt key={i} item={item} fact={i} reference={`${item.id}.${i + 1}`} lang={lang} short onEdit={() => setForm({ item: item.id, position: i + 1 })}>
              {data.disagree.includes(`${item.id}.${i + 1}`) && <span className="tag review"><Icon name="question" />{t("disagree")}</span>}
            </Receipt>)}
            <button className="add" onClick={() => setForm({ item: item.id })}><Icon name="plus" />{t("add_evidence")}</button>
          </div>
        </section>
      ))}
      {form && <FactForm profile={data} {...form} onClose={() => setForm(null)} onSaved={accept} />}
      {entry && <ItemForm profile={data} item={entry === "new" ? undefined : entry} onClose={() => setEntry(null)} onSaved={accept} />}
      {toast}
    </div>
  );
}

function Source({ data, onSaved, onClose }: { data: Profile; onSaved: (profile: Profile) => void; onClose: () => void }) {
  const { t } = useText();
  const describe = useErrorText();
  const stash = useStash("evidence", data.source);
  const [error, setError] = useState<unknown>(null);
  const [leaving, setLeaving] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const line = error instanceof ApiError ? error.line : null;
    if (!line || !area.current) return;
    const lines = stash.text.split("\n");
    const start = lines.slice(0, line - 1).join("\n").length + (line > 1 ? 1 : 0);
    area.current.focus();
    area.current.setSelectionRange(start, start + (lines[line - 1]?.length ?? 0));
    area.current.scrollTop = Math.max(0, (line - 4) * parseFloat(getComputedStyle(area.current).lineHeight));
  }, [error]); // eslint-disable-line
  const save = () => api.saveProfile(stash.text, data.version).then((saved) => { stash.clear(); onSaved(saved); }, setError);
  return (
    <form className="source" onSubmit={(event) => { event.preventDefault(); void save(); }}>
      {data.version === 0 && (
        <div className="row">
          <button type="button" className="button" onClick={() => stash.change(EXAMPLE)}>{t("insert_example")}</button>
        </div>
      )}
      <textarea ref={area} aria-label={t("evidence")} spellCheck={false} value={stash.text} onChange={(event) => stash.change(event.target.value)} />
      <footer>
        <span role="status">{error !== null ? <span className="error">{describe(error)}</span> : stash.dirty ? t("unsaved") : ""}</span>
        <div className="row">
          <button type="button" className="button" onClick={() => (stash.dirty ? setLeaving(true) : onClose())}>{t("cancel")}</button>
          <button className="button primary" disabled={!stash.dirty}>{t("save")}</button>
        </div>
      </footer>
      {leaving && <Confirm title={t("discard_question")} action={t("discard")} no={t("keep_editing")} onNo={() => setLeaving(false)} onYes={() => { stash.clear(); onClose(); }} />}
    </form>
  );
}
