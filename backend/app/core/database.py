from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

engine = create_engine(
    settings.DATABASE_URL,
    echo=settings.DB_ECHO,
    pool_pre_ping=True,
    # Docker/Postgres chết giữa chừng: báo lỗi sau 10 giây thay vì treo vô hạn
    connect_args={"connect_timeout": 10},
    pool_size=10,
    max_overflow=20,
)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: mở một session cho mỗi request và luôn đóng lại sau đó."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
