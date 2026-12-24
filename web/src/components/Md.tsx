import { Fragment, ReactNode } from "react";

// The little Markdown the brain writes: bold, italic, code, links, lists, headings. Everything becomes React nodes, never HTML.
const INLINE = /(\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|\*[^*\s][^*\n]*\*|\[[^\]\n]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s<>]+[^\s<>.,;:!?)\]])/g;

function inline(s: string): ReactNode[] {
  return s.split(INLINE).map((p, i) => {
    if (i % 2 === 0) return p;
    if (p.startsWith("**") || p.startsWith("__")) return <b key={i}>{p.slice(2, -2)}</b>;
    if (p.startsWith("`")) return <code key={i}>{p.slice(1, -1)}</code>;
    if (p.startsWith("*")) return <em key={i}>{p.slice(1, -1)}</em>;
    const m = p.match(/^\[(.+)\]\((.+)\)$/);
    return <a key={i} href={m ? m[2] : p} target="_blank" rel="noreferrer">{m ? m[1] : p.replace(/^https?:\/\//, "")}</a>;
  });
}

export function Md({ text }: { text: string }) {
  const out: ReactNode[] = [];
  let list: ReactNode[] = [], ordered = false;
  const flush = () => { if (list.length) out.push(ordered ? <ol key={`l${out.length}`}>{list}</ol> : <ul key={`l${out.length}`}>{list}</ul>); list = []; };
  let para: string[] = [];
  const flushP = () => { if (para.length) out.push(<p key={`p${out.length}`}>{para.map((l, i) => <Fragment key={i}>{i > 0 && <br />}{inline(l)}</Fragment>)}</p>); para = []; };
  for (const raw of text.trim().split("\n")) {
    const li = raw.match(/^\s*(?:([-*•])|(\d+)[.)])\s+(.*)$/), h = raw.match(/^#{1,4}\s+(.*)$/);
    if (li) { flushP(); if (!!li[2] !== ordered) flush(); ordered = !!li[2]; list.push(<li key={list.length}>{inline(li[3])}</li>); continue; }
    flush();
    if (h) { flushP(); out.push(<p key={`h${out.length}`}><b>{inline(h[1])}</b></p>); }
    else if (!raw.trim()) flushP();
    else para.push(raw);
  }
  flush(); flushP();
  return <div className="md">{out}</div>;
}
