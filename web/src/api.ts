import type { Lang, Messages } from "./i18n";

export type Verdict = keyof Messages["verdict"];
export type Coverage = keyof Messages["coverage"];
export type Decision = keyof Messages["decision"];
export type Status = keyof Messages["status"];
export type ErrorCode = keyof Messages["errors"];
export type Kind = "letter" | "cv";
export type Format = "docx" | "html" | "md";

export interface Text { en: string; zh: string }
export interface Reason { code: keyof Messages["reasons"]; value: string }
export interface Claim { start: number; end: number; text: string; verdict: Verdict; facts: string[]; reasons: Reason[] }
export interface Note { code: keyof Messages["notes"]; value: string; limit: string }
export interface Report { claims: Claim[]; notes: Note[]; verified: number; review: number; blocked: number }
export interface Draft { version: number; text: string; author: "composer" | "model" | "you"; created_at: string; report: Report }
export interface Match { requirement: { text: string; kind: "must" | "plus" }; status: Coverage; facts: string[]; missing: string[] }
export interface JobRow {
  /** The facts that the letter and the CV rest on. */
  facts: string[];
  id: number; title: string; org: string; location: string; status: Status; origin: string;
  decision: Decision; score: number; must_covered: number; must_total: number;
  /** Sentences of its letter and CV that are not settled. */
  blocked: number; review: number;
}
export interface JobDetail {
  id: number; status: Status; language: Lang;
  job: { title: string; org: string; location: string; url: string; text: string };
  match: { decision: Decision; score: number; must_covered: number; must_total: number; matches: Match[] };
  drafts: Record<Kind, Draft | null>;
}
export type ItemKind = keyof Messages["kind"];
export interface Item {
  id: string; kind: ItemKind; title: Text; org: Text | null; start: string | null; end: string | null;
  facts: Text[]; skills: string[];
}
/** A plain string is stored under the language it is written in. */
export interface ItemBody {
  id?: string; name?: string; kind: ItemKind; title: string | Text; org: string | Text | null;
  start: string | null; end: string | null; skills: string[]; facts?: string[];
}
export interface Profile {
  version: number; source: string; years: number; facts: number; disagree: string[];
  profile: { name: string; email: string; location: string; items: Item[] };
}
export interface Source { id: number; provider: string; board: string; org: string; scanned_at: string | null }
export interface State { version: string; model: string | null }
export type Version = Omit<Draft, "report">;

export class ApiError extends Error {
  constructor(readonly code: ErrorCode, readonly detail = "", readonly line: number | null = null) {
    super(code);
  }
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("offline");
  }
  if (response.ok) return response;
  const data = await response.json().catch(() => ({}));
  throw new ApiError(data.code ?? "request_invalid", data.detail ?? "", data.line ?? null);
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await request(method, path, body);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/** Fetched first, so that a failure is reported on this page and never replaces it. */
async function download(path: string): Promise<void> {
  const response = await request("GET", path);
  const name = /filename\*=UTF-8''([^;]+)/.exec(response.headers.get("Content-Disposition") ?? "")?.[1];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await response.blob());
  link.download = decodeURIComponent(name ?? "export");
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

export const api = {
  state: () => call<State>("GET", "/state"),
  jobs: () => call<JobRow[]>("GET", "/jobs"),
  job: (id: number) => call<JobDetail>("GET", `/jobs/${id}`),
  addJob: (body: { text: string; title: string; org: string; location: string; url: string }) =>
    call<{ id: number }>("POST", "/jobs", body),
  headline: (text: string) => call<{ title: string; org: string; location: string }>("POST", "/jobs/headline", { text }),
  setStatus: (id: number, status: Status) => call<JobDetail>("PATCH", `/jobs/${id}`, { status }),
  deleteJob: (id: number) => call<void>("DELETE", `/jobs/${id}`),
  check: (text: string, job_id: number, kind: Kind) => call<Report>("POST", "/check", { text, job_id, kind }),
  write: (id: number, kind: Kind, lang: Lang, base_version: number, use_model: boolean) =>
    call<JobDetail>("POST", `/jobs/${id}/${kind}/write`, { lang, base_version, use_model }),
  saveDraft: (id: number, kind: Kind, text: string, base_version: number) =>
    call<JobDetail>("PUT", `/jobs/${id}/${kind}`, { text, base_version }),
  versions: (id: number, kind: Kind) => call<Version[]>("GET", `/jobs/${id}/${kind}/versions`),
  exportDraft: (id: number, kind: Kind, format: Format, acknowledge: boolean) =>
    download(`/jobs/${id}/${kind}/export?format=${format}${acknowledge ? "&acknowledge=true" : ""}`),
  profile: () => call<Profile>("GET", "/profile"),
  putItem: (body: ItemBody & { base_version: number }) => call<Profile>("PUT", "/profile/items", body),
  dropItem: (item: string, base: number) => call<Profile>("DELETE", `/profile/items?item=${item}&base_version=${base}`),
  dropFact: (item: string, position: number, base: number) =>
    call<Profile>("DELETE", `/profile/facts?item=${item}&position=${position}&base_version=${base}`),
  saveProfile: (source: string, base_version: number) => call<Profile>("PUT", "/profile", { source, base_version }),
  setFact: (body: { item: string; position?: number; en: string; zh: string; base_version: number }) => call<Profile>("PUT", "/profile/facts", body),
  editJob: (id: number, body: { title: string; org: string; location: string }) => call<JobDetail>("PUT", `/jobs/${id}`, body),
  importResume: (resume: string) => call<{ source: string }>("POST", "/profile/import", { resume }),
  sources: () => call<Source[]>("GET", "/sources"),
  addSource: (board: string, org: string) => call<{ id: number }>("POST", "/sources", { board, org }),
  deleteSource: (id: number) => call<void>("DELETE", `/sources/${id}`),
  scan: (id: number) => call<{ seen: number; added: number }>("POST", `/sources/${id}/scan`),
};
