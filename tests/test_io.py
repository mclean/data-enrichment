import os
import tempfile
import pandas as pd
from src.utils.io import read_input_file, write_enriched_file

def test_read_csv():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
        f.write("Name,Email\nAlice,alice@example.com\n")
        path = f.name
    try:
        df = read_input_file(path)
        assert len(df) == 1
        assert "Name" in df.columns
    finally:
        os.unlink(path)

def test_read_xlsx():
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        df = pd.DataFrame({"Name": ["Bob"], "Phone": ["555-1234"]})
        df.to_excel(path, index=False)
        result = read_input_file(path)
        assert len(result) == 1
        assert "Phone" in result.columns
    finally:
        os.unlink(path)

def test_write_enriched_csv():
    df = pd.DataFrame({"Name": ["Alice"], "enriched_email": ["alice@example.com"]})
    with tempfile.TemporaryDirectory() as tmpdir:
        outpath = os.path.join(tmpdir, "enriched_test.csv")
        write_enriched_file(df, outpath)
        assert os.path.exists(outpath)
        result = pd.read_csv(outpath)
        assert len(result) == 1
