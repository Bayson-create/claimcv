import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, type Coverage, type Item, type Text, type Verdict } from "./api";
import { useText, type Lang } from "./i18n";

const PATHS = {
  check: "m5 12.500 4.500 4.500L19 7.500",
  question: "M9 9a3 3 0 1 1 4.200 2.700c-.8.4-1.200 1-1.200 1.900v.4M12 17.500v.1",
  cross: "m7 7 10 10M17 7 7 17",
  half: "M6 12h12",
  plus: "M12 5v14M5 12h14",
  back: "m14 6-6 6 6 6",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 3v1.500M12 19.500V21M3 12h1.500M19.500 12H21M5.600 5.600l1.100 1.100M17.300 17.300l1.100 1.100M5.600 18.400l1.100-1.100M17.300 6.700l1.100-1.100",
  moon: "M19 14.500A7.500 7.500 0 0 1 9.500 5a7.500 7.500 0 1 0 9.500 9.500Z",
  trash: "M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12",
  pen: "M4 20l1-4.500L16.500 4 20 7.500 8.500 19ZM14 6.500l3.500 3.500",
  link: "M10 14 19 5M13 5h6v6M17 14v5H5V7h5",
} as const;

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

export const VERDICT_ICON = { verified: "check", review: "question", blocked: "cross", neutral: "half" } as const;
const COVERAGE_ICON = { covered: "check", partial: "half", gap: "cross", unclear: "question" } as const;

export function VerdictTag({ verdict }: { verdict: Verdict }) {
  const { m } = useText();
  return (
    <span className={`tag ${verdict}`}>
      <Icon name={VERDICT_ICON[verdict]} />
      {m("verdict", verdict)}
    </span>
  );
}

export function CoverageMark({ status }: { status: Coverage }) {
  const { m } = useText();
  return (
    <span className={`tag ${status}`}>
      <Icon name={COVERAGE_ICON[status]} />
      {m("coverage", status)}
    </span>
  );
}

export function pick(text: Text | null | undefined, lang: Lang): string {
  return text ? text[lang] || text.en || text.zh : "";
}

export function useDates() {
  const { t } = useText();
  return (item: Item) =>
    item.start ? `${item.start} – ${!item.end || item.end === "present" ? t("present") : item.end}` : "";
}

/** A receipt: the torn edge is used for evidence and for nothing else. `short` leaves out what the page already says. */
export function Receipt({ item, fact, reference, lang, short, onEdit, children }: { onEdit?: () => void; item: Item; fact: number; reference: string; lang: Lang; short?: boolean; children?: ReactNode }) {
  const dates = useDates();
  const { t } = useText();
  return (
    <article className="receipt" id={short ? reference : undefined}>
      <header>
        {!short && <span>{pick(item.org ?? item.title, lang)}</span>}
        {short ? <button className="open-fact" onClick={onEdit} aria-label={`${t("edit_fact")} ${reference}`}><code>{reference}</code><Icon name="pen" /></button> : <a href={`#/evidence/${reference}`}><code>{reference}</code></a>}
      </header>
      <p>{pick(item.facts[fact], lang)}</p>
      {short && item.facts[fact]!.en && item.facts[fact]!.zh && <p className="other">{item.facts[fact]![lang === "zh" ? "en" : "zh"]}</p>}
      {children}
      {!short && <footer>{[dates(item), item.skills.join(lang === "zh" ? "、" : ", ")].filter(Boolean).map((text) => <span key={text}>{text}</span>)}</footer>}
    </article>
  );
}

export function useErrorText() {
  const { m, t, lang } = useText();
  return useCallback(
    (error: unknown) => {
      if (!(error instanceof ApiError)) return m("errors", "request_invalid");
      const where = error.line ? ` · ${t("line", { value: error.line })}` : "";
      return `${m("errors", error.code)}${where}${error.detail && !(lang === "zh" && error.code === "profile_not_yaml") ? ` · ${error.detail}` : ""}`;
    },
    [m, t, lang],
  );
}

export function useLoad<T>(load: () => Promise<T>, key: unknown) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const loader = useRef(load);
  loader.current = load;
  const reload = useCallback(() => {
    setError(null);
    return loader.current().then(setData, setError);
  }, []);
  useEffect(() => {
    void reload();
  }, [reload, key]);
  return { data, setData, error, reload };
}

