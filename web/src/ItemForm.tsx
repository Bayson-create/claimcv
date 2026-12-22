import { useState } from "react";
import { api, type Item, type ItemBody, type ItemKind, type Profile, type Text } from "./api";
import { useText } from "./i18n";
import { Confirm, Dialog, Field, pick, useErrorText, useLeave } from "./ui";

const KINDS: ItemKind[] = ["work", "project", "education", "other"];
const both = (text: Text | null | undefined) => ({ en: text?.en ?? "", zh: text?.zh ?? "" });

/** One job, project or degree. A new one needs a single language; an existing one shows both, so neither goes stale. */
export function ItemForm({ profile, item, quote, onSaved, onClose }: {
  profile: Profile; item?: Item; quote?: string; onSaved: (saved: Profile) => void; onClose: () => void;
}) {
  const { t, m, lang } = useText();
  const describe = useErrorText();
  const nameless = !profile.profile.name;
  const [form, setForm] = useState({
    name: "", kind: item?.kind ?? "work" as ItemKind, title: both(item?.title), org: both(item?.org),
    start: item?.start ?? "", end: item?.end === "present" ? "" : item?.end ?? "", present: item ? item.end === "present" : true,
    skills: item?.skills.join(lang === "zh" ? "、" : ", ") ?? "", fact: "",
  });
  const [first] = useState(() => JSON.stringify(form));
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { leave, confirm } = useLeave(JSON.stringify(form) !== first, onClose);
  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm({ ...form, [key]: value });
  const run = (work: Promise<Profile>) => {
    setBusy(true);
    work.then(onSaved, (e: unknown) => { setError(e); setBusy(false); setDeleting(false); });
  };
  const save = () => {
    // A new entry is typed once, in whichever language, and the server sees which one it is.
    const text = (value: Text) => (item ? value : value[lang]);
    const org = form.org.en.trim() || form.org.zh.trim() ? text(form.org) : null;
    const body: ItemBody = {
      ...(item ? { id: item.id } : { name: form.name, facts: form.fact.trim() ? [form.fact.trim().replace(/\s+/g, " ")] : [] }),
      kind: form.kind, title: text(form.title), org,
      start: form.start || null, end: form.present ? (form.start || item?.end ? "present" : null) : form.end || null,
      skills: form.skills.split(/[,，、;；\n]/).map((skill) => skill.trim()).filter(Boolean),
    };
    run(api.putItem({ ...body, base_version: profile.version }));
  };
  const langs = item ? (lang === "zh" ? (["zh", "en"] as const) : (["en", "zh"] as const)) : [lang];
  const label = (key: "heading" | "organisation", name: "en" | "zh") => (item ? `${t(key)} · ${t(name === "en" ? "in_english" : "in_chinese")}` : t(key));
  const other = (name: "en" | "zh") => form.title[name === "en" ? "zh" : "en"].trim() !== "";
  return (
    <Dialog title={t(item ? "edit_item" : "add_item")} onClose={leave}>
      <form onSubmit={(event) => { event.preventDefault(); save(); }}>
        {quote && <p className="quote">{quote}</p>}
        {!item && nameless && <Field label={t("your_name")} value={form.name} onChange={(value) => set("name", value)} autoFocus />}
        {!item && (
          <div className="field">
            <span id="sort">{t("sort")}</span>
            <div className="segments" role="group" aria-labelledby="sort">
              {KINDS.map((kind) => <button key={kind} type="button" aria-pressed={form.kind === kind} onClick={() => set("kind", kind)}>{m("kind", kind)}</button>)}
            </div>
          </div>
        )}
        <div className="two">
          {langs.map((name, i) => <Field key={name} label={label("heading", name)} value={form.title[name]} optional={item && other(name)}
            autoFocus={i === 0 && !(nameless && !item)} onChange={(value) => set("title", { ...form.title, [name]: value })} />)}
          {langs.map((name) => <Field key={name} label={label("organisation", name)} value={form.org[name]} optional onChange={(value) => set("org", { ...form.org, [name]: value })} />)}
          <Field label={t("start")} placeholder={t("example", { value: "2022-03" })} pattern="\d{4}-(0[1-9]|1[0-2])" value={form.start} optional={form.kind !== "work"} onChange={(value) => set("start", value)} />
          <div>
            <Field label={t("end")} placeholder={t("example", { value: "2024-09" })} pattern="\d{4}-(0[1-9]|1[0-2])" value={form.end} disabled={form.present} optional={form.kind !== "work" || form.present} onChange={(value) => set("end", value)} />
            <label className="tick"><input type="checkbox" checked={form.present} onChange={(event) => set("present", event.target.checked)} />{t("present")}</label>
          </div>
        </div>
        <Field label={t("skills")} placeholder={t("example", { value: lang === "zh" ? "Python、数据分析" : "Python, data analysis" })} value={form.skills} optional onChange={(value) => set("skills", value)} />
        {!item && <Field label={t("fact")} rows={3} placeholder={t("example", { value: lang === "zh" ? "把结账错误减少了 31%。" : "Reduced checkout errors by 31%." })} value={form.fact} optional={!quote} onChange={(value) => set("fact", value)} />}
        {error !== null && <p className="error" role="alert">{describe(error)}</p>}
        <footer>
          {item && <button type="button" className="button quiet remove" disabled={busy} onClick={() => setDeleting(true)}>{t("delete")}</button>}
          <button type="button" className="button" onClick={leave}>{t("cancel")}</button>
          <button className="button primary" disabled={busy}>{t("save")}</button>
        </footer>
      </form>
      {confirm}
      {deleting && item && <Confirm title={t("delete_item_question", { value: pick(item.title, lang) })} action={t("delete")} onNo={() => setDeleting(false)}
        onYes={() => run(api.dropItem(item.id, profile.version))} />}
    </Dialog>
  );
}
