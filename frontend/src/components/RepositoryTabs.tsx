import { useRef, useState, type ReactNode } from "react";
import type { AnalysisSection } from "../types/analysis";

export const repositorySections: { id: AnalysisSection; label: string; description: string }[] = [
  { id: "overview", label: "Overview", description: "Understand what the project does, with evidence from its code." },
  { id: "files", label: "Files & folders", description: "Find a file or folder, then explore its purpose and source code." },
  { id: "features", label: "Features", description: "See capabilities identified in the code and the files that support them." },
  { id: "commits", label: "Commit history", description: "Choose a commit to see what changed, which files it touched, and why." },
  { id: "issues", label: "Issues", description: "Review reported bugs and possible code problems, with their supporting evidence." },
];

export default function RepositoryTabs({ view, onChange, children }: {
  view: AnalysisSection; onChange: (view: AnalysisSection) => void; children: ReactNode;
}) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const [focused, setFocused] = useState<AnalysisSection | null>(null);
  return <>
    <div className="board-nav" role="tablist" aria-label="Repository sections"
      onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setFocused(null); }}>
      {repositorySections.map((section, index) => <button key={section.id}
        ref={element => { buttons.current[index] = element; }}
        type="button" role="tab" id={`repository-tab-${section.id}`}
        aria-controls={`repository-panel-${section.id}`} aria-selected={view === section.id}
        tabIndex={(focused ?? view) === section.id ? 0 : -1}
        onFocus={() => setFocused(section.id)} onClick={() => onChange(section.id)}
        onKeyDown={event => {
          // Manual activation: focusing a tab must not start its analysis request.
          const next = event.key === "ArrowRight" ? (index + 1) % repositorySections.length
            : event.key === "ArrowLeft" ? (index - 1 + repositorySections.length) % repositorySections.length
            : event.key === "Home" ? 0 : event.key === "End" ? repositorySections.length - 1 : -1;
          if (next >= 0) { event.preventDefault(); buttons.current[next]?.focus(); }
        }}>{section.label}</button>)}
    </div>
    {repositorySections.map(section => <section key={section.id}
      role="tabpanel" id={`repository-panel-${section.id}`}
      aria-labelledby={`repository-tab-${section.id}`} tabIndex={0}
      hidden={view !== section.id} className="board-view">
      {view === section.id && children}
    </section>)}
  </>;
}
