import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type Claim, type Draft, type Format, type Item, type JobDetail, type Kind, type Match, type Report, type Status, type Version } from "./api";
import { useText, type Lang } from "./i18n";
import { CoverageMark, Dialog, Icon, Pending, Receipt, VERDICT_ICON, VerdictTag, useErrorText, useLoad } from "./ui";

const STATUSES: Status[] = ["inbox", "preparing", "applied", "interview", "offer", "rejected", "dropped"];
type Selection = { type: "claim" | "requirement"; index: number } | null;

export function JobPage({ id }: { id: number }) {
  const { t, m, lang } = useText();
  const describe = useErrorText();
  const page = useLoad(() => Promise.all([api.job(id), api.profile(), api.state()]), id);
  const [kind, setKind] = useState<Kind>("letter");
  const [editing, setEditing] = useState(false);
  const [selection, setSelection] = useState<Selection>(null);
  const [language, setLanguage] = useState<Lang | null>(null);
  const [dialog, setDialog] = useState<"history" | "delete" | "blocked" | null>(null);
  const [format, setFormat] = useState<Format>("docx");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const data = page.data;
  const draft = data?.[0].drafts[kind] ?? null;
  useEffect(() => {
    const claims = draft?.report.claims ?? [];
    const first = claims.findIndex((c) => c.verdict === "blocked");
    const next = first >= 0 ? first : claims.findIndex((c) => c.verdict === "review");
    const wide = matchMedia("(min-width: 1000px)").matches;
    setSelection(wide && next >= 0 ? { type: "claim", index: next } : null);
  }, [draft?.version, kind]); // eslint-disable-line

  if (!data) return <Pending error={page.error} retry={page.reload} />;
  const [detail, profile, state] = data;
  const { job, match } = detail;
  const items = new Map(profile.profile.items.map((item) => [item.id, item]));
  const update = (next: JobDetail) => page.setData([next, profile, state]);
  const run = (action: Promise<JobDetail>) => {
    setBusy(true);
    setError(null);
    return action.then((next) => { update(next); return true; }, (e: unknown) => { setError(e); return false; }).finally(() => setBusy(false));
  };
  const draftLang = language ?? detail.language;
  const write = (model: boolean) => run(api.write(id, kind, draftLang, draft?.version ?? 0, model));
  const download = (acknowledge: boolean) => {
    if (draft?.report.blocked && !acknowledge) return setDialog("blocked");
    setDialog(null);
    location.assign(api.exportUrl(id, kind, format, acknowledge));
  };
  const toggle = (next: NonNullable<Selection>) =>
    setSelection(selection?.type === next.type && selection.index === next.index ? null : next);
  const evidence = <Proof selection={selection} report={draft?.report} matches={match.matches} items={items} />;

  return (
    <div className="page job-page">
      <a className="back" href="#/"><Icon name="back" />{t("back")}</a>
      <div className="title-row">
        <div>
          <h1>{job.title}</h1>
          <p className="summary">
            {[job.org, job.location].filter(Boolean).join(" · ")}
            {job.url && <a href={job.url} target="_blank" rel="noreferrer"><Icon name="link" />{t("link")}</a>}
          </p>
        </div>
        <div className="row">
          <select aria-label={t("status")} value={detail.status} onChange={(event) => void run(api.setStatus(id, event.target.value as Status))}>
            {STATUSES.map((status) => <option key={status} value={status}>{m("status", status)}</option>)}
          </select>
          <button className="button quiet square" aria-label={t("delete")} onClick={() => setDialog("delete")}><Icon name="trash" /></button>
        </div>
      </div>

      <div className="workspace">
        <section className="requirements" aria-labelledby="requirements">
          <div className="section-head">
            <h2 id="requirements">{t("requirements")}</h2>
            <span className={`decision ${match.decision}`}>{m("decision", match.decision)}</span>
          </div>
          {match.matches.length === 0 && <p className="empty">{t("no_requirements")}</p>}
          <ul>
            {match.matches.map((row, index) => {
              const on = selection?.type === "requirement" && selection.index === index;
              return (
                <li key={index}>
                  <button aria-pressed={on} onClick={() => toggle({ type: "requirement", index })}>
                    <span>{row.requirement.text}</span>
                    <span className="meta"><CoverageMark status={row.status} /><small>{t(row.requirement.kind)}</small></span>
                  </button>
                  {on && <div className="inline-proof">{evidence}</div>}
                </li>
              );
            })}
          </ul>
        </section>

        <section className="draft" aria-label={t(kind)}>
          <div className="draft-bar">
            <div className="segments" role="group" aria-label={`${t("letter")} / ${t("cv")}`}>
              {(["letter", "cv"] as const).map((value) => (
                <button key={value} disabled={editing} aria-pressed={kind === value} onClick={() => { setKind(value); setError(null); }}>{t(value)}</button>
              ))}
            </div>
            {draft && !editing && (
              <div className="row">
                <button className="button quiet" onClick={() => setDialog("history")}>{t("history")}</button>
                <button className="button" onClick={() => setEditing(true)}>{t("edit")}</button>
              </div>
            )}
          </div>
          {error !== null && <p className="error" role="alert">{describe(error)}</p>}
          {editing && draft ? (
            <Editor id={id} kind={kind} draft={draft} busy={busy}
              onCancel={() => setEditing(false)}
              onSave={(text) => void run(api.saveDraft(id, kind, text, draft.version)).then((ok) => ok && setEditing(false))} />
          ) : (
            <>
              {draft ? <Paper draft={draft} selection={selection} onSelect={(index) => toggle({ type: "claim", index })} proof={evidence} />
                : <p className="empty paper">{t("no_draft")}</p>}
              <div className="draft-foot">
                <div className="row">
                  <div className="segments small" role="group" aria-label={`${t(kind)}: English / 中文`}>
                    {(["en", "zh"] as const).map((value) => (
                      <button key={value} aria-pressed={draftLang === value} onClick={() => setLanguage(value)} lang={value === "zh" ? "zh-CN" : "en"}>{value === "en" ? "English" : "中文"}</button>
                    ))}
                  </div>
                  <button className={draft ? "button" : "button primary"} disabled={busy} onClick={() => void write(false)}>
                    {t(draft ? "rewrite" : kind === "letter" ? "write_letter" : "write_cv")}
                  </button>
                  {kind === "letter" && state.model && (
                    <button className="button" disabled={busy} onClick={() => void write(true)}>{t("write_model", { model: state.model })}</button>
                  )}
                </div>
                {draft && (
                  <div className="row">
                    <select aria-label={t("export")} value={format} onChange={(event) => setFormat(event.target.value as Format)}>
                      <option value="docx">Word</option><option value="html">HTML</option><option value="md">Markdown</option>
                    </select>
                    <button className="button primary" onClick={() => download(false)}>{t("export")}</button>
                  </div>
                )}
              </div>
            </>
          )}
        </section>
        {selection?.type === "requirement" && <aside className="requirement-proof">{evidence}</aside>}
      </div>

      {dialog === "history" && <History id={id} kind={kind} lang={lang} onClose={() => setDialog(null)}
        onRestore={(text) => { setDialog(null); void run(api.saveDraft(id, kind, text, draft?.version ?? 0)); }} />}
      {dialog === "delete" && (
        <Dialog title={t("delete_question")} onClose={() => setDialog(null)}>
          <footer>
            <button className="button" onClick={() => setDialog(null)}>{t("cancel")}</button>
            <button className="button danger" onClick={() => void api.deleteJob(id).then(() => { location.hash = "#/"; }, setError)}>{t("delete")}</button>
          </footer>
        </Dialog>
      )}
      {dialog === "blocked" && draft && (
        <Dialog title={m("errors", "blocked_claims")} onClose={() => setDialog(null)}>
          <ul className="blocked-list">{draft.report.claims.filter((c) => c.verdict === "blocked").map((c) => <li key={c.start}>{c.text}</li>)}</ul>
          <footer>
            <button className="button" onClick={() => download(true)}>{t("export_anyway")}</button>
            <button className="button primary" onClick={() => { setDialog(null); setEditing(true); }}>{t("edit")}</button>
          </footer>
        </Dialog>
      )}
    </div>
  );
}

