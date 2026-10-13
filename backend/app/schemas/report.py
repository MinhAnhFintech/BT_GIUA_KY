"""Request / response cho /reports (xuất báo cáo PDF bất đồng bộ - Giai đoạn 6)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Section = Literal["summary", "technical", "fundamental", "ai", "documents"]


class ReportRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=10, examples=["FPT"])
    sections: list[Section] | None = Field(None, description="Mục cần đưa vào báo cáo; bỏ trống = tất cả")
    price_period: Literal["6M", "1Y", "2Y"] = Field("1Y", description="Khung thời gian biểu đồ giá")


class ReportTaskOut(BaseModel):
    task_id: uuid.UUID
    ticker: str
    status: Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]
    options: dict | None = None
    download_url: str | None = Field(None, description="Có khi status = COMPLETED")
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
