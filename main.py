from fastapi import FastAPI, Query, HTTPException, Depends, Request, status
from pydantic import BaseModel
from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError
import os
import time
import math
import logging
from typing import Optional, List, Dict, Any
import json
from app.database import get_database
from app.models import *
from app.auth import verify_api_key

logging.basicConfig(
    level=logging.INFO,
    format='{"time": "%(asctime)s", "level": "%(levelname)s", "message": %(message)s}',
    datefmt='%Y-%m-%dT%H:%M:%S'
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="GoodBooks API (MongoDB)",
    description="A REST API for the GoodBooks-10k dataset",
    version="1.0.0"
)

@app.on_event("startup")
def startup_event():
    db = get_database()
    db.books.create_index([("title", ASCENDING)])
    db.books.create_index([("authors", ASCENDING)])
    db.books.create_index([("average_rating", DESCENDING)])
    db.books.create_index([("book_id", ASCENDING)], unique=True)
    db.books.create_index([("original_publication_year", ASCENDING)])
    db.ratings.create_index([("book_id", ASCENDING)])
    db.ratings.create_index([("user_id", ASCENDING), ("book_id", ASCENDING)], unique=True)
    db.tags.create_index([("tag_id", ASCENDING)], unique=True)
    db.tags.create_index([("tag_name", ASCENDING)])
    db.book_tags.create_index([("tag_id", ASCENDING)])
    db.book_tags.create_index([("goodreads_book_id", ASCENDING)])
    db.to_read.create_index([("user_id", ASCENDING), ("book_id", ASCENDING)], unique=True)
    logger.info("Database indexes created")

@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()
    response = await call_next(request)
    process_time = int((time.time() - start_time) * 1000)
    log_data = {
        "route": str(request.url.path),
        "method": request.method,
        "query_params": dict(request.query_params),
        "status_code": response.status_code,
        "latency_ms": process_time,
        "client_ip": request.client.host if request.client else "unknown"
    }
    logger.info(json.dumps(log_data))
    return response

@app.get("/healthz")
def health_check():
    try:
        db = get_database()
        db.command('ping')
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database connection failed: {str(e)}")

@app.get("/books", response_model=PaginatedResponse)
def list_books(
        q: Optional[str] = None,
        tag: Optional[str] = None,
        min_avg: Optional[float] = None,
        year_from: Optional[int] = None,
        year_to: Optional[int] = None,
        sort: str = Query("avg", regex="^(avg|ratings_count|year|title)$"),
        order: str = Query("desc", regex="^(asc|desc)$"),
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100)
):
    db = get_database()
    filt = {}
    if q:
        filt["$or"] = [
            {"title": {"$regex": q, "$options": "i"}},
            {"authors": {"$regex": q, "$options": "i"}}
        ]
    if min_avg is not None:
        filt["average_rating"] = {"$gte": min_avg}

    if year_from is not None or year_to is not None:
        year_filt = {}
        if year_from is not None:
            year_filt["$gte"] = year_from
        if year_to is not None:
            year_filt["$lte"] = year_to
        filt["original_publication_year"] = year_filt

    if tag:
        tag_doc = db.tags.find_one({"tag_name": {"$regex": f"^{tag}$", "$options": "i"}})
        if tag_doc:
            tag_id = tag_doc["tag_id"]
            book_tags = list(db.book_tags.find({"tag_id": tag_id}))
            goodreads_ids = [bt["goodreads_book_id"] for bt in book_tags]
            if "goodreads_book_id" not in filt:
                filt["goodreads_book_id"] = {"$in": goodreads_ids}
            else:
                filt["goodreads_book_id"] = {"$in": goodreads_ids}
    sort_map = {
        "avg": "average_rating",
        "ratings_count": "ratings_count",
        "year": "original_publication_year",
        "title": "title"
    }
    sort_direction = DESCENDING if order == "desc" else ASCENDING
    sort_field = [(sort_map[sort], sort_direction)]
    total = db.books.count_documents(filt)
    skip = (page - 1) * page_size
    limit = page_size
    books_cursor = db.books.find(filt).sort(sort_field).skip(skip).limit(limit)
    books = list(books_cursor)
    for book in books:
        book["_id"] = str(book["_id"])

    return PaginatedResponse(
        items=books,
        page=page,
        page_size=page_size,
        total=total
    )

