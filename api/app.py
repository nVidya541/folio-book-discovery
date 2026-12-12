from __future__ import annotations

import os
import re
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

load_dotenv()

DB_PATH = os.getenv("FOLIO_DB_PATH", "folio.db")
DATABASE_URL = os.getenv("DATABASE_URL", "")
GOOGLE_BOOKS_KEY = os.getenv("GOOGLE_BOOKS_API_KEY", "")
NYT_BOOKS_KEY = os.getenv("NYT_BOOKS_API_KEY", "")


def execute_sql(connection: Any, query: str, params: tuple[Any, ...] = ()) -> Any:
    if DATABASE_URL:
        query = query.replace("?", "%s")
    return connection.execute(query, params)


def table_columns(connection: Any, table: str) -> set[str]:
    if DATABASE_URL:
        rows = execute_sql(
            connection,
            "SELECT column_name AS name FROM information_schema.columns WHERE table_name = ?",
            (table,),
        ).fetchall()
    else:
        rows = execute_sql(connection, f"PRAGMA table_info({table})").fetchall()
    return {row["name"] for row in rows}


@contextmanager
def db():
    if DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row

        connection = psycopg.connect(DATABASE_URL.replace("postgres://", "postgresql://", 1), row_factory=dict_row)
    else:
        connection = sqlite3.connect(DB_PATH)
        connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    with db() as connection:
        id_type = "SERIAL PRIMARY KEY" if DATABASE_URL else "INTEGER PRIMARY KEY AUTOINCREMENT"
        statements = f"""
            CREATE TABLE IF NOT EXISTS reviews (
                id {id_type},
                book_id TEXT NOT NULL,
                display_name TEXT NOT NULL,
                text TEXT NOT NULL,
                rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
                age_band TEXT,
                external_rating REAL,
                ratings_count INTEGER NOT NULL DEFAULT 0,
                publication_year INTEGER,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reactions (
                id {id_type},
                review_id INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
                reaction TEXT NOT NULL,
                actor_key TEXT NOT NULL,
                UNIQUE(review_id, reaction, actor_key)
            );
            """
        for statement in statements.split(";"):
            if statement.strip():
                execute_sql(connection, statement)
        columns = table_columns(connection, "reviews")
        if "external_rating" not in columns:
            execute_sql(connection, "ALTER TABLE reviews ADD COLUMN external_rating REAL")
        if "ratings_count" not in columns:
            execute_sql(connection, "ALTER TABLE reviews ADD COLUMN ratings_count INTEGER NOT NULL DEFAULT 0")
        if "publication_year" not in columns:
            execute_sql(connection, "ALTER TABLE reviews ADD COLUMN publication_year INTEGER")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="Folio Book Discovery API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


class ReviewInput(BaseModel):
    display_name: str = Field(min_length=1, max_length=50)
    text: str = Field(min_length=1, max_length=1500)
    rating: int = Field(ge=1, le=5)
    age_band: str | None = Field(default=None, pattern=r"^(18_24|25_34|35_44|45_54|55_plus)$")
    external_rating: float | None = Field(default=None, ge=0, le=5)
    ratings_count: int = Field(default=0, ge=0)
    publication_year: int | None = Field(default=None, ge=0, le=2200)


class ReactionInput(BaseModel):
    reaction: str = Field(pattern=r"^(helpful|love|insightful)$")
    actor_key: str = Field(min_length=8, max_length=80)


class GuideInput(BaseModel):
    title: str
    authors: list[str] = Field(default_factory=list)
    description: str = ""


class RankInput(BaseModel):
    candidates: list[dict[str, Any]] = Field(min_length=1, max_length=100)


def normalized_book(item: dict[str, Any]) -> dict[str, Any]:
    info = item.get("volumeInfo", {})
    image = info.get("imageLinks", {}).get("thumbnail", "")
    return {
        "id": item.get("id", ""),
        "title": info.get("title", "Untitled"),
        "authors": info.get("authors", []),
        "description": re.sub(r"<[^>]+>", "", info.get("description", ""))[:1000],
        "year": (info.get("publishedDate") or "")[:4],
        "rating": info.get("averageRating"),
        "ratings_count": info.get("ratingsCount", 0),
        "cover": image.replace("http://", "https://"),
        "source": "Google Books",
        "external_url": info.get("infoLink", ""),
    }


