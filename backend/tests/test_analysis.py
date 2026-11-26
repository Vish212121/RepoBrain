"""Regression tests for import completeness, citations, source parsing, and the board API."""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agent.ollama import OllamaError
from app.agent.router import route_question
from app.analysis.explain import explain_commit, interpret
from app.analysis.service import AnalysisService, repository_name
from app.analysis.source import analyzable, inspect_source, scan_python
from app.analysis.store import AnalysisStore
from app.api.analysis_routes import service
from app.api.routes import create_app
from app.config import Settings
from app.ingestion.github_client import GitHubClient, GitHubResponse


class Model:
    def __init__(self, output):
        self.output = output
        self.prompt = ""

    def generate(self, system, prompt):
        self.prompt = prompt
        if isinstance(self.output, Exception):
            raise self.output
        return self.output


@pytest.mark.parametrize("url,expected", [("https://github.com/pallets/flask.git", "pallets/flask"),
                                         ("Vish212121/RepoGraph", "Vish212121/RepoGraph")])
def test_repository_url_normalization(url, expected):
    assert repository_name(url) == expected


@pytest.mark.parametrize("url", ["https://evil.test/a/b", "https://github.com@evil.test/a/b", "http://github.com/a/b", "a/../b", "a/b?foo=x", "../b", "file:///tmp/repo"])
def test_repository_url_rejects_untrusted_destinations(url):
    with pytest.raises(ValueError):
        repository_name(url)


def test_commit_pagination_deduplicates_and_does_not_follow_external_link(monkeypatch):
    client = GitHubClient()
    calls = []
    pages = iter([GitHubResponse({"sha": "a" * 40, "files": [{"filename": "a.py"}]}, {"link": '<https://evil.test/steal>; rel="next"'}),
                  GitHubResponse({"sha": "a" * 40, "files": [{"filename": "a.py"}, {"filename": "b.py"}]}, {})])
    monkeypatch.setattr(client, "_request", lambda path, params: (calls.append((path, params)) or next(pages)))
    result = client.get_commit("acme/demo", "feature/one")
    assert len(result["files"]) == 2 and result["files_complete"] is True
    assert all(path == "/repos/acme/demo/commits/feature%2Fone" for path, _ in calls)
    assert calls[1][1]["page"] == 2


def test_commit_api_ceiling_is_marked_incomplete(monkeypatch):
    client = GitHubClient()
    monkeypatch.setattr(client, "_request", lambda *args: GitHubResponse({"sha": "a" * 40, "files": [{"filename": f"{i}.py"} for i in range(3000)]}, {}))
    assert client.get_commit("acme/demo", "main")["files_complete"] is False


def test_python_structure_is_parsed_without_executing_source():
    content = '"""Application entry point."""\nimport os\nraise RuntimeError("never execute")\ndef start():\n    """Start the app."""\n    return 1\n'
    report = inspect_source("app.py", content, "https://github.com/a/b/blob/abc/app.py")
    assert report["coverage"] == "python_ast"
    assert report["symbols"][0]["line"] == 4
    assert report["docstring"] == "Application entry point."
    assert report["imports"] == ["os"]


def test_documented_features_retain_line_evidence():
    report = inspect_source("README.md", "# Demo\n## Features\n- Reads files\n- Saves notes\n## Install\n- pip install demo\n", "https://source")
    assert len(report["features"]) == 2
    assert report["features"][0]["source_url"].endswith("#L3")


@pytest.mark.parametrize("path,size,mode", [("node_modules/x/a.js", 20, "100644"), (".env", 20, "100644"), ("photo.png", 20, "100644"), ("link.py", 20, "120000"), ("big.py", 200001, "100644")])
def test_source_exclusions(path, size, mode):
    assert not analyzable(path, size, mode, 100000)


def test_invalid_python_is_labeled():
    assert inspect_source("bad.py", "def broken(\n", "https://source")["coverage"] == "parse_failed"


def test_fabricated_citations_trigger_fallback():
    model = Model('{"claims":[{"text":"Makes tea", "evidence_ids":["E99"]}]}')
    result = interpret(model, [{"id": "E1", "text": "Writes files"}], "Source-only fallback")
    assert result["basis"] == "metadata" and result["fallback"] == "Source-only fallback"


def test_model_unavailable_retains_evidence():
    evidence = [{"id": "E1", "text": "Writes files"}]
    result = interpret(Model(OllamaError("offline")), evidence, "fallback")
    assert result["evidence"] == evidence and result["claims"] == []


