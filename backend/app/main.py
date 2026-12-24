import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

# Adjust these imports if your module/function names differ slightly
from app.auth import verify_jwt_token
from app.database import Base, async_session, engine
from app.mcp_server import mcp
from app.models import Restaurant
from app.routers import audit, chat, eval_token, orders
from app.seed import seed_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Ensure tables exist and auto-seed on cold start (for serverless SQLite /tmp)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_session() as session:
        count = await session.scalar(select(func.count()).select_from(Restaurant))
        if not count:
            await seed_database(session)

    # 2. Run MCP StreamableHTTP session manager
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie API", lifespan=lifespan)

# CORS: read explicit origins from env + allow all twiggy-genie Vercel deployments
origins = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=r"https://twiggy-genie.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def mcp_auth_middleware(request: Request, call_next):
    # Allow CORS preflight requests through untouched
    if request.method == "OPTIONS":
        return await call_next(request)

    if request.url.path.startswith("/mcp"):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(
                status_code=401,
                content={"error": "Missing Bearer token"},
            )
        token = auth_header.split(" ", 1)[1].strip()
        try:
            verify_jwt_token(token)
        except Exception:
            return JSONResponse(
                status_code=401,
                content={"error": "Invalid or expired Bearer token"},
            )

    return await call_next(request)


# Health check endpoint
@app.get("/")
async def root():
    return {"status": "ok", "service": "twiggy-genie-backend"}


# Register API routers
app.include_router(chat.router)
app.include_router(eval_token.router)
app.include_router(orders.router)
app.include_router(audit.router)

# Mount stateless MCP server at /mcp/ (requires streamable_http_path="/" in FastMCP)
app.mount("/mcp", mcp.streamable_http_app())