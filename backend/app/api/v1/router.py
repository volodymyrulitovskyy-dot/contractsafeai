"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.endpoints import auth, contracts, documents, search, reviews, enterprise

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(auth.router)
api_router.include_router(contracts.router)
api_router.include_router(documents.router)
api_router.include_router(search.router)
api_router.include_router(reviews.router)
api_router.include_router(enterprise.router)