function Counts({ report }: { report: Report }) {
  const { t } = useText();
  return (
    <p className="counts" role="status">
      {report.blocked > 0 && <span className="tag blocked"><Icon name="cross" />{t("blocked_count", { value: report.blocked })}</span>}
      {report.review > 0 && <span className="tag review"><Icon name="question" />{t("review_count", { value: report.review })}</span>}
      <span className="tag verified"><Icon name="check" />{t("verified_count", { value: report.verified })}</span>
    </p>
  );
}

function Notes({ report }: { report: Report }) {
  const { t, m } = useText();
  if (!report.notes.length) return null;
  return (
    <section className="notes">
      <h3>{t("writing_notes")}</h3>
      <ul>{report.notes.map((n, i) => <li key={i}>{m("notes", n.code, { value: n.value, limit: n.limit })}</li>)}</ul>
    </section>
  );
}

/** What stands behind the selected sentence or requirement. */
function Proof({ selection, report, matches, items }: { selection: Selection; report?: Report; matches: Match[]; items: Map<string, Item> }) {
  const { t, m, lang } = useText();
  if (!selection) return null;
  const claim = selection.type === "claim" ? report?.claims[selection.index] : undefined;
  const match = selection.type === "requirement" ? matches[selection.index] : undefined;
  if (!claim && !match) return null;
  const receipts = (claim ?? match)!.facts.flatMap((reference) => {
    const [name = "", position] = reference.split(".");
    const item = items.get(name);
    const fact = Number(position) - 1;
    return item?.facts[fact] ? [<Receipt key={reference} item={item} fact={fact} reference={reference} lang={claim ? textLang(claim.text) : lang} />] : [];
  });
  return (
    <div className="proof">
      {claim ? <VerdictTag verdict={claim.verdict} /> : <CoverageMark status={match!.status} />}
      {claim && claim.reasons.length > 0 && (
        <ul className="reasons">{claim.reasons.map((r, i) => <li key={i}>{m("reasons", r.code, { value: r.value })}</li>)}</ul>
      )}
      {match && match.missing.length > 0 && <p className="reasons">{t("missing", { value: match.missing.join(", ") })}</p>}
      {receipts.slice(0, 2)}
      {receipts.length === 0 && (claim ?? match)!.facts.length === 0 && claim?.verdict !== "verified" && <p className="none">{t("no_receipt")}</p>}
    </div>
  );
}

