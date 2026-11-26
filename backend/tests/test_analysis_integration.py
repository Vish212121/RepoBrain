"""Opt-in integration tests against a disposable FalkorDB graph, never the user's graph."""

import os
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.analysis.service import AnalysisService
from app.analysis.store import AnalysisStore
from app.api.analysis_routes import service
from app.api.routes import create_app
from app.config import Settings
from app.graph.connection import create_client
from app.ingestion.normalizer import normalize_snapshot
from app.ingestion.loader import GraphLoader
from app.tools.graph_queries import GraphQueryTools

pytestmark = pytest.mark.skipif(os.environ.get("REPOBRAIN_INTEGRATION") != "1", reason="Set REPOBRAIN_INTEGRATION=1 with FalkorDB running")


class GitHubFixture:
    def __init__(self):
        self.issue_reads = 0
    sources = {
        "README.md": "# Sample\n## Features\n- Reads messages\n- Saves reports\n",
        "app.py": '"""Message application."""\nimport utils\ndef run():\n    return missing_name\n',
        "utils.py": '"""Helpers."""\ndef ok():\n    return 1\n',
        "package.json": '{"dependencies":{"react":"18.3.1"}}',
    }

    def get_repository(self, repo):
        return {"full_name": repo, "name": "sample", "default_branch": "main", "description": "Test fixture", "private": False}

    def get_commit(self, repo, ref):
        sha = ref if len(ref) == 40 else "a" * 40
        return {"sha": sha, "parents": [{"sha": "b" * 40}], "files_complete": True,
                "commit": {"message": "Change message handling", "tree": {"sha": "tree"},
                           "author": {"name": "Fixture", "date": "2026-01-01T00:00:00Z"}, "committer": {}},
                "author": {"login": "fixture"}, "committer": {"login": "fixture"},
                "stats": {"additions": 4, "deletions": 2},
                "files": [{"filename": "app.py", "status": "modified", "additions": 2, "deletions": 1,
                           "patch": "@@ -1 +1 @@\n-return 0\n+return missing_name"},
                          {"filename": "utils.py", "status": "renamed", "previous_filename": "helpers.py",
                           "additions": 2, "deletions": 1, "patch": "@@ -1 +1 @@\n-old\n+new"}]}

    def get_tree(self, *args):
        return {"sha": "tree", "tree": [{"path": path, "type": "blob", "mode": "100644", "size": len(text), "sha": "blob" + path} for path, text in self.sources.items()]}

    def list_commits(self, repo, sha, limit):
        return [{"sha": sha}]

    def get_file_content(self, repo, path, ref, max_bytes=200000):
        return self.sources[path], {"sha": "blob" + path}

    def list_issues(self, *args):
        self.issue_reads += 1
        return [{"number": 1, "title": "Reported problem", "state": "open", "labels": [{"name": "bug"}],
                 "html_url": "https://github.com/fixture/sample/issues/1", "body": "Fixture issue"}]


class ModelFixture:
    def __init__(self):
        self.calls = []

    def generate(self, *args):
        self.calls.append(args)
        if '"kind": "diff"' in args[1]:
            return '{"claims":[{"text":"Fixture explanation of source.","evidence_ids":["E2"]}]}'
        return '{"claims":[{"text":"Fixture explanation of source.","evidence_ids":["E1"]}]}'


def await_job(engine, job):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and engine.job(job["id"])["status"] in {"queued", "running", "cancelling"}:
        time.sleep(.05)
    completed = engine.job(job["id"])
    assert completed["status"] == "complete", completed
    return completed


