import type { AnalysisJob, AnalysisSection, Board, CommitDetail, Explanation, FileReport, FolderReport } from "./types/analysis";
import { request } from "./api";

const snapshot = (id: string) => `/api/analysis/snapshots/${encodeURIComponent(id)}`;
export const getBoard = (id: string, signal?: AbortSignal) => request<Board>(snapshot(id), { signal });
export const getFolderReport = (id: string, path: string, signal?: AbortSignal) => request<FolderReport>(`${snapshot(id)}/folder?${new URLSearchParams({ path })}`, { signal });
export const explainFolder = (id: string, path: string, signal?: AbortSignal) => request<FolderReport>(`${snapshot(id)}/folder/explain?${new URLSearchParams({ path })}`, { method: "POST", signal });
export const startAnalysis = (repository: string, ref: string) => request<AnalysisJob>("/api/analysis/runs", { method: "POST", body: JSON.stringify({ repository, ref: ref || null }) });
export const startSectionAnalysis = (id: string, section: AnalysisSection, force = false) => request<AnalysisJob>(`${snapshot(id)}/sections`, { method: "POST", body: JSON.stringify({ section, force }) });
export const getJob = (id: string, signal?: AbortSignal) => request<AnalysisJob>(`/api/analysis/runs/${encodeURIComponent(id)}`, { signal });
export const cancelJob = (id: string) => request<AnalysisJob>(`/api/analysis/runs/${encodeURIComponent(id)}/cancel`, { method: "POST" });
export const getFileReport = (id: string, path: string, signal?: AbortSignal) => request<FileReport>(`${snapshot(id)}/file?${new URLSearchParams({ path })}`, { signal });
export const explainFile = (id: string, path: string, signal?: AbortSignal) => request<FileReport>(`${snapshot(id)}/file/explain?${new URLSearchParams({ path })}`, { method: "POST", signal });
export const getCommit = (id: string, sha: string, offset = 0, signal?: AbortSignal) => request<CommitDetail>(`${snapshot(id)}/commits/${encodeURIComponent(sha)}?offset=${offset}`, { signal });
export const explainCommit = (id: string, sha: string, path?: string, signal?: AbortSignal) => request<Explanation>(`${snapshot(id)}/commits/${encodeURIComponent(sha)}/explain${path ? `?${new URLSearchParams({ path })}` : ""}`, { method: "POST", signal });