@app.get("/books/{book_id}", response_model=BookResponse)
def get_book(book_id: int):
    db = get_database()
    book = db.books.find_one({"book_id": book_id})
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    book["_id"] = str(book["_id"])
    return book

@app.get("/books/{book_id}/tags", response_model=List[Dict[str, Any]])
def get_book_tags(book_id: int):
    db = get_database()
    book = db.books.find_one({"book_id": book_id})
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    goodreads_id = book["goodreads_book_id"]

    pipeline = [
        {"$match": {"goodreads_book_id": goodreads_id}},
        {"$lookup": {
            "from": "tags",
            "localField": "tag_id",
            "foreignField": "tag_id",
            "as": "tag_info"
        }},
        {"$unwind": "$tag_info"},
        {"$project": {
            "tag_id": 1,
            "tag_name": "$tag_info.tag_name",
            "count": 1
        }},
        {"$sort": {"count": DESCENDING}}
    ]
    tags = list(db.book_tags.aggregate(pipeline))
    for tag in tags:
        if "_id" in tag:
            tag["_id"] = str(tag["_id"])

    return tags

@app.get("/authors/{author_name}/books", response_model=PaginatedResponse)
def get_books_by_author(
        author_name: str,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100)
):
    db = get_database()
    filt = {"authors": {"$regex": author_name, "$options": "i"}}
    total = db.books.count_documents(filt)
    skip = (page - 1) * page_size
    books = list(db.books.find(filt)
                 .sort([("average_rating", DESCENDING)])
                 .skip(skip)
                 .limit(page_size))

    for book in books:
        book["_id"] = str(book["_id"])

    return PaginatedResponse(
        items=books,
        page=page,
        page_size=page_size,
        total=total
    )

@app.get("/tags", response_model=PaginatedResponse)
def list_tags(
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100)
):
    db = get_database()
    pipeline = [
        {"$group": {
            "_id": "$tag_id",
            "book_count": {"$sum": 1}
        }},
        {"$lookup": {
            "from": "tags",
            "localField": "_id",
            "foreignField": "tag_id",
            "as": "tag_info"
        }},
        {"$unwind": "$tag_info"},
        {"$project": {
            "tag_id": "$_id",
            "tag_name": "$tag_info.tag_name",
            "book_count": 1,
            "_id": 0
        }},
        {"$sort": {"book_count": DESCENDING}}
    ]
    total_cursor = db.book_tags.aggregate(pipeline)
    total = len(list(total_cursor))

    pipeline.extend([
        {"$skip": (page - 1) * page_size},
        {"$limit": page_size}
    ])

    tags = list(db.book_tags.aggregate(pipeline))

    return PaginatedResponse(
        items=tags,
        page=page,
        page_size=page_size,
        total=total
    )

@app.get("/users/{user_id}/to-read", response_model=List[Dict[str, Any]])
def get_user_to_read(user_id: int):
    db = get_database()
    to_read_books = list(db.to_read.find({"user_id": user_id}))
    result = []
    for tr in to_read_books:
        book = db.books.find_one({"book_id": tr["book_id"]})
        if book:
            book_data = {
                "book_id": book["book_id"],
                "title": book["title"],
                "authors": book["authors"],
                "average_rating": book.get("average_rating"),
                "user_id": tr["user_id"]
            }
            result.append(book_data)
    return result

