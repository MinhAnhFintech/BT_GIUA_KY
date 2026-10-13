from fastapi import APIRouter

from app.api import documents, health, reports, stocks, sync

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(stocks.router)
api_router.include_router(sync.router)
api_router.include_router(documents.router)
api_router.include_router(reports.router)
