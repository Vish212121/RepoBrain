import { useState } from "react";
import type { CommitSummary } from "../types/analysis";
import Icon from "./Icon";

export default function CommitTimeline({ commits, onSelect }: { commits: CommitSummary[]; onSelect: (sha: string) => void }) {
  const [search, setSearch] = useState("");
  const filtered = commits.filter(commit => [commit.display_title, commit.subject, commit.sha].join(" ").toLowerCase().includes(search.trim().toLowerCase()));
  return <article className="panel">
    <div className="commit-list-heading"><div><h3>Browse commits</h3><p className="muted">Original titles are preserved. AI summaries appear separately when available.</p></div><label className="commit-search">Find a commit<input type="search" value={search} onChange={event => setSearch(event.target.value)} placeholder="Title or commit ID…"/></label></div>
    <p className="muted" role="status">{filtered.length} of {commits.length} imported commits</p>
    <div className="commit-timeline">
      {filtered.map(commit => {
        const explanation = commit.analysis?.explanation;
        const titleId = `commit-title-${commit.sha}`, metaId = `commit-meta-${commit.sha}`;
        return <button id={`commit-${commit.sha}`} key={commit.sha} onClick={() => onSelect(commit.sha)} aria-labelledby={titleId} aria-describedby={metaId}>
          <span className="timeline-point" aria-hidden="true"/>
          <div>
            <strong id={titleId}>{commit.display_title || commit.subject || "Untitled commit"}</strong>
            <small id={metaId}>{commit.sha.slice(0, 8)} · {commit.authored_at ? new Date(commit.authored_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "Date unavailable"} · {commit.file_count ?? "Unknown"}{commit.file_count !== null && !commit.files_complete ? "+" : ""} {commit.file_count === 1 ? "file" : "files"}{commit.title_origin === "ai" ? " · AI-generated title" : ""}</small>
            {explanation?.basis === "ai_interpretation"
              ? <p className="commit-summary"><span>AI summary</span>{explanation.claims.slice(0, 2).map(claim => claim.text).join(" ")}</p>
              : null}
          </div>
          <span className="commit-open-label" aria-hidden="true">View changes</span>
          <Icon name="arrow"/>
        </button>;
      })}
    </div>
    {!filtered.length && <div className="empty-search"><p>{commits.length ? `No commits match “${search}”. Try part of a title or commit ID.` : "No commits were imported for this repository version."}</p>{search && <button className="secondary-button" onClick={() => setSearch("")}>Clear search</button>}</div>}
    <details className="analysis-details"><summary>About commit titles and history</summary><p className="muted">Titles come from the original Git commit message. RepoBrain only generates a title if the original is empty, and labels it as AI-generated. AI summaries interpret recorded changes; the original message, files, and diffs remain available in each commit.</p><p className="muted">This list contains imported recent history, which may be a subset of the repository’s commits.</p></details>
  </article>;
}
