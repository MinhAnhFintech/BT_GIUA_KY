"""SYNTHETIC demo data goes through the real pipeline but is always labelled."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import FundamentalValue, PriceBar, SourceFetch


def test_demo_refresh_labels_every_record_synthetic(tmp_path, monkeypatch):
    from backend.app.data import store
    from backend.app.data.demo import DemoFundamentalsProvider, DemoNewsProvider, DemoPriceProvider
    from backend.app.data.updater import DataUpdater
    from backend.app.db.session import initialize_database
    from backend.app.jobs.ingest import run_refresh

    engine = initialize_database(tmp_path / "demo.sqlite3")
    monkeypatch.setattr(store, "engine", engine)
    updater = DataUpdater()
    updater.price_provider = DemoPriceProvider()
    updater.fundamentals_provider = DemoFundamentalsProvider()
    updater.news_provider = DemoNewsProvider()
    out = run_refresh(engine, updater, ["DMA", "DMF"], date(2026, 10, 10))
    assert out["status"] == "completed"
    for result in out["symbols"]:
        assert all(v == "OK" for v in result["stages"].values()), result["stages"]
    with Session(engine) as session:
        sources = set(session.scalars(select(PriceBar.source)).all())
        sources |= set(session.scalars(select(FundamentalValue.source)).all())
        sources |= set(session.scalars(select(SourceFetch.source)).all())
        assert sources == {"SYNTHETIC/demo"}
        assert session.scalar(select(PriceBar.id).limit(1)) is not None


def test_demo_prices_are_deterministic():
    from backend.app.data.demo import DemoPriceProvider

    a = DemoPriceProvider().prices("DMA", date(2026, 1, 1), date(2026, 3, 1)).records
    b = DemoPriceProvider().prices("DMA", date(2026, 1, 1), date(2026, 3, 1)).records
    assert a == b and len(a) > 30
