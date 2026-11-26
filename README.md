# RepoBrain

RepoBrain is an evidence-backed engineering agent that uses FalkorDB to reason over public GitHub repositories. Its UI combines source-based repository analysis, tenant-scoped memory, change details, source records, and a query-scoped interactive 3D relationship explorer. Static dependency extraction and correctness checks currently target Python; other supported source files receive text-based explanations.

## Repository board, commit explorer, and issues

The **Repository board** is now the default screen. Paste a public GitHub repository URL
(or `owner/name`) and optionally a branch or commit, then choose **Analyze repository**.
The backend pins the revision, imports repository records, and runs **only the overview
analysis** initially. It reads representative implementation files and entry points,
with a manifest and documentation as supporting context. Every generated overview claim
must cite implementation evidence; README-only claims are rejected. The UI shows which
source excerpts were used and the limits of the sample.

Opening **Files**, **Features**, **Commits**, or **Issues** starts that section's own
background analysis on its first visit. Results persist for the selected revision.
Returning to a completed section uses its saved results; **Reanalyze** explicitly
refreshes that section. One job runs at a time, with progress and cancellation.
If a different section is opened during a job, its analysis starts when the current
job finishes. Partial/model-unavailable results remain visible and can be retried.
Run one backend worker for this local prototype; the importer queue is process-local.
Job records survive a restart, but unfinished jobs are marked interrupted and must be restarted.

- **Overview:** cited project introduction, declared dependencies, folders, and analysis coverage.
- **Files:** a separate walkthrough job, searchable folder tree, folder explanations,
  Python functions/classes/imports, and cited local-model explanations. Python receives AST inspection;
  other supported text files receive source-excerpt explanations. File and folder coverage is shown.
- **Features:** a separate code-analysis job groups implementation excerpts and derives
  capabilities with code citations. These are labeled AI interpretations, not runtime tests.
- **Commits:** select a commit to see distinct file totals, statuses, rename information,
  additions/deletions, parent context, message references, and expandable recorded diffs.
  The tab analyzes every imported commit and saves a separate AI summary. Existing titles
  remain the original commit message's first line, including generic messages such as "Update".
  Only an empty original title gets a separately labeled generated title, and only when
  a valid diff-supported explanation exists. No Git commits are amended or rewritten.
  Explanations must cite actual bounded patch excerpts with source IDs. File counts are independent
  of displayed pages. GitHub's file-list ceiling and missing/truncated patches are disclosed.
- **Issues:** separate lanes for GitHub reports, static-analysis candidates, and reproduced
  defects. This version does not run repository code or reproduction tests, so it does not
  automatically populate the reproduced lane. This analysis runs only when the Issues
  tab is opened or reanalyzed. Closed GitHub issues are not assumed fixed
  in the pinned revision. Reports are fetched at analysis time from a bounded recent sample.

Install the optional Python correctness scanner with the backend extras:

```powershell
cd D:\Projects\RepoBrain
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".\backend[test,analysis]"
```

Ruff runs selected correctness rules against source on stdin with `--isolated`, no fixes,
and a time limit. If it is unavailable, coverage reports that the scan did not run.
Ollama remains local and optional: unavailable/invalid model responses fall back to source
metadata and excerpts. No hosted model API key is required.

Existing snapshots show **unverified file inventory** until refreshed via
**Analyze this pinned snapshot** or by analyzing the same repository with its exact SHA.
Opening a file analyzes that file on demand; it does not rerun the board's issue scan.
Defaults: 25 recent commits, up to 16 implementation files plus supporting context for
the overview, up to 60 files in each deeper source analysis, 100 KB per file, and
50 recent issue records. Long source files are sampled at the beginning, middle, and end;
this does not establish exhaustive understanding of their behavior.
The API accepts a commit limit of 1–100. Configure the source/issue bounds using
`ANALYSIS_MAX_FILES`, `ANALYSIS_CONTENT_MAX_BYTES`, and `ANALYSIS_ISSUE_LIMIT`.
Generated, vendor, binary, symlink, oversized, and environment files are excluded from source analysis.

