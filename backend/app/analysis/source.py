"""Bounded, deterministic source inspection. Repository code is never imported."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import PurePosixPath
import re
import subprocess
import sys

VERSION = "board-1"
TEXT_EXTENSIONS = {".py", ".md", ".rst", ".txt", ".toml", ".json", ".yaml", ".yml", ".ini", ".cfg",
                   ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".css", ".html", ".sh", ".sql", ".go", ".rs", ".java"}
EXCLUDED_PARTS = {"node_modules", ".git", ".venv", "venv", ".vendor", ".mcp_vendor", "dist", "build", "vendor", "__pycache__"}


def analyzable(path: str, size: int | None, mode: str | None, max_bytes: int) -> bool:
    p = PurePosixPath(path)
    return (not EXCLUDED_PARTS.intersection(p.parts) and mode != "120000" and
            (size or 0) <= max_bytes and (p.suffix.lower() in TEXT_EXTENSIONS or p.name in {"Dockerfile", "Makefile"})
            and not p.name.startswith(".env") and not p.name.endswith((".min.js", ".min.css", "-lock.json", ".lock")))


def inspect_source(path: str, content: str, source_url: str) -> dict:
    lines = content.splitlines()
    report = {"path": path, "source_url": source_url, "content_hash": hashlib.sha256(content.encode()).hexdigest(),
              "version": VERSION, "line_count": len(lines), "symbols": [], "imports": [], "technologies": [],
              "features": [], "docstring": "", "coverage": "text", "warnings": [], "excerpt": "\n".join(lines[:100])[:8000]}
    suffix = PurePosixPath(path).suffix.lower()
    if suffix == ".py":
        try:
            tree = ast.parse(content, filename=path)
            report["docstring"] = (ast.get_docstring(tree) or "")[:3000]
            report["coverage"] = "python_ast"
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    report["symbols"].append({"name": node.name, "kind": "class" if isinstance(node, ast.ClassDef) else "function",
                                              "line": node.lineno, "end_line": node.end_lineno,
                                              "description": (ast.get_docstring(node) or "")[:800]})
                elif isinstance(node, ast.Import):
                    report["imports"].extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    report["imports"].append("." * node.level + (node.module or ""))
            report["symbols"] = report["symbols"][:150]
            report["imports"] = sorted(set(report["imports"]))[:150]
        except (SyntaxError, RecursionError) as exc:
            report["coverage"] = "parse_failed"
            report["warnings"].append(f"Python parser could not parse this file: {str(exc)[:300]}")
    if PurePosixPath(path).name == "package.json":
        try:
            package = json.loads(content)
            report["technologies"] = sorted(set(package.get("dependencies", {})) | set(package.get("devDependencies", {})))[:100]
        except (ValueError, TypeError, AttributeError):
            report["warnings"].append("Could not read package dependencies")
    elif PurePosixPath(path).name == "pyproject.toml":
        try:
            import tomllib
            package = tomllib.loads(content)
            report["technologies"] = [re.split(r"[<>=!~\[; ]", str(item))[0] for item in package.get("project", {}).get("dependencies", [])][:100]
        except (ValueError, TypeError, AttributeError):
            report["warnings"].append("Could not read Python project dependencies")
    if PurePosixPath(path).name.lower().startswith("readme") or suffix in {".md", ".rst"}:
        in_features = False
        in_code = False
        for number, line in enumerate(lines, 1):
            if line.strip().startswith("```"):
                in_code = not in_code
            if in_code:
                continue
            if line.startswith("#"):
                in_features = bool(re.search(r"features|capabilities|what.*does|what.*can", line, re.I))
            if in_features and re.match(r"^\s*[-*]\s+", line):
                report["features"].append({"title": re.sub(r"^\s*[-*]\s+", "", line).strip()[:300],
                                           "basis": "Documented capability; runtime behavior not verified",
                                           "source_url": f"{source_url}#L{number}", "path": path, "line": number})
        report["features"] = report["features"][:30]
    return report


def scan_python(path: str, content: str, source_url: str) -> tuple[list[dict], str]:
    """Run selected correctness rules on stdin, ignoring repository configurations."""
    try:
        result = subprocess.run([sys.executable, "-m", "ruff", "check", "--isolated", "--no-cache",
                                 "--select", "F821,F822,F823,F631,F634,B006,B008,B012",
                                 "--output-format", "json", "--stdin-filename", path, "-"],
                                input=content, capture_output=True, text=True, encoding="utf-8", timeout=15)
        if result.returncode not in (0, 1):
            return [], "unavailable"
        diagnostics = json.loads(result.stdout)
        findings = []
        for item in diagnostics[:100]:
            line = int(item["location"]["row"])
            rule = item.get("code") or "syntax"
            findings.append({"id": f"ruff:{path}:{line}:{rule}", "kind": "suspected", "title": item["message"],
                             "path": path, "line": line, "rule": rule, "status": "needs_review",
                             "basis": "Ruff static analysis; not a reproduced runtime defect",
                             "source_url": f"{source_url}#L{line}", "rule_url": item.get("url")})
        return findings, "checked"
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return [], "unavailable"
