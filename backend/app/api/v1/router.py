from fastapi import APIRouter

from app.api.v1 import (
    academic,
    admin,
    auth,
    books,
    community,
    coverage,
    health,
    jobs,
    planner,
    playlists,
    resources,
    syllabi,
    transcripts,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(academic.router)
api_router.include_router(admin.router)
api_router.include_router(syllabi.router)
api_router.include_router(jobs.router)
api_router.include_router(resources.router)
api_router.include_router(playlists.router)
api_router.include_router(planner.router)
api_router.include_router(community.router)
api_router.include_router(books.router)
api_router.include_router(transcripts.router)
api_router.include_router(coverage.router)