New graph records include `FileAnalysis` linked through `DESCRIBES` to a snapshot's file,
`Feature-[:SUPPORTED_BY]->File`, `CodeFinding-[:IN_FILE]->File`,
`CommitAnalysis-[:EXPLAINS_COMMIT]->Commit`, and persistent `AnalysisRun` records.
Each analysis is connected to its snapshot; generated results never overwrite the
original commit message. Repository reads remain
bounded; source analysis/import and saved findings are explicit writes. Public repository
analysis is shared across the local demo tenants; saved personal findings remain tenant-filtered.

New agent questions include `Explain commit <sha>`, `What does src/app.py do?`,
`What is this project about?`, and `What bugs does this have?`. File-purpose and issue
queries use already analyzed graph records. Analyze the source through the board first.

Run regression and opt-in database integration checks:

```powershell
$env:PYTHONPATH='backend;.vendor;.mcp_vendor'
$env:REPOBRAIN_INTEGRATION='1'
python -m pytest backend/tests -q
```

The new integration test uses a uniquely named disposable graph and deterministic GitHub/model
fixtures; it exercises the actual FalkorDB writes, queries, source scanner, and HTTP responses.
The fixture graph is deleted afterward. It does not modify the imported repository graph.

## Why FalkorDB is essential

RepoBrain does not ask the language model to guess repository facts from a text
dump. A typed, read-only MCP tool runs a parameterized graph traversal in
FalkorDB, returns matching entities and provenance, and the answer layer
summarizes only that evidence. For example, contributor history follows a
snapshot through commits to files, then follows authorship to people. The query
also returns source commit/file URLs and recorded change summaries.

```mermaid
flowchart LR
    Q["Question"] --> A["FastAPI agent"]
    A --> M["MCP client"]
    M --> T["Typed read-only graph tool"]
    T -->|"parameterized Cypher"| G[("FalkorDB")]
    subgraph SG["Snapshot-scoped graph records"]
        S["Snapshot"] -->|"CONTAINS_COMMIT"| C["Commit"]
        S -->|"CONTAINS_FILE"| F["File"]
        C -->|"CHANGED"| F
        C -->|"AUTHORED_BY"| P["Person"]
    end
    G --- SG
    G --> E["Evidence rows + source URLs"]
    E --> T
    M --> A
    A --> R["Answer with evidence and limits"]
```

The selected tool, snapshot ID, parameters, evidence rows, and source URLs are
exposed in the UI's reasoning/evidence panels. The LLM is the presentation
layer; FalkorDB supplies repository facts and relationship paths.

## Project location

The canonical working copy for this project is:

```text
D:\projects\RepoBrain
```

## Start FalkorDB

Prerequisite: Docker Desktop must be running.

```powershell
Copy-Item .env.example .env
docker compose up -d
docker compose ps
```

FalkorDB is exposed on port `6379`. The browser UI is exposed on port `3000`.

## Install the backend dependencies

From the repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".\backend[test]"
```

## Run the connection smoke test

```powershell
python -m pytest backend/tests/test_connection.py -q
```

The test creates a uniquely identified temporary node, reads it, and removes only that node.

## Run repository ingestion

The first snapshot targets `pallets/flask`. A GitHub token is optional for
public repositories.

```powershell
$env:PYTHONPATH='backend;.vendor'
python -m app.ingestion.cli ingest
```

The command writes repository, snapshot, commit, file, person, and relationship
data into FalkorDB. It refuses to mark a snapshot complete when GitHub returns
a truncated tree or when the fetched history does not begin at the requested
commit SHA.

## Ask graph-backed repository questions

The agent uses a local MCP gateway for read-only graph tools and an Ollama answer layer. Install and
start Ollama separately, then pull the configured local model:

```powershell
ollama pull llama3.2:3b
```

With FalkorDB running and the repository snapshot already ingested:

```powershell
$env:PYTHONPATH='backend;.vendor'
python -m app.agent.cli "Show the history of src/flask/app.py"
python -m app.agent.cli "Which contributors changed files matching app.py?" --json
```

The agent launches `app.mcp.server` over stdio for each tool call by default.
The MCP server exposes only whitelisted, read-only operations. The JSON response
includes `execution_mode`, the MCP tool name, arguments, result-row count, and
the evidence bundle. For troubleshooting or direct-mode comparison, use:

```powershell
$env:TOOL_MODE='direct'
python -m app.agent.cli "Which contributors changed files matching app.py" --json
```

The underlying tools use whitelisted, read-only Cypher traversals such as
`Snapshot -> Commit -> CHANGED -> File -> AUTHORED_BY -> Person`. It returns
the selected graph tool, snapshot ID, evidence rows, and source URLs. If Ollama
is unavailable, it returns a deterministic evidence summary instead of
inventing an answer.

## Run the RepoBrain workspace

Start the backend on port `8010` in one PowerShell window from the repositoryroot:

```powershell
$env:PYTHONPATH='backend;.vendor;.mcp_vendor'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

