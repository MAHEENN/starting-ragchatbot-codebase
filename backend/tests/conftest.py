"""Shared fixtures for the backend tests.

Run from the repo root (uv run pytest) or from backend/ (uv run pytest tests).
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from models import Course, CourseChunk, Lesson  # noqa: E402
from vector_store import SearchResults  # noqa: E402

REAL_CHROMA_PATH = BACKEND_DIR / "chroma_db"
HAS_API_KEY = (
    bool(os.getenv("ANTHROPIC_API_KEY")) or (BACKEND_DIR.parent / ".env").exists()
)


@pytest.fixture(scope="session", autouse=True)
def run_from_backend_dir():
    """The app's paths (../frontend, ../docs, ./chroma_db) are relative to backend/, the
    same reason the server must be started from there. Switching here, after collection,
    lets pytest be run from any directory."""
    previous = os.getcwd()
    os.chdir(BACKEND_DIR)
    yield
    os.chdir(previous)


# ---------- Fake Anthropic response objects ----------


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def tool_use_block(name, input, id="toolu_test_1"):
    return SimpleNamespace(type="tool_use", name=name, input=input, id=id)


def thinking_block(thinking="thinking..."):
    return SimpleNamespace(type="thinking", thinking=thinking, signature="sig")


def make_response(content, stop_reason="end_turn"):
    return SimpleNamespace(content=content, stop_reason=stop_reason)


# ---------- Test course data ----------

TEST_COURSE = Course(
    title="Testing Course: Vector Search Basics",
    course_link="https://example.com/course",
    instructor="Test Instructor",
    lessons=[
        Lesson(
            lesson_number=0,
            title="Introduction",
            lesson_link="https://example.com/lesson0",
        ),
        Lesson(
            lesson_number=1,
            title="Embeddings",
            lesson_link="https://example.com/lesson1",
        ),
    ],
)

TEST_CHUNKS = [
    CourseChunk(
        content="Lesson 0 content: This course introduces vector search and why it matters.",
        course_title=TEST_COURSE.title,
        lesson_number=0,
        chunk_index=0,
    ),
    CourseChunk(
        content="Lesson 1 content: Embeddings map text to dense vectors so similar meanings are close together.",
        course_title=TEST_COURSE.title,
        lesson_number=1,
        chunk_index=1,
    ),
    CourseChunk(
        content="Lesson 1 content: Cosine similarity compares two embedding vectors.",
        course_title=TEST_COURSE.title,
        lesson_number=1,
        chunk_index=2,
    ),
]


@pytest.fixture
def mock_store():
    """A mocked VectorStore with one course's lesson lookups wired up."""
    store = MagicMock()
    store.get_course_link.return_value = TEST_COURSE.course_link
    lessons = {
        lesson.lesson_number: {
            "lesson_number": lesson.lesson_number,
            "lesson_title": lesson.title,
            "lesson_link": lesson.lesson_link,
        }
        for lesson in TEST_COURSE.lessons
    }
    store.get_lesson.side_effect = lambda title, num: lessons.get(num)
    return store


@pytest.fixture
def sample_results():
    return SearchResults(
        documents=[TEST_CHUNKS[1].content, TEST_CHUNKS[2].content],
        metadata=[
            {"course_title": TEST_COURSE.title, "lesson_number": 1, "chunk_index": 1},
            {"course_title": TEST_COURSE.title, "lesson_number": 1, "chunk_index": 2},
        ],
        distances=[0.1, 0.2],
    )


SAMPLE_SOURCES = [
    {
        "label": f"{TEST_COURSE.title} - Lesson 1",
        "url": "https://example.com/lesson1",
        "course_title": TEST_COURSE.title,
        "lesson_number": 1,
        "lesson_title": "Embeddings",
    },
]


# ---------- API test app ----------


def create_test_app(rag_system):
    """The API endpoints of app.py, built on `rag_system` without app.py's side effects.

    Importing app.py builds a real RAGSystem (embedding model + ./chroma_db, which it
    creates if missing), loads ../docs on startup and mounts ../frontend. None of that
    is wanted in API tests, so the endpoints are defined here against an injected
    (usually mocked) RAG system. Keep them in step with app.py.
    """
    from typing import List, Optional

    from fastapi import FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import HTMLResponse
    from pydantic import BaseModel

    class QueryRequest(BaseModel):
        query: str
        session_id: Optional[str] = None

    class Source(BaseModel):
        label: str
        url: Optional[str] = None
        course_title: Optional[str] = None
        lesson_number: Optional[int] = None
        lesson_title: Optional[str] = None

    class QueryResponse(BaseModel):
        answer: str
        sources: List[Source]
        session_id: str

    class CourseStats(BaseModel):
        total_courses: int
        course_titles: List[str]

    app = FastAPI(title="Course Materials RAG System (test)")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["*"],
    )

    @app.post("/api/query", response_model=QueryResponse)
    async def query_documents(request: QueryRequest):
        try:
            session_id = (
                request.session_id or rag_system.session_manager.create_session()
            )
            answer, sources = rag_system.query(request.query, session_id)
            return QueryResponse(answer=answer, sources=sources, session_id=session_id)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.get("/api/courses", response_model=CourseStats)
    async def get_course_stats():
        try:
            analytics = rag_system.get_course_analytics()
            return CourseStats(
                total_courses=analytics["total_courses"],
                course_titles=analytics["course_titles"],
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.delete("/api/session/{session_id}")
    async def delete_session(session_id: str):
        return {"deleted": rag_system.session_manager.delete_session(session_id)}

    # Stands in for the StaticFiles mount of ../frontend at "/".
    @app.get("/", response_class=HTMLResponse)
    async def index():
        return "<!DOCTYPE html><html><head><title>Course Materials Assistant</title></head><body></body></html>"

    return app


@pytest.fixture
def mock_rag_system():
    """A mocked RAGSystem with sensible defaults for API tests."""
    rag = MagicMock()
    rag.session_manager.create_session.return_value = "session_1"
    rag.session_manager.delete_session.return_value = True
    rag.query.return_value = ("an answer", SAMPLE_SOURCES)
    rag.get_course_analytics.return_value = {
        "total_courses": 1,
        "course_titles": [TEST_COURSE.title],
    }
    return rag


@pytest.fixture
def client(mock_rag_system):
    """A TestClient for the test app, backed by mock_rag_system."""
    from fastapi.testclient import TestClient

    with TestClient(create_test_app(mock_rag_system)) as c:
        yield c


@pytest.fixture(scope="session")
def temp_vector_store(tmp_path_factory):
    """A real VectorStore in a temp dir, loaded with the test course."""
    from config import config
    from vector_store import VectorStore

    path = tmp_path_factory.mktemp("chroma")
    store = VectorStore(str(path), config.EMBEDDING_MODEL, max_results=5)
    store.add_course_metadata(TEST_COURSE)
    store.add_course_content(TEST_CHUNKS)
    return store
