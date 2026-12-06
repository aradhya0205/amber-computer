import os
import sys
import tempfile
from pathlib import Path

# Isolate test data BEFORE amber.config is imported.
_TMP = tempfile.mkdtemp(prefix="amber_test_")
os.environ["AMBER_DATA_DIR"] = _TMP
os.environ["AMBER_LLM_PROVIDER"] = "none"

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from amber.documents.extract import ExtractedDocument, Page  # noqa: E402

SAMPLE = ROOT / "sample_data"


@pytest.fixture(scope="session", autouse=True)
def demo_files():
    if not (SAMPLE / "demo_project.json").exists():
        import runpy
        runpy.run_path(str(ROOT / "scripts" / "generate_sample_data.py"), run_name="__main__")
    return SAMPLE


def doc_from_text(name: str, pages: list[str], tables: list[list[list[list[str]]]] | None = None) -> ExtractedDocument:
    """Build an ExtractedDocument directly from text (unit tests)."""
    tables = tables or [[] for _ in pages]
    return ExtractedDocument(name, "txt", [Page(page=i + 1, text=t, tables=tables[i] if i < len(tables) else [])
                                            for i, t in enumerate(pages)])


@pytest.fixture
def make_doc():
    return doc_from_text