In a second PowerShell window:

```powershell
cd D:\Projects\RepoBrain\frontend
npm install
$env:VITE_API_BASE_URL='http://127.0.0.1:8010'
npm run dev -- --host 127.0.0.1
```

Open `http://127.0.0.1:5173`. Choose a tenant and snapshot, ask a repositoryquestion, and open **Graph** to inspect supported relationships in 3D. Use **List**
to navigate the same entities without WebGL. **Memory recall** searches saved findings
for the currently selected tenant. The frontend defaults to API port `8010` if
`VITE_API_BASE_URL` is not set.

Run the UI evidence-mapping tests and production build from `frontend`:

```powershell
npm run test
npm run build
```

## Run the evaluation harness

The golden questions compare distinct answer facts with returned evidence, source
coverage, tool selection, relationship proof, execution mode, and latency. A
baseline cannot pass merely by repeating a file path from the question: graph
proof requires the expected tool, evidence facts, sources, and any configured
witness-path or relationship checks.

The latest checked-in run uses 8 project-specific questions: RepoBrain achieved
87.5% answer-fact accuracy and 100% evidence-fact accuracy, source coverage,
tool-selection accuracy, relationship-proof coverage, and graph-proof accuracy.
The local no-graph baseline scored 0% on those checks. This is a small,
repository-specific demonstration set, not a statistically broad benchmark;
latency and full details are in `outputs/evaluation/latest_run.md`.

```powershell
$env:PYTHONPATH='backend;.vendor;.mcp_vendor'
python -m app.evaluation.cli --mode direct
python -m app.evaluation.cli --mode mcp
python -m app.evaluation.cli --mode mcp --include-baseline
python -m app.evaluation.cli --mode mcp --include-baseline --include-memory-isolation-check
```

Each run writes machine-readable output to `outputs/evaluation/latest_run.json`
and a presentation-ready scorecard to `outputs/evaluation/latest_run.md`. With
`--include-baseline`, the scorecard separates RepoBrain's evidence and
relationship proof from the same local model receiving no repository context.
The optional memory-isolation check creates one random Alpha finding, verifies
that Beta cannot retrieve it, then deletes that temporary probe before the
command returns.
See `outputs/HACKATHON_DEMO.md` for the live-demo sequence.

## Enrich static dependency edges

Milestone 7 adds bounded, snapshot-scoped Python import relationships. The
enrichment command uses GitHub contents with a raw-content fallback when the
unauthenticated API rate limit is reached:

```powershell
$env:PYTHONPATH='backend;.vendor'
python -m app.ingestion.cli enrich-dependencies --snapshot pallets-flask-d086db856be1
```

Then ask a multi-hop impact question:

```powershell
$env:TOOL_MODE='mcp'
python -m app.agent.cli `
  "What files may be affected if src/flask/app.py changes?" `
  --snapshot pallets-flask-d086db856be1 `
  --json
```

Impact results are derived from statically extracted Python imports. Runtime,
dynamic, and external-package dependencies are not claimed as verified.

## Suggest reviewers from graph history

Reviewer suggestions combine transparent file coverage, recency, and activity
signals from authored commits with verified pull-request review activity when the
snapshot has been enriched. They do not claim maintainer status:

```powershell
$env:TOOL_MODE='mcp'
python -m app.agent.cli `
  "Who should review changes to src/flask/app.py?" `
  --snapshot pallets-flask-d086db856be1 `
  --json
```

Enrich an existing complete snapshot with a bounded amount of GitHub pull-request
and review metadata before asking reviewer questions:

```powershell
$env:PYTHONPATH='backend;.vendor'
python -m app.ingestion.cli enrich-reviews `
  --snapshot pallets-flask-d086db856be1 `
  --pr-limit 50
```

