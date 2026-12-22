import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { FactForm } from "./FactForm";
import { api, type Claim, type Draft, type Format, type Item, type JobDetail, type Kind, type Match, type Status, type Verdict, type Version } from "./api";
import { useText, type Lang } from "./i18n";
import { Paper, shiftClaims, textLang } from "./Paper";
import { Confirm, CoverageMark, Dialog, Field, Icon, Pending, Receipt, VERDICT_ICON, VerdictTag, hasStash, useErrorText, useLeave, useLoad, useNotice, useStash } from "./ui";

const STATUSES: Status[] = ["inbox", "preparing", "applied", "interview", "offer", "rejected", "dropped"];
type Items = Map<string, Item>;
type Popup = "job" | "history" | "delete" | "open" | "rewrite" | null;

const isOpen = (claim: Claim) => claim.verdict === "blocked" || claim.verdict === "review";
const stashKey = (id: number, kind: Kind, draft: Draft) => `${id}.${kind}.${draft.version}`;

function firstOpen(claims: Claim[]): number {
  const blocked = claims.findIndex((c) => c.verdict === "blocked");
  return blocked >= 0 ? blocked : claims.findIndex((c) => c.verdict === "review");
}

export function JobPage({ id }: { id: number }) {
  const { t, m } = useText();
  const page = useLoad(() => Promise.all([api.job(id), api.profile(), api.state()]), id);
  const [kind, setKind] = useState<Kind>("letter");
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState(-1);
  const [adding, setAdding] = useState<string | null>(null);
  const [requirement, setRequirement] = useState(-1);
  const [popup, setPopup] = useState<Popup>(null);
  const [format, setFormat] = useState<Format>("docx");
  const [busy, setBusy] = useState(false);
  const { setNotice, setFailure: setError, toast } = useNotice();
  const [actions, setActions] = useState<HTMLElement | null>(null);

  const data = page.data;
  const draft = data?.[0].drafts[kind] ?? null;
  useLayoutEffect(() => {
    setSelected(firstOpen(draft?.report.claims ?? []));
    setEditing(draft !== null && hasStash(stashKey(id, kind, draft)));
  }, [draft?.version, kind]); // eslint-disable-line

  if (!data) return <Pending error={page.error} retry={page.reload} />;
  const [detail, profile, state] = data;
  const { job, match } = detail;
  const items: Items = new Map(profile.profile.items.map((item) => [item.id, item]));
  const run = (action: Promise<JobDetail>) => {
    setBusy(true);
    setError(null);
    return action
      .then((next) => { page.setData([next, profile, state]); return true; }, (e: unknown) => { setError(e); return false; })
      .finally(() => setBusy(false));
  };
  const write = (language: Lang, model: boolean) => {
    setPopup(null);
    void run(api.write(id, kind, language, draft?.version ?? 0, model));
  };
  const download = (acknowledge: boolean) => {
    setPopup(null);
    setError(null);
    api.exportDraft(id, kind, format, acknowledge).then(() => setNotice(t("exported")), setError);
  };
  const exporter = draft && !editing && (
    <div className="row exporter">
      <select aria-label={t("export")} value={format} onChange={(event) => setFormat(event.target.value as Format)}>
        <option value="docx">Word</option><option value="html">HTML</option><option value="md">Markdown</option>
      </select>
      <button className="button primary" onClick={() => (draft.report.claims.some(isOpen) ? setPopup("open") : download(false))}>{t("export")}</button>
    </div>
  );

  return (
    <div className="page job-page">
      <a className="back" href="#/"><Icon name="back" />{t("back")}</a>
      <div className="title-row">
        <div>
          <h1>{job.title}</h1>
          <p className="summary">
            {[job.org, job.location].filter(Boolean).map((part) => <span key={part}>{part}</span>)}
            <span className={`decision ${match.decision}`}>{m("decision", match.decision)}</span>
            {match.must_total > 0 && (
              <button className="to-requirements" onClick={() => {
                const gap = match.matches.findIndex((row) => row.requirement.kind === "must" && row.status !== "covered");
                setRequirement(gap);
                requestAnimationFrame(() => (document.querySelector(".requirements [aria-expanded=true]") ?? document.getElementById("requirements"))?.scrollIntoView({ behavior: "smooth", block: "start" }));
              }}>
                {t("required_met", { covered: match.must_covered, total: match.must_total })}
              </button>
            )}
            {job.url && <a href={job.url} target="_blank" rel="noreferrer"><Icon name="link" />{t("link")}</a>}
          </p>
        </div>
        <div className="row">
          <select aria-label={t("status")} value={detail.status} onChange={(event) => void run(api.setStatus(id, event.target.value as Status))}>
            {STATUSES.map((status) => <option key={status} value={status}>{m("status", status)}</option>)}
          </select>
          <button className="button quiet square" aria-label={t("edit_job")} onClick={() => setPopup("job")}><Icon name="pen" /></button>
          <button className="button quiet square" aria-label={t("delete")} onClick={() => setPopup("delete")}><Icon name="trash" /></button>
        </div>
      </div>

      <div className="workspace">
        <section className="requirements" aria-labelledby="requirements">
          <div className="section-head">
            <h2 id="requirements">{t("requirements")}</h2>
            {match.must_total > 0 && <small>{t("required_met", { covered: match.must_covered, total: match.must_total })}</small>}
          </div>
          {match.matches.length === 0 && <p className="empty">{t("no_requirements")}</p>}
          <ul hidden={match.matches.length === 0}>
            {match.matches.map((row, index) => (
              <li key={index}>
                <button aria-expanded={requirement === index} onClick={() => setRequirement(requirement === index ? -1 : index)}>
                  <span>{row.requirement.text}</span>
                  <span className="meta"><CoverageMark status={row.status} /><small>{t(row.requirement.kind)}</small><Icon name="back" /></span>
                </button>
                {requirement === index && <RequirementProof match={row} items={items} lang={detail.language} onAdd={setAdding} />}
              </li>
            ))}
          </ul>
          <details className="posting"><summary>{t("posting")}</summary><p>{job.text}</p></details>
        </section>

        <section className="draft" aria-label={t(kind)}>
          <div className={`draft-bar${editing ? " editing-bar" : ""}`}>
            <div className="segments" role="group" aria-label={`${t("letter")} / ${t("cv")}`}>
              {(["letter", "cv"] as const).map((value) => (
                <button key={value} disabled={editing} aria-pressed={kind === value} onClick={() => { setKind(value); setError(null); }}>{t(value)}{kind !== value && <OpenMark draft={detail.drafts[value]} />}</button>
              ))}
            </div>
            <div className="row" id="draft-actions" ref={setActions}>
              {draft && !editing && <button className="button" onClick={() => setEditing(true)}>{t("edit")}</button>}
              {exporter}
            </div>
          </div>
          {!draft ? (
            <div className="paper blank">
              <p className="empty">{t(busy ? "writing" : profile.facts ? "no_draft" : "no_evidence_yet")}</p>
              {profile.facts === 0 ? <button className="button primary" onClick={() => setAdding("")}><Icon name="plus" />{t("add_evidence")}</button> : <WriteForm kind={kind} model={state.model} initial={detail.language} busy={busy} onWrite={write} />}
            </div>
          ) : (
            <Workbench key={`${kind}.${draft.version}.${editing}`} id={id} kind={kind} draft={draft} items={items} editing={editing} busy={busy} actions={actions}
              selected={selected} onSelect={setSelected} revision={profile.version} onAdd={setAdding} onEdit={() => setEditing(true)}
              onClose={() => setEditing(false)}
              onSave={(text) => run(api.saveDraft(id, kind, text, draft.version)).then((ok) => { if (ok) setNotice(t("saved")); return ok; })} />
          )}
          {draft && !editing && (
            <div className="draft-foot">
              <div className="row">
                <button className="button" disabled={busy} onClick={() => setPopup("rewrite")}>{t(busy ? "writing" : "rewrite")}</button>
                <button className="button quiet" onClick={() => setPopup("history")}>{t("history")}</button>
              </div>
              {exporter}
            </div>
          )}
        </section>
      </div>

      {adding !== null && (
        <FactForm profile={profile} quote={adding} onClose={() => setAdding(null)} onSaved={() => { setAdding(null); setNotice(t("saved")); void page.reload(); }} />
      )}
      {popup === "job" && <JobForm detail={detail} onClose={() => setPopup(null)} onSaved={(next) => { setPopup(null); page.setData([next, profile, state]); }} />}
      {popup === "rewrite" && (
        <Dialog title={t("rewrite")} onClose={() => setPopup(null)}>
          <WriteForm kind={kind} model={state.model} initial={draft ? textLang(draft.text) : detail.language} replace busy={busy} onWrite={write} />
        </Dialog>
      )}
      {popup === "history" && <History id={id} kind={kind} onClose={() => setPopup(null)}
        onRestore={(old) => { setPopup(null); void run(api.saveDraft(id, kind, old.text, draft?.version ?? 0)).then((ok) => { if (ok) setNotice(t("restored", { value: old.version })); }); }} />}
      {popup === "delete" && <Confirm title={t("delete_question")} action={t("delete")} onNo={() => setPopup(null)}
        onYes={() => api.deleteJob(id).then(() => { location.hash = "#/"; })} />}
      {popup === "open" && draft && (
        <Dialog title={(["blocked", "review"] as const).filter((v) => draft.report[v] > 0).map((v) => t(`${v}_count`, { value: draft.report[v] })).join(t("list_comma"))} onClose={() => setPopup(null)}>
          <div className="open-claims">
            {draft.report.claims.map((claim, index) => isOpen(claim) && (
              <button key={index} onClick={() => { setPopup(null); setSelected(index); setEditing(true); }}>
                <VerdictTag verdict={claim.verdict} />
                <span className="quote">{claim.text}</span>
                <Reasons claim={claim} />
                <Icon name="back" />
              </button>
            ))}
          </div>
          <footer>
            <button className={`button${draft.report.blocked ? " risky" : ""}`} onClick={() => download(true)}>{draft.report.blocked ? t("export_blocked", { value: draft.report.blocked }) : t("export_anyway")}</button>
            <button className="button primary" onClick={() => { setPopup(null); setSelected(firstOpen(draft.report.claims)); setEditing(true); }}>{t("edit")}</button>
          </footer>
        </Dialog>
      )}
      {toast}
    </div>
  );
}

