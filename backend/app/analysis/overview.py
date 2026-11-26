"""Source-backed repository orientation that remains useful without a model.

Every observation below names a line in inspected implementation code. The
scanner does not execute imported repository code or treat README prose as proof.
"""

from __future__ import annotations

import json
from pathlib import PurePosixPath
import re
import tomllib


CODE_SUFFIXES = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".go", ".rs", ".java", ".sh", ".sql", ".html"}


# These patterns describe constructs visible in source, not verified runtime behavior.
SIGNALS = (
    ("interface", "mcp", "MCP server", "Creates an MCP server that exposes tools or resources to connected clients.", r"\bnew\s+McpServer\s*\(|\bMcpServer\s*\("),
    ("interface", "stdio", "Local agent connection", "Connects an MCP server through standard input and output.", r"\bnew\s+StdioServerTransport\s*\("),
    ("interface", "react", "React interface", "Mounts a React application as a browser interface.", r"\b(?:createRoot|ReactDOM\.render)\s*\("),
    ("interface", "fastapi", "Python web API", "Creates a FastAPI application for HTTP requests.", r"\bFastAPI\s*\("),
    ("interface", "flask", "Flask application", "Defines the Flask application class used by the package.", r"\bclass\s+Flask\s*\("),
    ("interface", "express", "Node web server", "Creates an Express application for HTTP requests.", r"\bexpress\s*\("),
    ("interface", "cli", "Command-line interface", "Defines command-line commands or arguments.", r"\bnew\s+Command\s*\(|\bArgumentParser\s*\(|\bclick\.group\s*\("),
    ("interface", "routes", "HTTP routes", "Registers HTTP request handlers.", r"\b(?:app|router|server)\.(?:get|post|put|patch|delete)\s*\("),
    ("behavior", "mcp_tools", "Agent tools", "Registers tools that an MCP client can call.", r"\b(?:register\w+Tools|registerTool|\.tool)\s*\("),
    ("behavior", "mcp_resource", "Shared context resource", "Registers a work-state resource for MCP clients.", r"\bregisterWorkStateResource\s*\("),
    ("behavior", "file_artifacts", "File output", "Writes files to disk from application code.", r"\b(?:writeFileSync|writeFile)\s*\("),
    ("data", "database", "Database connection", "Opens a database connection used by the repository layer.", r"\b(?:betterSqlite3|Database|sqlite3)\s*\(|\bopenDatabase\s*\("),
    ("data", "data_repos", "Data access layer", "Creates repository objects for reading or writing application records.", r"\bcreate\w+Repository\s*\("),
    ("integration", "cloud_proxy", "Cloud connection", "Contains code for a cloud proxy or relay connection.", r"\b(?:createCloudProxyServer|connectCloud)\s*\("),
    ("integration", "http_client", "External HTTP calls", "Makes outbound HTTP requests with fetch.", r"\bfetch\s*\("),
)


def _source_at(report: dict, match: re.Match[str]) -> dict:
    line = report["content"].count("\n", 0, match.start()) + 1
    return {"path": report["path"], "line": line, "source_url": f"{report['source_url']}#L{line}"}


def _declared_purpose(reports: list[dict]) -> dict | None:
    """Read an explicit manifest description, but label it as a project claim."""
    for report in reports:
        name = PurePosixPath(report["path"]).name
        content = report["content"]
        try:
            if name == "package.json":
                value = json.loads(content).get("description")
            elif name == "pyproject.toml":
                value = tomllib.loads(content).get("project", {}).get("description")
            elif name == "Cargo.toml":
                value = tomllib.loads(content).get("package", {}).get("description")
            else:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        if isinstance(value, str) and value.strip():
            match = re.search(r"(?m)^\s*[\"']?description[\"']?\s*[:=]", content)
            source = _source_at(report, match) if match else {"path": report["path"], "line": 1, "source_url": report["source_url"]}
            return {"text": value.strip()[:500], "origin": "Project configuration", **source}
    return None


