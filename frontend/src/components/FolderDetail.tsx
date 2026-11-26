import { useEffect, useRef, useState } from "react";
import { explainFolder, getFolderReport } from "../analysisApi";
import type { FolderReport } from "../types/analysis";
import ExplanationView from "./ExplanationView";

export default function FolderDetail({ snapshotId, path }: { snapshotId: string; path: string }) {
  const [report, setReport] = useState<FolderReport | null>(null), [error, setError] = useState("");
  const [loading, setLoading] = useState(false), pending = useRef<AbortController | null>(null);
  useEffect(() => { const controller = new AbortController(); getFolderReport(snapshotId, path, controller.signal).then(setReport).catch(e => { if (!controller.signal.aborted) setError(e.message); }); return () => { controller.abort(); pending.current?.abort(); }; }, [snapshotId, path]);
  async function explain() { const controller = new AbortController(); pending.current = controller; setLoading(true); setError("");
    try { const value = await explainFolder(snapshotId, path, controller.signal); if (!controller.signal.aborted) setReport(value); }
    catch(e) { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Folder explanation unavailable"); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }
  return <article className="panel"><span className="panel-kicker">FOLDER WALKTHROUGH</span><h2 className="board-section-label">{path === "/" || !path ? "Root folder" : path}</h2>{error && <p className="notice" role="alert">{error}</p>}{report ? <><p>{report.file_count} files · {report.children.length} items directly in this folder</p><div className="technology-tags">{Object.entries(report.extensions).map(([ext, count]) => <span key={ext}>{ext} · {count}</span>)}</div><button className="ask-button" onClick={explain} disabled={loading}>{loading ? "Inspecting representative files…" : "Explain this folder"}</button>{report.explanation && <ExplanationView value={report.explanation}/>}<h3 className="board-section-label">Inside this folder</h3><div className="technology-tags">{report.children.map(child => <code key={child}>{child}</code>)}</div></> : !error && <p role="status">Loading folder…</p>}</article>;
}
