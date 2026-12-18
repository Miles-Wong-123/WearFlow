"""Run against PostgreSQL by setting WEARFLOW_TEST_DATABASE_URL. Each case owns a temporary schema."""

import os
import unittest
import time
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import psycopg
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from PIL import Image
from psycopg import sql
from psycopg.conninfo import make_conninfo

from backend import worker
from backend.main import app
from backend.core import db, storage
from backend.services import ai


def picture(color='blue', orientation=None):
    image = Image.new('RGB', (20, 12), color)
    exif = Image.Exif()
    if orientation:
        exif[274] = orientation
    out = BytesIO()
    image.save(out, 'JPEG', exif=exif)
    return out.getvalue()


@unittest.skipUnless(os.getenv('WEARFLOW_TEST_DATABASE_URL'), 'set WEARFLOW_TEST_DATABASE_URL for PostgreSQL integration')
class BackendWorkflow(unittest.TestCase):
    def setUp(self):
        dsn = os.environ['WEARFLOW_TEST_DATABASE_URL']
        schema = 'wearflow_test_' + uuid4().hex
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))

        def drop_schema():
            with psycopg.connect(dsn) as conn:
                conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
        self.addCleanup(drop_schema)
        self.enterContext(patch.dict(os.environ, DATABASE_URL=make_conninfo(dsn, options=f'-c search_path={schema}'),
                                     JWT_SECRET='test-only-' * 5, APP_ORIGIN='', DASHSCOPE_TRYON_MODE='sync'))
        self.objects = {}

        def put(key, data, mime):
            self.objects[key] = data

        def get(key):
            if key not in self.objects:
                raise ClientError({'Error': {'Code': 'NoSuchKey'}}, 'GetObject')
            return self.objects[key]

        self.enterContext(patch.object(storage, 'put', put))
        self.enterContext(patch.object(storage, 'get', get))
        self.client = self.enterContext(TestClient(app, base_url='https://testserver',
                                                   headers={'X-Aida-Request': '1'}))
        self.create_account('owner@example.com')

    def create_account(self, email, **fields):
        body = {'email': email, 'password': 'test-only-password'}
        with patch('backend.services.mail.send_code') as deliver:
            self.client.post('/api/v1/auth/code', json={'email': email}).raise_for_status()
            code = deliver.call_args.args[1]
        self.client.post('/api/v1/auth/register', json={**body, 'code': code, **fields}).raise_for_status()
        self.client.post('/api/v1/auth/login', json=body).raise_for_status()

    def test_starter_wardrobe_is_ready_for_both_models_and_each_owner(self):
        models = self.client.get('/api/v1/models').json()
        self.assertEqual(len(models), 2)
        with ThreadPoolExecutor(2) as pool:
            lists = list(pool.map(lambda _: self.client.get('/api/v1/garments').json(), range(2)))
        self.assertEqual(*lists)
        items = lists[0]
        self.assertEqual(sorted(item['category'] for item in items), ['bottom']*2 + ['shoes']*2 + ['top']*2)
        for model in models:
            for item in items:
                layer = self.client.post('/api/v1/preview-layers', json={'model_id': model['id'], 'garment_id': item['id']}).json()
                self.assertEqual(layer['status'], 'ready')
                url = item['previews'][model['image_url']]
                self.assertEqual(layer['image_url'], url)
                response = self.client.get(url)
                self.assertEqual(response.headers['Content-Type'], 'image/webp')
                image = Image.open(BytesIO(response.content))
                self.assertEqual(image.mode, 'RGBA')
                self.assertEqual(image.size, (768, 1152))
        self.assertEqual(self.client.get('/api/v1/tryons').json(), [])
        self.assertEqual(self.client.get('/api/v1/garments').json(), items)
        self.create_account('second@example.com')
        others = self.client.get('/api/v1/garments').json()
        self.assertEqual({i['name'] for i in others}, {i['name'] for i in items})
        self.assertFalse({i['id'] for i in others} & {i['id'] for i in items})
        outfit = {i['category']: i['id'] for i in others}
        self.client.post('/api/v1/tryons', json={'items': outfit, 'model_id': 'young-man',
                                              'operation_key': 'starter-outfit'}).raise_for_status()

    def test_community_pieces_reuse_each_owners_wardrobe_and_original_models(self):
        from backend.core import starter

        route = '/api/v1/garments/community'
        models = self.client.get('/api/v1/models').json()
        before = self.client.get('/api/v1/garments').json()
        for item in before:
            self.client.get(item['image_url']).raise_for_status()
        for invalid in ([], ['unknown'], ['1t', '1i'], ['0s', '0s']):
            self.assertEqual(self.client.post(route, json={'keys': invalid}).status_code, 422)

        def add(keys):
            response = self.client.post(route, json={'keys': keys})
            response.raise_for_status()
            return {g['community_key']: g for g in response.json()['garments'] if 'community_key' in g}

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(add, [['0t'], ['0t']])
        self.assertEqual(first, second)
        self.assertEqual(len(first), 1)
        for i in range(10):
            keys = [str(i) + suffix for suffix in 'tbs']
            added = add(keys)
            self.assertEqual([added[key]['category'] for key in keys], ['top', 'bottom', 'shoes'])
        for key in starter.COMMUNITY_ITEMS:
            if key.endswith('i'):
                added = add([key])
        self.assertEqual(set(added), set(starter.COMMUNITY_ITEMS))
        self.assertEqual(first['0t']['id'], added['0t']['id'])
        self.assertEqual(self.client.get('/api/v1/models').json(), models)
        for item in added.values():
            self.client.get(item['image_url']).raise_for_status()
            for model in models:
                url = item['previews'][model['image_url']]
                response = self.client.get(url)
                response.raise_for_status()
                with Image.open(BytesIO(response.content)) as layer:
                    self.assertEqual(layer.size, (768, 1152))
                    self.assertEqual(layer.mode, 'RGBA')
                    self.assertGreater(layer.getbbox()[1], 145)
        self.assertEqual(self.client.get('/api/v1/tryons').json(), [])
        self.create_account('another@example.com')
        self.assertEqual(len(self.client.get('/api/v1/garments').json()), len(before))
        self.assertNotEqual(add(['0t'])['0t']['id'], first['0t']['id'])

    def test_profile_and_private_avatar_survive_login(self):
        auth = '/api/v1/auth'
        self.assertEqual(self.client.patch(auth+'/profile', json={'username':'   '}).status_code, 422)
        self.assertEqual(self.client.patch(auth+'/profile', json={'username':'x'*33}).status_code, 422)
        self.assertEqual(self.client.patch(auth+'/profile', json={'username':'  小米  '}).json()['username'], '小米')
        endpoint = auth+'/avatar'
        self.assertEqual(self.client.post(endpoint, files={'file':('bad.jpg', b'invalid')}).status_code, 422)
        url = self.client.post(endpoint, files={'file':('test.jpg', picture(orientation=6))}).json()['avatar_url']
        self.assertEqual(self.client.get(auth+'/session').json()['avatar_url'], url)
        with Image.open(BytesIO(self.client.get(url).content)) as image:
            self.assertEqual(image.size, (12,12))
            self.assertFalse(image.getexif())
        self.client.post(auth+'/logout')
        self.assertEqual(self.client.get(url).status_code, 401)
        self.create_account('reader@example.com')
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(auth+'/profile', json={'username':'小米'}).status_code, 409)
        user = self.client.post(auth+'/login', json={'email':'owner@example.com','password':'test-only-password'}).json()
        self.assertEqual((user['username'], user['avatar_url']), ('小米', url))
        self.client.post(endpoint, files={'file':('new.jpg',picture('red'))}).raise_for_status()
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_standing_models_share_only_compatible_previews(self):
        models = self.client.get('/api/v1/models').json()
        self.assertEqual([m['pose'] for m in models], ['standing-v1']*2)
        self.assertNotEqual(models[0]['image_url'], models[1]['image_url'])
        items = self.client.post('/api/v1/garments/community', json={'keys':['0t','0b','0s']}).json()['garments']
        for item in items:
            self.assertEqual(len(set(item['previews'].values())), 1)
        upload = self.upload()
        saved = self.client.post('/api/v1/uploads/'+upload['id']+'/confirm', json={'items':[
            {'id':upload['candidates'][0]['id'],'category':'top'}]}).json()['garments'][0]
        def request(mid):
            return self.client.post('/api/v1/preview-layers', json={'model_id':mid,'garment_id':saved['id']})
        with ThreadPoolExecutor(2) as pool:
            both = list(pool.map(request, ('young-woman','young-man')))
        self.assertEqual(both[0].json()['id'], both[1].json()['id'])
        with patch.object(ai, 'try_on', return_value=picture('green')) as generate:
            self.assertTrue(worker.run_one('tryons'))
            self.assertFalse(worker.run_one('tryons'))
            generate.assert_called_once()
        self.assertEqual(self.client.get('/api/v1/tryons').json(), [])
        db.import_model('young-woman','青年女性',picture('red'))
        self.assertNotEqual(request('young-woman').json()['id'], both[0].json()['id'])
        self.client.patch('/api/v1/garments/'+saved['id'],json={'audience':'women'}).raise_for_status()
        self.assertEqual(request('young-man').status_code, 422)

    def test_custom_and_automatic_usernames(self):
        self.assertEqual(self.client.get('/api/v1/auth/session').json().get('username'), '用户1')
        credentials = {'email': 'style@example.com', 'password': 'test-only-password'}
        with patch('backend.services.mail.send_code') as deliver:
            self.client.post('/api/v1/auth/code', json={'email': credentials['email']}).raise_for_status()
            code = deliver.call_args.args[1]
        registration = {**credentials, 'code': code}
        self.assertEqual(self.client.post('/api/v1/auth/register', json={**registration, 'username': '用户1'}).status_code, 409)
        result = self.client.post('/api/v1/auth/register', json={**registration, 'username': '  用户2  '})
        self.assertEqual(result.json()['username'], '用户2')
        self.assertEqual(self.client.post('/api/v1/auth/login', json=credentials).json()['username'], '用户2')
        self.assertEqual(self.client.get('/api/v1/auth/session').json()['username'], '用户2')
        self.create_account('auto@example.com', username='  ')
        self.assertEqual(self.client.get('/api/v1/auth/session').json()['username'], '用户3')

    def test_registration_login_logout_and_revocation(self):
        from backend.core.accounts import COOKIE

        body = {'email': 'Reader@example.com', 'password': 'another-password'}
        self.assertEqual(self.client.post('/api/v1/auth/login', json=body).json()['detail'], '用户不存在')
        with patch('backend.services.mail.send_code') as deliver:
            self.client.post('/api/v1/auth/code', json={'email': body['email']}).raise_for_status()
            code = deliver.call_args.args[1]
            self.assertEqual(self.client.post('/api/v1/auth/code', json={'email': body['email']}).status_code, 429)
        wrong = '000000' if code != '000000' else '000001'
        self.assertEqual(self.client.post('/api/v1/auth/register', json={**body, 'code': wrong}).status_code, 400)
        self.client.post('/api/v1/auth/register', json={**body, 'code': code}).raise_for_status()
        self.assertEqual(self.client.post('/api/v1/auth/register', json={**body, 'code': code}).status_code, 409)
        with db.connect() as conn:
            stored = conn.execute("SELECT password_hash FROM accounts WHERE email='reader@example.com'").fetchone()
            self.assertTrue(stored['password_hash'].startswith('$argon2id$'))
            self.assertNotIn(body['password'], stored['password_hash'])
        self.assertEqual(self.client.post('/api/v1/auth/login', json={**body, 'password': 'wrong'}).status_code, 401)
        result = self.client.post('/api/v1/auth/login', json=body)
        result.raise_for_status()
        for flag in ('HttpOnly', 'SameSite=strict', 'Secure'):
            self.assertIn(flag, result.headers['set-cookie'])
        token = self.client.cookies[COOKIE]
        self.assertEqual(len(token.split('.')), 3)
        self.assertEqual(self.client.get('/api/v1/auth/session').json()['email'], 'reader@example.com')
        self.client.post('/api/v1/auth/logout').raise_for_status()
        self.assertEqual(self.client.get('/api/v1/models', headers={'Cookie': f'{COOKIE}={token}'}).status_code, 401)

    def test_password_reset_requires_code_and_revokes_sessions(self):
        address = {'email': 'owner@example.com'}
        base = '/api/v1/auth'
        with patch('backend.services.mail.send_code') as delivery:
            response = self.client.post(base + '/reset-code', json=address)
            self.assertEqual(response.status_code, 200)
            code = delivery.call_args.args[1]
        new = {**address, 'password': 'replacement-password'}
        wrong = '000000' if code != '000000' else '000001'
        self.assertEqual(self.client.post(base + '/reset-password', json={**new, 'code': wrong}).status_code, 400)
        self.assertEqual(self.client.get(base + '/session').status_code, 200)
        self.client.post(base + '/reset-password', json={**new, 'code': code}).raise_for_status()
        self.assertEqual(self.client.get(base + '/session').status_code, 401)
        self.assertEqual(self.client.post(base + '/reset-password', json={**new, 'code': code}).status_code, 400)
        self.assertEqual(self.client.post(base + '/login', json={**address, 'password': 'test-only-password'}).status_code, 401)
        self.client.post(base + '/login', json=new).raise_for_status()

    def test_expired_session_and_code_limits(self):
        import jwt
        from backend.core.accounts import COOKIE, ISSUER, signing_key

        token = self.client.cookies[COOKIE]
        claims = jwt.decode(token, signing_key(), algorithms=['HS256'], issuer=ISSUER)
        claims['iat'] -= 8 * 24 * 3600
        claims['exp'] = claims['iat'] + 10
        expired = jwt.encode(claims, signing_key(), algorithm='HS256')
        for invalid in (expired, jwt.encode(claims, 'wrong-test-key' * 3, algorithm='HS256')):
            self.assertEqual(self.client.get('/api/v1/garments', headers={'Cookie': f'{COOKIE}={invalid}'}).status_code, 401)

        for expired_code in (False, True):
            body = {'email': f'limit-{int(expired_code)}@example.com', 'password': 'another-password'}
            with patch('backend.services.mail.send_code') as deliver:
                self.client.post('/api/v1/auth/code', json={'email': body['email']}).raise_for_status()
                code = deliver.call_args.args[1]
            if expired_code:
                with db.connect() as conn:
                    conn.execute("UPDATE registration_codes SET issued_at=now()-interval '11 minutes' WHERE email=%s", (body['email'],))
            else:
                wrong = '000000' if code != '000000' else '000001'
                for _ in range(5):
                    self.assertEqual(self.client.post('/api/v1/auth/register', json={**body, 'code': wrong}).status_code, 400)
            self.assertEqual(self.client.post('/api/v1/auth/register', json={**body, 'code': code}).status_code, 400)

    def test_private_wardrobe_and_operation_keys(self):
        outfit = self.outfit()
        gid = outfit['items']['shoes']
        first = self.client.post('/api/v1/tryons', json=outfit).json()
        layer = self.client.post('/api/v1/preview-layers', json={'model_id': 'young-man', 'garment_id': gid}).json()
        own = self.client.get('/api/v1/garments').json()[0]
        self.create_account('other@example.com')
        self.assertEqual([g for g in self.client.get('/api/v1/garments').json() if 'previews' not in g], [])
        self.assertEqual(self.client.get('/api/v1/tryons').json(), [])
        for url in (own['image_url'], own['original_url'], '/api/v1/uploads/' + own['upload_id'],
                    '/api/v1/tryons/' + first['id'], '/api/v1/preview-layers/' + layer['id']):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.patch('/api/v1/garments/' + gid, json={'audience': 'men'}).status_code, 404)
        self.assertEqual(self.client.post('/api/v1/tryons', json=outfit).status_code, 404)
        self.assertEqual(self.client.post('/api/v1/preview-layers/' + layer['id'] + '/retry').status_code, 404)
        second = self.client.post('/api/v1/tryons', json={**self.outfit(), 'operation_key': outfit['operation_key']})
        second.raise_for_status()
        self.assertNotEqual(first['id'], second.json()['id'])


    def upload(self, mode='manual', data=None):
        res = self.client.post('/api/v1/uploads', data={'mode': mode}, files={'file': ('photo.jpg', data or picture())})
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()

    def outfit(self):
        db.import_model('young-man', '青年男性', picture('white'))
        upload = self.upload()
        response = self.client.post(f"/api/v1/uploads/{upload['id']}/confirm", json={'items': [
            {'id': upload['candidates'][0]['id'], 'category': 'shoes', 'color': '蓝色'}]})
        self.assertEqual(response.status_code, 200, response.text)
        return {'operation_key': str(uuid4()), 'items': {'shoes': response.json()['garments'][0]['id']},
                'model_id': 'young-man'}

    def expire(self):
        with db.connect() as conn:
            conn.execute("UPDATE tryons SET lease_until=now()-interval '1 second' WHERE status='processing'")

    def test_upload_links_use_versioned_api(self):
        upload = self.upload()
        self.assertTrue(upload['original_url'].startswith('/api/v1/assets/'))
        self.assertEqual(self.client.get('/api/v1/uploads/' + upload['id']).json(), upload)
        self.assertEqual(self.client.get('/api/uploads/' + upload['id']).status_code, 404)
        paths = self.client.get('/openapi.json').json()['paths']
        self.assertIn('/api/v1/uploads', paths)
        self.assertNotIn('/api/uploads', paths)

    def test_validation_orientation_and_original(self):
        bad = self.client.post('/api/v1/uploads', files={'file': ('bad.jpg', b'not an image')})
        self.assertEqual(bad.status_code, 422)
        data = picture(orientation=6)
        upload = self.upload(data=data)
        self.assertEqual(self.client.get(upload['original_url']).content, data)
        preview = self.client.get(upload['candidates'][0]['image_url'])
        self.assertEqual(Image.open(BytesIO(preview.content)).size, (12, 20))

    def test_partial_confirmation_replay_and_atomic_validation(self):
        upload = self.upload('auto')
        candidates = [dict(category=category, color='红', pattern='条纹', material='棉', bbox=[0, 0, 1, 1])
                      for category in ('top', 'bottom')]
        started = Barrier(2)

        def extract(original, candidate):
            started.wait(timeout=2)
            if candidate['category'] == 'top':
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    progress = self.client.get(f"/api/v1/uploads/{upload['id']}").json()
                    if (progress['completed_items'], progress['total_items']) == (1, 2):
                        break
                    time.sleep(0.02)
                else:
                    raise AssertionError('Progress was not visible while one image was still processing')
            return picture()

        with patch.object(ai, 'recognize', return_value=candidates), patch.object(ai, 'extract', side_effect=extract):
            self.assertTrue(worker.run_one('uploads'))
        detail = self.client.get(f"/api/v1/uploads/{upload['id']}").json()
        self.assertEqual(detail['status'], 'ready')
        self.assertEqual((detail['completed_items'], detail['total_items']), (2, 2))
        self.assertEqual([c['category'] for c in detail['candidates']], ['top', 'bottom'])
        url = f"/api/v1/uploads/{upload['id']}/confirm"
        top = {'id': detail['candidates'][0]['id'], 'category': 'top', 'color': '藏蓝', 'material': ''}
        self.assertEqual(self.client.post(url, json={'items': [top, {**top, 'id': str(uuid4())}]}).status_code, 404)
        self.assertEqual([g for g in self.client.get('/api/v1/garments').json() if 'previews' not in g], [])
        first = self.client.post(url, json={'items': [top]}).json()
        self.assertEqual(first, self.client.post(url, json={'items': [top]}).json())
        wardrobe = self.client.get('/api/v1/garments').json()
        self.assertEqual(len(wardrobe), 7)
        self.assertEqual(wardrobe[0]['original_url'], upload['original_url'])
        self.assertEqual(first['garments'][0], wardrobe[0])
        self.assertEqual((wardrobe[0]['category'], wardrobe[0]['color'], wardrobe[0]['material']), ('top', '藏蓝', None))

    def test_tryon_validation_snapshots_and_concurrent_claim(self):
        outfit = self.outfit()
        old_model = self.client.get('/api/v1/models').json()[0]
        db.import_model('young-man', '青年男性', picture('white'))
        self.assertEqual(old_model, self.client.get('/api/v1/models').json()[0])
        self.assertEqual(self.client.post('/api/v1/tryons', json={**outfit, 'items': {}}).status_code, 422)
        wrong_slot = {**outfit, 'items': {'bottom': outfit['items']['shoes']}}
        self.assertEqual(self.client.post('/api/v1/tryons', json=wrong_slot).status_code, 422)
        with ThreadPoolExecutor(2) as pool:
            submits = list(pool.map(lambda _: self.client.post('/api/v1/tryons', json=outfit).json(), range(2)))
        self.assertEqual(submits[0], submits[1])
        db.import_model('young-man', '青年男性', picture('red'))
        self.assertNotEqual(self.client.get('/api/v1/models').json()[0]['image_url'], submits[0]['model_url'])
        with ThreadPoolExecutor(2) as pool:
            claims = list(pool.map(worker.claim, ['tryons', 'tryons']))
        self.assertEqual(sum(job is not None for job in claims), 1)
        job = next(job for job in claims if job)
        with patch.object(ai, 'try_on', return_value=picture('purple')) as generate:
            worker.process_tryon(job)
        self.assertEqual(generate.call_args.args[0], picture('white'))
        self.assertEqual(set(generate.call_args.args[1]), {'shoes'})
        result = self.client.get('/api/v1/tryons').json()[0]
        self.assertEqual(result['status'], 'succeeded')
        download = self.client.get(result['download_url'])
        self.assertEqual(download.content, picture('purple'))
        self.assertIn('attachment', download.headers['Content-Disposition'])

    def test_same_outfit_shares_one_job_and_historical_result(self):
        outfit = self.outfit()
        top = self.upload()
        saved = self.client.post(f"/api/v1/uploads/{top['id']}/confirm", json={'items': [
            {'id': top['candidates'][0]['id'], 'category': 'top'}]}).json()
        outfit['items']['top'] = saved['garments'][0]['id']

        def submit(key, items):
            return self.client.post('/api/v1/tryons', json={**outfit, 'items': items, 'operation_key': key})

        with ThreadPoolExecutor(2) as pool:
            reverse_order = dict(reversed(list(outfit['items'].items())))
            first = pool.submit(submit, 'a', outfit['items'])
            second = pool.submit(submit, 'b', reverse_order)
            rows = [first.result().json(), second.result().json()]
        self.assertEqual(rows[0]['id'], rows[1]['id'])
        with patch.object(ai, 'try_on', return_value=picture('green')) as generate:
            self.assertTrue(worker.run_one('tryons'))
            hit = submit('c', outfit['items']).json()
            self.assertEqual((hit['id'], hit['status']), (rows[0]['id'], 'succeeded'))
            self.assertFalse(worker.run_one('tryons'))
            generate.assert_called_once()
        subset = {'top': outfit['items']['top']}
        self.assertEqual(submit('c', subset).status_code, 409)
        self.assertNotEqual(submit('d', subset).json()['id'], hit['id'])
        db.import_model('young-man', '青年男性', picture('red'))
        self.assertEqual(submit('c', outfit['items']).json()['id'], hit['id'])
        self.assertNotEqual(submit('e', outfit['items']).json()['id'], hit['id'])

    def test_only_young_models_available_for_new_tryons(self):
        outfit = self.outfit()
        for slug in ('older-man', 'child', 'young-woman'):
            db.import_model(slug, slug, picture())
        self.assertEqual({m['id'] for m in self.client.get('/api/v1/models').json()}, {'young-man', 'young-woman'})
        self.assertEqual(self.client.post('/api/v1/tryons', json={**outfit, 'model_id': 'older-man'}).status_code, 422)

    def test_interrupted_write_and_explicit_retry(self):
        outfit = self.outfit()
        previous = self.client.post('/api/v1/tryons', json=outfit).json()
        job = worker.claim('tryons')
        worker.dispatch('tryons', job)
        self.expire()
        with patch.object(ai, 'try_on', side_effect=AssertionError):
            worker.run_one('tryons')
        url = f"/api/v1/tryons/{previous['id']}"
        self.assertEqual(self.client.get(url).json()['status'], 'uncertain')
        db.import_model('young-man', '青年男性', picture('red'))
        body = {'operation_key': 'retry-1'}
        second = self.client.post(url + '/retry', json=body).json()
        self.assertEqual(second, self.client.post(url + '/retry', json=body).json())
        self.assertEqual(second['model_url'], previous['model_url'])
        self.assertEqual(second['items'], previous['items'])
        job = worker.claim('tryons')
        worker.dispatch('tryons', job)
        storage.put(worker.result_key(job), picture('green'), 'image/jpeg')
        self.expire()
        with patch.object(ai, 'try_on', side_effect=AssertionError):
            worker.run_one('tryons')
        detail = self.client.get(f"/api/v1/tryons/{second['id']}").json()
        self.assertEqual(detail['status'], 'succeeded')
        self.assertEqual(self.client.get(detail['result_url']).content, picture('green'))

    def test_poll_recovery_and_failures(self):
        outfit = self.outfit()
        first = self.client.post('/api/v1/tryons', json=outfit).json()
        with patch.dict(os.environ, DASHSCOPE_TRYON_MODE='async'), patch.object(ai, 'submit_try_on', return_value='task-7') as submit:
            worker.run_one('tryons')
            for result in (None, ai.UncertainGeneration('request timed out'), picture('green')):
                self.expire()
                with patch.object(ai, 'poll_try_on', side_effect=[result]) as poll:
                    worker.run_one('tryons')
                    poll.assert_called_once_with('task-7')
            submit.assert_called_once()
        self.assertEqual(self.client.get(f"/api/v1/tryons/{first['id']}").json()['status'], 'succeeded')
        for exc, expected in [(RuntimeError('rejected'), 'failed'), (ai.UncertainGeneration('timeout'), 'uncertain')]:
            task = self.client.post('/api/v1/tryons', json=self.outfit()).json()
            with patch.object(ai, 'try_on', side_effect=exc):
                worker.run_one('tryons')
            self.assertEqual(self.client.get(f"/api/v1/tryons/{task['id']}").json()['status'], expected)

    def test_failure_keeps_original_and_manual_import(self):
        source = picture('grey')
        uploaded = self.upload('auto', data=source)
        with patch.object(ai, 'recognize', side_effect=ai.ProviderError('识别服务未配置')):
            worker.run_one('uploads')
        failed = self.client.get(f"/api/v1/uploads/{uploaded['id']}").json()
        self.assertEqual((failed['status'], failed['error'], failed['candidates']), ('failed', '识别服务未配置', []))
        self.assertEqual(self.client.get(failed['original_url']).content, source)
        outfit = self.outfit()
        self.assertEqual(self.client.post('/api/v1/tryons', json=outfit).json()['status'], 'queued')

    def test_constraints_and_stale_worker_fencing(self):
        outfit = self.outfit()
        task = self.client.post('/api/v1/tryons', json=outfit).json()
        with self.assertRaises(psycopg.errors.UniqueViolation), db.connect() as conn:
            conn.execute('''INSERT INTO garments(candidate_id,asset_id,category,color,pattern,material)
                            SELECT candidate_id,asset_id,category,color,pattern,material FROM garments''')
        with self.assertRaises(psycopg.errors.UniqueViolation), db.connect() as conn:
            conn.execute('INSERT INTO tryon_items SELECT * FROM tryon_items')
        stale = worker.claim('tryons')
        self.expire()
        new = worker.claim('tryons')
        with patch.object(ai, 'try_on', return_value=picture('green')) as generate:
            worker.process_tryon(stale)
            generate.assert_not_called()
            worker.process_tryon(new)
            generate.assert_called_once()
        self.assertEqual(self.client.get(f"/api/v1/tryons/{task['id']}").json()['status'], 'succeeded')

    def test_missing_and_corrupt_input_settle_while_transient_reads_can_recover(self):
        for damage in ('missing', 'corrupt'):
            upload = self.upload('auto')
            with db.connect() as conn:
                key = conn.execute('''SELECT a.object_key FROM assets a JOIN uploads u ON a.id=u.original_id
                                      WHERE u.id=%s''', (upload['id'],)).fetchone()['object_key']
            if damage == 'missing':
                del self.objects[key]
            else:
                self.objects[key] = b'invalid'
            with patch.object(ai, 'recognize', side_effect=AssertionError) as recognize:
                worker.run_one('uploads')
                recognize.assert_not_called()
            self.assertEqual(self.client.get(f"/api/v1/uploads/{upload['id']}").json()['status'], 'failed')

        outfit = self.outfit()
        task = self.client.post('/api/v1/tryons', json=outfit).json()
        outage = ClientError({'Error': {'Code': 'ServiceUnavailable'}}, 'GetObject')
        with patch.object(storage, 'get', side_effect=outage), self.assertRaises(ClientError):
            worker.run_one('tryons')
        self.assertEqual(self.client.get(f"/api/v1/tryons/{task['id']}").json()['status'], 'processing')
        self.expire()
        with db.connect() as conn:
            key = conn.execute('''SELECT a.object_key FROM assets a JOIN tryon_items i ON a.id=i.asset_id
                                  WHERE i.tryon_id=%s''', (task['id'],)).fetchone()['object_key']
        del self.objects[key]
        with patch.object(ai, 'try_on', side_effect=AssertionError) as generate:
            worker.run_one('tryons')
            generate.assert_not_called()
        self.assertEqual(self.client.get(f"/api/v1/tryons/{task['id']}").json()['status'], 'failed')

    def test_layer_preparation_reuses_single_tryon_and_keeps_history_private(self):
        outfit = self.outfit()
        args = {'model_id': outfit['model_id'], 'garment_id': outfit['items']['shoes']}
        with ThreadPoolExecutor(2) as pool:
            layers = list(pool.map(lambda _: self.client.post('/api/v1/preview-layers', json=args).json(), range(2)))
        self.assertIn('id', layers[0])
        self.assertEqual(layers[0]['id'], layers[1]['id'])
        self.assertEqual(self.client.get('/api/v1/tryons').json(), [])
        with patch.object(ai, 'try_on', return_value=picture('green')) as generate:
            self.assertTrue(worker.run_one('tryons'))
            self.assertFalse(worker.run_one('tryons'))
            generate.assert_called_once()
        precise = self.client.post('/api/v1/tryons', json=outfit).json()
        self.assertEqual(precise['status'], 'succeeded')
        self.assertEqual(len(self.client.get('/api/v1/tryons').json()), 1)

    def test_confirm_prepares_only_selected_model_and_only_saved_items(self):
        db.import_model('young-woman', '青年女性', picture())
        db.import_model('young-man', '青年男性', picture('white'))
        uploaded = self.client.post('/api/v1/uploads', data={'mode':'manual', 'preview_model_id':'young-woman'},
                                    files={'file':('shirt.jpg', picture())}).json()
        body = {'items':[{'id':uploaded['candidates'][0]['id'], 'category':'top'}]}
        url = '/api/v1/uploads/' + uploaded['id'] + '/confirm'
        self.assertEqual(self.client.post(url, json=body).status_code, 200)
        self.assertEqual(self.client.post(url, json=body).status_code, 200)
        with db.connect() as conn:
            self.assertEqual(conn.execute('SELECT model_id FROM preview_layers').fetchall(), [{'model_id':'young-woman'}])

    def test_inflight_tryons_limit_new_jobs_but_allow_polling(self):
        for _ in range(3):
            self.client.post('/api/v1/tryons', json=self.outfit()).raise_for_status()
        with ThreadPoolExecutor(3) as pool:
            jobs = [j for j in pool.map(worker.claim, ['tryons'] * 3) if j]
        self.assertEqual(len(jobs), 2)
        self.expire()
        self.assertIn(worker.claim('tryons')['id'], {j['id'] for j in jobs})

    def test_provider_throttle_delays_same_job_without_resubmitting_early(self):
        self.client.post('/api/v1/tryons', json=self.outfit()).raise_for_status()
        job = worker.claim('tryons')
        with patch.object(ai, 'try_on', side_effect=ai.RateLimited(80)):
            worker.process_tryon(job)
        self.assertIsNone(worker.claim('tryons'))
        with db.connect() as conn:
            row = conn.execute("""SELECT status,dispatched,throttle_retries,lease_until > now()+interval '75 seconds' AS delayed
                                  FROM tryons WHERE id=%s""", (job['id'],)).fetchone()
            self.assertEqual(row, {'status':'queued','dispatched':False,'throttle_retries':1,'delayed':True})
            conn.execute('UPDATE tryons SET lease_until=now() WHERE id=%s', (job['id'],))
        with patch.object(ai, 'try_on', return_value=picture()) as generate:
            self.assertTrue(worker.run_one('tryons'))
            generate.assert_called_once()
        self.assertEqual(self.client.get('/api/v1/tryons').json()[0]['status'], 'succeeded')

    def test_recover_preview_submission_rejected_on_previous_release(self):
        outfit = self.outfit()
        args = {'model_id': outfit['model_id'], 'garment_id': outfit['items']['shoes']}
        layer = self.client.post('/api/v1/preview-layers', json=args).json()
        job = worker.claim('tryons')
        worker.finish_error('tryons', job, 'failed', '千问请求未成功（HTTP 429）。请核对地域、模型和账户配置。')
        db.migrate()
        url = '/api/v1/preview-layers/' + layer['id']
        self.assertTrue(self.client.get(url).json()['throttled'])
        resumed = worker.claim('tryons')
        self.assertEqual(resumed['id'], job['id'])
        self.assertFalse(resumed['dispatched'])
        worker.finish_error('tryons', resumed, 'failed', ai.THROTTLE_EXHAUSTED)
        self.assertTrue(self.client.get(url).json()['can_retry'])
        for _ in range(2):
            self.assertEqual(self.client.post(url+'/retry').json()['status'], 'queued')
        self.assertEqual(worker.claim('tryons')['id'], job['id'])
        self.assertIsNone(worker.claim('tryons'))

    def test_audience_edit_filters_models_and_blocks_incompatible_generation(self):
        outfit = self.outfit()
        gid = outfit['items']['shoes']
        self.assertEqual(self.client.get('/api/v1/garments').json()[0]['audience'], 'unisex')
        edit = self.client.patch('/api/v1/garments/'+gid, json={'audience':'women'})
        self.assertEqual(edit.status_code, 200, edit.text)
        self.assertEqual([g for g in self.client.get('/api/v1/garments?model_id=young-man').json() if 'previews' not in g], [])
        self.assertEqual(self.client.get('/api/v1/garments?model_id=young-woman').json()[0]['id'], gid)
        self.assertEqual(self.client.post('/api/v1/tryons', json=outfit).status_code, 422)
        self.assertEqual(self.client.post('/api/v1/preview-layers', json={
            'model_id':'young-man', 'garment_id':gid}).status_code, 422)
        self.client.patch('/api/v1/garments/'+gid, json={'audience':'unisex'}).raise_for_status()
        self.client.post('/api/v1/tryons', json=outfit).raise_for_status()

    def test_user_can_override_detected_audience_before_preparation(self):
        db.import_model('young-man', '青年男性', picture('grey'))
        upload = self.client.post('/api/v1/uploads', data={'mode':'auto','preview_model_id':'young-man'},
                                  files={'file':('photo.jpg',picture())}).json()
        detected = {'category':'top','color':'蓝','audience':'men','bbox':[0,0,1,1]}
        with patch.object(ai,'recognize',return_value=[detected]), patch.object(ai,'extract',return_value=picture()):
            worker.run_one('uploads')
        url = '/api/v1/uploads/' + upload['id']
        candidate = self.client.get(url).json()['candidates'][0]
        self.assertEqual(candidate['audience'], 'men')
        saved = self.client.post(url+'/confirm', json={'items':[{'id':candidate['id'],'category':'top','audience':'women'}]}).json()
        self.assertEqual(saved['garments'][0]['audience'], 'women')
        self.assertIsNone(worker.claim('tryons'))
