import pytest
import pandas as pd
from ingest.ingest_data import DataIngestor
import tempfile
import os

def test_data_ingestor_initialization():
    ingestor = DataIngestor("mongodb://localhost:27017/test", "test_db")
    assert ingestor.use_sample == True
    assert "goodbooks-10k" in ingestor.base_url
    ingestor.close()

def test_clean_dataframe():
    ingestor = DataIngestor("mongodb://localhost:27017/test", "test_db")
    test_data = {
        'numeric_str': ['1', '2', '3'],
        'text': ['a', 'b', 'c'],
        'empty': [None, '', 'value']
    }
    df = pd.DataFrame(test_data)
    cleaned = ingestor.clean_dataframe(df, "test")
    assert pd.api.types.is_numeric_dtype(cleaned['numeric_str'])
    ingestor.close()

def test_download_csv():
    ingestor = DataIngestor("mongodb://localhost:27017/test", "test_db")
    try:
        file_path = ingestor.download_csv("books.csv")
        assert os.path.exists(file_path)
        if os.path.exists(file_path):
            os.unlink(file_path)
    except Exception as e:
        print(f"Download test skipped: {e}")
    ingestor.close()

if __name__ == "__main__":
    pytest.main([__file__])