def test_commit_explanation_gets_real_patch_content_and_focused_file():
    model = Model('{"claims":[{"text":"Changes return value", "evidence_ids":["E2"]}]}')
    commit = {"subject": "Fix", "message": "Fix", "source_url": "https://source", "files": [
        {"path": "a.py", "patch": "@@ -1 +1 @@\n-return 0\n+return 1"},
        {"path": "b.py", "patch": "@@ -1 +1 @@\n-secret\n+other"}]}
    result = explain_commit(model, commit, "a.py")
    assert "+return 1" in model.prompt and "secret" not in model.prompt
    assert result["basis"] == "ai_interpretation"
    with pytest.raises(KeyError):
        explain_commit(model, commit, "missing.py")


def test_static_findings_are_not_confirmed_bugs(monkeypatch):
    monkeypatch.setattr("app.analysis.source.subprocess.run", lambda *a, **k: SimpleNamespace(returncode=1, stdout=json.dumps([
        {"location": {"row": 7}, "code": "F821", "message": "Undefined name", "url": "https://docs"}])))
    findings, state = scan_python("x.py", "source", "https://file")
    assert state == "checked" and findings[0]["kind"] == "suspected" and findings[0]["line"] == 7


def test_scanner_failure_not_reported_as_zero_bugs(monkeypatch):
    monkeypatch.setattr("app.analysis.source.subprocess.run", lambda *a, **k: SimpleNamespace(returncode=2, stdout=""))
    assert scan_python("x.py", "source", "https://file") == ([], "unavailable")


@pytest.mark.parametrize("question,intent", [("Explain commit abcdef123", "commit_detail"),
                                           ("What does src/app.py do?", "file_purpose"),
                                           ("What bugs does this have?", "repository_issues"),
                                           ("What is this project about?", "repository_board")])
def test_new_question_routing(question, intent):
    assert route_question(question).intent == intent


def test_commit_total_is_not_page_length():
    app = create_app()
    engine = SimpleNamespace(store=SimpleNamespace(commit=lambda *args: {"file_count": 75, "files": [{"path": str(i)} for i in range(75)]}))
    app.dependency_overrides[service] = lambda: engine
    with TestClient(app) as client:
        response = client.get("/api/analysis/snapshots/snap/commits/abcdef1?offset=50&limit=50")
        assert response.status_code == 200
        assert response.json()["file_count"] == 75
        assert len(response.json()["files"]) == 25
        assert response.json()["has_more"] is False


def test_api_errors_and_input_validation():
    def missing(*args):
        raise KeyError("Snapshot not found")
    app = create_app()
    app.dependency_overrides[service] = lambda: SimpleNamespace(store=SimpleNamespace(board=missing))
    with TestClient(app) as client:
        assert client.get("/api/analysis/snapshots/nope").status_code == 404
        assert client.post("/api/analysis/runs", json={"repository": "x", "commit_limit": 999}).status_code == 422


def test_ambiguous_sha_is_rejected(monkeypatch):
    store = AnalysisStore(None)
    monkeypatch.setattr(store, "snapshot", lambda _: {"repository": "a/b"})
    monkeypatch.setattr(store, "read", lambda *args: [{"sha": "a" * 40}, {"sha": "a" * 39 + "b"}])
    with pytest.raises(ValueError, match="Ambiguous"):
        store.commit("snapshot", "aaaaaaa")


def test_old_active_job_becomes_interrupted():
    store = SimpleNamespace(job=lambda _: {"id": "old", "owner": "old-process", "status": "running"})
    engine = AnalysisService(Settings(), store=store)
    assert engine.job("old")["status"] == "interrupted"
    engine.executor.shutdown()


def test_readme_only_claim_is_rejected_for_code_based_overview():
    class Model:
        def generate(self, *_):
            return '{"claims":[{"text":"It processes payments.","evidence_ids":["E2"]}]}'
    result = interpret(Model(), [
        {"id": "E1", "kind": "code", "text": "print('hello')", "source_url": "https://code"},
        {"id": "E2", "kind": "documentation", "text": "We process payments", "source_url": "https://docs"},
    ], "Insufficient code evidence", required_kind="code")
    assert result["basis"] == "metadata" and not result["claims"]


def test_original_commit_title_always_wins_over_generated_title():
    assert AnalysisStore.commit_title("Update", {"generated_title": "Rewritten title"}) == {"display_title": "Update", "title_origin": "original"}
    assert AnalysisStore.commit_title("", None)["title_origin"] == "unavailable"
    long_title = "An original title " * 25
    assert AnalysisStore.original_title(long_title + "\nBody", long_title[:300]) == long_title