def _observations(reports: list[dict]) -> list[dict]:
    code = [report for report in reports if PurePosixPath(report["path"]).suffix.lower() in CODE_SUFFIXES]
    found = []
    for category, key, title, detail, pattern in SIGNALS:
        for report in code:
            for match in re.finditer(pattern, report["content"]):
                line = report["content"].splitlines()[report["content"].count("\n", 0, match.start())].strip()
                if line.startswith(("#", "//", "/*", "*")):
                    continue
                # Avoid claiming any behavior from an import or a quoted string.
                if line.startswith(("import ", "from ", "const ")) and "(" not in line:
                    continue
                observed_title, observed_detail = title, detail
                if key == "file_artifacts" and "HANDOFF.md" in report["content"] and "REVIEW_PACKET.md" in report["content"]:
                    observed_title = "Handoff and review files"
                    observed_detail = "Writes handoff and review artifacts from application records."
                found.append({"category": category, "key": key, "title": observed_title,
                              "detail": observed_detail, **_source_at(report, match)})
                break
            if found and found[-1]["key"] == key:
                break
    for report in code:
        if PurePosixPath(report["path"]).stem.lower() != "app" or PurePosixPath(report["path"]).suffix.lower() not in {".jsx", ".tsx"}:
            continue
        components = list(dict.fromkeys(re.findall(r"<([A-Z][A-Za-z0-9]*)\b", report["content"])))[:5]
        if components:
            match = re.search(rf"<{re.escape(components[0])}\b", report["content"])
            found.append({"category": "behavior", "key": "app_components", "title": "Rendered interface components",
                          "detail": "The inspected JSX view renders " + ", ".join(components) + ".",
                          **_source_at(report, match)})
            break
    for report in code:
        match = re.search(r"\bPUBLIC_WORKFLOW_TOOLS\s*=\s*\[([^]]+)\]", report["content"], re.S)
        if match:
            names = re.findall(r"['\"]([a-z][a-z0-9_]{2,50})['\"]", match.group(1))[:10]
            if names:
                found.append({"category": "behavior", "key": "public_workflow_tools", "title": "Public workflow operations",
                              "detail": "Declares these public tools: " + ", ".join(names) + ".",
                              **_source_at(report, match)})
                break
    return found


def _package_groups(reports: list[dict]) -> dict | None:
    for report in reports:
        if PurePosixPath(report["path"]).name != "package.json":
            continue
        try:
            package = json.loads(report["content"])
            if not isinstance(package, dict):
                continue
            runtime = package.get("dependencies") or {}
            development = package.get("devDependencies") or {}
            if not isinstance(runtime, dict) or not isinstance(development, dict):
                continue
            return {"runtime": sorted(runtime)[:50], "development": sorted(development)[:50],
                    "source_url": report["source_url"]}
        except (TypeError, ValueError, AttributeError):
            continue
    return None


def _connections(reports: list[dict]) -> list[dict]:
    """Show only imports whose source and target were both actually inspected."""
    indexed = {report["path"]: report for report in reports}
    connections = []
    for report in reports:
        path = report["path"]
        if PurePosixPath(path).suffix.lower() not in {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}:
            continue
        patterns = (r"\bfrom\s*['\"](\.[^'\"]+)['\"]", r"\bimport\s*\(\s*['\"](\.[^'\"]+)['\"]\s*\)")
        for pattern in patterns:
            for match in re.finditer(pattern, report["content"]):
                module = match.group(1)
                base = str(PurePosixPath(path).parent / module)
                normalized = []
                for part in base.split("/"):
                    if part == ".." and normalized:
                        normalized.pop()
                    elif part not in {".", ""}:
                        normalized.append(part)
                candidate = "/".join(normalized)
                roots = [candidate]
                if PurePosixPath(candidate).suffix in {".js", ".mjs", ".cjs"}:
                    stem = candidate.rsplit(".", 1)[0]
                    roots += [stem + ext for ext in (".ts", ".tsx", ".jsx")]
                else:
                    roots += [candidate + ext for ext in (".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.js")]
                target = next((item for item in roots if item in indexed and item != path), None)
                if target and not any(edge["from"] == path and edge["to"] == target for edge in connections):
                    connections.append({"from": path, "to": target, **_source_at(report, match)})
                    if len(connections) == 8:
                        return connections
    return connections


def _main_files(reports: list[dict], observations: list[dict]) -> list[dict]:
    seen = set()
    files = []
    ordered = [{"path": r["path"], "source_url": r["source_url"]} for r in reports]
    for item in ordered + observations:
        path = item["path"]
        if path in seen or PurePosixPath(path).suffix.lower() not in CODE_SUFFIXES:
            continue
        seen.add(path)
        files.append({"path": path, "source_url": item["source_url"].split("#", 1)[0]})
        if len(files) == 6:
            break
    return files


def build_implementation_map(reports: list[dict], *, repository_description: str | None = None,
                             repository_url: str | None = None) -> dict:
    """Build a small, cited map from inspected files only."""
    observations = _observations(reports)
    primary = next((item for item in observations if item["key"] in {"mcp", "react", "fastapi", "flask", "express", "cli"}), None)
    identity = {"mcp": "The inspected code defines an MCP server.",
                "react": "The inspected code mounts a React web interface.",
                "fastapi": "The inspected code defines a Python web API.",
                "flask": "The inspected code defines a Flask application class.",
                "express": "The inspected code defines a Node web server.",
                "cli": "The inspected code defines a command-line program."}.get(primary["key"]) if primary else None
    declared = _declared_purpose(reports)
    if not declared and repository_description and repository_description.strip() and repository_url:
        declared = {"text": repository_description.strip()[:500], "origin": "GitHub repository description",
                    "path": "Repository page", "source_url": repository_url}
    return {"declared_purpose": declared, "observations": observations,
            "identity": {"text": identity, "path": primary["path"], "line": primary["line"], "source_url": primary["source_url"]} if primary else None,
            "main_files": _main_files(reports, observations), "connections": _connections(reports),
            "packages": _package_groups(reports),
            "code_files": sum(PurePosixPath(r["path"]).suffix.lower() in CODE_SUFFIXES for r in reports)}
