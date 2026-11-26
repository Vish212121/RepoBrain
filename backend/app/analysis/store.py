"""Graph storage for the repository board; file contents never leave detail APIs."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote


class AnalysisStore:
    def __init__(self, graph: Any):
        self.graph = graph
        self.read_steps: list[dict] = []

    def read(self, query: str, params: dict) -> list[dict]:
        self.read_steps.append({"query": query.strip(), "parameters": params})
        self.read_steps = self.read_steps[-20:]
        response = self.graph.ro_query(query, params)
        columns = [str(col[1]) if isinstance(col, (list, tuple)) else str(col) for col in response.header]
        return [dict(zip(columns, row)) for row in response.result_set]

    def snapshot(self, snapshot_id: str) -> dict:
        rows = self.read("""
        MATCH (r:Repository)-[:HAS_SNAPSHOT]->(s:Snapshot {id: $id})
        WHERE s.status = 'complete'
        RETURN r.full_name AS repository, r.description AS description,
               s.id AS snapshot_id, s.commit_sha AS commit_sha, s.captured_at AS captured_at,
               s.source_url AS source_url, s.file_count AS file_count, s.commit_count AS commit_count
        """, {"id": snapshot_id})
        if not rows:
            raise KeyError("Complete snapshot not found")
        return rows[0]

    def files(self, snapshot_id: str) -> list[dict]:
        return self.read("""
        MATCH (:Snapshot {id: $id})-[membership:CONTAINS_FILE]->(f:File)
        RETURN f.path AS path, f.extension AS extension, membership.size AS size,
               membership.file_sha AS content_sha, membership.source_url AS source_url,
               membership.mode AS mode
        ORDER BY path
        """, {"id": snapshot_id})

    def commits(self, snapshot_id: str) -> list[dict]:
        rows = self.read("""
        MATCH (s:Snapshot {id: $id})-[membership:CONTAINS_COMMIT]->(c:Commit)
        OPTIONAL MATCH (s)-[:HAS_COMMIT_ANALYSIS]->(analysis:CommitAnalysis)-[:EXPLAINS_COMMIT]->(c)
        RETURN c.sha AS sha, c.subject AS subject, c.message AS original_message, c.authored_at AS authored_at,
               membership.file_count AS file_count, membership.files_complete AS files_complete,
               c.additions AS additions, c.deletions AS deletions, analysis.report_json AS analysis_json
        ORDER BY authored_at DESC LIMIT 100
        """, {"id": snapshot_id})
        for row in rows:
            row["subject"] = self.original_title(row.pop("original_message"), row["subject"])
            row["analysis"] = json.loads(row.pop("analysis_json") or "null")
            row.update(self.commit_title(row["subject"], row["analysis"]))
        return rows

    @staticmethod
    def original_title(message: str | None, saved_subject: str | None) -> str:
        # Older ingestions truncated the cached subject; the source message is intact.
        if message is None:
            return saved_subject or ""
        return (message.splitlines() or [""])[0]

    @staticmethod
    def commit_title(subject: str | None, analysis: dict | None) -> dict:
        if subject and subject.strip():
            return {"display_title": subject, "title_origin": "original"}
        title = (analysis or {}).get("generated_title")
        return {"display_title": title or "Untitled commit", "title_origin": "ai" if title else "unavailable"}

    def commit_analysis(self, snapshot_id: str, sha: str) -> dict | None:
        rows = self.read("""
        MATCH (:Snapshot {id: $id})-[:HAS_COMMIT_ANALYSIS]->(a:CommitAnalysis)-[:EXPLAINS_COMMIT]->(:Commit {sha: $sha})
        RETURN a.report_json AS report
        """, {"id": snapshot_id, "sha": sha})
        return json.loads(rows[0]["report"]) if rows else None

    def save_commit_analysis(self, snapshot_id: str, sha: str, report: dict) -> None:
        self.graph.query("""
        MATCH (s:Snapshot {id: $snapshot_id})-[:CONTAINS_COMMIT]->(c:Commit {sha: $sha})
        MERGE (a:CommitAnalysis {id: $id}) SET a.report_json = $report
        MERGE (s)-[:HAS_COMMIT_ANALYSIS]->(a)
        MERGE (a)-[:EXPLAINS_COMMIT]->(c)
        """, {"id": f"{snapshot_id}:{sha}", "snapshot_id": snapshot_id, "sha": sha, "report": json.dumps(report)})

    def commit(self, snapshot_id: str, prefix: str) -> dict:
        snapshot = self.snapshot(snapshot_id)
        if not re.fullmatch(r"[0-9a-fA-F]{7,40}", prefix):
            raise ValueError("Use a commit SHA with 7 to 40 hexadecimal characters")
        rows = self.read("""
        MATCH (:Snapshot {id: $id})-[membership:CONTAINS_COMMIT]->(c:Commit)
        WHERE c.sha STARTS WITH $prefix
        RETURN c.sha AS sha, c.subject AS subject, c.message AS message,
               c.authored_at AS authored_at, c.additions AS additions, c.deletions AS deletions,
               membership.files_complete AS files_complete, membership.parent_shas AS parents
        LIMIT 2
        """, {"id": snapshot_id, "prefix": prefix.lower()})
        if not rows:
            raise KeyError("Commit was not imported into this snapshot")
        if len(rows) > 1:
            raise ValueError("Ambiguous commit prefix; use the full SHA")
        commit = rows[0]
        commit["subject"] = self.original_title(commit["message"], commit["subject"])
        files = self.read("""
        MATCH (:Snapshot {id: $id})-[:CONTAINS_COMMIT]->(c:Commit {sha: $sha})
              -[ch:CHANGED {snapshot_id: $id}]->(f:File)
        WHERE f.repository_id = $repository_id
        RETURN DISTINCT f.path AS path, ch.status AS status, ch.previous_path AS previous_path,
               ch.additions AS additions, ch.deletions AS deletions, ch.patch AS patch,
               ch.patch_available AS patch_available, ch.patch_truncated AS patch_truncated
        ORDER BY path
        """, {"id": snapshot_id, "sha": commit["sha"], "repository_id": f"github:{snapshot['repository']}"})
        people = self.read("""
        MATCH (c:Commit {sha: $sha})-[:AUTHORED_BY {snapshot_id: $id}]->(p:Person)
        RETURN DISTINCT p.login AS login, p.display_name AS name
        """, {"id": snapshot_id, "sha": commit["sha"]})
        parents = commit.get("parents")
        analysis = self.commit_analysis(snapshot_id, commit["sha"])
        commit_url = f"https://github.com/{snapshot['repository']}/commit/{commit['sha']}"
        for item in files:
            ref = parents[0] if item["status"] == "removed" and parents else commit["sha"]
            item["source_url"] = f"https://github.com/{snapshot['repository']}/blob/{ref}/{quote(item['path'], safe='/')}"
            if item["status"] == "removed" and not parents:
                item["source_url"] = commit_url
        return {**commit, "repository": snapshot["repository"], "snapshot_id": snapshot_id,
                "analysis": analysis, **self.commit_title(commit["subject"], analysis),
                "source_url": commit_url, "authors": people, "files": files,
                "file_count": len(files), "files_complete": bool(commit.get("files_complete")),
                "comparison": ("GitHub commit diff; comparison base not recorded" if parents is None else
                               "Root commit (no parent)" if not parents else
                               f"GitHub commit diff; first parent {parents[0]}"),
                "is_merge": bool(parents and len(parents) > 1),
                "references": [{"label": f"Referenced #{number}", "source_url": f"https://github.com/{snapshot['repository']}/issues/{number}"}
                               for number in sorted(set(re.findall(r"(?<![A-Za-z0-9])#(\d+)\b", commit.get("message") or "")))],
                "warnings": ([] if commit.get("files_complete") else
                             ["File inventory completeness is unverified. Refresh the snapshot to fetch available pages."])}

    def save_file(self, snapshot_id: str, path: str, content: str, report: dict) -> None:
        self.graph.query("""
        MATCH (s:Snapshot {id: $snapshot_id})-[:CONTAINS_FILE]->(f:File {path: $path})
        MERGE (a:FileAnalysis {id: $id})
        SET a.snapshot_id = $snapshot_id, a.path = $path, a.content = $content, a.report_json = $report
        MERGE (s)-[:HAS_FILE_ANALYSIS]->(a)
        MERGE (a)-[:DESCRIBES]->(f)
        """, {"snapshot_id": snapshot_id, "path": path, "id": f"{snapshot_id}:{path}",
              "content": content, "report": json.dumps(report)})

    def file(self, snapshot_id: str, path: str) -> dict | None:
        rows = self.read("""
        MATCH (:Snapshot {id: $id})-[:HAS_FILE_ANALYSIS]->(a:FileAnalysis {path: $path})
        RETURN a.report_json AS report, a.content AS content
        """, {"id": snapshot_id, "path": path})
        return {**json.loads(rows[0]["report"]), "content": rows[0]["content"]} if rows else None

    def file_reports(self, snapshot_id: str) -> list[dict]:
        return [json.loads(row["report"]) for row in self.read("""
        MATCH (:Snapshot {id: $id})-[:HAS_FILE_ANALYSIS]->(a:FileAnalysis)
        RETURN a.report_json AS report ORDER BY a.path
        """, {"id": snapshot_id})]

    def findings(self, snapshot_id: str) -> list[dict]:
        return [json.loads(row["report"]) for row in self.read("""
        MATCH (:Snapshot {id: $id})-[:HAS_CODE_FINDING]->(f:CodeFinding)
        RETURN f.report_json AS report ORDER BY f.id
        """, {"id": snapshot_id})]

    def save_board(self, snapshot_id: str, report: dict) -> None:
        self.graph.query("""
        MATCH (s:Snapshot {id: $id}) SET s.board_report = $report
        """, {"id": snapshot_id, "report": json.dumps(report)})
        self.graph.query("MATCH (n:CodeFinding {snapshot_id: $id}) WHERE NOT n.id IN $keep DETACH DELETE n",
                         {"id": snapshot_id, "keep": [f"{snapshot_id}:{item['id']}" for item in report.get("findings", [])]})
        # Findings have stable IDs and explicit edges back to analyzed files.
        for finding in report.get("findings", []):
            self.graph.query("""
            MATCH (s:Snapshot {id: $snapshot_id})
            MERGE (n:CodeFinding {id: $id}) SET n.snapshot_id = $snapshot_id, n.report_json = $report
            MERGE (s)-[:HAS_CODE_FINDING]->(n)
            WITH n
            MATCH (s:Snapshot {id: $snapshot_id})-[:CONTAINS_FILE]->(f:File {path: $path})
            MERGE (n)-[:IN_FILE]->(f)
            """, {"snapshot_id": snapshot_id, "id": f"{snapshot_id}:{finding['id']}",
                  "path": finding.get("path", ""), "report": json.dumps(finding)})
        for index, feature in enumerate(report.get("features", [])):
            feature_id = f"{snapshot_id}:feature:{index}"
            self.graph.query("MATCH (:Feature {id: $id})-[r:SUPPORTED_BY]->() DELETE r", {"id": feature_id})
            self.graph.query("""
            MATCH (s:Snapshot {id: $snapshot_id})-[:CONTAINS_FILE]->(f:File {path: $path})
            MERGE (n:Feature {id: $id}) SET n.snapshot_id = $snapshot_id, n.statement = $statement,
                n.basis = $basis, n.source_url = $source_url
            MERGE (s)-[:HAS_FEATURE]->(n)
            MERGE (n)-[:SUPPORTED_BY]->(f)
            """, {"snapshot_id": snapshot_id, "id": feature_id, "path": feature["path"],
                  "statement": feature["title"], "basis": feature["basis"], "source_url": feature["source_url"]})
            for source in feature.get("sources", []):
                self.graph.query("""
                MATCH (n:Feature {id: $id}), (:Snapshot {id: $snapshot_id})-[:CONTAINS_FILE]->(f:File {path: $path})
                MERGE (n)-[:SUPPORTED_BY]->(f)
                """, {"id": feature_id, "snapshot_id": snapshot_id, "path": source["path"]})
        self.graph.query("MATCH (n:Feature {snapshot_id: $id}) WHERE NOT n.id IN $keep DETACH DELETE n",
                         {"id": snapshot_id, "keep": [f"{snapshot_id}:feature:{i}" for i in range(len(report.get("features", [])))]})

    def board(self, snapshot_id: str) -> dict:
        snapshot = self.snapshot(snapshot_id)
        rows = self.read("MATCH (s:Snapshot {id: $id}) RETURN s.board_report AS report", {"id": snapshot_id})
        report = json.loads(rows[0]["report"]) if rows and rows[0]["report"] else {}
        return {"snapshot": snapshot, "files": self.files(snapshot_id), "commits": self.commits(snapshot_id),
                "analysis": report, "file_reports": self.file_reports(snapshot_id)}

    def save_job(self, job: dict) -> None:
        self.graph.query("MERGE (j:AnalysisRun {id: $id}) SET j.report_json = $report",
                         {"id": job["id"], "report": json.dumps(job)})

    def job(self, job_id: str) -> dict:
        rows = self.read("MATCH (j:AnalysisRun {id: $id}) RETURN j.report_json AS report", {"id": job_id})
        if not rows:
            raise KeyError("Analysis run not found")
        return json.loads(rows[0]["report"])
