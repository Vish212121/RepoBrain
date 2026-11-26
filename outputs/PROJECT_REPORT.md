# RepoBrain — Project Report

## In one sentence

RepoBrain is a local web app that lets a developer ask questions about a public code repository and see an answer together with the graph relationships and source records that support it.

## What problem it solves

In a large software project, useful context is scattered across files, commit history, contributors, pull requests, reviews, and discussions. A normal keyword search can find individual records, but it is harder to answer questions that depend on how those records connect—for example, who changed a file, what a commit changed, or which files import another file.

RepoBrain organizes selected repository information as a graph in FalkorDB. A graph is a set of things (such as files and people) joined by named relationships (such as “this commit changed this file” or “this person authored this commit”). The app follows those relationships to retrieve evidence, then presents a concise answer and lets the user inspect the evidence.

The project can import a public GitHub repository from the web interface. Its ingestion process records an exact commit snapshot, so answers are tied to a known version of the repository rather than an unspecified moving target. The first demo used `pallets/flask`; language-specific static analysis is still strongest for Python.

## Who it is for

- Developers exploring an unfamiliar repository.
- Maintainers reviewing file history and contributor activity.
- Engineers checking likely file dependencies before changing code.
- Teams that want to save useful repository findings and recall them later.

## What a user can do

### Ask questions about repository history

The agent can answer supported questions about:

- **Repository snapshots:** which repository and captured commit are represented, and snapshot counts.
- **File contributors:** who authored commits that changed files matching a path or filename.
- **Contributor changes:** which files a named contributor changed.
- **File history:** commits, authors, dates, and change counts associated with a file.
- **Exact recorded changes:** when GitHub supplied a patch, inspect a bounded unified diff, including added and removed lines. If the patch is missing or truncated, the app marks that limitation.
- **Commit impact:** which files are recorded as changed by a particular commit.
- **Static dependency impact:** which Python files may depend on a target file, with hop counts and a witness path through the graph.
- **Reviewer suggestions:** rank people using file-change history and available verified pull-request review activity. This is a suggestion based on recorded activity, not a claim that someone is the maintainer or is available.
- **Decision tracing:** find candidate decisions extracted from bounded GitHub discussion text, with excerpts, sources, and confidence information. These candidates are not guaranteed to be authoritative decisions.

### Inspect how an answer was obtained

For a repository question, the interface can show:

- The answer and whether it came from model synthesis or a deterministic evidence fallback.
- The selected graph tool and its arguments.
- The snapshot ID used for the query.
- Evidence rows, supporting commit records, warnings, and source links.
- A query-scoped 3D view of entities and relationships, plus a list view for navigation.
- Patch, change-summary, dependency-path, reviewer, or decision panels when the result contains the corresponding data.

The 3D graph is a way to explore the returned evidence. The underlying graph query—not the visual animation—is what establishes the result.

### Save and recall findings

A user can save an answer as a finding, along with available source links, snapshot information, and references to files. Findings are stored in FalkorDB, can be edited or archived, and can be recalled later. The app first tries semantic matching using local embeddings and FalkorDB's vector index, then can use lexical matching as a fallback. The interface labels saved findings as memory, not as newly verified repository facts, and can warn when a finding belongs to a different snapshot.

The two identities shown in the demo (`demo-alpha` and `demo-beta`) are controlled demo tenants. This is tenant filtering for a prototype, not production login or enterprise-grade identity management.

## How it works, from question to answer

```text
GitHub repository
       │
       ▼
Ingestion fetches a pinned snapshot and normalizes repository records
       │
       ▼
FalkorDB stores repository, snapshot, file, commit, person, and other nodes
       │
       ▼
User asks a question in the React web interface
       │
       ▼
FastAPI backend routes the wording to one approved, typed graph tool
       │
       ▼
MCP passes the tool call to the graph-tool server
       │
       ▼
FalkorDB runs bounded, parameterized, read-only Cypher
       │
       ▼
The tool returns rows, relationship evidence, snapshot ID, warnings, and URLs
       │
       ▼
Local Ollama model summarizes only that evidence (or a deterministic fallback does)
       │
       ▼
The UI displays the answer, evidence, sources, reasoning trace, and graph view
```

For example, a contributor question follows a path like:

```text
Snapshot ──CONTAINS_COMMIT──> Commit ──CHANGED──> File
                                  │
                                  └──AUTHORED_BY──> Person
```

That relationship path matters: it lets the system count distinct commits and connect each matching file to the person who authored its change. The language model does not get to make up a Cypher query. The question router selects a known tool, and that tool uses a fixed query template with parameters.

## The core technology, in plain language

