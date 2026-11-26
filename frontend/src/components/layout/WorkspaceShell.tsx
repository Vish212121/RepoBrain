import { useEffect, useRef, type ReactNode } from "react";
import Icon from "../Icon";
import TenantSwitcher from "../TenantSwitcher";
import type { Snapshot } from "../../types";

export default function WorkspaceShell({ children, page, onPageChange, tenant, onTenantChange, snapshots, snapshotId, onSnapshotChange, snapshotsState, collapsed, onToggle }: {
  children: ReactNode; page: "board" | "explore" | "memory"; onPageChange: (page: "board" | "explore" | "memory") => void;
  tenant: string; onTenantChange: (tenant: string) => void; snapshots: Snapshot[]; snapshotId: string;
  onSnapshotChange: (id: string) => void; snapshotsState: "loading" | "ready" | "error"; collapsed: boolean; onToggle: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const previousPage = useRef(page);
  useEffect(() => {
    if (previousPage.current !== page) heading.current?.focus();
    previousPage.current = page;
  }, [page]);
  return <div className={`workspace-shell ${collapsed ? "rail-collapsed" : ""}`}>
    <a href="#workspace-content" className="skip-link">Skip to workspace</a>
    <aside className="nav-rail">
      <a className="brand-lockup" href="#workspace-content" aria-label="RepoBrain workspace"><span className="brand-mark"><Icon name="graph" size={23}/></span><span className="rail-label">Repo<span className="brand-light">Brain</span><small>CONNECTED INTELLIGENCE</small></span></a>
      <span className="rail-heading rail-label">WORKSPACE</span>
      <nav aria-label="Main navigation">
        <button onClick={() => onPageChange("board")} aria-current={page === "board" ? "page" : undefined} aria-label="Repository" title="Repository"><Icon name="overview"/><span className="rail-label">Repository</span><span className="nav-indicator"/></button>
        <button onClick={() => onPageChange("explore")} aria-current={page === "explore" ? "page" : undefined} aria-label="Ask RepoBrain" title="Ask RepoBrain"><Icon name="graph"/><span className="rail-label">Ask RepoBrain</span><span className="nav-indicator"/></button>
        <button onClick={() => onPageChange("memory")} aria-current={page === "memory" ? "page" : undefined} aria-label="Saved findings" title="Saved findings"><Icon name="memory"/><span className="rail-label">Saved findings</span><span className="nav-indicator"/></button>
      </nav>
      <div className="rail-bottom"><div className="rail-note rail-label"><span className="small-caps">BUILT ON CONNECTIONS</span><p>Follow an answer<br/>back to its evidence.</p><span className="stack-label">FalkorDB / Ollama</span></div><button className="rail-toggle" onClick={onToggle} aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} aria-expanded={!collapsed}><Icon name="menu"/><span className="rail-label">Collapse sidebar</span></button></div>
    </aside>
    <div className="workspace-body">
      <header className="workspace-topbar">
        <div className="breadcrumb"><Icon name={page === "board" ? "overview" : page === "explore" ? "graph" : "memory"}/><span>Workspace</span><span className="slash">/</span><strong>{page === "board" ? "Repository" : page === "explore" ? "Ask RepoBrain" : "Saved findings"}</strong></div>
        <div className="context-controls"><label className="snapshot-picker"><span>Repository version</span><select aria-describedby="version-help" value={snapshotId} onChange={event => onSnapshotChange(event.target.value)} disabled={snapshotsState === "loading" || !snapshots.length}>
          {!snapshots.length && <option value="">{snapshotsState === "loading" ? "Loading versions…" : snapshotsState === "error" ? "Versions unavailable" : "No repository imported yet"}</option>}
          {snapshots.map(item => <option key={item.snapshot_id} value={item.snapshot_id}>{item.repository ?? "Repository"} · {item.commit_sha?.slice(0, 8) ?? item.snapshot_id}</option>)}
        </select></label><span id="version-help" className="sr-only">Choose an imported repository and its saved code version. All answers use this version.</span><TenantSwitcher tenant={tenant} onChange={onTenantChange}/></div>
      </header>
      <main id="workspace-content" className="workspace-content" tabIndex={-1}>
        <div className="page-heading"><div><p className="eyebrow">{page === "board" ? "YOUR CODE, EXPLAINED" : page === "explore" ? "ANSWERS WITH EVIDENCE" : "PICK UP WHERE YOU LEFT OFF"}</p><h1 ref={heading} tabIndex={-1}>{page === "board" ? "Understand your repository" : page === "explore" ? "Ask RepoBrain" : "Saved findings"}</h1><p>{page === "board" ? "Start with an overview, then explore files, features, changes, and issues." : page === "explore" ? "Ask about the selected repository. Follow each answer back to its sources." : "Find answers you saved in this demo workspace. They may need checking against newer code."}</p></div></div>
        {children}
      </main>
      <footer className="workspace-footer"><span>REPOBRAIN <span className="footer-divider">/</span> EVIDENCE BEFORE ASSUMPTIONS</span><span>Repository code is never modified · Findings belong to the selected demo workspace</span></footer>
    </div>
  </div>;
}
