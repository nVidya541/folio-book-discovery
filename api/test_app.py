import app as api
from fastapi.testclient import TestClient


def test_review_and_reaction_are_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB_PATH", str(tmp_path / "folio-test.db"))
    api.init_db()
    client = TestClient(api.app)
    review = client.post(
        "/api/books/test-book/reviews",
        json={"display_name": "Reader", "text": "Thoughtful and moving.", "rating": 4, "age_band": "25_34"},
    )
    assert review.status_code == 200
    review_data = review.json()
    assert review_data["rating"] == 4
    react = client.post(
        f"/api/reviews/{review_data['id']}/reactions",
        json={"reaction": "helpful", "actor_key": "test-visitor-123"},
    )
    assert react.status_code == 200
    assert react.json()["helpful"] == 1
    assert client.get("/api/books/test-book/reviews").json()[0]["reactions"] == 1


def test_demographics_are_optional_and_app_submitted(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB_PATH", str(tmp_path / "folio-demographics.db"))
    api.init_db()
    client = TestClient(api.app)
    client.post(
        "/api/books/test-book/reviews",
        json={"display_name": "Reader", "text": "A review.", "rating": 5, "age_band": "18_24"},
    )
    result = client.get("/api/books/test-book/demographics")
    assert result.status_code == 200
    assert result.json()["counts"] == {"18_24": 1}
    assert "reviewers" in result.json()["source"]


def test_bestseller_endpoint_does_not_invent_external_rankings(monkeypatch):
    monkeypatch.setattr(api, "NYT_BOOKS_KEY", "")
    result = TestClient(api.app).get("/api/books/bestsellers").json()
    assert result["available"] is False
    assert result["items"] == []
    assert "not bestseller rankings" in result["message"]


def test_new_releases_only_returns_requested_publication_year(monkeypatch):
    async def google_books(*args, **kwargs):
        return [
            {"id": "2026-book", "title": "New Story", "year": "2026", "source": "Google Books"},
            {"id": "2025-book", "title": "Older Story", "year": "2025", "source": "Google Books"},
        ]

    monkeypatch.setattr(api, "search_google_books", google_books)
    result = TestClient(api.app).get("/api/books/new-releases?year=2026").json()
    assert result["year"] == 2026
    assert [book["id"] for book in result["items"]] == ["2026-book"]


def test_reading_guide_uses_explicit_fallback_without_model_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    response = TestClient(api.app).post(
        "/api/books/guide",
        json={"title": "Sample Novel", "authors": ["A. Reader"], "description": "A catalog summary."},
    )
    assert response.status_code == 200
    assert response.json()["mode"] == "catalog-fallback"
    assert "general prompts, not an AI-generated analysis" in response.json()["text"]


def test_postgres_query_placeholders_are_adapted(monkeypatch):
    class CaptureConnection:
        def execute(self, query, params):
            self.query = query
            self.params = params
            return self

    monkeypatch.setattr(api, "DATABASE_URL", "postgresql://example")
    connection = CaptureConnection()
    api.execute_sql(connection, "SELECT ? AS id", (7,))
    assert connection.query == "SELECT %s AS id"
    assert connection.params == (7,)


def test_personalized_ranker_requires_trained_model(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOK_RANKER_PATH", str(tmp_path / "not-trained.pt"))
    response = TestClient(api.app).post("/api/books/rank", json={"candidates": [{"title": "Example"}]})
    assert response.status_code == 503
    assert "Train the optional PyTorch ranker" in response.json()["detail"]


def test_review_does_not_accept_minor_age_band(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB_PATH", str(tmp_path / "folio-age-band.db"))
    api.init_db()
    response = TestClient(api.app).post(
        "/api/books/test-book/reviews",
        json={"display_name": "Reader", "text": "A review.", "rating": 5, "age_band": "under_18"},
    )
    assert response.status_code == 422