| Technology | What it does in RepoBrain |
| --- | --- |
| **FalkorDB** (`falkordb/falkordb:v4.20.4`, run with Docker Compose) | Stores the repository knowledge graph and saved findings. It executes Cypher graph queries and vector search for memory. |
| **Cypher** | Describes which nodes and relationships to follow in FalkorDB. Queries are parameterized and restricted to approved operations. |
| **Python 3.11+** | Implements ingestion, graph tools, question routing, memory, evaluation, and backend services. |
| **FastAPI + Uvicorn** | Serves the HTTP API used by the web UI. The documented local setup uses port `8010`. |
| **MCP Python SDK** | Connects the agent host to a separate server that exposes the approved graph tools. MCP is the tool boundary; it is not itself the source of repository knowledge. |
| **Ollama** | Runs models locally, so the demo does not require a paid hosted LLM API. |
| **`llama3.2:3b`** | Configured local chat model that turns returned evidence into readable answers. If it is unavailable or its answer fails consistency checks, the backend uses a deterministic fallback. |
| **`nomic-embed-text`** | Configured local embedding model for semantic recall of saved findings. It is separate from the chat model. |
| **React + TypeScript + Vite** | Builds and serves the interactive frontend during development. |
| **`react-force-graph-3d` + Three.js** | Renders an interactive 3D view of the entities and edges associated with a query result. |
| **GitHub REST API** | Supplies repository, commit, file-tree, pull-request, review, issue, and discussion data during ingestion/enrichment. A token is optional for public repositories, subject to API limits. |
| **pytest and Node's test runner** | Run backend and frontend tests; the frontend also uses TypeScript checks and a Vite production build. |

The app is not a conventional vector-only RAG system. For repository facts, its primary retrieval is structured graph traversal. Embeddings are used for saved-finding recall; they do not replace the repository graph.

## How the project was built

The implementation was assembled in milestones around one core rule: repository answers must be traceable to graph evidence. The main build stages are:

1. **Connect the graph database:** configure FalkorDB locally in Docker and add a connection smoke test.
2. **Import a known repository snapshot:** retrieve GitHub records, normalize them, and load nodes and relationships into FalkorDB. The loader marks a snapshot complete only after validation succeeds.
3. **Add safe repository queries:** implement fixed, read-only graph tools for overview, contributors, file history, commit changes, and later enriched workflows.
4. **Add the agent/API boundary:** route a user's wording to an approved tool, call it through MCP, collect evidence, and ask the local model to summarize that evidence.
5. **Build the web workspace:** provide question examples, snapshot and demo-tenant selection, answer/evidence views, source links, 3D graph exploration, and change-specific panels.
6. **Add memory and richer graph context:** save tenant-scoped findings, link findings to repository entities, add local embeddings and hybrid recall, and enrich snapshots with static imports, review activity, and decision candidates.
7. **Add checks and evaluation:** test routing, query logic, API behavior, memory boundaries, UI evidence mapping, and compare a small set of graph-grounded questions with a no-graph baseline.

This describes the implementation structure visible in the repository. It should not be read as a claim that every optional enrichment was run against every snapshot; the graph only contains the data that has actually been ingested or enriched.

## Graph data model

The main repository nodes include:

- `Repository`: GitHub repository identity and URL.
- `Snapshot`: a captured repository state, with commit SHA, counts, capture time, and completion status.
- `File`: repository-relative path and source URL.
- `Commit`: SHA, message/subject, author time, and source URL.
- `Person`: GitHub login and display name.

Important relationships include:

- `Repository-[:HAS_SNAPSHOT]->Snapshot`
- `Snapshot-[:CONTAINS_FILE]->File`
- `Snapshot-[:CONTAINS_COMMIT]->Commit`
- `Commit-[:CHANGED]->File` (with change status, additions/deletions, patch metadata, and source information)
- `Commit-[:AUTHORED_BY]->Person`
- `Commit-[:COMMITTED_BY]->Person`
- `Commit-[:PARENT_OF]->Commit`
- `File-[:DEPENDS_ON]->File` for statically extracted Python imports
- Review, pull-request, issue, decision, evidence, session, question, and finding relationships when the corresponding enrichment or user action has populated them.
- `Finding-[:ABOUT]->` a repository entity for explicit memory references.

The snapshot relationship is important: it limits a query to one captured repository version instead of accidentally mixing records from different versions.

### Example graph query

This simplified query finds people connected to commits that changed files whose paths contain `app.py`:

```cypher
MATCH (s:Snapshot)-[:CONTAINS_FILE]->(f:File),
      (s)-[:CONTAINS_COMMIT]->(c:Commit)-[:CHANGED]->(f),
      (c)-[:AUTHORED_BY]->(p:Person)
WHERE s.id = $snapshot_id
  AND toLower(f.path) CONTAINS toLower($path_fragment)
RETURN p.login AS contributor,
       count(DISTINCT c) AS commit_count,
       collect(DISTINCT f.path) AS file_paths
ORDER BY commit_count DESC
LIMIT $limit
```

The actual tool also returns additional dates, display names, URLs, and supporting change records. Values such as the snapshot ID and path fragment are passed as parameters rather than pasted into executable query text.