def test_source_evidence_uses_code_away_from_readme_and_samples_long_files():
    from app.analysis.sections import code_evidence, representative_sources
    files = [{"path": path} for path in ["src/main.js", "src/ui/view.js", "src/api/routes.py", "README.md"]]
    selected = representative_sources(files)
    assert all(item["path"] != "README.md" for item in selected)
    evidence = code_evidence([{"path": "src/main.js", "content": "\n".join(f"line{i}" for i in range(120)), "source_url": "https://source"}])
    assert "line0" in evidence[0]["text"] and "line119" in evidence[0]["text"]
    assert evidence[0]["kind"] == "code"
    assert analyzable("server.cjs", 200, "100644", 100000)
    assert analyzable("vite.config.mjs", 200, "100644", 100000)


def test_overview_samples_core_modules_before_scripts_and_examples():
    from app.analysis.sections import representative_sources

    paths = ["src/index.ts", "src/server.ts", "src/tools/workflow.ts", "src/db/index.ts",
             "src/workspaces/manager.ts", "examples/demo.js", "scripts/setup.sh", "test/server.test.ts"]
    selected = [item["path"] for item in representative_sources([{"path": path} for path in paths], 5)]
    assert "src/tools/workflow.ts" in selected
    assert "src/workspaces/manager.ts" in selected
    assert not any(path.startswith(("examples/", "scripts/", "test/")) for path in selected)


def test_overview_map_separates_declared_purpose_from_observed_code():
    from app.analysis.overview import build_implementation_map

    def report(path, content):
        return {"path": path, "content": content, "source_url": f"https://github.com/acme/demo/blob/abc/{path}"}

    result = build_implementation_map([
        report("README.md", "# Demo\nThis app securely processes payments."),
        report("package.json", '{"description":"Shared work state for agents","dependencies":{"@modelcontextprotocol/sdk":"1"},"devDependencies":{"vitest":"2"}}'),
        report("src/index.ts", "import { createServer } from './server.js';\nconst server = createServer();\nconst transport = new StdioServerTransport();"),
        report("src/server.ts", "const server = new McpServer({});\nregisterWorkflowTools(server);\nconst repos = openDatabase('state.db');"),
    ])
    assert result["declared_purpose"]["text"] == "Shared work state for agents"
    assert result["identity"]["text"] == "The inspected code defines an MCP server."
    assert result["identity"]["line"] == 1
    assert {item["key"] for item in result["observations"]} >= {"mcp", "stdio", "mcp_tools", "database"}
    assert result["connections"][0]["from"] == "src/index.ts" and result["connections"][0]["to"] == "src/server.ts"
    assert result["packages"]["development"] == ["vitest"]
    assert "payments" not in str(result)


def test_overview_remains_useful_when_local_model_is_offline():
    from threading import Event
    from app.analysis.sections import OVERVIEW_VERSION, analyze_overview, section_version

    contents = {
        "src/server.ts": "const server = new McpServer({});\nregisterWorkflowTools(server);",
        "package.json": '{"description":"Agent collaboration"}',
        "README.md": "# A description that does not prove code behavior",
    }
    engine = SimpleNamespace(
        settings=SimpleNamespace(analysis_content_max_bytes=100000, analysis_max_files=10),
        store=SimpleNamespace(files=lambda _: [{"path": path, "size": len(content), "mode": "100644"} for path, content in contents.items()],
                              snapshot=lambda _: {"repository": "acme/demo", "description": "README-like project claim"}),
        inspect_file=lambda _, path: {"path": path, "content": contents[path], "source_url": f"https://github.com/acme/demo/blob/abc/{path}", "technologies": []},
        model=Model(OllamaError("offline")), _update=lambda *args, **kwargs: None,
    )
    report = {}
    coverage = analyze_overview(engine, {"snapshot_id": "snap", "section": "overview"}, Event(), report)
    assert report["overview"]["basis"] == "metadata"
    assert report["overview_map"]["identity"]["text"] == "The inspected code defines an MCP server."
    assert report["overview_map"]["declared_purpose"]["text"] == "Agent collaboration"
    assert coverage["unavailable"] == 0 and coverage["ai_available"] is False
    assert section_version("overview") == OVERVIEW_VERSION
    assert section_version("commits") != OVERVIEW_VERSION


def test_commit_message_alone_cannot_become_an_ai_change_summary():
    model = Model('{"claims":[{"text":"Fixes every bug", "evidence_ids":["E1"]}]}')
    commit = {"subject": "Fixes every bug", "message": "Fixes every bug", "source_url": "https://source",
              "files": [{"path": "a.py", "patch": "@@ -1 +1 @@\n-x\n+y"}]}
    assert explain_commit(model, commit)["basis"] == "metadata"
    commit["files"][0]["patch"] = None
    assert explain_commit(model, commit)["claims"] == []
