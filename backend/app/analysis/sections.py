"""Independent, bounded analysis jobs for each repository board section."""

from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from app.analysis.explain import interpret
from app.analysis.overview import build_implementation_map
from app.analysis.source import analyzable, scan_python
from app.ingestion.dependencies import extract_python_dependencies

if TYPE_CHECKING:
    from threading import Event
    from app.analysis.service import AnalysisService

SECTION_VERSION = "sections-2"
OVERVIEW_VERSION = "overview-3"
CODE_EXTENSIONS = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".go", ".rs", ".java", ".sh", ".sql", ".html"}
ENTRY_POINTS = {"main", "app", "index", "server", "cli", "routes", "router", "engine", "workflow", "manager", "proxy", "register-agent"}
MANIFESTS = {"package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod", "Dockerfile"}


def source_kind(path: str) -> str:
    file = PurePosixPath(path)
    if file.name in MANIFESTS:
        return "manifest"
    return "code" if file.suffix.lower() in CODE_EXTENSIONS else "documentation" if file.suffix.lower() in {".md", ".rst", ".txt"} else "configuration"


def section_version(section: str) -> str:
    return OVERVIEW_VERSION if section == "overview" else SECTION_VERSION


def candidates(engine: AnalysisService, snapshot_id: str) -> tuple[list[dict], list[dict]]:
    files = engine.store.files(snapshot_id)
    eligible = [f for f in files if analyzable(f["path"], f.get("size"), f.get("mode"), engine.settings.analysis_content_max_bytes)]

    def rank(file):
        path = PurePosixPath(file["path"])
        return (0 if source_kind(file["path"]) == "code" else 1,
                0 if path.stem.lower() in ENTRY_POINTS else 1,
                1 if any(part in {"tests", "test", "__tests__"} for part in path.parts) else 0,
                len(path.parts), file["path"])

    eligible.sort(key=rank)
    return files, eligible


def representative_sources(files: list[dict], limit: int = 10) -> list[dict]:
    """Keep entry points plus a spread of modules instead of only alphabetical files."""
    code = [file for file in files if source_kind(file["path"]) == "code"]
    secondary_folders = {"test", "tests", "__tests__", "docs", "examples", "scripts", ".github"}
    has_application_code = sum(PurePosixPath(file["path"]).suffix.lower() not in {".sh", ".html", ".sql"} for file in code) >= 6
    def is_core(file: dict) -> bool:
        path = PurePosixPath(file["path"])
        return (not secondary_folders.intersection(path.parts) and ".devcontainer" not in path.parts
                and not path.name.endswith((".config.js", ".config.mjs", ".config.ts"))
                and (not has_application_code or path.suffix.lower() not in {".sh", ".html", ".sql"}))

    core = [file for file in code if is_core(file)]
    pool = core if core else code
    entry = [file for file in pool if PurePosixPath(file["path"]).stem.lower() in ENTRY_POINTS
             and len(PurePosixPath(file["path"]).parts) <= 2]
    selected = entry[:min(3, limit)]
    selected_paths = {item["path"] for item in selected}
    groups: dict[str, list[dict]] = defaultdict(list)
    for file in pool:
        if file["path"] in selected_paths:
            continue
        groups[str(PurePosixPath(file["path"]).parent)].append(file)
    while groups and len(selected) < limit:
        folders = sorted(groups, key=lambda folder: (
            0 if any(PurePosixPath(file["path"]).stem.lower() in ENTRY_POINTS for file in groups[folder]) else 1,
            len(PurePosixPath(folder).parts), folder))
        for folder in folders:
            if len(selected) >= limit:
                break
            group = groups[folder]
            preferred = next((i for i, file in enumerate(group) if PurePosixPath(file["path"]).stem.lower() in {"workflow", "manager", "proxy", "app", "main", "server", "routes", "router"}), 0)
            selected.append(group.pop(preferred))
            if not groups[folder]:
                del groups[folder]
    if len(selected) < limit:
        selected_paths = {item["path"] for item in selected}
        selected.extend(file for file in code if file["path"] not in selected_paths)
    return selected[:limit]


