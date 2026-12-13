"""Copy one offline shared database to an empty platform and tenant databases."""
import asyncio
import re
import sys
from database import control_db
from tenancy import RoutedDatabase, TENANT_COLLECTIONS, tenant_db


async def migrate(source, destination):
    platform = RoutedDatabase(destination)
    ids = await source.restaurants.distinct("id")
    if not ids or not await source.users.find_one({"role": "SUPER_ADMIN"}):
        raise RuntimeError("Source must include restaurants and a platform admin")
    targets = {rid: tenant_db(platform, rid) for rid in ids}
    if len({destination.name, *(t.name for t in targets.values())}) != len(ids) + 1:
        raise RuntimeError("Destination database names overlap")
    for target in [destination, *targets.values()]:
        if await target.list_collection_names():
            raise RuntimeError("Destination must be empty. Use a fresh DB_NAME.")
    counts = {}
    for name in await source.list_collection_names():
        if name.startswith("system."):
            continue
        async for doc in source[name].find({}):
            target = destination
            if name in TENANT_COLLECTIONS:
                rid = doc["id"].partition(":")[2] if name == "counters" else doc.get("restaurant_id")
                if rid not in targets:
                    raise RuntimeError(f"Unassigned record in {name}. Review source and restart with a fresh destination.")
                target = targets[rid]
            await target[name].insert_one(doc)
            key = (target.name, name)
            counts[key] = counts.get(key, 0) + 1
    for (dbname, name), expected in counts.items():
        if await source.client[dbname][name].count_documents({}) != expected:
            raise RuntimeError("Count mismatch. Keep the original database active.")
    print(f"Verified {sum(counts.values())} documents across {len(ids)} restaurants.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch("[a-zA-Z0-9_-]+", sys.argv[1]):
        raise SystemExit("Use python migrate_tenants.py SOURCE_DB with DB_NAME set to a fresh target")
    asyncio.run(migrate(control_db.client[sys.argv[1]], control_db))
