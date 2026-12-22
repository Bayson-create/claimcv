import { useState } from "react";
import { api, type Profile } from "./api";
import { useText } from "./i18n";
import { Dialog, Field, pick, useErrorText } from "./ui";

/** One fact in both languages, side by side, so that neither goes stale. */
export function FactForm({ profile, item, position, quote, onSaved, onClose }: {
  profile: Profile; item?: string; position?: number; quote?: string; onSaved: (saved: Profile) => void; onClose: () => void;
}) {
  const { t, lang } = useText();
  const describe = useErrorText();
  const { items } = profile.profile;
  const old = position ? items.find((entry) => entry.id === item)?.facts[position - 1] : undefined;
  const [home, setHome] = useState(item ?? items[0]?.id ?? "");
  const [text, setText] = useState({ en: old?.en ?? "", zh: old?.zh ?? "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const save = () => {
    setBusy(true);
    api.setFact({ item: home, ...(position && { position }), ...text, base_version: profile.version })
      .then(onSaved, (e: unknown) => { setError(e); setBusy(false); });
  };
  const fields = lang === "zh" ? (["zh", "en"] as const) : (["en", "zh"] as const);
  return (
    <Dialog title={t(position ? "edit_fact" : "add_evidence")} onClose={onClose}>
      <form onSubmit={(event) => { event.preventDefault(); save(); }}>
        {quote && <p className="quote">{quote}</p>}
        {!position && (
          <label className="field">
            <span>{t("belongs_to")}</span>
            <select value={home} onChange={(event) => setHome(event.target.value)}>
              {items.map((entry) => <option key={entry.id} value={entry.id}>{[pick(entry.title, lang), pick(entry.org, lang)].filter(Boolean).join(" · ")}</option>)}
            </select>
          </label>
        )}
        {fields.map((name, i) => (
          <Field key={name} label={t(name === "en" ? "in_english" : "in_chinese")} rows={3} autoFocus={i === 0}
            optional={text[name === "en" ? "zh" : "en"].trim() !== ""} value={text[name]} onChange={(value) => setText({ ...text, [name]: value })} />
        ))}
        {error !== null && <p className="error" role="alert">{describe(error)}</p>}
        <footer>
          <button type="button" className="button" onClick={onClose}>{t("cancel")}</button>
          <button className="button primary" disabled={busy || !(text.en.trim() || text.zh.trim())}>{t("save")}</button>
        </footer>
      </form>
    </Dialog>
  );
}