async def search_google_books(query: str, limit: int = 20, order_by: str | None = None) -> list[dict[str, Any]]:
    params = {"q": query, "maxResults": min(limit, 40), "printType": "books"}
    if order_by:
        params["orderBy"] = order_by
    if GOOGLE_BOOKS_KEY:
        params["key"] = GOOGLE_BOOKS_KEY
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get("https://www.googleapis.com/books/v1/volumes", params=params)
        response.raise_for_status()
    return [normalized_book(item) for item in response.json().get("items", [])]


async def search_openlibrary(query: str, limit: int = 20, sort: str | None = None) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "q": query,
        "limit": min(limit, 40),
        "fields": "key,title,author_name,first_publish_year,cover_i,edition_count",
    }
    if sort:
        params["sort"] = sort
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get(
            "https://openlibrary.org/search.json",
            params=params,
        )
        response.raise_for_status()
    books = []
    for item in response.json().get("docs", []):
        key = item.get("key", "")
        books.append({
            "id": key.removeprefix("/works/"),
            "title": item.get("title", "Untitled"),
            "authors": item.get("author_name", []),
            "description": "",
            "year": item.get("first_publish_year", ""),
            "rating": None,
            "ratings_count": 0,
            "cover": f"https://covers.openlibrary.org/b/id/{item['cover_i']}-M.jpg" if item.get("cover_i") else "",
            "source": "Open Library",
            "external_url": f"https://openlibrary.org{key}",
        })
    return books


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/books/search")
async def search_books(q: str, limit: int = 20) -> dict[str, Any]:
    if not q.strip():
        raise HTTPException(400, "Provide a title, author, or topic.")
    try:
        books = await search_google_books(q, limit)
    except httpx.HTTPError:
        books = []
    if not books:
        try:
            books = await search_openlibrary(q, limit)
        except httpx.HTTPError as error:
            raise HTTPException(502, "Book catalogs are temporarily unavailable.") from error
    return {"items": books, "source": books[0]["source"] if books else "none"}


@app.get("/api/books/new-releases")
async def new_releases(year: int = Query(default=2026, ge=1900, le=2100), limit: int = Query(default=20, ge=1, le=40)) -> dict[str, Any]:
    try:
        books = await search_google_books("subject:fiction", 40, order_by="newest")
        books = [book for book in books if str(book.get("year", ""))[:4] == str(year)]
        if books:
            return {"items": books[:limit], "year": year, "source": "Google Books"}
    except httpx.HTTPError:
        pass

    try:
        books = await search_openlibrary(f"first_publish_year:{year} AND subject:fiction", limit, sort="new")
        books = [book for book in books if str(book.get("year", ""))[:4] == str(year)]
    except httpx.HTTPError as error:
        raise HTTPException(502, "Book catalogs are temporarily unavailable.") from error
    return {"items": books[:limit], "year": year, "source": books[0]["source"] if books else "Open Library"}


@app.get("/api/books/bestsellers")
async def bestsellers() -> dict[str, Any]:
    if not NYT_BOOKS_KEY:
        return {
            "items": [],
            "available": False,
            "message": "Connect an authorized NYT Books API key to show official bestseller lists. Google Books ratings are not bestseller rankings.",
        }
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get(
            "https://api.nytimes.com/svc/books/v3/lists/current/hardcover-fiction.json",
            params={"api-key": NYT_BOOKS_KEY},
        )
        response.raise_for_status()
    results = response.json().get("results", {})
    items = []
    for book in results.get("books", []):
        items.append({
            "id": f"nyt-{book.get('primary_isbn13', book.get('rank'))}",
            "title": book.get("title"),
            "authors": [book.get("author", "")],
            "description": book.get("description", ""),
            "year": "",
            "rating": None,
            "ratings_count": 0,
            "cover": book.get("book_image", ""),
            "source": "The New York Times Best Sellers",
            "rank": book.get("rank"),
            "external_url": book.get("amazon_product_url", ""),
        })
    return {"items": items, "available": True, "source": "The New York Times Best Sellers"}


