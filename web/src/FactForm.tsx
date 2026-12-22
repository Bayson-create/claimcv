import { useState, type ReactNode } from "react";
import { api, type Item, type Profile } from "./api";
import { useText } from "./i18n";
import { ItemForm } from "./ItemForm";
import { Confirm, Dialog, Field, pick, useErrorText, useLeave } from "./ui";

/** The entry whose employer the sentence names, or its title when it has no employer. Otherwise the person has to choose: a wrong employer is worse than one more click. */
function guess(items: Item[], quote = ""): string {
  const named = items.filter((entry) => {
    const text = entry.org ?? entry.title;
    return [text.en, text.zh].some((name) => name && quote.toLowerCase().includes(name.toLowerCase()));
  });
  return named.length === 1 ? named[0]!.id : "";
}

/** One fact in both languages, side by side, so that neither goes stale. */
export function FactForm({ profile, item, position, quote, uses, onSaved, onClose }: {
  /** Where the fact is cited, to be seen before it is deleted. */
  uses?: ReactNode;
  profile: Profile; item?: string; position?: number; quote?: string; onSaved: (saved: Profile) => void; onClose: () => void;
}) {
  const { t, lang } = useText();
  const describe = useErrorText();
  const { items } = profile.profile;
  const old = position ? items.find((entry) => entry.id === item)?.facts[position - 1] : undefined;
  const [home, setHome] = useState(item ?? (items.length ? guess(items, quote) : "new"));
  const [text, setText] = useState({ en: old?.en ?? "", zh: old?.zh ?? "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [deleting, setDeleting] = useState(false);
  const dirty = text.en !== (old?.en ?? "") || text.zh !== (old?.zh ?? "");
  const { leave, confirm } = useLeave(dirty, onClose);
  const run = (work: Promise<Profile>) => {
    setBusy(true);
    work.then(onSaved, (e: unknown) => { setError(e); setBusy(false); setDeleting(false); });
  };
  const save = () => run(api.setFact({ item: home, ...(position && { position }), ...text, base_version: profile.version }));
  if (home === "new") return <ItemForm profile={profile} quote={quote} onSaved={onSaved} onClose={onClose} />;
  const fields = lang === "zh" ? (["zh", "en"] as const) : (["en", "zh"] as const);
  return (
    <Dialog title={t(position ? "edit_fact" : "add_evidence")} onClose={leave}>
      <form onSubmit={(event) => { event.preventDefault(); save(); }}>
        {quote && <p className="quote">{quote}</p>}
        {!position && (
          <label className="field">
            <span>{t("belongs_to")}</span>
            <select value={home} required onChange={(event) => setHome(event.target.value)}>
              <option value="" disabled>{t("choose")}</option>
              {items.map((entry) => <option key={entry.id} value={entry.id}>{[pick(entry.title, lang), pick(entry.org, lang)].filter(Boolean).join(" · ")}</option>)}
              {!item && <option value="new" disabled={dirty}>{t("new_item")}</option>}
            </select>
          </label>
        )}
        {fields.map((name, i) => (
          <Field key={name} label={t(name === "en" ? "in_english" : "in_chinese")} rows={3} autoFocus={i === 0}
            optional={text[name === "en" ? "zh" : "en"].trim() !== ""} value={text[name]} onChange={(value) => setText({ ...text, [name]: value })} />
        ))}
        {error !== null && <p className="error" role="alert">{describe(error)}</p>}
        <footer>
          {position && <button type="button" className="button quiet remove" disabled={busy} onClick={() => setDeleting(true)}>{t("delete")}</button>}
          <button type="button" className="button" onClick={leave}>{t("cancel")}</button>
          <button className="button primary" disabled={busy || !(text.en.trim() || text.zh.trim())}>{t("save")}</button>
        </footer>
      </form>
      {confirm}
      {deleting && position && <Confirm title={t("delete_fact_question")} action={t("delete")} onNo={() => setDeleting(false)}
        onYes={() => run(api.dropFact(home, position, profile.version))}>
        <p className="quote">{pick(old, lang)}</p>{uses}
      </Confirm>}
    </Dialog>
  );
}
