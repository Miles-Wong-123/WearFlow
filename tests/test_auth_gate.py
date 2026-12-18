import unittest
from fastapi.testclient import TestClient
from backend.main import app


class AccountGate(unittest.TestCase):
    def test_missing_cookie(self):
        for route in ('models', 'garments', 'tryons'):
            with self.subTest(route=route):
                res = TestClient(app).get(f'/api/v1/{route}')
                self.assertEqual(res.status_code, 401)
                self.assertEqual(res.headers['Cache-Control'], 'private, no-store')

    def test_no_html_pages_or_unversioned_api(self):
        client = TestClient(app)
        for path in ('/', '/index.html', '/docs', '/redoc', '/api/garments'):
            with self.subTest(path=path):
                res = client.get(path)
                self.assertEqual(res.status_code, 404)
                self.assertEqual(res.headers['content-type'], 'application/json')

    def test_foreign_origin(self):
        for headers in ({'Origin': 'https://other.example', 'X-Aida-Request': '1'},
                        {'Sec-Fetch-Site': 'cross-site', 'X-Aida-Request': '1'}, {}):
            res = TestClient(app).post('/api/v1/auth/login', json={}, headers=headers)
            self.assertEqual(res.status_code, 403)
