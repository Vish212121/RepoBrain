import type { AnalysisSection, SectionStatus } from "../types/analysis";
import { repositorySections } from "./RepositoryTabs";

export default function SectionAnalysisStatus({ view, section, current, busy, blocked, onAnalyze }: {
  view: AnalysisSection; section?: SectionStatus; current: boolean; busy: boolean; blocked: boolean;
  onAnalyze: () => void;
}) {
  const info = repositorySections.find(item => item.id === view)!;
  const status = busy ? "Analyzing…" : !current ? "Not analyzed yet"
    : ({ complete: "Analysis saved", partial: "Partly complete", failed: "Analysis failed", cancelled: "Analysis stopped" }[section!.status] ?? "Not analyzed yet");
  const retry = current && section?.status !== "complete";
  return <div className="section-analysis">
    <div className="section-analysis-heading">
      <div><h3>{info.label}</h3><p>{info.description}</p></div>
      <div className="section-analysis-actions">
        <span className="analysis-status" role="status" aria-atomic="true">{status}</span>
        <button className="secondary-button" disabled={blocked} onClick={onAnalyze}
          aria-label={`${retry ? "Retry" : current ? "Reanalyze" : "Analyze"} ${info.label.toLowerCase()}`}>
          {retry ? "Retry analysis" : current ? "Reanalyze" : "Analyze section"}
        </button>
      </div>
    </div>
    {busy && <p>Reading this section’s evidence. You can browse saved results while it runs.</p>}
    {!busy && blocked && <p>Another analysis is running. This section will be checked when it finishes.</p>}
    {!busy && current && !!section?.unavailable && <p className="analysis-notice">Some AI explanations are unavailable. You can still inspect the source records below.</p>}
    {current && section && <details className="analysis-details">
      <summary>Analysis details{section.unavailable ? " & troubleshooting" : ""}</summary>
      <dl>
        <div><dt>Repository version</dt><dd>Results belong to the selected version of the code.</dd></div>
        {section.inspected !== undefined && <div><dt>Code inspected</dt><dd>{section.inspected} files{section.eligible !== undefined ? ` of ${section.eligible} eligible text files` : ""}</dd></div>}
        {section.explained !== undefined && <div><dt>AI explanations</dt><dd>{section.explained} of {section.commits ?? section.selected ?? 0} {view === "commits" ? "commits" : "files"}</dd></div>}
        {section.finished_at && <div><dt>Last run</dt><dd><time dateTime={section.finished_at}>{new Date(section.finished_at).toLocaleString()}</time></dd></div>}
      </dl>
      {!!section.unavailable && <p>{section.unavailable} {section.unavailable === 1 ? "item is" : "items are"} unavailable. Check that your local Ollama service is running with the configured model, then choose <strong>Retry analysis</strong>. Missing or invalid model responses can also cause incomplete results.</p>}
      <p>Saved results are reused when you return. Reanalyze to check this section again.</p>
    </details>}
  </div>;
}
