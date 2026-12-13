import asyncio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from auth import authenticate_token, require_password_changed
from events import ADMIN_CHANNEL, bus

router = APIRouter(tags=["stream"])

@router.get("/stream")
async def stream(request: Request, token: str = ""):
    user = await authenticate_token(token)
    require_password_changed(user)
    channel = ADMIN_CHANNEL if user.get("role") == "SUPER_ADMIN" else user.get("restaurant_id")
    if not channel:
        raise HTTPException(status_code=403, detail="No workspace associated with this account")

    async def events():
        queue = await bus.subscribe(channel)
        try:
            yield "event: ready\ndata: connected\n\n"
            while not await request.is_disconnected():
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=2)
                except asyncio.TimeoutError:
                    message = None
                # Revalidate persisted state before delivery, including idle streams.
                try:
                    current = await authenticate_token(token)
                    require_password_changed(current)
                except HTTPException:
                    yield "event: session_revoked\ndata: {}\n\n"
                    break
                yield f"data: {message}\n\n" if message else ": heartbeat\n\n"
        finally:
            bus.unsubscribe(channel, queue)
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
