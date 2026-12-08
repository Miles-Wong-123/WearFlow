import unittest
from fastapi.testclient import TestClient
from backend.main import app


class AccountGate(unittest.TestCase):
    def test_missing_cookie(self):
        for prefix in ('/api', '/api/v1'):
            for route in ('models', 'garments', 'tryons'):
                with self.subTest(prefix=prefix, route=route):
                    res = TestClient(app, raise_server_exceptions=False).get(f'{prefix}/{route}')
                    self.assertEqual(res.status_code, 401)

    def test_foreign_origin(self):
        for headers in ({'Origin': 'https://other.example', 'X-Aida-Request': '1'},
                        {'Sec-Fetch-Site': 'cross-site', 'X-Aida-Request': '1'}, {}):
            res = TestClient(app).post('/api/v1/auth/login', json={}, headers=headers)
            self.assertEqual(res.status_code, 403)