function JobForm({ detail, onSaved, onClose }: { detail: JobDetail; onSaved: (next: JobDetail) => void; onClose: () => void }) {
  const { t } = useText();
  const describe = useErrorText();
  const { title, org, location: place } = detail.job;
  const [form, setForm] = useState({ title, org, location: place });
  const [busy, setBusy] = useState(false);
  const { leave, confirm } = useLeave(form.title !== title || form.org !== org || form.location !== place, onClose);
  const [error, setError] = useState<unknown>(null);
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value });
  return (
    <Dialog title={t("edit_job")} onClose={leave}>
      <form onSubmit={(event) => { event.preventDefault(); setBusy(true); api.editJob(detail.id, form).then(onSaved, (e: unknown) => { setError(e); setBusy(false); }); }}>
        <Field label={t("title")} value={form.title} onChange={set("title")} autoFocus />
        <Field label={t("employer")} value={form.org} onChange={set("org")} optional />
        <Field label={t("location")} value={form.location} onChange={set("location")} optional />
        <footer>
          {error !== null && <p className="error" role="alert">{describe(error)}</p>}
          <button type="button" className="button" onClick={leave}>{t("cancel")}</button>
          <button className="button primary" disabled={busy}>{t("save")}</button>
        </footer>
      </form>
      {confirm}
    </Dialog>
  );
}

