import pandas as pd
import pymongo
import os
import sys
from typing import Dict, Any
import argparse
from urllib.request import urlopen
import tempfile


class DataIngestor:
    def __init__(self, mongo_uri: str, db_name: str, use_sample: bool = True):
        self.client = pymongo.MongoClient(mongo_uri)
        self.db = self.client[db_name]
        self.use_sample = use_sample
        self.base_url = "https://raw.githubusercontent.com/zygmuntz/goodbooks-10k/master/"
        if use_sample:
            self.base_url += "samples/"
        else:
            self.base_url += "data/"

    def download_csv(self, filename: str) -> str:
        url = self.base_url + filename
        print(f"Downloading {url}...")
        response = urlopen(url)
        content = response.read().decode('utf-8')
        temp_file = tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False)
        temp_file.write(content)
        temp_file.close()
        return temp_file.name

    def clean_dataframe(self, df: pd.DataFrame, collection_name: str) -> pd.DataFrame:
        df = df.fillna('')
        numeric_columns = ['book_id', 'goodreads_book_id', 'original_publication_year',
                           'average_rating', 'ratings_count', 'tag_id', 'count',
                           'user_id', 'rating']
        for col in df.columns:
            if col in numeric_columns and col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0).astype(int)
        return df

    def fix_book_tags_mapping(self):
        print("\nFixing book_tags goodreads_book_id mappings")
        books = list(self.db.books.find({}, {'book_id': 1, 'goodreads_book_id': 1}))
        book_mapping = {book['book_id']: book['goodreads_book_id'] for book in books}
        updated_count = 0
        for book_id, goodreads_id in book_mapping.items():
            result = self.db.book_tags.update_many(
                {'goodreads_book_id': book_id},
                {'$set': {'goodreads_book_id': goodreads_id}}
            )
            if result.modified_count > 0:
                updated_count += result.modified_count
        print(f"Updated {updated_count} book_tags records with correct goodreads_book_id")

    def ingest_collection(self, collection_name: str, filename: str, unique_index: str = None):
        print(f"\nIngesting {collection_name}...")
        try:
            local_file = self.download_csv(filename)
            df = pd.read_csv(local_file)
            df = self.clean_dataframe(df, collection_name)

            records = df.to_dict('records')

            self.db[collection_name].delete_many({})

            if records:
                result = self.db[collection_name].insert_many(records)
                print(f"Inserted {len(result.inserted_ids)} documents into {collection_name}")

            if unique_index and unique_index in df.columns:
                self.db[collection_name].create_index([(unique_index, 1)], unique=True)
                print(f"Created unique index on {unique_index}")

            os.unlink(local_file)

        except Exception as e:
            print(f"Error ingesting {collection_name}: {str(e)}")
            raise

    def ingest_all(self):
        print("Starting data ingestion...")
        collections_config = [
            {
                "collection": "books",
                "filename": "books.csv",
                "unique_index": "book_id"
            },
            {
                "collection": "ratings",
                "filename": "ratings.csv",
                "unique_index": None
            },
            {
                "collection": "tags",
                "filename": "tags.csv",
                "unique_index": "tag_id"
            },
            {
                "collection": "book_tags",
                "filename": "book_tags.csv",
                "unique_index": None
            },
            {
                "collection": "to_read",
                "filename": "to_read.csv",
                "unique_index": None
            }
        ]

        for config in collections_config:
            self.ingest_collection(
                config["collection"],
                config["filename"],
                config["unique_index"]
            )

        self.fix_book_tags_mapping()

        print("\nData ingestion completed successfully")

    def close(self):
        self.client.close()


def main():
    parser = argparse.ArgumentParser(description='Ingest GoodBooks-10k data into MongoDB')
    parser.add_argument('--mongo-uri', default='mongodb://localhost:27017/goodbooks',
                        help='MongoDB connection URI')
    parser.add_argument('--db-name', default='goodbooks', help='Database name')
    parser.add_argument('--full-data', action='store_true',help='Use full dataset instead of samples')

    args = parser.parse_args()

    ingestor = DataIngestor(
        mongo_uri=args.mongo_uri,
        db_name=args.db_name,
        use_sample=not args.full_data
    )
    try:
        ingestor.ingest_all()
    finally:
        ingestor.close()

if __name__ == "__main__":
    main()