const textLang = (text: string): Lang => (/[\u4e00-\u9fff]/.test(text) ? "zh" : "en");

interface Line { start: number; text: string; tag: "h1" | "h2" | "h3" | "li" | "p" }

function blocks(text: string): Line[][] {
  const result: Line[][] = [[]];
  let start = 0;
  for (const raw of text.split("\n")) {
    if (!raw.trim()) result.push([]);
    else {
      const [prefix = ""] = /^(#{1,3} |- )?/.exec(raw) ?? [];
      const tag = prefix.startsWith("#") ? (`h${prefix.length - 1}` as "h1") : prefix ? "li" : "p";
      result.at(-1)!.push({ start: start + prefix.length, text: raw.slice(prefix.length), tag });
    }
    start += raw.length + 1;
  }
  return result.filter((block) => block.length);
}

function Paper({ draft, selection, onSelect, proof }: { draft: Draft; selection: Selection; onSelect: (index: number) => void; proof: ReactNode }) {
  const { t, m } = useText();
  const { claims } = draft.report;
  const paper = useRef<HTMLDivElement>(null);
  const side = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<{ top: number; from: number; to: number } | null>(null);
  const parts = useMemo(() => blocks(draft.text), [draft.text]);
  const selected = selection?.type === "claim" ? selection.index : -1;

  // The slip sits beside its sentence; a bracket in the margin joins the two.
  useLayoutEffect(() => {
    const measure = () => {
      const sheet = paper.current;
      const mark = sheet?.querySelector<HTMLElement>("[aria-pressed=true]");
      if (!sheet || !mark || !side.current) return setPlace(null);
      const base = sheet.getBoundingClientRect();
      const box = mark.getBoundingClientRect();
      const from = box.top - base.top;
      const top = Math.max(0, Math.min(from, Math.max(0, base.height - side.current.offsetHeight)));
      setPlace({ top, from, to: box.bottom - base.top });
    };
    measure();
    const observer = new ResizeObserver(measure);
    if (paper.current) observer.observe(paper.current);
    if (side.current) observer.observe(side.current);
    return () => observer.disconnect();
  }, [selected, draft.text]);

  const render = (line: Line) => {
    const end = line.start + line.text.length;
    const out: ReactNode[] = [];
    let at = line.start;
    claims.forEach((claim, index) => {
      const from = Math.max(claim.start, line.start);
      const to = Math.min(claim.end, end);
      if (from >= to) return;
      if (from > at) out.push(draft.text.slice(at, from));
      const body = draft.text.slice(from, to);
      // The stamp must not wrap away from the last word.
      const tail = body.search(/[\u4e00-\u9fff]?[\u4e00-\u9fff。！？]$|\S+$/);
      out.push(claim.verdict === "neutral" ? body : (
        <span key={index} role="button" tabIndex={0} className={`claim ${claim.verdict}`} aria-pressed={index === selected}
          onClick={() => onSelect(index)}
          onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect(index); } }}>
          {body.slice(0, tail)}<span className="keep">{body.slice(tail)}<span className="stamp" title={m("verdict", claim.verdict)}><Icon name={VERDICT_ICON[claim.verdict]} /><span className="sr">{m("verdict", claim.verdict)}</span></span></span>
        </span>
      ));
      at = to;
    });
    if (at < end) out.push(draft.text.slice(at, end));
    return out;
  };
  const verdict = claims[selected]?.verdict ?? "neutral";
  const middle = place ? (place.from + place.to) / 2 : 0;
  return (
    <div className="desk">
      <div className="sheet">
        <Counts report={draft.report} />
        <div className="paper" ref={paper} lang={textLang(draft.text) === "zh" ? "zh-CN" : "en"}>
          {parts.map((block, i) => {
            const last = block.at(-1)!;
            const claim = claims[selected];
            const here = claim && claim.start < last.start + last.text.length && claim.end > block[0]!.start;
            return (
              <div key={i} className="block">
                {block.map((line) => <Tagged key={line.start} tag={line.tag}>{render(line)}</Tagged>)}
                {here && <div className="inline-proof">{proof}</div>}
              </div>
            );
          })}
          {place && (
            <svg className={`thread ${verdict}`} aria-hidden="true">
              <path d={`M4 ${place.from + 3}H12V${place.to - 3}H4M12 ${middle}H26V${place.top + 14}H44`} />
            </svg>
          )}
          <aside className="slip" ref={side} style={{ top: place?.top ?? 0 }}>{selected >= 0 && proof}</aside>
        </div>
        {draft.author === "model" && <p className="ai">{t("ai_content")}</p>}
        <Notes report={draft.report} />
      </div>
    </div>
  );
}

