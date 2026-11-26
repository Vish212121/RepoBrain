"""HTTP interface for repository import, overview, source details, and commits."""

from functools import lru_cache
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.analysis.service import AnalysisService
from app.config import get_settings

router = APIRouter(prefix="/api/analysis", tags=["Repository board"])


@lru_cache(maxsize=1)
def service() -> AnalysisService:
    try:
        return AnalysisService(get_settings())
    except Exception as exc:
        raise HTTPException(503, "Start FalkorDB before using the repository board") from exc


class StartAnalysis(BaseModel):
    repository: str = Field(min_length=3, max_length=300)
    ref: str | None = Field(default=None, max_length=200)
    commit_limit: int = Field(default=25, ge=1, le=100)


class StartSection(BaseModel):
    section: Literal["overview", "files", "features", "commits", "issues"]
    force: bool = False


def invoke(operation):
    try:
        return operation()
    except KeyError as exc:
        raise HTTPException(404, str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        logging.getLogger(__name__).exception("Repository board request failed")
        raise HTTPException(503, "Repository analysis service unavailable; check FalkorDB and GitHub connectivity") from exc


@router.post("/runs", status_code=202)
def start(payload: StartAnalysis, engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.start(payload.repository, payload.ref, payload.commit_limit))


@router.get("/runs/{run_id}")
def job(run_id: str, engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.job(run_id))


@router.post("/snapshots/{snapshot_id}/sections", status_code=202)
def start_section(snapshot_id: str, payload: StartSection, engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.start_section(snapshot_id, payload.section, payload.force))


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str, engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.cancel(run_id))


@router.get("/snapshots/{snapshot_id}")
def board(snapshot_id: str, engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.store.board(snapshot_id))


@router.get("/snapshots/{snapshot_id}/file")
def file(snapshot_id: str, path: str = Query(min_length=1, max_length=1000), engine: AnalysisService = Depends(service)):
    def inspect():
        report = engine.inspect_file(snapshot_id, path)
        report.pop("content", None)
        return report
    return invoke(inspect)


@router.get("/snapshots/{snapshot_id}/folder")
def folder(snapshot_id: str, path: str = Query(default="", max_length=1000), engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.folder(snapshot_id, path))


@router.post("/snapshots/{snapshot_id}/folder/explain")
def explain_folder(snapshot_id: str, path: str = Query(default="", max_length=1000), engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.folder(snapshot_id, path, True))


@router.post("/snapshots/{snapshot_id}/file/explain")
def explain_file(snapshot_id: str, path: str = Query(min_length=1, max_length=1000), engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.explain_file(snapshot_id, path))


@router.get("/snapshots/{snapshot_id}/commits/{sha}")
def commit(snapshot_id: str, sha: str, offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100), engine: AnalysisService = Depends(service)):
    def detail():
        result = engine.store.commit(snapshot_id, sha)
        result["files"] = result["files"][offset:offset + limit]
        result["offset"] = offset
        result["has_more"] = offset + limit < result["file_count"]
        return result
    return invoke(detail)


@router.post("/snapshots/{snapshot_id}/commits/{sha}/explain")
def explain_commit(snapshot_id: str, sha: str, path: str | None = Query(default=None, max_length=1000), engine: AnalysisService = Depends(service)):
    return invoke(lambda: engine.commit_explanation(snapshot_id, sha, path))
