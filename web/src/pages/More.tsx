import { go, PAGES } from "../lib/nav";
import { Icon } from "../components/Icon";

export function More() {
  return (
    <>
      <div className="topbar"><h1>Tot</h1></div>
      <div className="rows">
        {PAGES.map((p, i) => (
          <button key={p.id} className="row button" onClick={() => go(p.id)}>
            <span className="meta faint">{String(i + 1).padStart(2, "0")}</span><Icon name={p.icon} /><div className="grow">{p.label}</div><span className="faint">›</span>
          </button>
        ))}
      </div>
    </>
  );
}
