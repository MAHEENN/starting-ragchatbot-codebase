# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

A RAG chatbot that answers questions about course transcripts in `docs/`. FastAPI backend (`backend/`), ChromaDB vector store, Anthropic Claude for generation, and a static HTML/JS frontend (`frontend/`) served by the same FastAPI app.

## Commands

Requires Python 3.13+ and `uv`. Always use `uv` to run the server, run Python, and manage dependencies (`uv run ...`, `uv add <pkg>`). Never call `pip` directly. Run Python files with `uv run python <file>.py`, never bare `python`/`python3`. Add every new dependency with `uv add <pkg>` (`uv add --dev <pkg>` for dev-only tools) so `pyproject.toml` and `uv.lock` stay in sync; don't edit the dependency list by hand or create a `requirements.txt`.

```bash
uv sync                                   # install dependencies
cp .env.example .env                      # then set ANTHROPIC_API_KEY
./run.sh                                  # start server on :8000
cd backend && uv run uvicorn app:app --reload --port 8000   # equivalent manual start
```

Code quality (black, isort, flake8; config in `pyproject.toml` and `.flake8`, line length 88). Run these before committing:

```bash
./scripts/format.sh                       # sort imports + format in place
./scripts/lint.sh                         # check only: isort, black, flake8 (fails on problems)
./scripts/check.sh -k "not live"          # lint + pytest (args go to pytest)
```

- Web UI: http://localhost:8000 — API docs: http://localhost:8000/docs
- The server must be started from `backend/`: paths `../docs`, `../frontend` and `./chroma_db` are relative to that directory.
- Tests live in `backend/tests/` (pytest): run `uv run pytest` from the repo root, or `uv run pytest tests` from `backend/`. Add `-k "not live"` to skip the 2 tests that call the real Anthropic API (they auto-skip without an API key), or `-m api` to run only the endpoint tests. Endpoint tests run against `create_test_app()` in `tests/conftest.py`, a copy of `app.py`'s routes over a mocked `RAGSystem`; importing `app.py` in tests would build a real RAGSystem and create an empty `backend/chroma_db/`. Update that copy when you change an endpoint. `main.py` at the root is an unused placeholder.

## Architecture

**Query path (tool-based RAG).** `POST /api/query` → `RAGSystem.query()` → `AIGenerator.generate_response()` calls Claude with one tool, `search_course_content`. Claude decides whether to search; retrieval is not run on every query. If Claude calls the tool, `ToolManager` executes `CourseSearchTool` → `VectorStore.search()`, the results go back to Claude in a **second API call made without tools** (so at most one search round per query), and that answer is returned. Sources shown in the UI are not returned through the API call chain: `CourseSearchTool` stashes them in `last_sources`, and `RAGSystem` reads them via `ToolManager.get_last_sources()` and then resets them.

**Two ChromaDB collections** (`vector_store.py`), both embedded with `all-MiniLM-L6-v2`:
- `course_catalog` — one entry per course, the embedded text is the course title, the ID is the title; lessons are stored as a JSON string in `lessons_json` metadata. Used only to resolve a fuzzy `course_name` (e.g. "MCP") to an exact title via semantic search.
- `course_content` — one entry per chunk, with `course_title` / `lesson_number` / `chunk_index` metadata used as `where` filters.

**Ingestion** runs on FastAPI startup (`add_course_folder("../docs")`). It skips any course whose title already exists in ChromaDB, so **editing a doc does not re-index it** — delete `backend/chroma_db/` (or call with `clear_existing=True`) to rebuild. `DocumentProcessor` expects this file format:

```
Course Title: <title>
Course Link: <url>
Course Instructor: <name>

Lesson 0: <lesson title>
Lesson Link: <url>
<transcript text...>
```

Lesson text is chunked by sentence into ≤`CHUNK_SIZE` (800) characters, with up to `CHUNK_OVERLAP` (100) characters of whole sentences repeated in the next chunk. Despite the extension filter, `.pdf`/`.docx` are read as plain text.

**Sessions** (`session_manager.py`) are in memory only and keep the last `MAX_HISTORY` exchanges, which are injected into the system prompt as text rather than sent as prior messages.

**Configuration** lives in `backend/config.py` (model, chunking, result count, history length, Chroma path); only `ANTHROPIC_API_KEY` comes from `.env`. The system prompt is `AIGenerator.SYSTEM_PROMPT`.

**Adding a tool:** subclass `Tool` in `search_tools.py` (implement `get_tool_definition` and `execute`) and register it with `tool_manager.register_tool()` in `RAGSystem.__init__`. Note that `_handle_tool_execution` only does a single tool round.
