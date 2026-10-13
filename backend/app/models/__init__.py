# Import tất cả model để Base.metadata (và Alembic autogenerate) nhận diện đủ các bảng
from app.models.annual_report import AnnualReport, ExtractionStatus
from app.models.base import Base
from app.models.company_document import CompanyDocument
from app.models.financial_ratio import FinancialRatio
from app.models.report_task import ReportTask, TaskStatus
from app.models.stock import Stock
from app.models.stock_news import SentimentLabel, StockNews
from app.models.stock_price import StockPrice

__all__ = [
    "AnnualReport",
    "Base",
    "CompanyDocument",
    "ExtractionStatus",
    "FinancialRatio",
    "ReportTask",
    "SentimentLabel",
    "Stock",
    "StockNews",
    "StockPrice",
    "TaskStatus",
]