function WriteForm({ kind, model, initial, replace, busy, onWrite }: { replace?: boolean; kind: Kind; model: string | null; initial: Lang; busy: boolean; onWrite: (lang: Lang, model: boolean) => void }) {
  const { t } = useText();
  const [language, setLanguage] = useState(initial);
  return (
    <div className="write">
      <div className="segments" role="group" aria-label={t("draft_language")}>
        {(["en", "zh"] as const).map((value) => (
          <button key={value} aria-pressed={language === value} onClick={() => setLanguage(value)} lang={value === "zh" ? "zh-CN" : "en"}>{value === "en" ? "English" : "中文"}</button>
        ))}
      </div>
      <button className="button primary" disabled={busy} onClick={() => onWrite(language, false)}>{t(replace ? "replace_draft" : kind === "letter" ? "write_letter" : "write_cv")}</button>
      {kind === "letter" && model && <button className="button" disabled={busy} onClick={() => onWrite(language, true)}>{t("write_model", { model })}</button>}
    </div>
  );
}

interface WorkbenchProps {
  id: number; kind: Kind; draft: Draft; items: Items; editing: boolean; busy: boolean; actions: HTMLElement | null;
  revision: number; onAdd: (quote: string) => void; onEdit: () => void;
  selected: number; onSelect: (index: number) => void; onClose: () => void; onSave: (text: string) => Promise<boolean>;
}

