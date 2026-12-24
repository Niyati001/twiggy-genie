import asyncio
import json
import os
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

import jwt
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select

from app.config import settings
from app.db import async_session_maker, engine
from app.mcp_server import current_user_id, mcp
from app.models import Base, Order, OrderStatusEnum, SecurityAuditLog
from app.routers import auth, chat, eval_token

ORDER_FLOW = [
    OrderStatusEnum.PLACED,
    OrderStatusEnum.ACCEPTED,
    OrderStatusEnum.PREPARING,
    OrderStatusEnum.OUT_FOR_DELIVERY,
    OrderStatusEnum.DELIVERED,
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Copy bundled SQLite DB to writable /tmp on Vercel cold start
    if os.getenv("VERCEL"):
        source_db = Path(__file__).resolve().parent.parent / "twiggy.db"
        target_db = Path("/tmp/twiggy.db")
        if not target_db.exists() and source_db.exists():
            shutil.copy2(source_db, target_db)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy + Genie MCP Platform", lifespan=lifespan)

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
    if request.method == "OPTIONS":
        return await call_next(request)

    if request.url.path.startswith("/mcp"):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse({"error": "Missing Bearer token"}, status_code=401)
        token = auth_header.split(" ", 1)[1].strip()
        try:
            payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
            user_id = payload.get("sub")
            if not user_id:
                raise ValueError("Missing sub claim")
        except Exception:
            return JSONResponse({"error": "Invalid or expired Bearer token"}, status_code=401)

        reset_tok = current_user_id.set(user_id)
        try:
            return await call_next(request)
        finally:
            current_user_id.reset(reset_tok)

    return await call_next(request)


# Routers
app.include_router(auth.router)
app.include_router(eval_token.router)
app.include_router(chat.router)

# Mount official MCP Streamable HTTP server at /mcp
app.mount("/mcp", mcp.streamable_http_app())


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/audit-logs")
async def get_audit_logs(limit: int = 50):
    """Feeds the Security Audit Log panel in Genie's UI."""
    async with async_session_maker() as db:
        rows = (
            await db.execute(
                select(SecurityAuditLog).order_by(SecurityAuditLog.created_at.desc()).limit(limit)
            )
        ).scalars().all()
        return [
            {
                "id": r.id,
                "user_id": r.user_id,
                "event_type": r.event_type,
                "detail": r.detail,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]


@app.get("/api/orders/{order_id}/stream")
async def stream_order_status(order_id: str, step_seconds: float = 4.0):
    """G3: SSE order-status simulator (PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED)."""
    async def event_generator():
        async with async_session_maker() as db:
            order = await db.get(Order, order_id)
            if not order:
                yield f"data: {json.dumps({'error': 'Order not found'})}\n\n"
                return

            if order.status == OrderStatusEnum.CANCELLED:
                yield f"data: {json.dumps({'order_id': order.id, 'status': 'CANCELLED'})}\n\n"
                return

            start_idx = ORDER_FLOW.index(order.status) if order.status in ORDER_FLOW else 0
            for idx in range(start_idx, len(ORDER_FLOW)):
                await db.refresh(order)
                if order.status == OrderStatusEnum.CANCELLED:
                    yield f"data: {json.dumps({'order_id': order.id, 'status': 'CANCELLED'})}\n\n"
                    return
                new_status = ORDER_FLOW[idx]
                order.status = new_status
                await db.commit()
                yield f"data: {json.dumps({'order_id': order.id, 'status': new_status.value, 'eta_mins': order.eta_mins})}\n\n"
                if idx < len(ORDER_FLOW) - 1:
                    await asyncio.sleep(step_seconds)

    return StreamingResponse(event_generator(), media_type="text/event-stream")