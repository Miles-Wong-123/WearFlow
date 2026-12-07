from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core import db
from .common import Category, asset_url, require_row

router = APIRouter()


Key = Annotated[str, Field(min_length=1, max_length=128, pattern=r'\S')]


class Operation(BaseModel):
    operation_key: Key


class Outfit(Operation):
    model_id: str = Field(min_length=1, max_length=128)
    items: dict[Category, UUID] = Field(min_length=1, max_length=3)


HISTORY_QUERY = '''SELECT t.*, (SELECT jsonb_object_agg(category,garment_id) FROM tryon_items i
                                WHERE i.tryon_id=t.id) AS items FROM tryons t'''


def tryon_details(row):
    url = asset_url(row['result_id'])
    return {**{k: row[k] for k in ('id', 'model_id', 'items', 'status', 'error', 'created_at', 'retry_of',
                                   'generation_model')}, 'model_url': asset_url(row['model_asset_id']),
            'result_url': url, 'download_url': f'{url}?download=1' if url else None}


def history_row(conn, tryon_id):
    return require_row(conn.execute(HISTORY_QUERY + ' WHERE t.id=%s', (tryon_id,)).fetchone(), '试穿任务不存在')


def find_operation(conn, key):
    conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,2))', (key,))
    return conn.execute(HISTORY_QUERY + ' WHERE t.operation_key=%s', (key,)).fetchone()


@router.post('/tryons')
def create_tryon(body: Outfit):
    with db.connect() as conn:
        existing = find_operation(conn, body.operation_key)
        if existing:
            ids = {category: str(value) for category, value in body.items.items()}
            if existing['retry_of'] or existing['model_id'] != body.model_id or existing['items'] != ids:
                raise HTTPException(409, '操作键已用于另一套搭配')
            return tryon_details(existing)
        model = require_row(conn.execute('SELECT asset_id FROM models WHERE id=%s', (body.model_id,)).fetchone(),
                            '模特不存在')
        row = conn.execute('''INSERT INTO tryons(operation_key,model_id,model_asset_id,generation_model)
                              VALUES (%s,%s,%s,%s) RETURNING id''',
                           (body.operation_key, body.model_id, model['asset_id'], db.generation_model())).fetchone()
        for category, garment_id in body.items.items():
            item = require_row(conn.execute('SELECT category,asset_id FROM garments WHERE id=%s',
                                            (garment_id,)).fetchone(), '单品不存在')
            if item['category'] != category:
                raise HTTPException(422, '所选单品与穿搭位置不符')
            conn.execute('INSERT INTO tryon_items(tryon_id,category,garment_id,asset_id) VALUES (%s,%s,%s,%s)',
                         (row['id'], category, garment_id, item['asset_id']))
        return tryon_details(history_row(conn, row['id']))


@router.get('/tryons')
def tryons():
    with db.connect() as conn:
        return [tryon_details(row) for row in conn.execute(HISTORY_QUERY + ' ORDER BY t.created_at DESC,t.id')]


@router.get('/tryons/{tryon_id}')
def get_tryon(tryon_id: UUID):
    with db.connect() as conn:
        return tryon_details(history_row(conn, tryon_id))


@router.post('/tryons/{tryon_id}/retry')
def retry(tryon_id: UUID, body: Operation):
    with db.connect() as conn:
        existing = find_operation(conn, body.operation_key)
        if existing:
            if existing['retry_of'] != tryon_id:
                raise HTTPException(409, '操作键已用于另一任务')
            return tryon_details(existing)
        previous = history_row(conn, tryon_id)
        if previous['status'] not in ('failed', 'uncertain'):
            raise HTTPException(409, '仅失败或结果待确认的试穿支持重试')
        row = conn.execute('''INSERT INTO tryons(operation_key,retry_of,model_id,model_asset_id,generation_model)
                              VALUES (%s,%s,%s,%s,%s) RETURNING id''', (body.operation_key, tryon_id,
                              previous['model_id'], previous['model_asset_id'], previous['generation_model'])).fetchone()
        conn.execute('''INSERT INTO tryon_items(tryon_id,category,garment_id,asset_id)
                        SELECT %s,category,garment_id,asset_id FROM tryon_items WHERE tryon_id=%s''',
                     (row['id'], tryon_id))
        return tryon_details(history_row(conn, row['id']))
