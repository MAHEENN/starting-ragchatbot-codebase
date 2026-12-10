"""Tests for how RAGSystem (and the API) handle content questions."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from config import config
from rag_system import RAGSystem
from tests.conftest import (
    HAS_API_KEY,
    REAL_CHROMA_PATH,
    make_response,
    text_block,
    tool_use_block,
)


@pytest.fixture
def rag(temp_vector_store):
    """RAGSystem wired to the temp vector store and a mocked Anthropic client."""
    cfg = SimpleNamespace(**{**config.__dict__, "ANTHROPIC_API_KEY": "test-key"})
    with patch("rag_system.VectorStore", return_value=temp_vector_store):
        system = RAGSystem(cfg)
    system.ai_generator.client = MagicMock()
    return system


def test_both_tools_registered(rag):
    names = [d["name"] for d in rag.tool_manager.get_tool_definitions()]
    assert names == ["search_course_content", "get_course_outline"]


def test_content_query_runs_search_and_returns_sources(rag):
    rag.ai_generator.client.messages.create.side_effect = [
        make_response(
            [
                tool_use_block(
                    "search_course_content",
                    {
                        "query": "embeddings",
                        "course_name": "Vector Search",
                        "lesson_number": 1,
                    },
                )
            ],
            stop_reason="tool_use",
        ),
        make_response([text_block("Embeddings map text to vectors.")]),
    ]

    answer, sources = rag.query("What are embeddings in lesson 1?")

    assert answer == "Embeddings map text to vectors."
    assert sources and all(s["lesson_number"] == 1 for s in sources)
    assert sources[0]["url"] == "https://example.com/lesson1"
    # the real search result went back to Claude
    tool_result = rag.ai_generator.client.messages.create.call_args_list[1].kwargs[
        "messages"
    ][2]["content"][0]
    assert "Embeddings map text" in tool_result["content"]
    # sources are reset after each query
    assert rag.tool_manager.get_last_sources() == []


def test_query_without_tool_use_has_no_sources(rag):
    rag.ai_generator.client.messages.create.return_value = make_response(
        [text_block("4")]
    )
    answer, sources = rag.query("What is 2+2?")
    assert (answer, sources) == ("4", [])


def test_session_history_is_recorded_and_sent(rag):
    rag.ai_generator.client.messages.create.return_value = make_response(
        [text_block("first answer")]
    )
    sid = rag.session_manager.create_session()

    rag.query("first question", session_id=sid)
    rag.query("second question", session_id=sid)

    system = rag.ai_generator.client.messages.create.call_args.kwargs["system"]
    assert "first question" in system and "first answer" in system


def test_malformed_tool_call_does_not_fail_query(rag):
    """The model sending an unexpected argument must not turn into a 500."""
    rag.ai_generator.client.messages.create.side_effect = [
        make_response(
            [tool_use_block("search_course_content", {"query": "x", "course": "MCP"})],
            stop_reason="tool_use",
        ),
        make_response([text_block("Could not search.")]),
    ]
    answer, _ = rag.query("anything")
    assert answer == "Could not search."


# API endpoint tests are in test_api.py.


# ---------- Live end-to-end ----------


@pytest.mark.skipif(
    not (HAS_API_KEY and REAL_CHROMA_PATH.exists()),
    reason="needs API key and backend/chroma_db",
)
def test_live_content_question():
    system = RAGSystem(config)
    answer, sources = system.query("What is covered in lesson 2 of the MCP course?")
    assert answer.strip()
    assert any(s["lesson_number"] == 2 for s in sources), sources