def test_import_board_commit_scan_explanations_and_snapshot_isolation(tmp_path):
    graph_name = "repobrain_analysis_test_" + uuid4().hex
    settings = Settings(repo_graph=graph_name, data_dir=tmp_path, analysis_max_files=10)
    graph = create_client(settings).select_graph(graph_name)
    engine = AnalysisService(settings, AnalysisStore(graph), GitHubFixture())
    engine.model = ModelFixture()
    try:
        job = engine.start("fixture/sample", "main", 1)
        with pytest.raises(RuntimeError):
            engine.start("fixture/sample", "main", 1)
        completed = await_job(engine, job)
        sid = completed["snapshot_id"]
        board = engine.store.board(sid)
        assert board["analysis"]["analyzed_files"] == 4
        # Initial Analyze Repository only runs the code-based overview.
        assert set(board["analysis"]["sections"]) == {"overview"}
        assert not board["analysis"].get("features") and not board["analysis"].get("findings")
        assert engine.github.issue_reads == 0
        assert len(engine.model.calls) == 1
        assert "missing_name" in engine.model.calls[0][1]
        assert board["analysis"]["overview"]["evidence"][0]["kind"] == "code"
        original_overview = board["analysis"]["overview"]
        for section in ("files", "features", "commits", "issues"):
            await_job(engine, engine.start_section(sid, section))
        board = engine.store.board(sid)
        assert len(board["analysis"]["sections"]) == 5
        assert board["analysis"]["overview"] == original_overview
        assert engine.github.issue_reads == 1
        assert board["analysis"]["python_checked"] == 2, board["analysis"]
        assert {item["kind"] for item in board["analysis"]["findings"]} == {"reported", "suspected"}
        assert board["analysis"]["features"][0]["path"] == "app.py"
        assert board["analysis"]["technologies"] == ["react"]
        detail = engine.store.commit(sid, "aaaaaaa")
        assert detail["file_count"] == 2 and detail["files_complete"] is True
        assert detail["files"][1]["previous_path"] == "helpers.py"
        assert "missing_name" in detail["files"][0]["patch"]
        assert detail["display_title"] == "Change message handling"
        assert detail["title_origin"] == "original"
        assert detail["analysis"]["generated_title"] is None
        assert AnalysisStore(graph).commit_analysis(sid, detail["sha"])["explanation"]["claims"]
        assert engine.explain_file(sid, "app.py")["explanation"]["basis"] == "ai_interpretation"
        assert engine.commit_explanation(sid, "aaaaaaa")["claims"]
        assert engine.folder(sid, "", True)["file_count"] == 4
        assert GraphQueryTools(graph, settings).file_purpose("app.py", sid).rows
        assert GraphQueryTools(graph, settings).repository_issues(sid).rows
        # A shared commit in another snapshot must not double the current file rows.
        graph.query("MATCH (c:Commit)-[ch:CHANGED]->(f:File) CREATE (c)-[:CHANGED {snapshot_id: 'another'}]->(f)")
        assert engine.store.commit(sid, "aaaaaaa")["file_count"] == 2
        assert len(GraphQueryTools(graph, settings).file_history("app.py", sid).rows) == 1
        # Parent placeholders in a later snapshot must not erase known commit details.
        fixture = GitHubFixture()
        parent = fixture.get_commit("fixture/sample", "c" * 40)
        parent["parents"] = [{"sha": "a" * 40}]
        next_data = normalize_snapshot("fixture/sample", fixture.get_repository("fixture/sample"), "c" * 40, fixture.get_tree(), [parent])
        GraphLoader(graph).load(next_data)
        assert engine.store.commit(sid, "aaaaaaa")["subject"] == "Change message handling"
        tools = GraphQueryTools(graph, settings)
        contributors = tools.file_contributors("app.py", sid)
        assert contributors.rows[0]["file_urls"] == [f"https://github.com/fixture/sample/blob/{'a' * 40}/app.py"]
        assert f"/{'a' * 40}/app.py" in tools.file_history("app.py", sid).rows[0]["file_url"]
        impact = tools.impact_analysis("utils.py", sid)
        assert impact.rows[0]["witness_path"] == ["app.py", "utils.py"]
        assert f"/{'a' * 40}/app.py" in impact.rows[0]["affected_file_url"]
        assert tools.suggest_reviewers(["app.py"], sid).rows[0]["commit_count"] == 1
        assert len(engine.store.findings(sid)) == 2
        features = graph.ro_query("MATCH (:Snapshot {id: $id})-[:HAS_FEATURE]->(feature:Feature)-[:SUPPORTED_BY]->(f:File) RETURN feature.id, f.path", {"id": sid})
        assert len(features.result_set) == 1
        # Only an actually empty original title is allowed a separate generated title.
        graph.query("MATCH (c:Commit {sha: $sha}) SET c.subject = '', c.message = ''", {"sha": "c" * 40})
        next_sid = next_data.snapshot["id"]
        engine.commit_explanation(next_sid, "ccccccc")
        generated = engine.store.commit(next_sid, "ccccccc")
        assert generated["subject"] == "" and generated["title_origin"] == "ai"
        assert generated["display_title"] == "Fixture explanation of source."
        app = create_app()
        app.dependency_overrides[service] = lambda: engine
        with TestClient(app) as client:
            assert client.get(f"/api/analysis/snapshots/{sid}").status_code == 200
            assert client.get(f"/api/analysis/snapshots/{sid}/commits/aaaaaaa?limit=1").json()["file_count"] == 2
            assert client.get(f"/api/analysis/snapshots/{sid}/file?path=missing.py").status_code == 404
            assert client.post(f"/api/analysis/snapshots/{sid}/file/explain?path=app.py").json()["explanation"]["basis"] == "ai_interpretation"
            assert client.post(f"/api/analysis/snapshots/{sid}/sections", json={"section": "unknown"}).status_code == 422
    finally:
        engine.executor.shutdown(wait=True)
        graph.delete()
