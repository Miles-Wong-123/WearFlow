from fastapi import APIRouter

from backend.core import db

router = APIRouter()


@router.get('/health')
def health():
    with db.connect() as conn:
        conn.execute('SELECT 1')
    return {'status': 'ok'}
