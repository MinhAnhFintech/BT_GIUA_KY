from collections.abc import Sequence
from typing import Any, Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """CRUD dùng chung. Repository chỉ làm việc với DB, không chứa logic nghiệp vụ.

    Repository không tự commit: Service quyết định ranh giới transaction.
    """

    model: type[ModelT]

    def __init__(self, db: Session):
        self.db = db

    def get(self, id_: Any) -> ModelT | None:
        return self.db.get(self.model, id_)

    def get_by(self, **filters: Any) -> ModelT | None:
        return self.db.scalars(select(self.model).filter_by(**filters)).first()

    def list(self, *, offset: int = 0, limit: int = 100, **filters: Any) -> Sequence[ModelT]:
        stmt = select(self.model).filter_by(**filters).offset(offset).limit(limit)
        return self.db.scalars(stmt).all()

    def create(self, **data: Any) -> ModelT:
        obj = self.model(**data)
        self.db.add(obj)
        self.db.flush()
        return obj

    def update(self, obj: ModelT, **data: Any) -> ModelT:
        for key, value in data.items():
            setattr(obj, key, value)
        self.db.flush()
        return obj

    def delete(self, obj: ModelT) -> None:
        self.db.delete(obj)
        self.db.flush()
