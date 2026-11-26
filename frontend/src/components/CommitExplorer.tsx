import { useEffect, useRef, useState } from "react";
import { explainCommit, getCommit } from "../analysisApi";
import type { CommitDetail, Explanation } from "../types/analysis";
import { safeSource } from "../lib/sources";
import { PatchLines } from "./PatchPanel";
import ExplanationView from "./ExplanationView";

export default function CommitExplorer({ snapshotId, sha, onClose, closeLabel = "Back to results" }: { snapshotId: string; sha: string; onClose: () => void; closeLabel?: string }) {
  const [detail, setDetail] = useState<CommitDetail | null>(null), [offset, setOffset] = useState(0);
  const [explanation, setExplanation] = useState<Explanation | null>(null), [explaining, setExplaining] = useState(false);
  const [error, setError] = useState<string | null>(null), [loading, setLoading] = useState(true);
  const pending = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, [sha]);
  useEffect(() => { const controller = new AbortController(); setLoading(true); setError(null);
    getCommit(snapshotId, sha, offset, controller.signal).then(value => { setDetail(value); setExplanation(value.analysis?.explanation ?? null); }).catch(e => { if (!controller.signal.aborted) setError(String(e.message)); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [snapshotId, sha, offset]);
  useEffect(() => () => pending.current?.abort(), []);
  async function explain(path?: string) {
    pending.current?.abort(); const controller = new AbortController(); pending.current = controller;
    setExplaining(true); setExplanation(null); setError(null);
    try { const result = await explainCommit(snapshotId, sha, path, controller.signal); if (!controller.signal.aborted) setExplanation(result); }
    catch(e) { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Explanation failed"); }
    finally { if (!controller.signal.aborted) setExplaining(false); }
  }
  return <section className="panel commit-explorer" aria-label="Commit details">
    <button className="text-button back-to-files" onClick={onClose}>← {closeLabel}</button>
    <div className="panel-heading"><div><span className="panel-kicker">{detail?.title_origin === "ai" ? "AI-GENERATED TITLE" : detail?.title_origin === "unavailable" ? "UNTITLED COMMIT" : "ORIGINAL COMMIT TITLE"}</span><h2 ref={heading} tabIndex={-1}>{detail?.display_title || detail?.subject || sha.slice(0, 10)}</h2></div></div>
    {error && <p className="notice" role="alert">{error}</p>}
    {loading && <p role="status">Loading commit evidence…</p>}
    {detail && <><div className="commit-meta"><code>{detail.sha}</code><span>{detail.authors.map(a => a.name || a.login).join(", ") || "Author unavailable"}</span><span>{detail.authored_at ? new Date(detail.authored_at).toLocaleString() : "Date unavailable"}</span></div>
      <div className="board-stats"><div><strong>{detail.file_count}{!detail.files_complete && "+"}</strong><span>{detail.files_complete ? "files touched" : "files retrieved · partial/unknown"}</span></div><div><strong>+{detail.additions}</strong><span>added lines (GitHub total)</span></div><div><strong>−{detail.deletions}</strong><span>removed lines (GitHub total)</span></div></div>
      <p className="muted">{detail.comparison}{detail.is_merge && " · Merge commit; this view does not compare every parent."}</p>
      {detail.warnings.map(w => <p className="notice" key={w}>{w}</p>)}
      <details className="commit-message"><summary>Original commit message</summary><pre>{detail.message}</pre></details>
      {detail.references.length > 0 && <div className="board-actions">{detail.references.map(item => <a key={item.source_url} href={item.source_url} target="_blank" rel="noreferrer">{item.label} ↗</a>)}<span className="muted">References in the author's message; resolution is not verified.</span></div>}
      <div className="board-actions"><button className="ask-button" disabled={explaining} onClick={() => explain()}>{explaining ? "Reading diff evidence…" : "Explain this commit"}</button>{safeSource(detail.source_url) && <a href={detail.source_url} target="_blank" rel="noreferrer">Open commit source ↗</a>}</div>
      {explanation && <ExplanationView value={explanation}/>}
      <h3 className="board-section-label">What changed in each file</h3>
      <p className="diff-guide">Open <strong>View code changes</strong> below a file. <code>+</code> means added, <code>−</code> means removed, and unmarked lines provide context.</p>
      {detail.files.map(file => <article className="commit-file" key={file.path}><div className="commit-file-title"><code>{file.path}</code><span className="basis-badge">{file.status}</span><span>+{file.additions} / −{file.deletions}</span></div>
        {file.previous_path && <p className="muted">Previously: {file.previous_path}</p>}
        <div className="board-actions"><button className="text-button" disabled={explaining} onClick={() => explain(file.path)}>Explain changes in this file</button>{safeSource(file.source_url) && <a href={file.source_url} target="_blank" rel="noreferrer">{file.status === "removed" ? "View parent version" : "View file at commit"} ↗</a>}</div>
        {file.patch_available && file.patch ? <details><summary>View code changes {file.patch_truncated ? "· partial excerpt" : ""}</summary>{file.patch_truncated && <p className="notice">Stored patch is truncated. Follow the commit source for available full evidence.</p>}<PatchLines patch={file.patch} label={`Code changes in ${file.path}`}/></details> : <p className="muted">No inline patch available. Binary or omitted changes cannot be explained line by line.</p>}
      </article>)}
      <div className="board-pagination"><button disabled={offset === 0 || loading} onClick={() => setOffset(n => Math.max(0, n - 50))}>Previous files</button><span>{offset + (detail.files.length ? 1 : 0)}–{offset + detail.files.length} of {detail.file_count} retrieved</span><button disabled={!detail.has_more || loading} onClick={() => setOffset(n => n + 50)}>Next files</button></div>
    </>}
  </section>;
}
