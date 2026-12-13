import os
import logging
import asyncio
from contextlib import suppress
from fastapi import HTTPException
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI
from starlette.middleware.cors import CORSMiddleware


ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env', override=False)

# MongoDB connection
import seed
from routers import (admin, analytics, auth, billing, conversations, customers, menu, orders,
                     reservations, restaurant, simulator, stream, uploads, webhooks, whatsapp, riders, feedback)


from database import db
from services import startup_checks, whatsapp_inbox, delivery_automation
startup_checks.validate_environment()
app = FastAPI(title="AI Restaurant Ordering SaaS")


@app.on_event("startup")
async def seed_demo_data():
    await startup_checks.ensure_indexes()
    if os.environ.get("APP_ENV") != "production" and os.environ.get("SEED_DEMO", "true").lower() == "true":
        from tenancy import restaurant_scope
        with restaurant_scope(seed.DEMO_RESTAURANT_ID):
            await seed.seed()
    app.state.inbox_worker = asyncio.create_task(whatsapp_inbox.run())
    app.state.delivery_worker = asyncio.create_task(delivery_automation.run())


@app.on_event("shutdown")
async def stop_inbox():
    for name in ("inbox_worker", "delivery_worker"):
        task = getattr(app.state, name, None)
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")


@api_router.get("/")
async def root():
    return {"message": "AI Restaurant Ordering SaaS API", "status": "ok"}

@api_router.get("/health")
async def health():
    try:
        await asyncio.wait_for(db.command("ping"), timeout=3)
    except Exception:
        raise HTTPException(503, "Database unavailable")
    worker = getattr(app.state, "inbox_worker", None)
    if worker is None or worker.done():
        raise HTTPException(503, "Message worker unavailable")
    delivery_worker = getattr(app.state, "delivery_worker", None)
    if delivery_worker is None or delivery_worker.done():
        raise HTTPException(503, "Delivery automation worker unavailable")
    return {"status": "healthy"}

for router in (auth.router, admin.router, billing.router, restaurant.router, menu.router, orders.router, customers.router,
               analytics.router, whatsapp.router, conversations.router, simulator.router,
               webhooks.router, stream.router, uploads.router, reservations.router, riders.router, feedback.router):
    api_router.include_router(router)

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
