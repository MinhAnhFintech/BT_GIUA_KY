from typing import Generic, TypeVar

from pydantic import BaseModel

DataT = TypeVar("DataT")


class StandardResponse(BaseModel, Generic[DataT]):
    """Khuôn phản hồi chung cho mọi endpoint: {success, message, data}."""

    success: bool = True
    message: str = "OK"
    data: DataT | None = None


class HealthStatus(BaseModel):
    api: str
    database: str
    tables: list[str]
