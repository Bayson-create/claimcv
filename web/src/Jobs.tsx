import { useState, type FormEvent } from "react";
import { api } from "./api";
import { useText } from "./i18n";
import { Dialog, Field, Icon, Pending, useErrorText, useLoad, useStash } from "./ui";

export function Jobs() {
  const { t, m } = useText();
  const { data, error, reload } = useLoad(api.jobs, "jobs");
  const [adding, setAdding] = useState(false);
  if (!data) return <Pending error={error} retry={reload} />;
  return (
    <div className="page">
      <div className="title-row">
        <h1>{t("jobs")}</h1>
        <button className="button primary" onClick={() => setAdding(true)}><Icon name="plus" />{t("add_job")}</button>
      </div>
      {data.length === 0 && <p className="empty">{t("no_jobs")}</p>}
      <ul className="jobs" hidden={data.length === 0}>
        {data.map((job) => (
          <li key={job.id}>
            <a href={`#/jobs/${job.id}`}>
              <span className="job-name">
                <strong>{job.title}</strong>
                <span>{[job.org, job.location].filter(Boolean).join(" · ")}</span>
              </span>
              <span className="fit">
                <span className={`decision ${job.decision}`}>{m("decision", job.decision)}</span>
                {job.must_total > 0 && (
                  <>
                    <span className="steps" aria-hidden="true">
                      {Array.from({ length: job.must_total }, (_, i) => <i key={i} className={i < job.must_covered ? "on" : ""} />)}
                    </span>
                    <small>{t("required_met", { covered: job.must_covered, total: job.must_total })}</small>
                  </>
                )}
              </span>
              <span className="job-status">{m("status", job.status)}</span>
            </a>
          </li>
        ))}
      </ul>
      {adding && <AddJob onClose={() => setAdding(false)} />}
    </div>
  );
}

function AddJob({ onClose }: { onClose: () => void }) {
  const { t } = useText();
  const describe = useErrorText();
  const stash = useStash("job", JSON.stringify({ text: "", title: "", org: "", location: "", url: "" }));
  const form = JSON.parse(stash.text) as { text: string; title: string; org: string; location: string; url: string };
  const [error, setError] = useState<unknown>(null);
  const set = (key: keyof typeof form) => (value: string) => stash.change(JSON.stringify({ ...form, [key]: value }));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    api.addJob(form).then(({ id }) => { stash.clear(); location.hash = `#/jobs/${id}`; }, setError);
  };
  return (
    <Dialog title={t("add_job")} onClose={onClose}>
      <form onSubmit={submit}>
        <Field label={t("posting")} value={form.text} onChange={set("text")} rows={9} autoFocus />
        <div className="two">
          <Field label={t("title")} value={form.title} onChange={set("title")} optional />
          <Field label={t("employer")} value={form.org} onChange={set("org")} optional />
          <Field label={t("location")} value={form.location} onChange={set("location")} optional />
          <Field label={t("link")} value={form.url} onChange={set("url")} type="url" placeholder="https://" optional />
        </div>
        {error !== null && <p className="error" role="alert">{describe(error)}</p>}
        <footer>
          <button type="button" className="button" onClick={onClose}>{t("cancel")}</button>
          <button className="button primary">{t("save")}</button>
        </footer>
      </form>
    </Dialog>
  );
}
