"""Create the first platform administrator interactively on a new deployment."""
import asyncio
from getpass import getpass
from auth import hash_password, validate_password, validate_username
from database import db, new_id, now_iso


async def bootstrap():
    if await db.users.find_one({"role": "SUPER_ADMIN"}):
        raise SystemExit("An administrator already exists. No changes made.")
    email = input("Admin email: ").strip().lower()
    username = validate_username(input("Admin username: "))
    if "@" not in email or await db.users.find_one({"$or": [{"username": username}, {"email": email}]}):
        raise SystemExit("Invalid or duplicate login.")
    password = validate_password(getpass("New password (at least 12 characters): "))
    if len(password) < 12 or password != getpass("Repeat password: "):
        raise SystemExit("Passwords must match and be at least 12 characters.")
    await db.users.insert_one({"_id": "initial-platform-admin", "id": new_id(), "email": email,
        "username": username, "name": "Platform Admin", "role": "SUPER_ADMIN", "restaurant_id": None,
        "token_version": 0, "must_change_password": False, "created_at": now_iso(),
        "password_hash": hash_password(password)})
    print("Administrator created.")


if __name__ == "__main__":
    asyncio.run(bootstrap())