function Tagged({ tag, children }: { tag: Line["tag"]; children: ReactNode }) {
  if (tag === "h1") return <h2 className="name">{children}</h2>;
  if (tag === "h2") return <h3>{children}</h3>;
  if (tag === "h3") return <h4>{children}</h4>;
  return <p className={tag === "li" ? "bullet" : undefined}>{children}</p>;
}

function Editor({ id, kind, draft, busy, onCancel, onSave }: { id: number; kind: Kind; draft: Draft; busy: boolean; onCancel: () => void; onSave: (text: string) => void }) {
  const { t, m } = useText();
  const [text, setText] = useState(draft.text);
  const [report, setReport] = useState(draft.report);
  const area = useRef<HTMLTextAreaElement>(null);
  const dirty = text !== draft.text;

  useLayoutEffect(() => {
    if (!area.current) return;
    area.current.style.height = "auto";
    area.current.style.height = `${area.current.scrollHeight + 2}px`;
  }, [text]);
  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => {
      api.check(text, id, kind).then((next) => current && setReport(next), (e: unknown) => { if (!(e instanceof ApiError)) throw e; });
    }, 350);
    return () => { current = false; clearTimeout(timer); };
  }, [text, id, kind]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    addEventListener("beforeunload", warn);
    return () => removeEventListener("beforeunload", warn);
  }, [dirty]);

  const find = (claim: Claim) => {
    area.current?.focus();
    area.current?.setSelectionRange(claim.start, claim.end);
  };
  const open = report.claims.filter((c) => c.verdict === "blocked" || c.verdict === "review");
  return (
    <div className="editor">
      <div className="editor-bar">
        <Counts report={report} />
        <div className="row">
          <button className="button" onClick={onCancel}>{t("cancel")}</button>
          <button className="button primary" disabled={busy || !dirty} onClick={() => onSave(text)}>{t("save")}</button>
        </div>
      </div>
      <div className="editor-body">
        <textarea ref={area} className="paper" aria-label={t(kind)} value={text} onChange={(event) => setText(event.target.value)} />
        <div className="open-claims">
          {open.map((claim) => (
            <button key={claim.start} className={`open-claim ${claim.verdict}`} onClick={() => find(claim)}>
              <VerdictTag verdict={claim.verdict} />
              <span className="quote">{claim.text}</span>
              {claim.reasons.slice(0, 2).map((r, i) => <span key={i}>{m("reasons", r.code, { value: r.value })}</span>)}
            </button>
          ))}
          <Notes report={report} />
        </div>
      </div>
    </div>
  );
}

function History({ id, kind, lang, onClose, onRestore }: { id: number; kind: Kind; lang: Lang; onClose: () => void; onRestore: (text: string) => void }) {
  const { t } = useText();
  const { data, error, reload } = useLoad(() => api.versions(id, kind), kind);
  const [open, setOpen] = useState<Version | null>(null);
  const shown = open ?? data?.[0];
  return (
    <Dialog title={t("history")} onClose={onClose}>
      {!data || !shown ? <Pending error={error} retry={reload} /> : (
        <>
          <div className="versions">
            <ul>
              {data.map((version) => (
                <li key={version.version}>
                  <button aria-pressed={version.version === shown.version} onClick={() => setOpen(version)}>
                    <span>{t("version", { value: version.version })}</span>
                    <small>{new Date(version.created_at).toLocaleString(lang === "zh" ? "zh-CN" : "en", { dateStyle: "medium", timeStyle: "short" })}</small>
                  </button>
                </li>
              ))}
            </ul>
            <pre tabIndex={0}>{shown.text}</pre>
          </div>
          <footer>
            <button className="button primary" disabled={shown.version === data[0]!.version} onClick={() => onRestore(shown.text)}>{t("restore")}</button>
          </footer>
        </>
      )}
    </Dialog>
  );
}
