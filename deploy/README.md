# Hosting and launch plan

## Free pilot

Use one [Oracle Always Free A1](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) Ubuntu VM in the home region. Choose only resources marked Always Free, up to 2 OCPUs and 12 GB RAM total within the current allowance. Choose a 50 GB boot disk within the free allocation. Check the cost estimate, avoid paid upgrades and trial-only resources. Verification can require a payment card. Capacity varies and idle instances may be reclaimed. AI and official Meta messaging quotas are separate. No free uptime guarantee.

[Supabase Free](https://supabase.com/pricing) allows two active projects, a 500 MB database per project and inactivity pauses. Postgres would require rewriting this Mongo application. [Render Free](https://render.com/docs/free) sleeps and has ephemeral storage. A persistent VM fits QR pairing better.

## Launch on a new server

1. Provision Ubuntu ARM64 with a public IPv4 and SSH key. Permit TCP 80 and 443 through cloud and host firewalls. Restrict SSH to your IP. Do not expose Mongo, backend or gateway ports. Install [Docker Engine with Compose](https://docs.docker.com/engine/install/ubuntu/) and Git. Use an account with Docker access.
2. Use your DNS name or a free [sslip.io](https://sslip.io/) address. Replace 203-0-113-10 below with the actual public IP using dashes. Shared DNS and certificate rate limits apply. A changed IP changes this hostname.
3. On the new VM only, run

```sh
git clone https://github.com/muhammadhamid114386-bot/wa-automation.git
cd wa-automation/deploy
sh init.sh orders.203-0-113-10.sslip.io
docker compose config --quiet
docker compose build
docker compose up -d --wait --wait-timeout 240
docker compose exec backend python bootstrap_admin.py
docker compose ps
```

4. Verify HTTPS /api/health, open /login, create a restaurant and set its AI key. Sign in as its owner, change password, select the matching model, test the key, add menu items and run a simulator order.
5. In WhatsApp > Baileys QR > Connect, display the QR on a second screen. On the restaurant phone use WhatsApp > Linked devices > Link a device. Confirm the number. Have a consenting tester send a message. Verify one reply, order confirmation, dashboard update, dispatch and feedback. Repeat with another restaurant. Restart the gateway and verify both sessions reconnect. Never share QR images.

## Architecture

Caddy serves React and proxies /api to a single FastAPI instance. The browser never calls a local gateway. The backend calls gateway:3001 inside Compose. The gateway forwards authenticated messages to backend:8001. Public access to that callback is blocked. The wa_sessions volume retains credentials per restaurant. Keep a single writer. Invalid or logged-out sessions need re-pairing. [Baileys](https://github.com/WhiskeySockets/Baileys) is unofficial and can break when WhatsApp changes. Use official Meta for business-critical traffic.

The platform DB holds login accounts, restaurant directory and profile settings, billing, audits, public images and WhatsApp routing credentials. Per-restaurant databases hold orders, counters, feedback, chats, menus, customers, riders, reservations, AI settings, sync jobs and WhatsApp queues. Names derive from platform DB name and immutable restaurant ID. The authenticated user determines the tenant. Unscoped operational access fails closed. Admin reports read each DB explicitly. These are separate databases on one Mongo server with shared disk and a shared backend credential. The initial Compose stack uses a Mongo administrator credential. Narrow its privileges and encrypt stored integration secrets before scaling.

## Import and rollback

Start with an empty pilot. Keep local demos private. For an optional existing shared data import, freeze writes, back up all databases and restore a copy as legacy_source on an isolated new Mongo volume. Choose a fresh DB_NAME and run before first backend startup

```sh
docker compose up -d mongo
docker compose run --rm --no-deps backend python migrate_tenants.py legacy_source
docker compose up -d --wait
```

The migration preserves the source, copies IDs, verifies counts and rejects nonempty targets or unassigned records. After a failure fix the source copy and use fresh destination names. Keep DB_NAME stable after migration. Do not bootstrap an admin after importing accounts. Verify totals, login, orders and keys. Change old demo passwords before exposure. For rollback freeze writes and reconcile new orders before restoring the prior app and database together.

## Operations and expansion

Schedule daily encrypted off-server backups. Stop writers for a consistent mongodump of all databases. Protect deployment settings and gateway volume as secrets. Restore to a disposable private environment and test reads. Never start two gateways with the same credentials. Never remove persistent volumes on redeploy.

Monitor disk, memory, API and gateway health, queue age, retries, review-required records, photo storage, AI spend and backup age. Start with one test tenant then two pilot restaurants. Load-test before onboarding more. Current workers scan tenants serially. At growing queue latency move to a durable partitioned queue, per-chat serialization, shared SSE pub/sub, managed backups and one gateway owner per session. Move to a paid host when idle reclamation or downtime is unacceptable.

## Official Meta setup, per restaurant
1. Choose Meta Cloud API in WhatsApp settings. Save App ID, App Secret, a suitable production access token, Phone Number ID, WABA ID and a random verification token. App Secret is required to authenticate signed callbacks.
2. Click Verify & connect. Successful credential lookup alone is NOT end-to-end delivery verification.
3. Set the Meta callback to https://APP_DOMAIN/api/webhooks/whatsapp/meta using the saved verification token, subscribe to messages, and subscribe the app to the restaurant's WABA.
4. Finish Meta's applicable business/number registration, app access, token permissions and billing configuration. Confirm app/token access for every customer business; a development test number is not a production rollout.
5. A consenting tester must send a real customer message; confirm inbox receipt, AI reply on the phone, delivery status, order creation/amendment/cancellation and dashboard changes.
6. Test invalid/revoked tokens, duplicate callbacks, pause/resume, API/network failure and reconnect/restart.

Free-text sending only is implemented. Approved template sending outside the customer service window, interactive/media inbound handling and automated onboarding are not implemented. Do not advertise them as supported.

## Operations and review
- The signed webhook persists text messages before acknowledging; Meta retries reuse a deterministic inbox ID.
- Pending work survives restart. Interrupted/failed work becomes review_required; automatic replay is deliberately disabled because an order could already have been changed.
- WhatsApp diagnostics show pending/review counts and failed sends. Inspect the conversation and orders, reply manually after connection repair, then mark the inbox record reviewed through an operator DB workflow. A dedicated review/replay UI remains to be built.
- API acceptance and delivery receipts are stored separately. Provider error codes are retained, never access tokens/error bodies.
- Queue processing is serial and needs load testing. Text from expired/suspended subscriptions does not invoke AI.
- Order writes/customer aggregates use separate database updates: crash recovery and aggregate reconciliation need an operational procedure before a broad rollout.
- New uploads use Mongo in Compose. Legacy image paths require the original integration.
- Keep database disk/backups restricted: tenant credentials are currently stored in MongoDB without application-level encryption.
- Monitor health, disk space, queue age, review_required and failed delivery events. Do not log authorization headers or SSE token query strings.

References:
- https://whatsapp.github.io/WhatsApp-Nodejs-SDK/api-reference/webhooks/start/
- https://www.postman.com/meta/whatsapp-business-platform/folder/o48mro7/messages
- https://caddyserver.com/docs/caddyfile/directives/reverse_proxy
