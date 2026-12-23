import io
import zipfile

import pandas as pd
import pytest

from ytanalytics.importers import read_table
from ytanalytics.schema import DataError

STUDIO = """Content,Video title,Video publish time,Duration,Views,Watch time (hours),Subscribers,Average view duration,Average percentage viewed (%),Impressions,Impressions click-through rate (%)
Total,,,,3000,100.5,,,,,
abc,First video,"Mar 3, 2024",600,1000,50.2,5,0:04:30,45.0,20000,5.0
def,Second video,"Apr 10, 2024",45,2000,50.3,3,0:00:40,88.9,30000,6.67
"""


def test_studio_export_csv():
    df = read_table(STUDIO.encode(), "Table data.csv")
    assert list(df["video_id"]) == ["abc", "def"]  # the Total row is dropped
    assert df["views"].sum() == 3000
    assert df.loc[0, "avg_view_duration_s"] == 270
    assert df.loc[0, "avg_pct_viewed"] == pytest.approx(0.45)
    assert df.loc[1, "ctr"] == pytest.approx(0.0667)
    assert df["source"].iloc[0] == "studio_export"
    assert df["likes"].isna().all()  # not in this export: left empty


def test_studio_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Content 2024-01-01_2024-12-31/Table data.csv", STUDIO)
        z.writestr("Content 2024-01-01_2024-12-31/Chart data.csv", "Date,Views\n")
    assert len(read_table(buf.getvalue(), "export.zip")) == 2
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("other.csv", "a\n1\n")
    with pytest.raises(DataError, match="Table data"):
        read_table(empty.getvalue(), "export.zip")


def test_generic_csv_and_validation():
    csv = "video_id,title,published_at,views,likes,tags\nx1,A,2025-01-01T10:00:00Z,100,5,sql|python\nx1,A,2025-01-01T10:00:00Z,120,6,sql\nx2,B,bad-date,50,1,\n"
    df = read_table(csv.encode(), "videos.csv")
    assert list(df["video_id"]) == ["x1"]  # duplicate id keeps the last row; bad date dropped
    assert df.loc[0, "views"] == 120 and df.loc[0, "tags"] == ["sql"]
    with pytest.raises(DataError, match="missing"):
        read_table(b"id,count\n1,2\n", "x.csv")
    with pytest.raises(DataError):
        read_table(b"hello", "notes.txt")
    with pytest.raises(DataError, match="negative"):
        read_table(b"video_id,published_at,views\na,2025-01-01,-5\n", "x.csv")


def test_excel_upload():
    buf = io.BytesIO()
    pd.DataFrame({"video_id": ["a"], "published_at": ["2025-02-01"], "views": [10]}).to_excel(buf, index=False)
    assert read_table(buf.getvalue(), "v.xlsx")["views"].iloc[0] == 10
