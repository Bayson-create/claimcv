import { useState, type ReactNode } from "react";
import { api, ApiError, type Item, type ItemBody, type ItemKind, type Profile, type Text } from "./api";
import { useText } from "./i18n";
import { Confirm, Dialog, Field, pick, useErrorText, useLeave } from "./ui";

const KINDS: ItemKind[] = ["work", "project", "education", "other"];
const both = (text: Text | null | undefined) => ({ en: text?.en ?? "", zh: text?.zh ?? "" });

/** People write a month in many ways; the evidence keeps one. What is no month stays as typed, and the server says so. */
export function tidyMonth(value: string): string {
  const text = value.trim();
  const names = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
  const word = /^([a-z]{3})[a-z]*\.?,?\s+(\d{4})$/i.exec(text);
  const found = word ? [word[2]!, String(names.indexOf(word[1]!.toLowerCase()) + 1)]
    : /^(\d{4})\s*[-./年]\s*(\d{1,2})\s*月?$/.exec(text)?.slice(1) ?? /^(\d{1,2})[-./](\d{4})$/.exec(text)?.slice(1).reverse();
  const month = Number(found?.[1]);
  return month >= 1 && month <= 12 ? `${found![0]}-${String(month).padStart(2, "0")}` : text;
}

/** One fact per line or bullet; a bullet may run over several lines. */
export function factLines(text: string): string[] {
  const bullet = /^\s*(?:[-*•·–]|\d{1,2}[.)、])\s+/;
  const lines = text.split("\n").filter((line) => line.trim());
  const bulleted = lines.some((line) => bullet.test(line));
  const facts: string[] = [];
  for (const line of lines) {
    const body = line.replace(bullet, "").trim().replace(/\s+/g, " ");
    if (bulleted && !bullet.test(line) && facts.length) facts[facts.length - 1] += ` ${body}`;
    else facts.push(body);
  }
  return facts;
}

/** One job, project or degree. A new one needs a single language; an existing one shows both, so neither goes stale. */
export function ItemForm({ profile, item, quote, uses, onSaved, onClose }: {
  /** Where its facts are cited, to be seen before it is deleted. */
  uses?: ReactNode;
  profile: Profile; item?: Item; quote?: string; onSaved: (saved: Profile) => void; onClose: () => void;
}) {
  const { t, m, lang } = useText();
  const describe = useErrorText();
  const nameless = !profile.profile.name;
  const [form, setForm] = useState({
    name: "", kind: item?.kind ?? "work" as ItemKind, title: both(item?.title), org: both(item?.org),
    start: item?.start ?? "", end: item?.end === "present" ? "" : item?.end ?? "", present: item ? item.end === "present" : false,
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
    work.then(onSaved, (e: unknown) => { setError(e); setBusy(false); });
  };
  const save = () => {
    // A new entry is typed once, in whichever language, and the server sees which one it is.
    const text = (value: Text) => (item ? value : value[lang]);
    const org = form.org.en.trim() || form.org.zh.trim() ? text(form.org) : null;
    const [start, end] = [tidyMonth(form.start), tidyMonth(form.end)];
    if ([start, form.present ? "" : end].some((month) => month && !/^\d{4}-\d{2}$/.test(month))) return setError(new ApiError("date_format"));
    const body: ItemBody = {
      ...(item ? { id: item.id } : { name: form.name, facts: factLines(form.fact) }),
      kind: form.kind, title: text(form.title), org,
      start: start || null, end: form.present ? (start || item?.end ? "present" : null) : end || null,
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
          <Field label={t("start")} placeholder={t("example", { value: "2022-03" })} tidy={tidyMonth} value={form.start} optional={form.kind !== "work"} onChange={(value) => set("start", value)} />
          <div>
            <Field label={t("end")} placeholder={t("example", { value: "2024-09" })} tidy={tidyMonth} value={form.end} disabled={form.present} optional={form.kind !== "work" || form.present} onChange={(value) => set("end", value)} />
            <label className="tick"><input type="checkbox" checked={form.present} onChange={(event) => set("present", event.target.checked)} />{t("present")}</label>
          </div>
        </div>
        <Field label={t("skills")} placeholder={t("example", { value: lang === "zh" ? "Python、数据分析" : "Python, data analysis" })} value={form.skills} optional onChange={(value) => set("skills", value)} />
        {!item && <Field label={t("fact")} rows={3} placeholder={t("example", { value: lang === "zh" ? "把结账错误减少了 31%。" : "Reduced checkout errors by 31%." })} value={form.fact} optional={!quote} onChange={(value) => set("fact", value)} />}
        <footer>
          {error !== null && <p className="error" role="alert">{describe(error)}</p>}
          {item && <button type="button" className="button quiet remove" disabled={busy} onClick={() => setDeleting(true)}>{t("delete")}</button>}
          <button type="button" className="button" onClick={leave}>{t("cancel")}</button>
          <button className="button primary" disabled={busy}>{t("save")}</button>
        </footer>
      </form>
      {confirm}
      {deleting && item && <Confirm title={t("delete_item_question", { value: pick(item.title, lang) })} action={t("delete")} onNo={() => setDeleting(false)}
        onYes={() => api.dropItem(item.id, profile.version).then(onSaved)}>
        <p>{t("facts", { value: item.facts.length })}</p>{uses}
      </Confirm>}
    </Dialog>
  );
}
