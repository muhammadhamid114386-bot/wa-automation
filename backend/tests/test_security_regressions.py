"""Uses a dedicated local MongoDB instance; never touches application data."""
import asyncio
import os
import uuid
from datetime import timedelta
import jwt
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
from starlette.requests import Request
import auth
import seed
from routers import auth as routes, stream, billing
from services import subscription_service as subs


@pytest_asyncio.fixture
async def isolated(monkeypatch):
    client = AsyncIOMotorClient('mongodb://127.0.0.1:27019', serverSelectionTimeoutMS=3000)
    name = 'security_regression_' + uuid.uuid4().hex
    db = client[name]
    for module in (auth, seed, routes, subs, billing):
        monkeypatch.setattr(module, 'db', db)
    monkeypatch.setenv('JWT_SECRET', 'isolated-regression-secret-at-least-32-bytes')
    yield db
    assert name.startswith('security_regression_')
    await client.drop_database(name)
    client.close()


async def account(db, **changes):
    user = {'id': 'u', 'email': 'test@example.com', 'role': 'RESTAURANT_ADMIN', 'restaurant_id': 'r', 'password_hash': auth.hash_password('Password123'), 'token_version': 0, **changes}
    await db.users.insert_one(user.copy())
    return user, auth.create_access_token('u', user['email'])


def request(path='/api/stream', token=''):
    async def receive():
        return {'type': 'http.request', 'body': b'', 'more_body': False}
    return Request({'type': 'http', 'method': 'GET', 'path': path, 'headers': [(b'authorization', f'Bearer {token}'.encode())]}, receive)


async def test_concurrent_rotations(isolated):
    _, token = await account(isolated)
    versions = await asyncio.gather(*(auth.rotate_credentials('u', {}) for _ in range(20)))
    assert sorted(versions) == list(range(1, 21))
    with pytest.raises(HTTPException) as exc:
        await auth.authenticate_token(token)
    assert exc.value.status_code == 401


@pytest.mark.parametrize('kind', ['revoked', 'wrong_type', 'expired'])
async def test_sse_rejects_invalid_sessions(isolated, kind):
    _, token = await account(isolated)
    if kind == 'revoked':
        await auth.rotate_credentials('u', {})
    else:
        payload = jwt.decode(token, os.environ['JWT_SECRET'], algorithms=['HS256'])
        payload.update({'type': 'refresh'} if kind == 'wrong_type' else {'exp': 1})
        token = jwt.encode(payload, os.environ['JWT_SECRET'], algorithm='HS256')
    with pytest.raises(HTTPException) as exc:
        await stream.stream(request(), token)
    assert exc.value.status_code == 401


async def test_open_stream_revocation(isolated):
    _, token = await account(isolated)
    response = await stream.stream(request(), token)
    iterator = response.body_iterator
    assert 'ready' in await anext(iterator)
    await auth.rotate_credentials('u', {})
    await stream.bus.publish('r', 'private', {'secret': 'must not arrive'})
    event = await anext(iterator)
    assert 'session_revoked' in event and 'secret' not in event
    await iterator.aclose()
    assert 'r' not in stream.bus._subscribers


@pytest.mark.parametrize('role', ['SUPER_ADMIN', 'RESTAURANT_ADMIN'])
async def test_forced_change_gate_and_recovery(isolated, role):
    user, token = await account(isolated, role=role, must_change_password=True)
    for path in ['/api/restaurant', '/api/admin/settings', '/api/billing']:
        with pytest.raises(HTTPException) as exc:
            await auth.get_current_user(request(path, token))
        assert exc.value.status_code == 403
    with pytest.raises(HTTPException):
        await stream.stream(request(), token)
    for path in ['/api/auth/me', '/api/auth/change-password', '/api/auth/logout']:
        assert (await auth.get_current_user(request(path, token)))['id'] == 'u'
    result = await routes.change_password(routes.ChangePasswordBody(current_password='Password123', new_password='NewPassword456'), user)
    assert not (await auth.authenticate_token(result['access_token']))['must_change_password']
    with pytest.raises(HTTPException):
        await auth.authenticate_token(token)


async def test_logout_revokes_all_devices(isolated):
    user, token = await account(isolated)
    await routes.logout(user)
    with pytest.raises(HTTPException):
        await auth.authenticate_token(token)


async def test_seed_preserves_credentials_and_does_not_recreate(isolated):
    await seed.seed()
    for user in await isolated.users.find({}).to_list(10):
        await auth.rotate_credentials(user['id'], {'email': user['id'] + '@changed.test', 'username': user['id'], 'password_hash': 'changed-hash'})
    before = await isolated.users.find({}).sort('id').to_list(10)
    await seed.seed()
    assert await isolated.users.find({}).sort('id').to_list(10) == before
    await isolated.users.delete_many({})
    await seed.seed()
    assert await isolated.users.count_documents({}) == 0


@pytest.mark.parametrize('status,days,expected', [('TRIAL', -1, 'EXPIRED'), ('TRIAL', 0, 'TRIAL'), ('TRIAL', 3, 'TRIAL'), ('SUSPENDED', -1, 'SUSPENDED'), ('ACTIVE', -1, 'EXPIRED')])
async def test_trial_expiry_persisted(isolated, status, days, expected):
    await isolated.subscriptions.insert_one({'id': 's', 'restaurant_id': 'r', 'status': status, 'end_date': (subs.today() + timedelta(days=days)).isoformat()})
    assert (await subs.ensure_subscription('r'))['status'] == expected
    assert (await isolated.subscriptions.find_one({'id': 's'}))['status'] == expected
    if expected in {'EXPIRED', 'SUSPENDED'}:
        with pytest.raises(HTTPException) as exc:
            await auth.get_current_restaurant_id({'restaurant_id': 'r'})
        assert exc.value.status_code == 402
        assert (await billing.billing({"restaurant_id": "r"}))["subscription"]["status"] == expected


async def test_idle_stream_revocation(isolated):
    user, token = await account(isolated)
    response = await stream.stream(request(), token)
    iterator = response.body_iterator
    await anext(iterator)
    await routes.logout(user)
    assert 'session_revoked' in await asyncio.wait_for(anext(iterator), timeout=3)
    await iterator.aclose()


async def test_http_password_change_logout_and_billing(isolated):
    _, token = await account(isolated, must_change_password=True)
    app = FastAPI()
    for router in (routes.router, billing.router, stream.router):
        app.include_router(router, prefix='/api')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        headers = {'Authorization': f'Bearer {token}'}
        assert (await client.get('/api/billing', headers=headers)).status_code == 403
        assert (await client.get('/api/auth/me', headers=headers)).status_code == 200
        result = await client.post('/api/auth/change-password', headers=headers, json={'current_password': 'Password123', 'new_password': 'Updated123'})
        assert result.status_code == 200
        assert (await client.get('/api/auth/me', headers=headers)).status_code == 401
        headers = {'Authorization': 'Bearer ' + result.json()['access_token']}
        assert (await client.get('/api/billing', headers=headers)).status_code == 200
        assert (await client.post('/api/auth/logout', headers=headers)).status_code == 200
        assert (await client.get('/api/auth/me', headers=headers)).status_code == 401
