from pymongo import MongoClient
import os
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/goodbooks")
DB_NAME = os.getenv("DB_NAME", "goodbooks")

client = None
db = None

def get_database():
    global client, db
    if client is None:
        client = MongoClient(MONGO_URI)
        db = client[DB_NAME]
    return db

def close_database():
    global client
    if client:
        client.close()