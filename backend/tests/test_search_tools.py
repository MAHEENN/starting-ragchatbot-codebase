"""Tests for CourseSearchTool.execute and ToolManager."""

import pytest

from config import config
from search_tools import CourseOutlineTool, CourseSearchTool, ToolManager
from tests.conftest import REAL_CHROMA_PATH, TEST_COURSE
from vector_store import SearchResults, VectorStore

# ---------- execute() with a mocked store ----------


class TestCourseSearchToolExecute:
    def test_formats_results_with_course_and_lesson_header(
        self, mock_store, sample_results
    ):
        mock_store.search.return_value = sample_results
        tool = CourseSearchTool(mock_store)

        out = tool.execute(query="embeddings")

        assert f"[{TEST_COURSE.title} - Lesson 1]" in out
        assert "Embeddings map text to dense vectors" in out
        assert "Cosine similarity" in out

    def test_passes_filters_to_store(self, mock_store, sample_results):
        mock_store.search.return_value = sample_results
        tool = CourseSearchTool(mock_store)

        tool.execute(query="embeddings", course_name="Testing", lesson_number=1)

        mock_store.search.assert_called_once_with(
            query="embeddings", course_name="Testing", lesson_number=1
        )

    def test_sources_are_deduplicated_with_lesson_link_and_title(
        self, mock_store, sample_results
    ):
        mock_store.search.return_value = sample_results
        tool = CourseSearchTool(mock_store)

        tool.execute(query="embeddings")

        assert tool.last_sources == [
            {
                "label": f"{TEST_COURSE.title} - Lesson 1",
                "url": "https://example.com/lesson1",
                "course_title": TEST_COURSE.title,
                "lesson_number": 1,
                "lesson_title": "Embeddings",
            }
        ]

    def test_source_falls_back_to_course_link_without_lesson(self, mock_store):
        mock_store.search.return_value = SearchResults(
            documents=["doc"],
            metadata=[{"course_title": TEST_COURSE.title}],
            distances=[0.1],
        )
        tool = CourseSearchTool(mock_store)

        tool.execute(query="x")

        assert tool.last_sources[0]["url"] == TEST_COURSE.course_link
        assert tool.last_sources[0]["lesson_number"] is None

    def test_empty_results_message_includes_filters(self, mock_store):
        mock_store.search.return_value = SearchResults(
            documents=[], metadata=[], distances=[]
        )
        tool = CourseSearchTool(mock_store)

        out = tool.execute(query="x", course_name="Testing", lesson_number=3)

        assert out == "No relevant content found in course 'Testing' in lesson 3."
        assert tool.last_sources == []

    def test_error_from_store_is_returned(self, mock_store):
        mock_store.search.return_value = SearchResults.empty(
            "No course found matching 'Nope'"
        )
        tool = CourseSearchTool(mock_store)

        assert (
            tool.execute(query="x", course_name="Nope")
            == "No course found matching 'Nope'"
        )


# ---------- execute() against a real (temporary) ChromaDB ----------


class TestCourseSearchToolWithRealStore:
    def test_search_returns_relevant_chunks(self, temp_vector_store):
        out = CourseSearchTool(temp_vector_store).execute(query="What are embeddings?")
        assert "Embeddings map text" in out

    def test_partial_course_name_and_lesson_filter(self, temp_vector_store):
        tool = CourseSearchTool(temp_vector_store)
        out = tool.execute(
            query="introduction", course_name="Vector Search", lesson_number=0
        )

        assert "Lesson 0 content" in out
        assert "Lesson 1 content" not in out
        assert tool.last_sources[0]["url"] == "https://example.com/lesson0"


@pytest.fixture(scope="module")
def real_store():
    return VectorStore(
        str(REAL_CHROMA_PATH), config.EMBEDDING_MODEL, config.MAX_RESULTS
    )


@pytest.mark.skipif(not REAL_CHROMA_PATH.exists(), reason="no backend/chroma_db index")
class TestRealIndex:
    """Checks the index the app actually serves from (search only, no writes)."""

    def test_config_returns_results(self):
        assert (
            config.MAX_RESULTS > 0
        ), "MAX_RESULTS must be > 0 or every search returns nothing"

    def test_index_has_courses_and_content(self, real_store):
        assert real_store.get_course_count() > 0
        assert real_store.course_content.count() > 0

    def test_content_search_returns_results(self, real_store):
        out = CourseSearchTool(real_store).execute(
            query="MCP architecture", course_name="MCP"
        )
        assert not out.startswith("No relevant content")
        assert not out.startswith("Search error")
        assert "MCP" in out


# ---------- ToolManager ----------


class TestToolManager:
    def test_registers_and_executes(self, mock_store, sample_results):
        mock_store.search.return_value = sample_results
        tm = ToolManager()
        tm.register_tool(CourseSearchTool(mock_store))
        tm.register_tool(CourseOutlineTool(mock_store))

        names = [d["name"] for d in tm.get_tool_definitions()]
        assert names == ["search_course_content", "get_course_outline"]
        assert "Embeddings" in tm.execute_tool(
            "search_course_content", query="embeddings"
        )
        assert tm.get_last_sources()[0]["lesson_number"] == 1

        tm.reset_sources()
        assert tm.get_last_sources() == []

    def test_unknown_tool(self):
        assert ToolManager().execute_tool("nope") == "Tool 'nope' not found"

    def test_bad_tool_input_does_not_raise(self, mock_store):
        """A malformed tool call from the model must not crash the request."""
        tm = ToolManager()
        tm.register_tool(CourseSearchTool(mock_store))

        out = tm.execute_tool("search_course_content", query="x", unexpected_arg=1)

        assert isinstance(out, str)
        assert "error" in out.lower()

    def test_tool_exception_does_not_raise(self, mock_store):
        mock_store.search.side_effect = RuntimeError("chroma exploded")
        tm = ToolManager()
        tm.register_tool(CourseSearchTool(mock_store))

        out = tm.execute_tool("search_course_content", query="x")

        assert "chroma exploded" in out
