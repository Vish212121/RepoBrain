import { useEffect, useMemo, useRef, useState } from "react";
import { explainFile, getFileReport } from "../analysisApi";
import useBoardAnalysis, { activeJob, SECTION_VERSION, sectionVersion } from "../hooks/useBoardAnalysis";
import CommitTimeline from "./CommitTimeline";
import type { CodeFinding, FileReport, RepositoryFile } from "../types/analysis";
import { safeSource } from "../lib/sources";
import CommitExplorer from "./CommitExplorer";
import ExplanationView from "./ExplanationView";
import Icon from "./Icon";
import FolderDetail from "./FolderDetail";
import RepositoryTabs from "./RepositoryTabs";
import SectionAnalysisStatus from "./SectionAnalysisStatus";
import ImplementationOverview from "./ImplementationOverview";
import "../styles/board.css";

type View = "overview" | "files" | "features" | "commits" | "issues";

function FileTree({ files, selected, onSelect, prefix = "" }: { files: RepositoryFile[]; selected: string; onSelect: (path: string) => void; prefix?: string }) {
  const grouped = new Map<string, RepositoryFile[]>();
  for (const file of files) { const part = file.path.slice(prefix.length).split("/")[0]; grouped.set(part, [...(grouped.get(part) ?? []), file]); }
  return <ul className="file-tree">{[...grouped].sort(([a], [b]) => a.localeCompare(b)).map(([part, children]) => children.length === 1 && children[0].path === prefix + part ? <li key={part}><button title={children[0].path} aria-pressed={selected === children[0].path} onClick={() => onSelect(children[0].path)}><Icon name="file" size={14}/>{part}</button></li> : <li key={part}><details open={prefix === ""}><summary>{part}<small>{children.length}</small></summary><button className="text-button" onClick={() => onSelect(prefix + part + "/")}>Understand {part} ↗</button><FileTree files={children} prefix={prefix + part + "/"} selected={selected} onSelect={onSelect}/></details></li>)}</ul>;
}

