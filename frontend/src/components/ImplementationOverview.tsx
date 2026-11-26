import type { Explanation, OverviewMap } from "../types/analysis";
import { safeSource } from "../lib/sources";
import ExplanationView from "./ExplanationView";

const groups = [
  { id: "interface", title: "How people or tools use it" },
  { id: "behavior", title: "What the code does" },
  { id: "data", title: "Where it keeps state" },
  { id: "integration", title: "What it connects to" },
] as const;

function Source({ path, line, url }: { path: string; line?: number; url: string }) {
  const href = safeSource(url);
  return href ? <a className="implementation-source" href={href} target="_blank" rel="noreferrer" aria-label={`Open ${path}${line ? ` at line ${line}` : ""} in a new tab`}>{path}{line ? `:${line}` : ""} ↗</a>
    : <code>{path}{line ? `:${line}` : ""}</code>;
}

export default function ImplementationOverview({ value, interpretation, eligible }: {
  value: OverviewMap; interpretation?: Explanation; eligible?: number;
}) {
  type Observation = OverviewMap["observations"][number];
  const highlights: { label: string; item: Observation }[] = [];
  const mainWork = value.observations.find(item => item.key === "public_workflow_tools")
    ?? value.observations.find(item => item.category === "behavior" && item.key !== "app_components");
  const access = value.observations.find(item => ["stdio", "routes", "cli"].includes(item.key));
  const state = value.observations.find(item => item.category === "data");
  if (mainWork) highlights.push({ label: "Main work", item: mainWork });
  if (access) highlights.push({ label: "How to access it", item: access });
  if (state) highlights.push({ label: "Where state goes", item: state });

  return <div className="implementation-overview">
    <article className="panel implementation-intro">
      <span className="panel-kicker">PROJECT ORIENTATION</span>
      <h3>What this repository is</h3>
      {value.declared_purpose && <div className="declared-purpose"><span className="basis-badge">Maintainer description · {value.declared_purpose.origin}</span><p>{value.declared_purpose.text}</p><Source path={value.declared_purpose.path} line={value.declared_purpose.line} url={value.declared_purpose.source_url}/></div>}
      {value.identity && <div className="code-identity"><span className="basis-badge">Observed in code</span><p>{value.identity.text}</p><Source path={value.identity.path} line={value.identity.line} url={value.identity.source_url}/></div>}
      {highlights.length > 0 && <div className="overview-quick-read"><h4>In plain terms, from the code</h4><ul>{highlights.map(({ label, item }) => <li key={label}><span>{label}</span><p>{item.detail}</p><Source path={item.path} line={item.line} url={item.source_url}/></li>)}</ul></div>}
      {!value.identity && !value.declared_purpose && <p>The inspected files do not establish a clear project purpose yet. Start with the linked source files below or analyze more files in Files &amp; folders.</p>}
      <p className="overview-scope">This orientation comes from {value.code_files} inspected implementation {value.code_files === 1 ? "file" : "files"}{eligible ? ` out of ${eligible} eligible text files` : ""}. It describes source code; the project was not run or tested here.</p>
    </article>

    <div className="implementation-grid">
      <article className="panel"><span className="panel-kicker">IMPLEMENTATION EVIDENCE</span><h3>What the inspected code shows</h3>
        {value.observations.length ? <div className="observation-groups">{groups.map(group => {
          const items = value.observations.filter(item => item.category === group.id);
          return items.length ? <section key={group.id} className="observation-group"><h4>{group.title}</h4><ul>{items.map(item => <li key={item.key}><strong>{item.title}</strong><p>{item.detail}</p><Source path={item.path} line={item.line} url={item.source_url}/></li>)}</ul></section> : null;
        })}</div> : <p>No recognized behavior was found in this bounded code sample. Open the linked files for direct inspection.</p>}
      </article>
      <article className="panel"><span className="panel-kicker">START READING HERE</span><h3>Key sampled files</h3>
        <p className="muted">These are starting points from the files RepoBrain inspected, not a complete architecture map.</p>
        <ul className="overview-file-list">{value.main_files.map(item => <li key={item.path}><Source path={item.path} url={item.source_url}/></li>)}</ul>
        {value.connections.length > 0 && <><h4 className="overview-subtitle">Imports between sampled files</h4><p className="muted">These links are explicit imports in the code. They show how some files connect; they do not prove the full runtime path.</p><ul className="overview-imports">{value.connections.map((item, i) => <li key={`${item.from}-${item.to}-${i}`}><code>{item.from}</code><span aria-hidden="true">→</span><code>{item.to}</code><Source path="import" line={item.line} url={item.source_url}/></li>)}</ul></>}
      </article>
    </div>

    {interpretation?.basis === "ai_interpretation" && <article className="panel"><span className="panel-kicker">OPTIONAL AI INTERPRETATION</span><h3>How these pieces fit together</h3><ExplanationView value={interpretation}/></article>}
    {interpretation?.basis !== "ai_interpretation" && interpretation?.evidence?.length ? <details className="panel overview-source-details"><summary>Read the sampled code excerpts ({interpretation.evidence.length})</summary><ExplanationView value={{ ...interpretation, fallback: null, note: undefined }}/></details> : null}
  </div>;
}
