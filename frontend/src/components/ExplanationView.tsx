import type { Explanation } from "../types/analysis";
import { safeSource } from "../lib/sources";

export default function ExplanationView({ value }: { value: Explanation }) {
  return <div className="explanation-view">
    <span className="basis-badge">{value.basis === "ai_interpretation" ? "AI interpretation · cited excerpts" : "Source summary"}</span>
    {value.fallback && <p>{value.fallback}</p>}
    {value.claims.map((claim, index) => <p key={index}>{claim.text} <span className="claim-refs">{claim.evidence_ids.map(id => {
      const evidence = value.evidence.find(item => item.id === id);
      const url = safeSource(evidence?.source_url);
      return url ? <a key={id} href={url} target="_blank" rel="noreferrer" aria-label={`Source ${id}: ${evidence?.label ?? "supporting code"} (opens in a new tab)`} title={evidence?.label}>[{id}]</a> : <span key={id}>[{id}]</span>;
    })}</span></p>)}
    {value.coverage && <p className="muted">{value.coverage}</p>}
    {(value.note || value.evidence.length > 0) && <details className="source-excerpts"><summary>Sources &amp; explanation details{value.evidence.length > 0 ? ` (${value.evidence.length})` : ""}</summary>{value.note && <p className="muted">{value.note}</p>}{value.evidence.map(item => <div key={item.id}><strong>{item.id} · {item.label}</strong>{item.excerpt_truncated && <span className="basis-badge">Partial excerpt</span>}{safeSource(item.source_url) && <a className="excerpt-link" href={item.source_url} target="_blank" rel="noreferrer">Open source ↗</a>}<pre tabIndex={0} role="region" aria-label={`Source excerpt: ${item.label}`}>{item.text}</pre></div>)}</details>}
  </div>;
}