function FileDetail({ snapshotId, path, onAsk }: { snapshotId: string; path: string; onAsk: (question: string) => void }) {
  const [report, setReport] = useState<FileReport | null>(null), [error, setError] = useState("");
  const [loading, setLoading] = useState(true), [explaining, setExplaining] = useState(false);
  const pending = useRef<AbortController | null>(null);
  useEffect(() => { const controller = new AbortController(); getFileReport(snapshotId, path, controller.signal).then(setReport).catch(e => { if (!controller.signal.aborted) setError(e.message); }).finally(() => { if (!controller.signal.aborted) setLoading(false); }); return () => { controller.abort(); pending.current?.abort(); }; }, [snapshotId, path]);
  async function explain() { const controller = new AbortController(); pending.current = controller; setExplaining(true); setError("");
    try { const next = await explainFile(snapshotId, path, controller.signal); if (!controller.signal.aborted) setReport(next); }
    catch(e) { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Explanation failed"); }
    finally { if (!controller.signal.aborted) setExplaining(false); }
  }
  return <article className="panel file-detail"><span className="panel-kicker">FILE WALKTHROUGH</span><h2>{path}</h2>{error && <p className="notice" role="alert">{error}</p>}{loading && <p role="status">Inspecting pinned source…</p>}
    {report && <><div className="board-actions"><span className="basis-badge">{report.coverage === "python_ast" ? "Python structure parsed" : report.coverage === "parse_failed" ? "Parser unavailable for this source" : "Text inspection"}</span><span>{report.line_count} lines</span>{safeSource(report.source_url) && <a href={report.source_url} target="_blank" rel="noreferrer">Source ↗</a>}</div>
      {report.docstring && <p className="file-docstring">{report.docstring}</p>}
      <div className="board-actions"><button className="ask-button" disabled={explaining} onClick={explain}>{explaining ? "Reading code excerpts…" : "Explain this file"}</button><button className="text-button" onClick={() => onAsk(`What files may be affected if ${path} changes?`)}>Explore dependency graph ↗</button></div>
      {report.explanation && <ExplanationView value={report.explanation}/>}
      {report.warnings.map(w => <p className="notice" key={w}>{w}</p>)}
      {report.symbols.length > 0 && <><h3 className="board-section-label">Functions and classes</h3><div className="symbol-list">{report.symbols.map((symbol, i) => <div key={i}><a href={`${report.source_url}#L${symbol.line}-L${symbol.end_line}`} target="_blank" rel="noreferrer"><code>{symbol.name}</code></a><small>{symbol.kind} · lines {symbol.line}–{symbol.end_line}</small>{symbol.description && <p>{symbol.description}</p>}</div>)}</div></>}
      {report.imports.length > 0 && <><h3 className="board-section-label">Imports in this file</h3><div className="technology-tags">{report.imports.map(value => <code key={value}>{value}</code>)}</div></>}
      <details className="source-excerpts"><summary>View source code · first 100 lines</summary><pre tabIndex={0} role="region" aria-label={`Source code for ${path}`}>{report.excerpt}</pre></details>
    </>}
  </article>;
}

function IssueCard({ item, onFile }: { item: CodeFinding; onFile: (path: string) => void }) {
  return <article className="issue-card"><span className="small-caps">{item.rule ?? "GitHub issue"} · {item.status.replace(/_/g, " ")}</span><h3>{item.title}</h3><p>{item.basis}</p>{item.path && <button className="text-button" onClick={() => onFile(item.path!)}>{item.path}{item.line ? `:${item.line}` : ""}</button>}{safeSource(item.source_url) && <a href={item.source_url} target="_blank" rel="noreferrer">Inspect evidence ↗</a>}</article>;
}

export default function RepositoryBoard({ snapshotId, onImported, onAsk }: { snapshotId: string; onImported: (id: string) => void; onAsk: (question: string) => void }) {
  const [view, setView] = useState<View>("overview");
  const [filePath, setFilePath] = useState(""), [search, setSearch] = useState(""), [sha, setSha] = useState("");
  const fileSearch = useRef<HTMLInputElement>(null);
  const fileDetail = useRef<HTMLDivElement>(null);
  const { board, job, repo, setRepo, ref, setRef, error, starting, refresh, start, runSection, cancel } = useBoardAnalysis(snapshotId, view, onImported);
  useEffect(() => { setFilePath(""); setSha(""); setSearch(""); }, [snapshotId]);
  const section = board?.analysis.sections?.[view];
  const sectionCurrent = section?.version === sectionVersion(view);
  const sectionBusy = activeJob(job) && job?.snapshot_id === snapshotId && job.section === view;
  useEffect(() => { if (filePath && view === "files") fileDetail.current?.focus(); }, [filePath, view]);
  function openFile(path: string) { setFilePath(path); setView("files"); }
  function backToFiles() { setFilePath(""); requestAnimationFrame(() => fileSearch.current?.focus()); }
  function closeCommit() { const selected = sha; setSha(""); requestAnimationFrame(() => document.getElementById(`commit-${selected}`)?.focus()); }
  const visibleFiles = useMemo(() => (board?.files ?? []).filter(f => f.path.toLowerCase().includes(search.toLowerCase())), [board, search]);
  const features = board?.analysis.sections?.features?.version === SECTION_VERSION ? board.analysis.features ?? [] : [];
  const findings = board?.analysis.sections?.issues?.version === SECTION_VERSION ? board.analysis.findings ?? [] : [];
  const issuesChecked = board?.analysis.sections?.issues?.version === SECTION_VERSION && ["complete", "partial"].includes(board.analysis.sections.issues.status);
  const overviewSection = board?.analysis.sections?.overview;
  return <div className="repository-board">
    <form className="repository-import" onSubmit={event => { event.preventDefault(); setView("overview"); void start(); }}><div><label htmlFor="repository-url">Public GitHub repository</label><input id="repository-url" aria-describedby="repository-import-help" required value={repo} onChange={e => setRepo(e.target.value)} placeholder="https://github.com/owner/repository" autoCapitalize="none" spellCheck={false}/></div><div className="ref-input"><label htmlFor="repository-ref">Branch or commit <span>(optional)</span></label><input id="repository-ref" value={ref} onChange={e => setRef(e.target.value)} placeholder="Default branch" autoCapitalize="none" spellCheck={false}/></div><button className="ask-button" disabled={starting || activeJob(job)}>{starting ? "Starting…" : "Analyze repository"}<span aria-hidden="true">↗</span></button><p id="repository-import-help">Overview runs first. Files, features, commits, and issues are analyzed separately when you open them.</p></form>
    {error && <p className="notice" role="alert">{error}</p>}
    {job && activeJob(job) && <div className="analysis-progress"><div><span className="small-caps">{job.repository}</span><strong role="status" aria-live="polite">{job.stage}</strong>{job.total > 0 && <progress aria-label="Analysis progress" value={job.completed} max={job.total}/>}</div><button className="text-button" disabled={job.status === "cancelling"} onClick={cancel}>{job.status === "cancelling" ? "Stopping…" : "Cancel analysis"}</button></div>}
    {!snapshotId && <section className="panel board-empty"><Icon name="overview" size={34}/><h2>Start with a public GitHub repository</h2><ol className="getting-started"><li><strong>Paste a repository URL</strong><span>Choose Analyze repository to import a saved code version.</span></li><li><strong>Read the overview</strong><span>See an introduction based on sampled implementation files.</span></li><li><strong>Explore a section</strong><span>Open files, features, commits, or issues for a closer look.</span></li></ol><p className="muted">AI explanations use your local Ollama model. Source records remain available when AI is unavailable.</p></section>}
    {snapshotId && !board && !error && <p role="status">Loading the repository board…</p>}
    {board && <><div className="board-context"><div><span className="panel-kicker">CURRENT REPOSITORY</span><h2>{board.snapshot.repository}</h2></div><span className="version-label">Code version <code title={board.snapshot.commit_sha}>{board.snapshot.commit_sha.slice(0, 8)}</code></span></div>
      <RepositoryTabs view={view} onChange={setView}>
      <SectionAnalysisStatus view={view} section={section} current={sectionCurrent} busy={sectionBusy} blocked={starting || activeJob(job)} onAnalyze={() => void runSection(view, true)}/>

      {view === "overview" && <><div className="board-stats"><div><strong>{board.files.length}</strong><span>files in this version</span></div><div><strong>{board.commits.length}</strong><span>imported commits</span></div><div><strong>{overviewSection?.version === sectionVersion("overview") ? overviewSection.inspected ?? "—" : "—"}</strong><span>files read for overview</span></div><div><strong className={!issuesChecked ? "stat-pending" : undefined}>{issuesChecked ? findings.length : "Not checked"}</strong><span>{issuesChecked ? "reported or possible issues" : "open Issues to analyze"}</span></div></div>
        {overviewSection?.version === sectionVersion("overview") && board.analysis.overview_map
          ? <ImplementationOverview value={board.analysis.overview_map} interpretation={board.analysis.overview} eligible={overviewSection.eligible}/>
          : <article className="panel overview-pending"><h3>{sectionBusy ? "Reading the repository’s code…" : "Preparing a clearer code walkthrough"}</h3><p>{sectionBusy ? "RepoBrain is inspecting entry points and key modules. Results will appear here when the analysis finishes." : "This saved overview needs the latest code walkthrough. Choose Analyze section above to refresh it."}</p></article>}
        <article className="panel package-panel"><span className="panel-kicker">PROJECT CONFIGURATION</span><h3>Technologies &amp; packages</h3>
          {board.analysis.overview_map?.packages ? <><div className="package-groups"><div><h4>App dependencies</h4><div className="technology-tags">{board.analysis.overview_map.packages.runtime.map(name => <span key={name}>{name}</span>)}</div>{!board.analysis.overview_map.packages.runtime.length && <p className="muted">No runtime dependencies declared.</p>}</div><details><summary>Development &amp; testing packages ({board.analysis.overview_map.packages.development.length})</summary><div className="technology-tags">{board.analysis.overview_map.packages.development.map(name => <span key={name}>{name}</span>)}</div></details></div><a className="implementation-source" href={board.analysis.overview_map.packages.source_url} target="_blank" rel="noreferrer">Open package manifest ↗</a></>
            : <><div className="technology-tags">{(board.analysis.technologies ?? []).map(name => <span key={name}>{name}</span>)}</div>{!board.analysis.technologies?.length && <p className="muted">No packages found yet in supported project configuration files.</p>}</>}
          <p className="muted">Packages are declared in project configuration. Being listed does not prove that a package runs or is used throughout the project.</p>
        </article>
        <article className="panel"><div className="panel-heading"><span className="panel-kicker">FOLDERS & STARTING POINTS</span><button className="text-button" onClick={() => setView("files")}>Browse all files ↗</button></div><div className="folder-cards">{[...new Set(board.files.map(f => f.path.includes("/") ? f.path.split("/")[0] : "(root files)"))].slice(0, 30).map(folder => { const files = board.files.filter(f => folder === "(root files)" ? !f.path.includes("/") : f.path.startsWith(folder + "/")); return <button key={folder} onClick={() => { setSearch(folder === "(root files)" ? "" : folder + "/"); setView("files"); }}><Icon name="file"/><strong>{folder}</strong><span>{files.length} files</span><small>{files.slice(0, 3).map(f => f.path.split("/").pop()).join(" · ")}</small></button>; })}</div></article>
        <p className="muted">The overview uses a sample of source files. Open Files &amp; folders to inspect more. Generated, binary, oversized, and environment files are excluded from code analysis.</p>
      </>}
      {view === "files" && <div className={`file-workspace ${filePath ? "has-selection" : ""}`}><aside className="panel tree-panel" aria-label="Repository files"><label htmlFor="file-search">Find a file or folder</label><input ref={fileSearch} id="file-search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by name or path…"/><div className="search-feedback"><p className="muted" role="status">{visibleFiles.length} of {board.files.length} files</p>{search && <button className="text-button" onClick={() => { setSearch(""); fileSearch.current?.focus(); }}>Clear search</button>}</div><button className="text-button" onClick={() => setFilePath("/")}>Explore the root folder ↗</button>{visibleFiles.length ? <FileTree files={visibleFiles} selected={filePath} onSelect={setFilePath}/> : <p className="muted">No files match “{search}”. Try a shorter name or clear the search.</p>}</aside><div ref={fileDetail} tabIndex={-1} aria-label={filePath ? `Details for ${filePath}` : "File details"} className="file-detail-region">{filePath && <button className="text-button back-to-files" onClick={backToFiles}>← Back to file list</button>}{filePath.endsWith("/") ? <FolderDetail key={snapshotId + filePath + refresh} snapshotId={snapshotId} path={filePath}/> : filePath ? <FileDetail key={snapshotId + filePath + refresh} snapshotId={snapshotId} path={filePath} onAsk={onAsk}/> : <article className="panel board-empty"><Icon name="file" size={32}/><h2>Choose a file or folder</h2><p>Browse the list or search by name. Select an item to see its source, structure, and explanation.</p></article>}</div></div>}
      {view === "features" && <article className="panel"><span className="panel-kicker">FEATURES SUPPORTED BY CODE</span><p className="muted">Capabilities inferred from implementation excerpts. Each card links to supporting code; runtime behavior has not been tested.</p>{features.length ? <div className="feature-cards">{features.map((feature, i) => <article key={i}><h3>{feature.title}</h3><p>{feature.basis}</p><p>{feature.path}{feature.line ? `:${feature.line}` : ""}</p><div className="board-actions"><button className="text-button" onClick={() => openFile(feature.path)}>Inspect supporting file</button><a href={feature.source_url} target="_blank" rel="noreferrer">Source ↗</a></div></article>)}</div> : <p className="notice">No code-supported feature explanations are available yet. Check this section’s analysis status or reanalyze after starting Ollama.</p>}</article>}
      {view === "commits" && <><div hidden={!!sha}><CommitTimeline commits={board.commits} onSelect={setSha}/></div>{sha && <CommitExplorer key={snapshotId + sha + refresh} snapshotId={snapshotId} sha={sha} onClose={closeCommit} closeLabel="Back to commit history"/>}</>}
      {view === "issues" && <>
        <p className="muted">A reported bug is a claim from GitHub. A possible code problem comes from a static check. Neither is a bug verified by running the project.</p>
        <div className="issue-board">{(["reported", "suspected", "reproduced"] as const).map(kind => <section className="issue-lane" key={kind}>
          <div className="panel-heading"><h3>{kind === "reported" ? "Reported on GitHub" : kind === "suspected" ? "Possible code problems" : "Verified by running"}</h3><span className="row-count">{kind === "reproduced" ? "Not run" : issuesChecked ? `${findings.filter(item => item.kind === kind).length} found` : "Not checked"}</span></div>
          {findings.filter(item => item.kind === kind).map(item => <IssueCard key={item.id} item={item} onFile={openFile}/>)}
          {!findings.some(item => item.kind === kind) && <p className="muted">{kind === "reproduced" ? "RepoBrain does not run this repository or reproduce its bugs. Review the evidence and test suspected problems yourself." : !issuesChecked ? "Results will appear after this section is analyzed." : kind === "suspected" && !board.analysis.python_checked ? "No Python files were checked. Other languages are not covered by these static checks." : "No records were found in the checked evidence. The repository may still contain bugs."}</p>}
        </section>)}</div>
        <details className="analysis-details issue-coverage"><summary>What was checked?</summary><p><strong>{board.analysis.python_checked ?? 0} Python files checked</strong> for selected correctness rules without running the code. {board.analysis.python_scan_unavailable ?? 0} checks were unavailable.</p><p>GitHub issues: {board.analysis.issues_status ?? "not analyzed"}. The analyzer reviews up to {board.analysis.issue_limit ?? 50} recent records and keeps those labeled as bugs or defects.{board.analysis.issues_checked_at && ` Last checked ${new Date(board.analysis.issues_checked_at).toLocaleString()}.`}</p></details>
      </>}
      {(section?.warnings ?? []).length > 0 && <details className="panel"><summary>Analysis coverage warnings ({section!.warnings!.length})</summary>{section!.warnings!.map((warning, i) => <p className="notice" key={i}>{warning}</p>)}</details>}
      </RepositoryTabs>
    </>}
  </div>;
}
