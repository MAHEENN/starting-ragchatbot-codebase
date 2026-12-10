"""Tests that AIGenerator calls the CourseSearchTool correctly."""

from unittest.mock import MagicMock

import pytest

from ai_generator import AIGenerator
from search_tools import CourseSearchTool, ToolManager
from tests.conftest import (
    HAS_API_KEY,
    make_response,
    text_block,
    thinking_block,
    tool_use_block,
)

SEARCH_TOOL_DEF = CourseSearchTool(MagicMock()).get_tool_definition()


@pytest.fixture
def generator():
    gen = AIGenerator(api_key="test-key", model="test-model")
    gen.client = MagicMock()
    return gen


def test_direct_answer_without_tool_use(generator):
    generator.client.messages.create.return_value = make_response([text_block("Paris")])
    tm = MagicMock()

    out = generator.generate_response(
        "Capital of France?", tools=[SEARCH_TOOL_DEF], tool_manager=tm
    )

    assert out == "Paris"
    tm.execute_tool.assert_not_called()
    params = generator.client.messages.create.call_args.kwargs
    assert params["tools"] == [SEARCH_TOOL_DEF]
    assert params["tool_choice"] == {"type": "auto"}
    assert "search_course_content" in params["system"]


def test_tool_use_calls_search_tool_with_model_input(generator):
    tool_input = {"query": "embeddings", "course_name": "MCP", "lesson_number": 2}
    generator.client.messages.create.side_effect = [
        make_response(
            [
                thinking_block(),
                tool_use_block("search_course_content", tool_input, id="toolu_1"),
            ],
            stop_reason="tool_use",
        ),
        make_response([text_block("Lesson 2 covers embeddings.")]),
    ]
    tm = MagicMock()
    tm.execute_tool.return_value = "[MCP - Lesson 2]\nembeddings text"

    out = generator.generate_response(
        "What does lesson 2 cover?", tools=[SEARCH_TOOL_DEF], tool_manager=tm
    )

    assert out == "Lesson 2 covers embeddings."
    tm.execute_tool.assert_called_once_with("search_course_content", **tool_input)


def test_follow_up_call_carries_tool_result(generator):
    first = make_response(
        [tool_use_block("search_course_content", {"query": "q"}, id="toolu_42")],
        stop_reason="tool_use",
    )
    generator.client.messages.create.side_effect = [
        first,
        make_response([text_block("answer")]),
    ]
    tm = MagicMock()
    tm.execute_tool.return_value = "search results"

    generator.generate_response(
        "q", conversation_history="User: hi", tools=[SEARCH_TOOL_DEF], tool_manager=tm
    )

    assert generator.client.messages.create.call_count == 2
    second = generator.client.messages.create.call_args_list[1].kwargs
    msgs = second["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[1]["content"] is first.content
    assert msgs[2]["content"] == [
        {"type": "tool_result", "tool_use_id": "toolu_42", "content": "search results"}
    ]
    assert second["tool_choice"] == {"type": "none"}
    assert "Previous conversation:\nUser: hi" in second["system"]


def test_extract_text_skips_non_text_blocks():
    resp = make_response(
        [thinking_block(), text_block("a"), tool_use_block("x", {}), text_block("b")]
    )
    assert AIGenerator._extract_text(resp) == "ab"


def test_end_to_end_with_real_tool_manager(generator, mock_store, sample_results):
    """Generator + real ToolManager + CourseSearchTool over a mocked store."""
    mock_store.search.return_value = sample_results
    tm = ToolManager()
    tm.register_tool(CourseSearchTool(mock_store))
    generator.client.messages.create.side_effect = [
        make_response(
            [tool_use_block("search_course_content", {"query": "embeddings"})],
            stop_reason="tool_use",
        ),
        make_response([text_block("Embeddings are vectors.")]),
    ]

    out = generator.generate_response(
        "q", tools=tm.get_tool_definitions(), tool_manager=tm
    )

    assert out == "Embeddings are vectors."
    tool_result = generator.client.messages.create.call_args_list[1].kwargs["messages"][
        2
    ]["content"][0]
    assert "Embeddings map text" in tool_result["content"]


def test_failing_tool_still_returns_an_answer(generator):
    """If the tool raises, Claude should get an error tool_result instead of the request failing."""
    generator.client.messages.create.side_effect = [
        make_response(
            [tool_use_block("search_course_content", {"query": "q"})],
            stop_reason="tool_use",
        ),
        make_response([text_block("Sorry, search failed.")]),
    ]
    tm = MagicMock()
    tm.execute_tool.side_effect = RuntimeError("boom")

    out = generator.generate_response("q", tools=[SEARCH_TOOL_DEF], tool_manager=tm)

    assert out == "Sorry, search failed."
    result = generator.client.messages.create.call_args_list[1].kwargs["messages"][2][
        "content"
    ][0]
    assert result.get("is_error") is True


@pytest.mark.skipif(not HAS_API_KEY, reason="no ANTHROPIC_API_KEY")
def test_live_model_calls_search_tool_for_content_question():
    from config import config

    gen = AIGenerator(config.ANTHROPIC_API_KEY, config.ANTHROPIC_MODEL)
    tm = MagicMock()
    tm.execute_tool.return_value = "[MCP: Build Rich-Context AI Apps with Anthropic - Lesson 2]\nMCP uses a client-server architecture."

    out = gen.generate_response(
        "Answer this question about course materials: What does lesson 2 of the MCP course explain?",
        tools=[SEARCH_TOOL_DEF],
        tool_manager=tm,
    )

    tm.execute_tool.assert_called_once()
    assert tm.execute_tool.call_args.args[0] == "search_course_content"
    assert out.strip()
