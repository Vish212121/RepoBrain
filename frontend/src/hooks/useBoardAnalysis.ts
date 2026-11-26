import { useCallback, useEffect, useRef, useState } from "react";
import { cancelJob, getBoard, getJob, startAnalysis, startSectionAnalysis } from "../analysisApi";
import type { AnalysisJob, AnalysisSection, Board } from "../types/analysis";

export const SECTION_VERSION = "sections-2";
export const sectionVersion = (section: AnalysisSection) => section === "overview" ? "overview-3" : SECTION_VERSION;
export const activeJob = (job: AnalysisJob | null) => !!job && ["queued", "running", "cancelling"].includes(job.status);

export default function useBoardAnalysis(snapshotId: string, view: AnalysisSection, onImported: (id: string) => void) {
  const [board, setBoard] = useState<Board | null>(null);
  const [job, setJob] = useState<AnalysisJob | null>(null);
  const [repo, setRepo] = useState("");
  const [ref, setRef] = useState("");
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(false);
  const [jobId, setJobId] = useState(() => sessionStorage.getItem("repobrain-analysis-run") ?? "");
  const callback = useRef(onImported);
  const attempted = useRef(new Set<string>());
  callback.current = onImported;

  useEffect(() => {
    setBoard(null);
  }, [snapshotId]);

  useEffect(() => {
    if (!snapshotId) return;
    const controller = new AbortController();
    setLoading(true);
    getBoard(snapshotId, controller.signal).then(value => {
      if (!controller.signal.aborted) { setBoard(value); setRepo(value.snapshot.repository); }
    }).catch(e => { if (!controller.signal.aborted) setError(e.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [snapshotId, refresh]);

  useEffect(() => {
    if (!jobId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const next = await getJob(jobId, controller.signal);
        if (controller.signal.aborted) return;
        setJob(next);
        if (activeJob(next)) timer = setTimeout(poll, 1500);
        else {
          sessionStorage.removeItem("repobrain-analysis-run");
          setJobId("");
          setLoading(true);
          if (next.snapshot_id && next.imported) callback.current(next.snapshot_id);
          setRefresh(n => n + 1);
          if (next.error) setError(next.error);
        }
      } catch (e) {
        if (!controller.signal.aborted) {
          setError(e instanceof Error ? e.message : "Could not read analysis progress");
          timer = setTimeout(poll, 5000);
        }
      }
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [jobId]);

  const followJob = (next: AnalysisJob) => {
    setJob(next);
    setJobId(next.id);
    sessionStorage.setItem("repobrain-analysis-run", next.id);
  };

  const runSection = useCallback(async (section: AnalysisSection, force = false) => {
    if (!snapshotId) return;
    setStarting(true);
    setError("");
    attempted.current.add(`${snapshotId}:${section}`);
    try { followJob(await startSectionAnalysis(snapshotId, section, force)); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not start section analysis"); }
    finally { setStarting(false); }
  }, [snapshotId]);

  useEffect(() => {
    if (!board || board.snapshot.snapshot_id !== snapshotId || loading || starting || activeJob(job)) return;
    const status = board.analysis.sections?.[view];
    const current = status?.version === sectionVersion(view) && ["complete", "partial", "cancelled", "failed"].includes(status.status);
    if (current || attempted.current.has(`${snapshotId}:${view}`)) return;
    void runSection(view);
  }, [board, snapshotId, view, loading, starting, job, runSection]);

  async function start(repository = repo, revision = ref) {
    setStarting(true);
    setError("");
    try { followJob(await startAnalysis(repository, revision)); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not start repository analysis"); }
    finally { setStarting(false); }
  }

  async function cancel() {
    if (!job) return;
    try { setJob(await cancelJob(job.id)); }
    catch (e) { setError(e instanceof Error ? e.message : "Cancellation failed"); }
  }

  return { board, job, repo, setRepo, ref, setRef, error, starting, refresh, start, runSection, cancel };
}