/** The same sheet for reading and editing, so nothing moves and no evidence disappears. */
function Workbench({ id, kind, draft, items, editing, busy, actions, revision, onAdd, onEdit, selected, onSelect, onClose, onSave }: WorkbenchProps) {
  const { t, m } = useText();
  const stash = useStash(stashKey(id, kind, draft), draft.text);
  const text = editing ? stash.text : draft.text;
  const [checked, setReport] = useState(draft.report);
  const report = editing ? checked : draft.report;
  const [checking, setChecking] = useState(false);
  const [failed, setFailed] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  const describe = useErrorText();
  const [leaving, setLeaving] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const bench = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!editing) return;
    let current = true;
    setChecking(true);
    const setReportIf = (next: typeof checked) => {
      if (!current) return;
      setReport(next);
      setChecking(false);
      setFailed(null);
    };
    const timer = setTimeout(() => {
      api.check(text, id, kind).then(setReportIf, (e: unknown) => {
        if (!current) return;
        setChecking(false);
        setFailed(e);
        // An old verdict must not vouch for a sentence that has changed since.
        setReport((old) => ({ ...old, claims: old.claims.filter((c) => c.text === text.slice(c.start, c.end)) }));
      });
    }, 300);
    return () => { current = false; clearTimeout(timer); };
  }, [text, id, kind, editing, revision, attempt]);

  useEffect(() => {
    const mark = editing && bench.current?.querySelector("[data-on]");
    if (!mark) return;
    const { top, bottom } = mark.getBoundingClientRect();
    if (top < 0 || bottom > innerHeight * 0.6) mark.scrollIntoView({ block: "center" });
  }, [editing]);

  const save = () => void onSave(text).then((ok) => { if (ok) { stash.clear(); onClose(); } });
  const canSave = !busy && stash.dirty;
  useEffect(() => {
    if (!editing) return;
    const shortcut = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "s" || !(event.ctrlKey || event.metaKey)) return;
      event.preventDefault();
      if (canSave) save();
    };
    addEventListener("keydown", shortcut);
    return () => removeEventListener("keydown", shortcut);
  });

  const change = (next: string) => {
    setReport({ ...report, claims: shiftClaims(report.claims, text, next) });
    stash.change(next);
  };
  const go = (index: number) => {
    onSelect(index);
    const claim = report.claims[index];
    if (editing && claim) {
      area.current?.focus({ preventScroll: true });
      area.current?.setSelectionRange(claim.end, claim.end);
    }
    requestAnimationFrame(() => bench.current?.querySelector("[data-on]")?.scrollIntoView({ block: "center", behavior: "smooth" }));
  };
  const step = (match: (claim: Claim) => boolean, direction = 1) => {
    const list = report.claims.flatMap((claim, index) => (match(claim) ? [index] : []));
    if (!list.length) return;
    const next = direction > 0 ? list.find((i) => i > selected) ?? list[0]! : list.filter((i) => i < selected).at(-1) ?? list.at(-1)!;
    go(next);
  };
  const claim = report.claims[selected];
  const proof = claim && <ClaimProof claim={claim} items={items} onAdd={onAdd} onEdit={editing ? undefined : onEdit} />;
  const counts = (["blocked", "review", "verified"] as const).map((verdict): [Verdict, number, string] => {
    const value = report.claims.filter((c) => c.verdict === verdict).length;
    return [verdict, value, t(`${verdict}_count`, { value })];
  });
  return (
    <div className="bench" ref={bench}>
      <div className="bench-bar">
        <div className="counts" role="group">
          {counts.map(([verdict, count, label]) => count > 0 && (
            <button key={verdict} className={`tag ${verdict}`} onClick={() => step((c) => c.verdict === verdict)}><Icon name={VERDICT_ICON[verdict as "verified"]} />{label}</button>
          ))}
        </div>
        {editing && actions && createPortal(
          <>
            <span className="checking" role="status">{checking ? t("checking") : stash.dirty && failed === null ? t("unsaved") : ""}</span>
            {failed !== null && !checking && (
              <span className="error row" role="alert">{describe(failed)}<button className="button" onClick={() => setAttempt(attempt + 1)}>{t("retry")}</button></span>
            )}
            <button className="button" onClick={() => (stash.dirty ? setLeaving(true) : onClose())}>{t("cancel")}</button>
            <button className="button primary" disabled={!canSave} onClick={save}>{t("save")}</button>
          </>, actions,
        )}
      </div>
      <Paper text={text} claims={report.claims} selected={selected} proof={proof} label={t(kind)} area={area}
        onSelect={onSelect} onChange={editing ? change : undefined} />
      {editing && claim && (
        <div className="dock">
          <div tabIndex={0} role="group" aria-label={t("evidence")} className="dock-proof">{proof}</div>
          <div className="row">
            <button className="button square" aria-label={t("previous")} onClick={() => step(isOpen, -1)}><Icon name="back" /></button>
            <button className="button square flip" aria-label={t("next")} onClick={() => step(isOpen)}><Icon name="back" /></button>
          </div>
        </div>
      )}
      {!editing && draft.author === "model" && <p className="ai">{t("ai_content")}</p>}
      {report.notes.length > 0 && (
        <section className="notes">
          <h3>{t("writing_notes")}</h3>
          <ul>{report.notes.map((n, i) => <li key={i}>{m("notes", n.code, { value: n.value, limit: n.limit })}</li>)}</ul>
        </section>
      )}
      {leaving && <Confirm title={t("discard_question")} action={t("discard")} no={t("keep_editing")} onNo={() => setLeaving(false)} onYes={() => { stash.clear(); onClose(); }} />}
    </div>
  );
}

