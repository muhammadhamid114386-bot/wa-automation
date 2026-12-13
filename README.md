# WhatsApp restaurant ordering

React dashboard, FastAPI backend, MongoDB and a persistent Baileys gateway. Restaurants can manage chat and staff orders, menus, reservations, riders, delivery feedback and sales. Admin manages restaurant accounts, billing and AI keys.

See [the pilot deployment plan](deploy/README.md) for hosting, database separation, QR pairing and backups. The production stack uses a single server. An active cloud account and a reachable hostname are required for a public deployment.

For an existing Windows workspace with dependencies under D:\Codex use Start-Project.bat. Local environment files, sessions, test reports and databases are intentionally excluded. New development setups need a backend .env with MONGO_URL, DB_NAME, JWT_SECRET and WHATSAPP_GATEWAY_SECRET, plus a gateway .env with the same gateway secret. Set ADMIN_PASSWORD and SUPER_ADMIN_PASSWORD before first demo seed or use the interactive bootstrap on an empty non-demo instance.

The isolated regression tests require a separate MongoDB on 127.0.0.1 port 27019. From backend run python -m pytest tests with MONGO_URL pointing to that database, DB_NAME set to a throwaway name and TENANT_DATABASES=shared. The tenant tests exercise separate databases explicitly. Never run legacy live-login tests on real accounts.
