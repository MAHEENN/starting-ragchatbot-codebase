"""Request/response tests for the FastAPI endpoints, run against the test app in conftest.py."""

import pytest

from tests.conftest import SAMPLE_SOURCES, TEST_COURSE

pytestmark = pytest.mark.api


# ---------- POST /api/query ----------


class TestQuery:
    def test_returns_answer_sources_and_new_session(self, client, mock_rag_system):
        r = client.post("/api/query", json={"query": "What are embeddings?"})

        assert r.status_code == 200
        assert r.json() == {
            "answer": "an answer",
            "sources": SAMPLE_SOURCES,
            "session_id": "session_1",
        }
        mock_rag_system.session_manager.create_session.assert_called_once()
        mock_rag_system.query.assert_called_once_with(
            "What are embeddings?", "session_1"
        )

    def test_reuses_given_session(self, client, mock_rag_system):
        r = client.post("/api/query", json={"query": "q", "session_id": "existing"})

        assert r.json()["session_id"] == "existing"
        mock_rag_system.session_manager.create_session.assert_not_called()
        mock_rag_system.query.assert_called_once_with("q", "existing")

    def test_source_optional_fields_default_to_null(self, client, mock_rag_system):
        mock_rag_system.query.return_value = ("a", [{"label": "Some course"}])

        source = client.post("/api/query", json={"query": "q"}).json()["sources"][0]

        assert source == {
            "label": "Some course",
            "url": None,
            "course_title": None,
            "lesson_number": None,
            "lesson_title": None,
        }

    def test_no_sources(self, client, mock_rag_system):
        mock_rag_system.query.return_value = ("4", [])
        assert client.post("/api/query", json={"query": "2+2?"}).json()["sources"] == []

    @pytest.mark.parametrize(
        "body", [{}, {"session_id": "s"}, {"query": None}, {"query": ["a"]}]
    )
    def test_invalid_body_is_422(self, client, mock_rag_system, body):
        r = client.post("/api/query", json=body)
        assert r.status_code == 422
        mock_rag_system.query.assert_not_called()

    def test_non_json_body_is_422(self, client):
        r = client.post(
            "/api/query",
            content="not json",
            headers={"Content-Type": "application/json"},
        )
        assert r.status_code == 422

    def test_rag_error_is_500_with_detail(self, client, mock_rag_system):
        mock_rag_system.query.side_effect = RuntimeError("boom")
        r = client.post("/api/query", json={"query": "q"})
        assert r.status_code == 500
        assert r.json() == {"detail": "boom"}

    def test_malformed_source_is_500(self, client, mock_rag_system):
        """A source missing its required label fails response validation inside the try block."""
        mock_rag_system.query.return_value = ("a", [{"url": "https://x"}])
        assert client.post("/api/query", json={"query": "q"}).status_code == 500

    def test_get_not_allowed(self, client):
        assert client.get("/api/query").status_code == 405


# ---------- GET /api/courses ----------


class TestCourses:
    def test_returns_course_stats(self, client, mock_rag_system):
        r = client.get("/api/courses")
        assert r.status_code == 200
        assert r.json() == {"total_courses": 1, "course_titles": [TEST_COURSE.title]}
        mock_rag_system.get_course_analytics.assert_called_once()

    def test_empty_catalog(self, client, mock_rag_system):
        mock_rag_system.get_course_analytics.return_value = {
            "total_courses": 0,
            "course_titles": [],
        }
        assert client.get("/api/courses").json() == {
            "total_courses": 0,
            "course_titles": [],
        }

    def test_analytics_error_is_500(self, client, mock_rag_system):
        mock_rag_system.get_course_analytics.side_effect = RuntimeError("chroma down")
        r = client.get("/api/courses")
        assert r.status_code == 500
        assert r.json() == {"detail": "chroma down"}

    def test_missing_key_is_500(self, client, mock_rag_system):
        mock_rag_system.get_course_analytics.return_value = {"total_courses": 1}
        assert client.get("/api/courses").status_code == 500


# ---------- DELETE /api/session/{id} ----------


class TestDeleteSession:
    @pytest.mark.parametrize("deleted", [True, False])
    def test_reports_whether_deleted(self, client, mock_rag_system, deleted):
        mock_rag_system.session_manager.delete_session.return_value = deleted
        r = client.delete("/api/session/session_1")
        assert r.status_code == 200
        assert r.json() == {"deleted": deleted}
        mock_rag_system.session_manager.delete_session.assert_called_once_with(
            "session_1"
        )


# ---------- GET / and CORS ----------


class TestRootAndCors:
    def test_root_serves_html(self, client):
        r = client.get("/")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/html")
        assert "<html" in r.text

    def test_unknown_api_route_is_404(self, client):
        assert client.get("/api/nope").status_code == 404

    def test_cors_preflight_allows_any_origin(self, client):
        r = client.options(
            "/api/query",
            headers={
                "Origin": "http://example.com",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] in ("*", "http://example.com")
