from pathlib import Path

import pandas as pd
import pytest

from ytanalytics import analysis as A
from ytanalytics.importers import read_table

ROOT = Path(__file__).resolve().parents[1]
AS_OF = pd.Timestamp("2025-12-20 12:00", tz="UTC")


@pytest.fixture(scope="session")
def public_raw():
    f = ROOT / "data" / "sample_channel.csv"
    return read_table(f.read_bytes(), f.name)


@pytest.fixture(scope="session")
def studio_raw():
    f = ROOT / "data" / "sample_studio_export.csv"
    return read_table(f.read_bytes(), f.name)


@pytest.fixture(scope="session")
def public(public_raw):
    return A.enrich(public_raw, AS_OF)


@pytest.fixture(scope="session")
def studio(studio_raw):
    return A.enrich(studio_raw, AS_OF)


@pytest.fixture
def tmp_store(tmp_path):
    from ytanalytics.store import Store
    return Store(f"sqlite:///{tmp_path / 'test.db'}")
