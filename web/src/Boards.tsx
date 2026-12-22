import { useState, type FormEvent } from "react";
import { api, type Source } from "./api";
import { useText } from "./i18n";
import { Confirm, Dialog, Field, Icon, Pending, useErrorText, useLeave, useLoad } from "./ui";

export function Boards() {
  const { t } = useText();
  const { data, error, reload } = useLoad(api.sources, "sources");
  const [adding, setAdding] = useState(false);
  if (!data) return <Pending error={error} retry={reload} />;
  return (
    <div className="page">
      <div className="title-row">
        <h1>{t("boards")}</h1>
        <button className="button primary" onClick={() => setAdding(true)}><Icon name="plus" />{t("add_board")}</button>
      </div>
      {data.length === 0 ? <p className="empty">{t("no_boards")}</p>
        : <ul className="boards">{data.map((source) => <Board key={source.id} source={source} reload={reload} />)}</ul>}
      {adding && <AddBoard onClose={() => setAdding(false)} onSaved={() => { setAdding(false); void reload(); }} />}
    </div>
  );
}

function Board({ source, reload }: { source: Source; reload: () => Promise<void> }) {
  const { t, lang } = useText();
  const describe = useErrorText();
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [message, setMessage] = useState<{ text: string; bad: boolean; added?: number } | null>(null);
  const scan = () => {
    setBusy(true);
    api.scan(source.id)
      .then((result) => { setMessage({ text: t("scan_result", result), bad: false, added: result.added }); return reload(); })
      .catch((error: unknown) => setMessage({ text: describe(error), bad: true }))
      .finally(() => setBusy(false));
  };
  const when = source.scanned_at
    ? t("last_scan", { value: new Date(source.scanned_at).toLocaleString(lang === "zh" ? "zh-CN" : "en") })
    : t("never_scanned");
  return (
    <li>
      <div>
        <strong>{source.org}</strong>
        <span>{`${source.provider}:${source.board} · ${when}`}</span>
        {message && <span role="status" className={message.bad ? "error" : "good"}>{message.text}{message.added ? <> <a href="#/">{t("view_jobs")}</a></> : null}</span>}
      </div>
      <button className="button" disabled={busy} onClick={scan}>{t(busy ? "scanning" : "scan")}</button>
      <button className="button quiet square" aria-label={`${t("delete")} ${source.org}`} onClick={() => setRemoving(true)}>
        <Icon name="trash" />
      </button>
      {removing && <Confirm title={t("delete_board_question", { value: source.org })} action={t("delete")} onNo={() => setRemoving(false)}
        onYes={() => api.deleteSource(source.id).then(reload)} />}
    </li>
  );
}

function AddBoard({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const { t } = useText();
  const describe = useErrorText();
  const [board, setBoard] = useState("");
  const [org, setOrg] = useState("");
  const { leave, confirm } = useLeave(board !== "" || org !== "", onClose);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    api.addSource(board, org).then(onSaved, setError).finally(() => setBusy(false));
  };
  return (
    <Dialog title={t("add_board")} onClose={leave}>
      <form onSubmit={submit}>
        <Field label={t("board_address")} value={board} onChange={setBoard} placeholder="https://jobs.lever.co/acme" autoFocus />
        <Field label={t("employer")} value={org} onChange={setOrg} optional />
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
