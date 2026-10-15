"""Trash preserves stored OCR/claims and remains separate from the PDF catalogue."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import BackgroundTasks, HTTPException

from app.api import documents as api
from app.models import CompanyDocument, ExtractionStatus
from tests.test_documents import _extraction


@pytest.fixture
def stored(monkeypatch):
    raw = _extraction([{"key": "net_profit_loss_after_tax", "current": 10}])
    raw["_mining_claim"] = "another-worker-token"
    doc = CompanyDocument(id=7, stock_id=1, category="FINANCIAL_STATEMENT", title="BCTC",
                          url="https://example.test/report.pdf", year=2025, quarter=0,
                          consolidated=True, status=ExtractionStatus.PROCESSING, extracted_data=raw)
    db = Mock()
    db.scalar.return_value = doc
    stock = SimpleNamespace(id=1, ticker="FPT", company_type="CT")
    monkeypatch.setattr(api, "StockAnalysisService", lambda db: SimpleNamespace(get_stock=lambda t: stock))
    monkeypatch.setattr(api, "InsightRepository", lambda db: SimpleNamespace(
        list_documents=lambda sid: [doc], get_document=lambda did: doc))
    monkeypatch.setattr(api, "figures_for", lambda *args: None)
    return db, doc


def test_trash_restore_is_idempotent_and_preserves_ocr_and_active_claim(stored):
    db, doc = stored
    before = deepcopy(doc.extracted_data)
    api.trash_analysis("FPT", doc.id, db)
    stamp = doc.analysis_deleted_at
    assert stamp is not None and stamp.tzinfo is not None
    api.trash_analysis("FPT", doc.id, db)
    assert doc.analysis_deleted_at == stamp
    statement = db.scalar.call_args.args[0]
    assert "FOR UPDATE" in str(statement) and "stock_id" in str(statement)
    api.restore_analysis("FPT", doc.id, db)
    api.restore_analysis("FPT", doc.id, db)
    assert doc.analysis_deleted_at is None
    assert doc.extracted_data == before and doc.status == ExtractionStatus.PROCESSING
    assert db.commit.call_count == 4


def test_listing_moves_only_the_analysis_and_restores_without_mining(stored, monkeypatch):
    db, doc = stored
    before = api.documents("FPT", None, db).data
    assert len(before.analyses) == 1 and not before.trashed_analyses
    api.trash_analysis("FPT", doc.id, db)
    # No fallback calculation or OCR is needed for a trashed card.
    with monkeypatch.context() as m:
        m.setattr(api, "for_response", lambda *a, **k: pytest.fail("trashed analysis must not be rendered"))
        hidden = api.documents("FPT", None, db).data
    assert hidden.analyses == [] and hidden.analysis_errors == []
    assert [d.id for d in hidden.trashed_analyses] == [doc.id]
    assert hidden.items[0].id == doc.id and hidden.items[0].analysis_deleted_at
    assert hidden.counts == before.counts
    api.restore_analysis("FPT", doc.id, db)
    after = api.documents("FPT", None, db).data
    assert after.analyses[0].income_statement == before.analyses[0].income_statement
    assert after.trashed_analyses == []


def test_mine_of_trashed_result_does_not_queue_ocr(stored):
    db, doc = stored
    api.trash_analysis("FPT", doc.id, db)
    background = BackgroundTasks()
    with pytest.raises(HTTPException) as e:
        api.mine_document("FPT", doc.id, background, db)
    assert e.value.status_code == 409 and background.tasks == []


@pytest.mark.parametrize("deleted", [True, False])
def test_missing_or_wrong_stock_document_cannot_be_changed(stored, deleted):
    db, doc = stored
    db.scalar.return_value = None  # SQL query scopes both document id and ticker's stock id
    with pytest.raises(HTTPException) as e:
        api._set_analysis_deleted("FPT", doc.id, deleted, db)
    assert e.value.status_code == 404
    db.commit.assert_not_called()


@pytest.mark.parametrize("category,raw", [("FINANCIAL_STATEMENT", None), ("ANNUAL_REPORT", {"audit": {}})])
def test_unanalysed_or_non_financial_catalogue_entry_cannot_be_trashed(stored, category, raw):
    db, doc = stored
    doc.category, doc.extracted_data = category, raw
    with pytest.raises(HTTPException) as e:
        api.trash_analysis("FPT", doc.id, db)
    assert e.value.status_code == 422
    db.commit.assert_not_called()
