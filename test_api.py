import pytest
from fastapi.testclient import TestClient
import os
import sys
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.main import app
from app.database import get_database
client = TestClient(app)
TEST_API_KEY = "dev-key-123"

def test_health_check():
    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "database" in data

def test_list_books():
    response = client.get("/books?page=1&page_size=5")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert "page" in data
    assert "total" in data
    assert len(data["items"]) <= 5

def test_list_books_with_search():
    response = client.get("/books?q=harry&page_size=5")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data

def test_list_books_with_filters():
    response = client.get("/books?min_avg=4.0&year_from=2000&page_size=5")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data

def test_get_book_by_id():
    list_response = client.get("/books?page_size=1")
    if list_response.status_code == 200 and list_response.json()["items"]:
        book_id = list_response.json()["items"][0]["book_id"]
        response = client.get(f"/books/{book_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["book_id"] == book_id

def test_get_nonexistent_book():
    response = client.get("/books/999999")
    assert response.status_code == 404

def test_get_book_tags():
    list_response = client.get("/books?page_size=1")
    if list_response.status_code == 200 and list_response.json()["items"]:
        book_id = list_response.json()["items"][0]["book_id"]
        response = client.get(f"/books/{book_id}/tags")
        assert response.status_code == 200
        assert isinstance(response.json(), list)

def test_get_books_by_author():
    response = client.get("/authors/rowling/books?page_size=5")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data

def test_list_tags():
    response = client.get("/tags?page_size=10")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data

def test_get_ratings_summary():
    list_response = client.get("/books?page_size=1")
    if list_response.status_code == 200 and list_response.json()["items"]:
        book_id = list_response.json()["items"][0]["book_id"]
        response = client.get(f"/books/{book_id}/ratings/summary")
        assert response.status_code == 200
        data = response.json()
        assert "average_rating" in data
        assert "ratings_count" in data
        assert "histogram" in data

def test_create_rating_unauthorized():
    response = client.post("/ratings", json={
        "user_id": 1,
        "book_id": 1,
        "rating": 5
    })
    assert response.status_code == 401

def test_create_rating_authorized():
    list_response = client.get("/books?page_size=1")
    if list_response.status_code == 200 and list_response.json()["items"]:
        book_id = list_response.json()["items"][0]["book_id"]
        response = client.post(
            "/ratings",
            json={
                "user_id": 9999,
                "book_id": book_id,
                "rating": 5
            },
            headers={"x-api-key": TEST_API_KEY}
        )
        assert response.status_code in [200, 201]

def test_create_rating_invalid():
    response = client.post(
        "/ratings",
        json={
            "user_id": 1,
            "book_id": 1,
            "rating": 6
        },
        headers={"x-api-key": TEST_API_KEY}
    )
    assert response.status_code == 422

def test_get_recommendations():
    response = client.get("/users/1/recommendations?top_k=5")
    assert response.status_code == 200
    data = response.json()
    assert "recommendations" in data
    assert "strategy" in data

if __name__ == "__main__":
    pytest.main([__file__])