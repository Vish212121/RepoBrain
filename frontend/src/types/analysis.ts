export interface Explanation {
  basis: string;
  claims: { text: string; evidence_ids: string[] }[];
  fallback: string | null;
  evidence: { id: string; label: string; text: string; source_url: string; excerpt_truncated?: boolean }[];
  note?: string;
  coverage?: string;
}
export interface OverviewSource { path: string; source_url: string; line?: number }
export interface OverviewMap {
  declared_purpose: (OverviewSource & { text: string; origin: string }) | null;
  identity: (OverviewSource & { text: string }) | null;
  observations: (OverviewSource & { category: "interface" | "behavior" | "data" | "integration"; key: string; title: string; detail: string })[];
  connections: (OverviewSource & { from: string; to: string })[];
  main_files: OverviewSource[];
  packages: { runtime: string[]; development: string[]; source_url: string } | null;
  code_files: number;
}
export interface RepositoryFile { path: string; extension: string; size: number | null; content_sha: string; source_url: string; mode: string }
export interface Feature { title: string; basis: string; source_url: string; path: string; line: number | null; sources?: { path: string; source_url: string }[] }
export interface FileReport {
  path: string; source_url: string; coverage: string; line_count: number; docstring: string; excerpt: string;
  symbols: { name: string; kind: string; line: number; end_line: number; description: string }[];
  imports: string[]; technologies: string[]; features: Feature[]; warnings: string[]; explanation?: Explanation;
}
export interface CodeFinding {
  id: string; kind: "reported" | "suspected" | "reproduced"; title: string; status: string; path: string | null;
  line: number | null; source_url: string; rule?: string; basis: string; description?: string;
}
export interface CommitSummary {
  sha: string; subject: string; display_title?: string; title_origin?: "original" | "ai" | "unavailable";
  authored_at: string; file_count: number | null; files_complete: boolean | null; additions: number; deletions: number;
  analysis?: { explanation: Explanation; generated_title: string | null; model: string; analyzed_at: string } | null;
}
export interface CommitDetail extends CommitSummary {
  references: { label: string; source_url: string }[];
  message: string; source_url: string; repository: string; snapshot_id: string; is_merge: boolean;
  authors: { login: string | null; name: string }[]; comparison: string; warnings: string[]; offset: number; has_more: boolean;
  files: { path: string; status: string; previous_path: string | null; additions: number; deletions: number;
    patch: string | null; patch_available: boolean; patch_truncated: boolean; source_url: string }[];
}
export interface FolderReport { path: string; file_count: number; extensions: Record<string, number>; children: string[]; source_url: string; sampled_files: string[]; explanation?: Explanation }
export interface Board {
  snapshot: { repository: string; snapshot_id: string; commit_sha: string; source_url: string; description: string | null; file_count: number; commit_count: number; captured_at: string };
  files: RepositoryFile[]; commits: CommitSummary[]; file_reports: FileReport[];
  analysis: { status?: string; analyzed_files?: number; eligible_files?: number; selected_files?: number;
    sections?: Partial<Record<AnalysisSection, SectionStatus>>;
    overview?: Explanation; overview_map?: OverviewMap; findings?: CodeFinding[]; features?: Feature[]; technologies?: string[]; warnings?: string[];
    python_checked?: number; python_scan_unavailable?: number; issues_status?: string; issues_checked_at?: string;
    issue_records_examined?: number; issue_limit?: number };
}
export type AnalysisSection = "overview" | "files" | "features" | "commits" | "issues";
export interface SectionStatus { status: string; version: string; inspected?: number; selected?: number; commits?: number; eligible?: number; explained?: number; unavailable?: number; finished_at?: string; warnings?: string[] }
export interface AnalysisJob { id: string; status: string; repository: string; section?: AnalysisSection; imported?: boolean; snapshot_id: string | null; stage: string; completed: number; total: number; error?: string; warnings: string[] }