The enrichment stores pull requests, changed-file links, review states, reviewer
identities, timestamps, and source URLs. Review bodies are intentionally omitted
from this milestone. If the GitHub API is unavailable or rate-limited, the
command records warnings and the reviewer tool falls back to authored change
history rather than fabricating review evidence.

## Trace decisions from repository discussions

Decision tracing extracts conservative candidates from explicit cue phrases in
bounded pull-request and issue discussions. It preserves the original excerpt,
source URL, confidence, and extraction method. A supersession relationship is
created only when the discussion explicitly references the replaced issue or
pull request:

```powershell
$env:PYTHONPATH='backend;.vendor;.mcp_vendor'
python -m app.ingestion.cli enrich-decisions `
  --snapshot pallets-flask-d086db856be1 `
  --source-limit 25

$env:TOOL_MODE='mcp'
python -m app.agent.cli `
  "Why was the automatic options route design chosen?" `
  --snapshot pallets-flask-d086db856be1 `
  --json
```

Decision candidates are not treated as authoritative architectural records by
themselves. Missing or ambiguous discussion evidence produces a warning or an
explicit empty result.

## Persistent tenant-isolated memory

Memory is stored in FalkorDB and is isolated between the controlled demo tenants
`demo-alpha` and `demo-beta`. Every query uses the `X-Demo-Tenant` header, which
the backend maps to an internal tenant ID; arbitrary tenant IDs are rejected.

Saved findings now use hybrid recall. RepoBrain generates a local Ollama embedding,
stores it on the `Finding` graph node, and uses FalkorDB's `Finding.embedding`
vector index to find semantically related memories. It then applies tenant and
status filters and expands explicit `Finding-[:ABOUT]->repository entity`
relationships before returning evidence. If local embedding generation is
unavailable, RepoBrain still saves the finding and uses bounded lexical recall
with an explicit warning.

Pull the free local embedding model once:

```powershell
ollama pull nomic-embed-text
```

After starting Ollama and the backend, backfill existing saved findings for a
demo tenant. This command is idempotent and does not change finding text,
sources, versions, or tenant ownership:

```powershell
cd D:\Projects\RepoBrain
$env:PYTHONPATH='backend;.vendor;.mcp_vendor'
python -m app.memory.cli backfill --tenant demo-alpha
```

Then save a finding and try a paraphrased recall question in the UI, for example:

```text
What did I previously discover about Flask's application entry point?
```

The memory panel identifies whether a result was found through semantic retrieval
or lexical fallback, shows its similarity score when available, and lists linked
repository entities. Raw embedding vectors are never returned through the API or
shown in the interface.

Keep the embedding model stable during the demo. Switching to a model with the
same vector dimension requires a backfill; switching dimensions requires
rebuilding the FalkorDB vector index before backfilling.

```powershell
$env:PYTHONPATH='backend;.vendor;.mcp_vendor'
$headers = @{ 'X-Demo-Tenant' = 'demo-alpha' }

Invoke-RestMethod 'http://127.0.0.1:8010/api/memory?q=app.py' `
  -Headers $headers
```

Findings preserve their snapshot, source URLs, references, version, and status.
Recall labels findings as user-owned memory and marks results from another
snapshot as stale. Updates require the expected version, so concurrent edits do
not silently overwrite each other.

## Line-level change evidence

RepoBrain stores a bounded unified diff patch on each snapshot-scoped `CHANGED`
relationship when the GitHub commit API provides one. Ask a direct change
question to retrieve that evidence through FalkorDB:

```powershell
$env:PYTHONPATH='backend;.vendor;.mcp_vendor'
$env:TOOL_MODE='mcp'
python -m app.agent.cli `
  "What exactly changed in src/flask/app.py?" `
  --snapshot pallets-flask-d086db856be1 `
  --json
```

Existing snapshots need to be ingested again before they contain patch data:

```powershell
$env:PYTHONPATH='backend;.vendor;.mcp_vendor'
python -m app.ingestion.cli ingest
```

Patches are limited to 12,000 characters per changed file. RepoBrain labels
missing and truncated patches instead of implying that complete line-level
evidence is available.


## Current project documents

- `outputs/ARCHITECTURE.md`
- `outputs/DEMO_AND_EVIDENCE.md`
- `outputs/EVALUATION_PLAN.md`

## Current target repository

The first graph snapshot will be built from `pallets/flask`. The exact commit SHA will be recorded in `data/raw/repository.json` before ingestion begins.
