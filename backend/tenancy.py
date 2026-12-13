"""One platform database and separate operational databases on the same Mongo server."""
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256

_current = ContextVar("restaurant_id", default=None)
TENANT_COLLECTIONS = frozenset({
    "orders", "riders", "customers", "conversations", "messages", "reservations",
    "menu_items", "menu_categories", "ai_settings", "google_sheet_connections",
    "google_sync_jobs", "counters", "whatsapp_inbox", "whatsapp_delivery_events",
    "whatsapp_outbound",
})


def tenant_db(platform, rid):
    if not isinstance(platform, RoutedDatabase):
        return platform
    if not isinstance(rid, str) or not rid:
        raise RuntimeError("Missing restaurant scope")
    suffix = sha256(f"{platform.control.name}:{rid}".encode()).hexdigest()[:40]
    return platform.control.client[f"restaurant_{suffix}"]


@contextmanager
def restaurant_scope(rid):
    token = _current.set(rid)
    try:
        yield
    finally:
        _current.reset(token)


class RoutedDatabase:
    def __init__(self, control):
        self.control = control

    def __getattr__(self, name):
        if name in TENANT_COLLECTIONS:
            return tenant_db(self, _current.get())[name]
        return getattr(self.control, name)


async def each_tenant(platform, operation):
    if not isinstance(platform, RoutedDatabase):
        return await operation()
    worked = False
    async for restaurant in platform.restaurants.find({}, {"id": 1}):
        with restaurant_scope(restaurant["id"]):
            result = await operation()
            worked = worked or bool(result)
    return worked