export function Pending({ error, retry }: { error: unknown; retry: () => void }) {
  const { t } = useText();
  const describe = useErrorText();
  if (!error) return <p className="empty" role="status">{t("loading")}</p>;
  return (
    <div className="empty" role="alert">
      <p>{describe(error)}</p>
      <button className="button" onClick={retry}>{t("retry")}</button>
    </div>
  );
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { t } = useText();
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    // Without a field to fill in, start at the title and not at the close button.
    if (document.activeElement?.tagName === "BUTTON") dialog?.querySelector("h2")?.focus();
    return () => dialog?.close();
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={(event) => { event.preventDefault(); onClose(); }}>
      <header>
        <h2 tabIndex={-1}>{title}</h2>
        <button className="button quiet square" aria-label={t("close")} onClick={onClose}><Icon name="cross" /></button>
      </header>
      {children}
    </dialog>
  );
}

export function Field(props: {
  label: string; value: string; onChange: (value: string) => void; optional?: boolean; rows?: number;
  type?: string; placeholder?: string; autoFocus?: boolean; tidy?: (value: string) => string; disabled?: boolean;
}) {
  const { t } = useText();
  const shared = {
    value: props.value,
    placeholder: props.placeholder,
    required: !props.optional,
    autoFocus: props.autoFocus,
    disabled: props.disabled,
    onChange: (event: { target: { value: string } }) => props.onChange(event.target.value),
  };
  return (
    <label className="field">
      <span>{props.label}{props.optional && <small>{t("optional")}</small>}</span>
      {props.rows ? <textarea rows={props.rows} {...shared} /> : <input type={props.type ?? "text"} {...shared}
        onBlur={() => props.tidy && props.onChange(props.tidy(props.value))}
        onKeyDown={(event) => { if (props.tidy && event.key === "Enter") props.onChange(props.tidy(props.value)); }} />}
    </label>
  );
}

/** Text that survives leaving the page. It is kept in this browser until it is saved or discarded. */
export function useStash(key: string, original: string) {
  const name = `claimcv.unsaved.${key}`;
  const [text, setText] = useState(() => localStorage.getItem(name) ?? original);
  const change = (next: string) => {
    if (next === original) localStorage.removeItem(name);
    else localStorage.setItem(name, next);
    setText(next);
  };
  const clear = () => localStorage.removeItem(name);
  return { text, change, clear, dirty: text !== original };
}
export const hasStash = (key: string) => localStorage.getItem(`claimcv.unsaved.${key}`) !== null;

export function Confirm({ title, action, onYes, onNo, no, children }: { children?: ReactNode; title: string; action: string; onYes: () => unknown; onNo: () => void; no?: string }) {
  const { t } = useText();
  const describe = useErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // A failure stays in front of the person who caused it.
  const yes = () => {
    setBusy(true);
    Promise.resolve(onYes()).catch(setError).finally(() => setBusy(false));
  };
  return (
    <Dialog title={title} onClose={onNo}>
      {children}
      <footer>
        {error !== null && <p className="error" role="alert">{describe(error)}</p>}
        <button className="button" onClick={onNo}>{no ?? t("cancel")}</button>
        <button className="button danger" disabled={busy} onClick={yes}>{action}</button>
      </footer>
    </Dialog>
  );
}

/** Asks before typed text is thrown away. `confirm` must be rendered outside the form. */
export function useLeave(dirty: boolean, onClose: () => void) {
  const { t } = useText();
  const [asking, setAsking] = useState(false);
  const leave = () => (dirty ? setAsking(true) : onClose());
  const confirm = asking && <Confirm title={t("discard_question")} action={t("discard")} no={t("keep_editing")} onNo={() => setAsking(false)} onYes={onClose} />;
  return { leave, confirm };
}

/** A short word about what just happened, always inside the window. */
export function useNotice() {
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState<unknown>(null);
  const { t } = useText();
  const describe = useErrorText();
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4000);
    return () => clearTimeout(timer);
  }, [notice]);
  const toast = (
    <>
      <p className="toast" role="status">{notice && failure === null && <><Icon name="check" />{notice}</>}</p>
      {/* A failure can come from any end of a long page, so it stays in the window until it is closed. */}
      {failure !== null && (
        <div className="toast bad" role="alert"><Icon name="cross" /><span>{describe(failure)}</span>
          <button className="button" onClick={() => setFailure(null)}>{t("close")}</button></div>
      )}
    </>
  );
  return { setNotice, setFailure, toast };
}