@app.get("/api/books/{book_id}/reviews")
def get_reviews(book_id: str) -> list[dict[str, Any]]:
    with db() as connection:
        rows = execute_sql(connection,
            """SELECT r.*, COUNT(x.id) AS reactions
               FROM reviews r LEFT JOIN reactions x ON x.review_id = r.id
               WHERE r.book_id = ? GROUP BY r.id ORDER BY r.created_at DESC""",
            (book_id,),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/books/{book_id}/reviews")
def add_review(book_id: str, review: ReviewInput) -> dict[str, Any]:
    with db() as connection:
        cursor = execute_sql(connection,
            """INSERT INTO reviews
               (book_id, display_name, text, rating, age_band, external_rating, ratings_count, publication_year, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
            (
                book_id, review.display_name.strip(), review.text.strip(), review.rating, review.age_band,
                review.external_rating, review.ratings_count, review.publication_year,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        row = execute_sql(connection, "SELECT * FROM reviews WHERE id = ?", (cursor.fetchone()["id"],)).fetchone()
    return {**dict(row), "reactions": 0}


@app.post("/api/reviews/{review_id}/reactions")
def react_to_review(review_id: int, reaction: ReactionInput) -> dict[str, Any]:
    with db() as connection:
        exists = execute_sql(connection, "SELECT id FROM reviews WHERE id = ?", (review_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "Review not found.")
        execute_sql(connection,
            "INSERT INTO reactions (review_id, reaction, actor_key) VALUES (?, ?, ?) ON CONFLICT(review_id, reaction, actor_key) DO NOTHING",
            (review_id, reaction.reaction, reaction.actor_key),
        )
        counts = execute_sql(connection,
            "SELECT reaction, COUNT(*) AS count FROM reactions WHERE review_id = ? GROUP BY reaction", (review_id,)
        ).fetchall()
    return {item["reaction"]: item["count"] for item in counts}


@app.get("/api/books/{book_id}/demographics")
def demographics(book_id: str, year: int | None = None) -> dict[str, Any]:
    with db() as connection:
        if year is None:
            rows = execute_sql(connection,
                "SELECT age_band, COUNT(*) AS count FROM reviews WHERE book_id = ? AND age_band IS NOT NULL GROUP BY age_band",
                (book_id,),
            ).fetchall()
        else:
            start = f"{year}-01-01"
            end = f"{year + 1}-01-01"
            rows = execute_sql(connection,
                """SELECT age_band, COUNT(*) AS count FROM reviews
                   WHERE book_id = ? AND age_band IS NOT NULL AND created_at >= ? AND created_at < ?
                   GROUP BY age_band""",
                (book_id, start, end),
            ).fetchall()
    return {"year": year, "source": "optional age-band fields submitted by this app's reviewers", "counts": {row["age_band"]: row["count"] for row in rows}}


@app.post("/api/books/guide")
async def reading_guide(payload: GuideInput) -> dict[str, Any]:
    try:
        from guide import generate_guide
        return await generate_guide(payload.model_dump())
    except ImportError:
        return {"text": "A generated reading guide is unavailable because the LangGraph dependencies are not installed.", "mode": "unavailable"}
    except Exception as error:
        raise HTTPException(502, "The reading-guide service is unavailable. Try again shortly.") from error


@app.post("/api/books/rank")
def rank_books(payload: RankInput) -> dict[str, Any]:
    model_path = os.getenv("BOOK_RANKER_PATH", "book-ranker.pt")
    if not os.path.isfile(model_path):
        raise HTTPException(503, "Train the optional PyTorch ranker on consented first-party ratings before requesting personalized ranking.")
    try:
        import torch
        from ranker import BookPreferenceRanker, rank_candidates
    except ImportError as error:
        raise HTTPException(503, "Install api/requirements-ml.txt to enable PyTorch ranking.") from error
    model = BookPreferenceRanker()
    model.load_state_dict(torch.load(model_path, map_location="cpu", weights_only=True))
    return {"items": rank_candidates(model, payload.candidates)}