def code_evidence(reports: list[dict]) -> list[dict]:
    evidence = []
    for report in reports:
        lines = report["content"].splitlines()
        # Read the start, middle, and end of long files, with explicit line ranges.
        starts = sorted({0, max(0, len(lines) // 2 - 10), max(0, len(lines) - 20)}) if len(lines) > 60 else [0]
        parts = []
        for start in starts:
            end = min(len(lines), start + (60 if len(lines) <= 60 else 20))
            parts.append(f"Lines {start + 1}-{end}:\n" + "\n".join(lines[start:end])[:600])
        evidence.append({"id": f"E{len(evidence) + 1}", "label": report["path"], "path": report["path"],
                         "kind": source_kind(report["path"]), "text": "\n\n".join(parts),
                         "source_url": report["source_url"], "excerpt_truncated": len(lines) > 60})
    return evidence


def inspect_selected(engine: AnalysisService, job: dict, cancelled: Event, selected: list[dict]) -> tuple[list[dict], list[str]]:
    reports, warnings = [], []
    engine._update(job, total=len(selected), completed=0)
    for index, file in enumerate(selected):
        if cancelled.is_set():
            break
        try:
            reports.append(engine.inspect_file(job["snapshot_id"], file["path"]))
        except Exception as exc:
            warnings.append(f"Could not inspect {file['path']}: {type(exc).__name__}")
        engine._update(job, completed=index + 1, stage=f"Reading {job['section']} source {index + 1}/{len(selected)}")
    return reports, warnings


def analyze_overview(engine: AnalysisService, job: dict, cancelled: Event, report: dict) -> dict:
    _, eligible = candidates(engine, job["snapshot_id"])
    selected = representative_sources(eligible, min(16, max(1, engine.settings.analysis_max_files - 2)))
    for kind in ("manifest", "documentation"):
        supporting = next((f for f in eligible if source_kind(f["path"]) == kind), None)
        if supporting and len(selected) < engine.settings.analysis_max_files:
            selected.append(supporting)
    inspected, warnings = inspect_selected(engine, job, cancelled, selected)
    evidence = code_evidence(inspected)
    code = [item for item in evidence if item["kind"] == "code"]
    fallback = "AI synthesis is unavailable. The code observations and source links below remain available."
    if cancelled.is_set():
        return {"inspected": len(inspected), "warnings": warnings}
    engine._update(job, stage="Mapping code entry points and behavior")
    snapshot = engine.store.snapshot(job["snapshot_id"])
    report["overview_map"] = build_implementation_map(inspected, repository_description=snapshot.get("description"),
                                                        repository_url=f"https://github.com/{snapshot['repository']}")
    # Keep the optional model prompt bounded to its configured context window.
    model_evidence = []
    budget = 17000
    for item in evidence:
        if len(model_evidence) == 12 or budget <= 0:
            break
        size = min(len(item["text"]), 1600, budget)
        model_evidence.append({**item, "text": item["text"][:size]})
        budget -= size
    engine._update(job, stage="Writing an optional AI interpretation of the code")
    report["overview"] = interpret(engine.model, model_evidence if code else [], fallback,
        "Explain what this project does, its main user-facing behavior, and how its main parts work together. "
        "Base every claim on implementation code and cite at least one code item for each claim. "
        "README text and dependency manifests are supporting context only; they cannot establish behavior. "
        "If documentation contradicts code, describe only what the code supports. Distinguish inferred intent from observed code.",
        required_kind="code")
    report["overview"]["coverage"] = f"Sampled {len(code)} implementation files and {len(evidence) - len(code)} supporting files; {len(eligible)} eligible text files exist. This is not an exhaustive runtime review."
    report["technologies"] = sorted({name for item in inspected for name in item["technologies"]})
    report.update(analyzed_files=len(inspected), eligible_files=len(eligible), selected_files=len(selected))
    return {"inspected": len(inspected), "eligible": len(eligible), "code_files": len(code),
            "unavailable": len(warnings) + int(not code), "ai_available": report["overview"]["basis"] == "ai_interpretation", "warnings": warnings}


def analyze_files(engine: AnalysisService, job: dict, cancelled: Event, report: dict) -> dict:
    from app.analysis.service import now

    all_files, eligible = candidates(engine, job["snapshot_id"])
    selected = eligible[:engine.settings.analysis_max_files]
    paths = {file["path"] for file in all_files}
    warnings, explained = [], 0
    engine._update(job, total=len(selected), completed=0)
    for index, file in enumerate(selected):
        if cancelled.is_set():
            break
        try:
            source = engine.inspect_file(job["snapshot_id"], file["path"])
            if file["path"].endswith(".py"):
                for edge in extract_python_dependencies(file["path"], source["content"], paths).dependencies:
                    engine.store.graph.query("""
                    MATCH (a:File {id: $source}), (b:File {id: $target})
                    MERGE (a)-[r:DEPENDS_ON {snapshot_id: $snapshot_id, source_file_id: $source, target_file_id: $target}]->(b)
                    SET r.import_name = $import_name, r.edge_type = $edge_type, r.source_url = $source_url,
                        r.content_sha = $content_sha, r.extracted_at = $at
                    """, {"source": f"github:{job['repository']}:file:{edge.source_path}",
                          "target": f"github:{job['repository']}:file:{edge.target_path}",
                          "snapshot_id": job["snapshot_id"], "import_name": edge.import_name, "edge_type": edge.edge_type,
                          "source_url": file["source_url"], "content_sha": file["content_sha"], "at": now()})
            explanation = engine.explain_file(job["snapshot_id"], file["path"], force=job["force"])["explanation"]
            explained += explanation["basis"] == "ai_interpretation"
        except Exception as exc:
            warnings.append(f"File walkthrough unavailable for {file['path']}: {type(exc).__name__}")
        engine._update(job, completed=index + 1, stage=f"Explaining file {index + 1}/{len(selected)}")
    return {"selected": len(selected), "eligible": len(eligible), "explained": explained,
            "unavailable": len(selected) - explained, "warnings": warnings}


def analyze_features(engine: AnalysisService, job: dict, cancelled: Event, report: dict) -> dict:
    _, eligible = candidates(engine, job["snapshot_id"])
    selected = [file for file in eligible if source_kind(file["path"]) == "code"][:engine.settings.analysis_max_files]
    inspected, warnings = inspect_selected(engine, job, cancelled, selected)
    features, seen, unavailable = [], set(), len(warnings)
    batches = [inspected[i:i + 8] for i in range(0, len(inspected), 8)]
    engine._update(job, total=len(batches), completed=0, stage="Deriving features from implementation")
    for index, batch in enumerate(batches):
        if cancelled.is_set():
            break
        evidence = code_evidence(batch)
        result = interpret(engine.model, evidence, "Code-based feature explanation unavailable.",
            "Identify the user-facing capabilities implemented by this code. Cite implementation evidence for every capability. "
            "Do not list imports, filenames, or installation steps as features. Do not claim execution or completeness.", required_kind="code")
        unavailable += result["basis"] != "ai_interpretation"
        for claim in result["claims"]:
            if claim["text"].casefold() in seen:
                continue
            seen.add(claim["text"].casefold())
            sources = [item for item in evidence if item["id"] in claim["evidence_ids"]]
            features.append({"title": claim["text"], "basis": "AI interpretation of implementation; runtime behavior not verified",
                             "path": sources[0]["path"], "line": None, "source_url": sources[0]["source_url"],
                             "sources": [{"path": item["path"], "source_url": item["source_url"]} for item in sources]})
        engine._update(job, completed=index + 1, stage=f"Analyzing feature group {index + 1}/{len(batches)}")
    report["features"] = features
    return {"inspected": len(inspected), "eligible": len(eligible), "features": len(features),
            "unavailable": unavailable + int(not selected), "warnings": warnings}


def analyze_commits(engine: AnalysisService, job: dict, cancelled: Event, report: dict) -> dict:
    commits = engine.store.commits(job["snapshot_id"])
    warnings, explained = [], 0
    engine._update(job, total=len(commits), completed=0)
    for index, commit in enumerate(commits):
        if cancelled.is_set():
            break
        try:
            result = engine.commit_explanation(job["snapshot_id"], commit["sha"], force=job["force"])
            explained += result["basis"] == "ai_interpretation"
        except Exception as exc:
            warnings.append(f"Explanation unavailable for {commit['sha'][:10]}: {type(exc).__name__}")
        engine._update(job, completed=index + 1, stage=f"Analyzing commit {index + 1}/{len(commits)}")
    return {"commits": len(commits), "explained": explained, "unavailable": len(commits) - explained, "warnings": warnings}


def analyze_issues(engine: AnalysisService, job: dict, cancelled: Event, report: dict) -> dict:
    from app.analysis.service import now

    _, eligible = candidates(engine, job["snapshot_id"])
    selected = [file for file in eligible if file["path"].endswith(".py")][:engine.settings.analysis_max_files]
    inspected, warnings = inspect_selected(engine, job, cancelled, selected)
    findings, checked, unavailable = [], 0, len(warnings)
    for item in inspected:
        if cancelled.is_set():
            break
        matches, state = scan_python(item["path"], item["content"], item["source_url"])
        findings.extend(matches)
        checked += state == "checked"
        unavailable += state != "checked"
    report.update(python_checked=checked, python_scan_unavailable=unavailable, issues_status="not_started",
                  issue_limit=engine.settings.analysis_issue_limit)
    if not cancelled.is_set():
        engine._update(job, stage="Checking GitHub-reported bugs")
        try:
            issues = engine.github.list_issues(job["repository"], engine.settings.analysis_issue_limit)
            for issue in issues:
                labels = [label.get("name", "") for label in issue.get("labels", []) if isinstance(label, dict)]
                if "pull_request" in issue or not any("bug" in label.casefold() or "defect" in label.casefold() for label in labels):
                    continue
                findings.append({"id": f"issue:{issue['number']}", "kind": "reported", "title": issue["title"],
                                 "status": issue["state"], "labels": labels, "path": None, "line": None,
                                 "source_url": issue["html_url"], "description": (issue.get("body") or "")[:2000],
                                 "basis": "GitHub issue labeled bug/defect at fetch time; not verified for this snapshot"})
            report.update(issues_status="checked", issues_checked_at=now(), issue_records_examined=len(issues))
        except Exception:
            report["issues_status"] = "unavailable"
            unavailable += 1
            warnings.append("GitHub issue retrieval unavailable; this does not mean there are no reported bugs.")
    report["findings"] = findings
    return {"python_checked": checked, "unavailable": unavailable, "findings": len(findings), "warnings": warnings}


def analyze_section(engine: AnalysisService, job: dict, cancelled: Event, report: dict) -> dict:
    operations = {"overview": analyze_overview, "files": analyze_files, "features": analyze_features,
                  "commits": analyze_commits, "issues": analyze_issues}
    return operations[job["section"]](engine, job, cancelled, report)
