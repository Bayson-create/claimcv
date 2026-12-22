import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import type { Claim } from "./api";
import { useText, type Lang } from "./i18n";
import { Icon, VERDICT_ICON } from "./ui";

export const textLang = (text: string): Lang => (/[\u4e00-\u9fff]/.test(text) ? "zh" : "en");

interface Line { start: number; text: string; tag: "h1" | "h2" | "h3" | "li" | "p" }

function toBlocks(text: string): Line[][] {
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

/** Keeps the marks in place between a keystroke and the next check. */
export function shiftClaims(claims: Claim[], before: string, after: string): Claim[] {
  let head = 0;
  while (head < before.length && before[head] === after[head]) head++;
  let tail = 0;
  while (tail < before.length - head && tail < after.length - head && before.at(-1 - tail) === after.at(-1 - tail)) tail++;
  const delta = after.length - before.length;
  const edge = before.length - tail;
  return claims
    .map((c) => ({ ...c, start: c.start >= edge ? c.start + delta : c.start, end: c.end >= edge ? c.end + delta : Math.min(c.end, head) }))
    .filter((c) => c.end > c.start);
}

interface Props {
  text: string;
  claims: Claim[];
  selected: number;
  proof: ReactNode;
  onSelect: (index: number) => void;
  /** Present while editing. */
  onChange?: (text: string) => void;
  area?: RefObject<HTMLTextAreaElement | null>;
  label: string;
}

export function Paper({ text, claims, selected, proof, onSelect, onChange, area, label }: Props) {
  const { m } = useText();
  const paper = useRef<HTMLDivElement>(null);
  const side = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<{ top: number; from: number; to: number } | null>(null);
  const parts = useMemo(() => toBlocks(text), [text]);
  const claim = claims[selected];
  const editing = onChange !== undefined;

  // The slip sits beside its sentence; a bracket in the margin joins the two.
  useLayoutEffect(() => {
    const measure = () => {
      const sheet = paper.current;
      const marks = sheet?.querySelectorAll<HTMLElement>("[data-on]");
      if (!sheet || !marks?.length || !side.current) return setPlace(null);
      const base = sheet.getBoundingClientRect();
      const boxes = [...marks].map((mark) => mark.getBoundingClientRect());
      const from = Math.min(...boxes.map((box) => box.top)) - base.top;
      const to = Math.max(...boxes.map((box) => box.bottom)) - base.top;
      const top = Math.max(0, Math.min(from, Math.max(0, base.height - side.current.offsetHeight)));
      setPlace({ top, from, to });
    };
    measure();
    // Late fonts change the line breaks without changing the size of the sheet.
    void document.fonts.ready.then(measure);
    document.fonts.addEventListener("loadingdone", measure);
    const observer = new ResizeObserver(measure);
    if (paper.current) observer.observe(paper.current);
    if (side.current) observer.observe(side.current);
    return () => {
      observer.disconnect();
      document.fonts.removeEventListener("loadingdone", measure);
    };
  }, [selected, text, claims, editing]);

  useEffect(() => {
    const field = area?.current;
    if (!field || !editing) return;
    field.focus({ preventScroll: true });
    if (claim) field.setSelectionRange(claim.end, claim.end);
  }, [editing]); // eslint-disable-line

  const slice = (from: number, to: number, mark: (index: number, body: string) => ReactNode) => {
    const out: ReactNode[] = [];
    let at = from;
    claims.forEach((c, index) => {
      const a = Math.max(c.start, from);
      const b = Math.min(c.end, to);
      if (a >= b || c.verdict === "neutral") return;
      if (a > at) out.push(text.slice(at, a));
      out.push(<Fragment key={index}>{mark(index, text.slice(a, b))}</Fragment>);
      at = b;
    });
    if (at < to) out.push(text.slice(at, to));
    return out;
  };

  const readMark = (index: number, body: string) => {
    const { verdict } = claims[index]!;
    const on = index === selected;
    // The stamp must not wrap away from the last word.
    const tail = body.search(/[\u4e00-\u9fff]?[\u4e00-\u9fff。！？]$|\S+$/);
    return (
      <span role="button" tabIndex={0} className={`claim ${verdict}`} aria-pressed={on} data-on={on || undefined}
        onClick={() => onSelect(index)}
        onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect(index); } }}>
        {body.slice(0, tail)}
        <span className="keep">
          {body.slice(tail)}
          <span className="stamp" title={m("verdict", verdict)}><Icon name={VERDICT_ICON[verdict]} /><span className="sr">{m("verdict", verdict)}</span></span>
        </span>
      </span>
    );
  };
  const editMark = (index: number, body: string) => (
    <mark className={`claim ${claims[index]!.verdict}`} data-on={index === selected || undefined}>
      {body}{body.length > 0 && <span className="over"><Icon name={VERDICT_ICON[claims[index]!.verdict]} /></span>}
    </mark>
  );
  const followCaret = () => {
    const at = area?.current?.selectionStart ?? 0;
    const index = claims.findIndex((c) => c.verdict !== "neutral" && c.start <= at && at <= c.end);
    if (index >= 0 && index !== selected) onSelect(index);
  };
  // A new check can move or create the claim under the caret.
  useEffect(() => { if (editing && document.activeElement === area?.current) followCaret(); }, [claims]); // eslint-disable-line

  return (
    <div className="desk">
      <div className={`paper${editing ? " editing" : ""}`} ref={paper} lang={textLang(text) === "zh" ? "zh-CN" : "en"}>
        {editing ? (
          <>
            <div className="mirror" aria-hidden="true">{slice(0, text.length, editMark)}{"\n"}</div>
            <textarea ref={area} aria-label={label} value={text} onChange={(event) => onChange(event.target.value)} onSelect={followCaret} />
          </>
        ) : parts.map((block, i) => {
          const last = block.at(-1)!;
          const here = claim && claim.start < last.start + last.text.length && claim.end > block[0]!.start;
          return (
            <div key={i} className="block">
              {block.map((line) => <Tagged key={line.start} tag={line.tag}>{slice(line.start, line.start + line.text.length, readMark)}</Tagged>)}
              {here && <div className="inline-proof">{proof}</div>}
            </div>
          );
        })}
        {place && claim && (
          <svg className={`thread ${claim.verdict}`} aria-hidden="true">
            <path d={`M4 ${place.from + 3}H12V${place.to - 3}H4M12 ${(place.from + place.to) / 2}H26V${place.top + 14}H50`} />
          </svg>
        )}
      </div>
      <aside className="slips"><div ref={side} style={{ top: place?.top ?? 0 }}>{claim && proof}</div></aside>
    </div>
  );
}

function Tagged({ tag, children }: { tag: Line["tag"]; children: ReactNode }) {
  if (tag === "h1") return <h2 className="name">{children}</h2>;
  if (tag === "h2") return <h3>{children}</h3>;
  if (tag === "h3") return <h4>{children}</h4>;
  return <p className={tag === "li" ? "bullet" : undefined}>{children}</p>;
}