@app.get("/books/{book_id}/ratings/summary", response_model=RatingSummary)
def get_ratings_summary(book_id: int):
    db = get_database()
    book = db.books.find_one({"book_id": book_id})
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    pipeline = [
        {"$match": {"book_id": book_id}},
        {"$group": {
            "_id": "$book_id",
            "average_rating": {"$avg": "$rating"},
            "ratings_count": {"$sum": 1},
            "histogram": {
                "$push": "$rating"
            }
        }}
    ]
    result = list(db.ratings.aggregate(pipeline))
    if not result:
        return RatingSummary(
            book_id=book_id,
            average_rating=0,
            ratings_count=0,
            histogram={1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
        )
    stats = result[0]

    histogram = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
    for rating in stats["histogram"]:
        histogram[rating] += 1

    return RatingSummary(
        book_id=book_id,
        average_rating=round(stats["average_rating"], 2),
        ratings_count=stats["ratings_count"],
        histogram=histogram
    )

@app.post("/ratings", status_code=status.HTTP_201_CREATED)
def upsert_rating(rating: RatingIn, authorized: bool = Depends(verify_api_key)):
    db = get_database()
    book = db.books.find_one({"book_id": rating.book_id})
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")

    try:
        result = db.ratings.update_one(
            {"user_id": rating.user_id, "book_id": rating.book_id},
            {"$set": rating.dict()},
            upsert=True
        )
        if result.upserted_id:
            return {"message": "Rating created", "upserted_id": str(result.upserted_id)}
        else:
            return {"message": "Rating updated", "matched_count": result.matched_count}

    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Duplicate rating found")

@app.get("/users/{user_id}/recommendations")
def get_recommendations(
        user_id: int,
        top_k: int = Query(20, ge=1, le=100)
):
    db = get_database()
    pipeline = [
        {"$match": {"user_id": user_id, "rating": {"$gte": 4}}},
        {"$lookup": {
            "from": "books",
            "localField": "book_id",
            "foreignField": "book_id",
            "as": "book_info"
        }},
        {"$unwind": "$book_info"},
        {"$lookup": {
            "from": "book_tags",
            "localField": "book_info.goodreads_book_id",
            "foreignField": "goodreads_book_id",
            "as": "book_tags"
        }},
        {"$unwind": "$book_tags"},
        {"$group": {
            "_id": "$book_tags.tag_id",
            "count": {"$sum": 1}
        }},
        {"$sort": {"count": DESCENDING}},
        {"$limit": 5}
    ]
    favorite_tags = list(db.ratings.aggregate(pipeline))
    if not favorite_tags:
        popular_books = list(db.books.find()
                             .sort([("ratings_count", DESCENDING)])
                             .limit(top_k))
        for book in popular_books:
            book["_id"] = str(book["_id"])
        return {"recommendations": popular_books, "strategy": "popular"}

    tag_ids = [tag["_id"] for tag in favorite_tags]
    pipeline = [
        {"$match": {"tag_id": {"$in": tag_ids}}},
        {"$lookup": {
            "from": "books",
            "localField": "goodreads_book_id",
            "foreignField": "goodreads_book_id",
            "as": "book_info"
        }},
        {"$unwind": "$book_info"},
        {"$match": {
            "book_info.book_id": {"$nin": list(db.ratings.find(
                {"user_id": user_id},
                {"book_id": 1, "_id": 0}
            ).distinct("book_id"))}
        }},
        {"$group": {
            "_id": "$book_info",
            "tag_match_score": {"$sum": "$count"}
        }},
        {"$sort": {"tag_match_score": DESCENDING, "book_info.average_rating": DESCENDING}},
        {"$limit": top_k},
        {"$replaceRoot": {"newRoot": {"$mergeObjects": ["$_id", {"tag_match_score": "$tag_match_score"}]}}}
    ]
    recommendations = list(db.book_tags.aggregate(pipeline))
    for book in recommendations:
        book["_id"] = str(book["_id"])
    return {"recommendations": recommendations, "strategy": "content_based"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)