"""One local background importer, persistent graph results, and on-demand explanations."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
from pathlib import PurePosixPath
import re
import threading
from urllib.parse import urlparse
from uuid import uuid4

from app.agent.ollama import OllamaClient
from app.analysis.explain import explain_commit, interpret
from app.analysis.source import VERSION, analyzable, inspect_source
from app.analysis.store import AnalysisStore
from app.config import Settings
from app.graph.connection import get_graph
from app.ingestion.github_client import GitHubClient
from app.ingestion.loader import GraphLoader
from app.ingestion.pipeline import ingest_repository

logger = logging.getLogger(__name__)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def repository_name(value: str) -> str:
    value = value.strip()
    if "://" in value:
        url = urlparse(value)
        if url.scheme != "https" or url.netloc.lower() != "github.com" or url.query or url.fragment:
            raise ValueError("Use a public https://github.com/owner/repository URL")
        value = url.path.strip("/")
    value = value.removesuffix(".git").strip("/")
    GitHubClient._split_repo(value)
    return value


class AnalysisService:
    def __init__(self, settings: Settings, store: AnalysisStore | None = None, github: GitHubClient | None = None):
        self.settings = settings
        self.store = store or AnalysisStore(get_graph(settings))
        self.github = github or GitHubClient(settings.github_api_base_url, settings.github_token)
        self.model = OllamaClient(settings.ollama_base_url, settings.agent_model, settings.agent_timeout_seconds, json_output=True)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="repobrain-analysis")
        self.lock = threading.Lock()
        self.active: dict | None = None
        self.cancel_event = threading.Event()
        self.instance = str(uuid4())
        self.explanation_lock = threading.Lock()
        self.commit_cache: dict[str, dict] = {}

    def start(self, repository: str, ref: str | None, commit_limit: int = 25) -> dict:
        repository = repository_name(repository)
        if ref and (len(ref) > 200 or not re.fullmatch(r"[A-Za-z0-9_./-]+", ref) or ".." in ref):
            raise ValueError("Invalid branch or commit reference")
        return self._enqueue(repository, ref, None, "overview", commit_limit, False)

    def start_section(self, snapshot_id: str, section: str, force: bool = False) -> dict:
        if section not in {"overview", "files", "features", "commits", "issues"}:
            raise ValueError("Unknown analysis section")
        snapshot = self.store.snapshot(snapshot_id)
        return self._enqueue(snapshot["repository"], snapshot["commit_sha"], snapshot_id, section, 25, force)

    def _enqueue(self, repository: str, ref: str | None, snapshot_id: str | None,
                 section: str, commit_limit: int, force: bool) -> dict:
        with self.lock:
            if self.active and self.active["status"] in {"queued", "running", "cancelling"}:
                if snapshot_id and self.active["snapshot_id"] == snapshot_id and self.active["section"] == section:
                    return dict(self.active)
                raise RuntimeError("Another analysis is running. This section can start after it finishes.")
            job = {"id": str(uuid4()), "owner": self.instance, "repository": repository, "ref": ref,
                   "section": section, "force": force, "imported": snapshot_id is None,
                   "status": "queued", "stage": f"Queued {section} analysis", "completed": 0, "total": 0,
                   "snapshot_id": snapshot_id, "created_at": now(), "updated_at": now(), "warnings": []}
            self.store.save_job(job)
            self.active = job
            self.cancel_event = threading.Event()
            self.executor.submit(self._run, job, commit_limit, self.cancel_event)
            return dict(job)

    def job(self, job_id: str) -> dict:
        with self.lock:
            if self.active and self.active["id"] == job_id:
                return dict(self.active)
        job = self.store.job(job_id)
        if job["status"] in {"queued", "running", "cancelling"} and job.get("owner") != self.instance:
            job.update(status="interrupted", stage="Backend restarted; start a new analysis")
        return job

    def cancel(self, job_id: str) -> dict:
        with self.lock:
            if not self.active or self.active["id"] != job_id:
                raise KeyError("No active analysis with this ID")
            if self.active["status"] in {"queued", "running"}:
                self.cancel_event.set()
                self.active.update(status="cancelling", stage="Cancelling after the current bounded operation")
                self.store.save_job(self.active)
            return dict(self.active)

    def _update(self, job: dict, **changes) -> None:
        with self.lock:
            job.update(changes, updated_at=now())
            self.store.save_job(job)

    def _run(self, job: dict, commit_limit: int, cancelled: threading.Event) -> None:
        from app.analysis.sections import SECTION_VERSION, analyze_section, section_version

        report = None
        try:
            self._update(job, status="running", stage=f"Starting {job['section']} analysis")
            if job["imported"]:
                repo = self.github.get_repository(job["repository"])
                if repo.get("private"):
                    raise ValueError("The board currently supports public repositories only")
                target = self.github.get_commit(job["repository"], job["ref"] or repo["default_branch"])["sha"]
                if cancelled.is_set():
                    self._update(job, status="cancelled", stage="Cancelled")
                    return
                self._update(job, stage="Importing pinned repository records")
                settings = self.settings.model_copy(update={
                    "target_repo": job["repository"], "target_sha": target,
                    "snapshot_commit_limit": commit_limit,
                    "data_dir": self.settings.data_dir / "boards" / job["repository"] / target,
                })
                data, _ = ingest_repository(settings, self.github, GraphLoader(self.store.graph))
                self._update(job, snapshot_id=data.snapshot["id"])
            report = self.store.board(job["snapshot_id"])["analysis"]
            report.update(version=SECTION_VERSION, snapshot_id=job["snapshot_id"])
            report.setdefault("sections", {})[job["section"]] = {
                "status": "running", "version": section_version(job["section"]), "started_at": now(), "run_id": job["id"],
            }
            self.store.save_board(job["snapshot_id"], report)
            coverage = analyze_section(self, job, cancelled, report)
            status = "cancelled" if cancelled.is_set() else "partial" if coverage.get("unavailable", 0) else "complete"
            report["sections"][job["section"]].update(coverage, status=status, finished_at=now())
            if job["section"] == "overview":
                report["status"] = status
            self.store.save_board(job["snapshot_id"], report)
            self._update(job, status=status, stage=f"{job['section'].capitalize()} analysis {status}",
                         warnings=coverage.get("warnings", []))
        except Exception as exc:
            logger.exception("Repository section analysis failed")
            if report is not None:
                report["sections"][job["section"]].update(status="failed", finished_at=now())
                try:
                    self.store.save_board(job["snapshot_id"], report)
                except Exception:
                    logger.exception("Could not persist section failure")
            self._update(job, status="failed", stage=f"{job['section'].capitalize()} analysis failed",
                         error=f"{type(exc).__name__}: {str(exc)[:500]}")

    def inspect_file(self, snapshot_id: str, path: str) -> dict:
        snapshot = self.store.snapshot(snapshot_id)
        files = self.store.files(snapshot_id)
        file = next((f for f in files if f["path"] == path), None)
        if not file:
            raise KeyError("File is not in this snapshot")
        if not analyzable(path, file.get("size"), file.get("mode"), self.settings.analysis_content_max_bytes):
            raise ValueError("This file is excluded, binary, a symlink, or exceeds the supported text size")
        cached = self.store.file(snapshot_id, path)
        if cached and cached.get("version") == VERSION:
            return cached
        content, _ = self.github.get_file_content(snapshot["repository"], path, snapshot["commit_sha"], self.settings.analysis_content_max_bytes)
        if "\x00" in content:
            raise ValueError("Binary file content is not supported")
        report = inspect_source(path, content, file["source_url"])
        self.store.save_file(snapshot_id, path, content, report)
        return {**report, "content": content}

    def explain_file(self, snapshot_id: str, path: str, force: bool = False) -> dict:
        with self.explanation_lock:
            report = self.inspect_file(snapshot_id, path)
            if force or not report.get("explanation") or report.get("explanation_model") != self.settings.agent_model:
                lines = report["content"].splitlines()
                evidence = [{"id": "E1", "label": f"{path}:1-{min(100, len(lines))}", "text": report["excerpt"],
                             "source_url": report["source_url"] + f"#L1-L{max(1, min(100, len(lines)))}"}]
                for symbol in report["symbols"][:8]:
                    start, end = symbol["line"], min(symbol["end_line"], symbol["line"] + 20)
                    evidence.append({"id": f"E{len(evidence) + 1}", "label": f"{symbol['kind']} {symbol['name']}",
                                     "text": "\n".join(lines[start - 1:end])[:1000], "source_url": report["source_url"] + f"#L{start}-L{end}"})
                report["explanation"] = interpret(self.model, evidence, report["docstring"] or "Inspect the source excerpt and extracted symbols; no verified prose description is available.")
                content = report.pop("content")
                if report["explanation"]["basis"] == "ai_interpretation":
                    report["explanation_model"] = self.settings.agent_model
                    self.store.save_file(snapshot_id, path, content, report)
            report.pop("content", None)
            return report

    def folder(self, snapshot_id: str, path: str, explain: bool = False) -> dict:
        path = path.strip("/")
        snapshot = self.store.snapshot(snapshot_id)
        prefix = path + "/" if path else ""
        files = [file for file in self.store.files(snapshot_id) if file["path"].startswith(prefix)]
        if not files:
            raise KeyError("Folder is not in this snapshot")
        extensions: dict[str, int] = {}
        for file in files:
            ext = file["extension"] or "(no extension)"
            extensions[ext] = extensions.get(ext, 0) + 1
        result = {"path": path or "/", "file_count": len(files), "extensions": extensions,
                  "children": sorted({file["path"][len(prefix):].split("/")[0] for file in files}),
                  "source_url": snapshot["source_url"] + ("/" + path if path else ""), "sampled_files": []}
        if explain:
            eligible = [f for f in files if analyzable(f["path"], f.get("size"), f.get("mode"), self.settings.analysis_content_max_bytes)]
            eligible.sort(key=lambda f: (f["path"].count("/"), 0 if PurePosixPath(f["path"]).name.lower().startswith("readme") else 1, f["path"]))
            evidence = []
            for file in eligible[:4]:
                try:
                    inspected = self.inspect_file(snapshot_id, file["path"])
                    evidence.append({"id": f"E{len(evidence) + 1}", "label": file["path"], "text": inspected["excerpt"][:3000], "source_url": file["source_url"]})
                    result["sampled_files"].append(file["path"])
                except (ValueError, RuntimeError, OSError):
                    continue
            result["explanation"] = interpret(self.model, evidence, "No prose explanation available. Inspect the folder's file list.",
                                              f"Explain the role of folder {path or '/'} using only these sampled source files. Do not generalize to unread files.")
            result["explanation"]["coverage"] = f"Explanation samples {len(evidence)} of {len(files)} files in this folder."
        return result

    def commit_explanation(self, snapshot_id: str, sha: str, path: str | None = None, force: bool = False) -> dict:
        commit = self.store.commit(snapshot_id, sha)
        key = sha256(json.dumps({"message": commit["message"], "files": commit["files"],
                                "comparison": commit["comparison"], "model": self.settings.agent_model,
                                "version": "commit-2"}, sort_keys=True).encode()).hexdigest() + (path or "")
        with self.explanation_lock:
            saved = commit.get("analysis")
            if not force and path is None and saved and saved.get("fingerprint") == key and saved["explanation"]["basis"] == "ai_interpretation":
                return saved["explanation"]
            if not force and key in self.commit_cache:
                return self.commit_cache[key]
            result = explain_commit(self.model, commit, path)
            if path is None:
                generated_title = None
                if not (commit.get("subject") or "").strip() and result["basis"] == "ai_interpretation":
                    generated_title = result["claims"][0]["text"].splitlines()[0][:100]
                self.store.save_commit_analysis(snapshot_id, commit["sha"], {
                    "explanation": result, "generated_title": generated_title, "fingerprint": key,
                    "model": self.settings.agent_model, "analyzed_at": now(),
                })
            if result["basis"] == "ai_interpretation":
                if len(self.commit_cache) >= 100:
                    self.commit_cache.pop(next(iter(self.commit_cache)))
                self.commit_cache[key] = result
            return result