/** What waits in the draft that is not on screen. */
function OpenMark({ draft }: { draft: Draft | null }) {
  const { t } = useText();
  const verdict = draft?.report.blocked ? "blocked" : "review";
  const value = draft?.report[verdict] ?? 0;
  if (!value) return null;
  return <span className={`tag ${verdict}`} title={t(`${verdict}_count`, { value })}><Icon name={VERDICT_ICON[verdict]} />{value}</span>;
}

function Reasons({ claim }: { claim: Claim }) {
  const { m } = useText();
  if (!claim.reasons.length) return null;
  return <span className="reasons">{claim.reasons.map((r, i) => <span key={i}>{m("reasons", r.code, { value: r.value })}</span>)}</span>;
}

function receipts(facts: string[], items: Items, lang: Lang): ReactNode[] {
  return facts.flatMap((reference) => {
    const [name = "", position] = reference.split(".");
    const item = items.get(name);
    const fact = Number(position) - 1;
    return item?.facts[fact] ? [<Receipt key={reference} item={item} fact={fact} reference={reference} lang={lang} />] : [];
  });
}

function AddEvidence({ onClick }: { onClick: () => void }) {
  const { t } = useText();
  return <button className="add" onClick={onClick}><Icon name="plus" />{t("add_evidence")}</button>;
}

// More evidence cannot settle these.
const WORDING = new Set(["nothing_to_check", "overclaim", "absolute_wording"]);

function ClaimProof({ claim, items, onAdd, onEdit }: { claim: Claim; items: Items; onAdd: (quote: string) => void; onEdit?: () => void }) {
  const { t } = useText();
  const slips = receipts(claim.facts, items, textLang(claim.text));
  return (
    <div className="proof">
      <VerdictTag verdict={claim.verdict} />
      <Reasons claim={claim} />
      {slips}
      {(slips.length === 0 || claim.verdict === "blocked") && isOpen(claim) && !claim.reasons.every((r) => WORDING.has(r.code)) && <AddEvidence onClick={() => onAdd(claim.text)} />}
      {onEdit && isOpen(claim) && <button className="add" onClick={onEdit}><Icon name="pen" />{t("edit_sentence")}</button>}
    </div>
  );
}

function RequirementProof({ match, items, lang, onAdd }: { match: Match; items: Items; lang: Lang; onAdd: (quote: string) => void }) {
  const { t } = useText();
  const slips = receipts(match.facts, items, lang);
  return (
    <div className="proof requirement-proof">
      {match.missing.length > 0 && <span className="reasons">{t("missing", { value: match.missing.join(", ") })}</span>}
      {slips}
      {match.status !== "covered" && <AddEvidence onClick={() => onAdd(match.requirement.text)} />}
    </div>
  );
}

function History({ id, kind, onClose, onRestore }: { id: number; kind: Kind; onClose: () => void; onRestore: (version: Version) => void }) {
  const { t, lang } = useText();
  const { data, error, reload } = useLoad(() => api.versions(id, kind), kind);
  const [open, setOpen] = useState<Version | null>(null);
  const shown = open ?? data?.[1] ?? data?.[0];
  return (
    <Dialog title={t("history")} onClose={onClose}>
      {!data || !shown ? <Pending error={error} retry={reload} /> : (
        <>
          <div className="versions">
            <ul>
              {data.map((version) => (
                <li key={version.version}>
                  <button aria-pressed={version.version === shown.version} onClick={() => setOpen(version)}>
                    <span>{t("version", { value: version.version })}{version === data[0] && <small> · {t("current")}</small>}</span>
                    <small>{new Date(version.created_at).toLocaleString(lang === "zh" ? "zh-CN" : "en", { dateStyle: "medium", timeStyle: "short" })}</small>
                  </button>
                </li>
              ))}
            </ul>
            <pre tabIndex={0}>{shown.text}</pre>
          </div>
          <footer>
            <button className="button primary" disabled={shown.version === data[0]!.version} onClick={() => onRestore(shown)}>{t("restore")}</button>
          </footer>
        </>
      )}
    </Dialog>
  );
}