## Evidence, uncertainty, and safety

- **Source attribution:** graph tools collect source URLs from returned records; the evidence panel also shows the selected tool, parameters, result rows, and snapshot.
- **No invented facts by design:** the language-model prompt says to use only supplied evidence. The backend performs basic answer/evidence consistency checks and falls back to a deterministic summary if the check fails or Ollama is unavailable.
- **Empty evidence:** an unsupported question or empty graph result is surfaced as unsupported/no evidence instead of being filled in with a general-knowledge guess.
- **Static imports are limited evidence:** impact analysis follows statically extracted Python import edges. It does not prove runtime behavior, dynamic imports, or external-package relationships.
- **Patches may be incomplete:** GitHub may not provide patch text for every change, and stored patches are bounded. The UI records unavailable/truncated status rather than claiming to show a complete diff.
- **Decision records are candidates:** they come from conservative cue-based extraction in bounded discussion content, so a candidate is not automatically an authoritative design decision.
- **Reviewer suggestions are heuristics:** they combine recorded file activity and available review activity; they are not a guaranteed endorsement.
- **Memory is labeled as user-owned context:** it may be from an older snapshot. Recall can identify stale snapshot context and distinguishes semantic retrieval from lexical fallback.
- **Demo tenancy is not authentication:** only the two configured demo identities are accepted. There is no claim of production-grade sign-in, authorization, or multi-tenant security.
- **Repository analysis is read-only:** the agent does not open pull requests, edit repository files, merge changes, or execute arbitrary user commands. Finding creation/update is an explicit memory write.

## How to run and use it

The complete setup is in the project README. At a high level:

1. Start Docker Desktop and run FalkorDB with `docker compose up -d` from `D:\Projects\RepoBrain`.
2. Install the Python backend dependencies and start Ollama with the configured chat model. Pull `nomic-embed-text` too if semantic memory is desired.
3. In one PowerShell window, start the backend on port `8010`:

   ```powershell
   cd D:\Projects\RepoBrain
   $env:PYTHONPATH='backend;.vendor;.mcp_vendor'
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8010
   ```

4. In another PowerShell window, start the frontend:

   ```powershell
   cd D:\Projects\RepoBrain\frontend
   npm install
   $env:VITE_API_BASE_URL='http://127.0.0.1:8010'
   npm run dev -- --host 127.0.0.1
   ```

5. Open `http://127.0.0.1:5173`, paste a public GitHub repository URL, and choose **Analyze repository**. Start with its Overview, then open Files, Features, Commits, or Issues for separate analysis. Choose **Ask RepoBrain** to ask a supported graph question for that snapshot, inspect its evidence, and save a finding for later recall.

If the graph is empty, import a public repository through the interface or use the ingestion commands in the README. Optional enrichment commands are also documented there.

## Evaluation and what it does—and does not—prove

The checked-in evaluation report covers **8 project-specific questions**. Its scorecard records 100% graph-proof passes for RepoBrain and 0% for the local no-graph baseline on its configured checks for tool choice, evidence facts, sources, and relationship proof. The README separately reports 87.5% answer-fact accuracy. These numbers come from a small, project-specific harness, not a broad independent benchmark; they should be described as a demonstration on those eight cases, not as a general accuracy guarantee. The graph-backed runs were slower in that recorded run, so the demonstrated benefit is traceable graph evidence rather than lower latency.

The evaluation does **not** prove that every answer for every repository is correct. It checks a known set of questions against expected evidence and graph paths. New repositories, incomplete ingestion, API omissions, stale snapshots, ambiguous wording, and unsupported questions can all affect results.

## Current scope and limitations

- Public GitHub repositories can be imported through the interface, but code understanding remains sample-based and language coverage varies. Python has additional AST inspection and static checks.
- Repository refresh is an ingestion/enrichment operation, not an automatic real-time sync.
- The question router supports defined question patterns and tools; it is not unrestricted natural-language database querying.
- Graph data completeness depends on GitHub API availability, configured fetch bounds, and whether optional enrichments have been run.
- The 3D view is query-scoped evidence visualization, not a rendered map of every node in the repository.
- Local Ollama avoids a required paid LLM API, but the user must install/run Ollama and download the chosen models.
- Demo tenant selection is a prototype isolation mechanism, not a substitute for authenticating real users.

## Short project description

**RepoBrain turns a public code repository's files, commits, contributors, dependencies, and selected discussions into a FalkorDB knowledge graph. A developer can ask supported questions, see the graph paths and source records behind the answer, inspect available code patches, visualize the returned relationships, and save findings for later tenant-scoped recall.**

## Files to read next

- `README.md` — setup and commands.
- `outputs/ARCHITECTURE.md` — architecture contract and graph model.
- `outputs/HACKATHON_DEMO.md` — suggested demonstration flow.
- `outputs/evaluation/latest_run.md` — recorded evaluation scorecard.
