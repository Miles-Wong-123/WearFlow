from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from backend.core.accounts import Owner
from backend.core import db
from backend.core.model_catalog import MODELS
from .common import Category, asset_url, require_compatible, require_row

router = APIRouter()


Key = Annotated[str, Field(min_length=1, max_length=128, pattern=r'\S')]


class Operation(BaseModel):
    operation_key: Key


class Outfit(Operation):
    model_id: str = Field(min_length=1, max_length=128)
    items: dict[Category, UUID] = Field(min_length=1, max_length=3)


HISTORY_QUERY = '''SELECT t.*, m.name AS model_name, (SELECT jsonb_object_agg(category,garment_id) FROM tryon_items i
                                WHERE i.tryon_id=t.id) AS items FROM tryons t JOIN models m ON m.id=t.model_id'''


def tryon_details(row):
    url = asset_url(row['result_id'])
    return {**{k: row[k] for k in ('id', 'model_id', 'model_name', 'items', 'status', 'error', 'created_at', 'retry_of',
                                   'generation_model')}, 'model_url': asset_url(row['model_asset_id']),
            'result_url': url, 'download_url': f'{url}?download=1' if url else None}


def history_row(conn, tryon_id, owner):
    return require_row(conn.execute(HISTORY_QUERY + ' WHERE t.id=%s AND t.owner_id=%s', (tryon_id, owner)).fetchone(), '试穿任务不存在')


def find_operation(conn, key, owner):
    conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,2))', (key,))
    request = conn.execute('''SELECT id AS tryon_id, retry_of FROM tryons WHERE operation_key=%s
                              UNION ALL SELECT tryon_id, retry_of FROM tryon_reused_requests
                              WHERE operation_key=%s''', (key, key)).fetchone()
    if request:
        return history_row(conn, request['tryon_id'], owner), request['retry_of']
    return None, None


def require_active(model_id):
    if model_id not in MODELS:
        raise HTTPException(422, '当前仅开放青年男性和青年女性模特')


def submit_snapshot(conn, key, model_id, model_asset_id, items, generation_model, owner, retry_of=None, preview_only=False):
    # Serialize the brief lookup/insert transaction for a model. Generation runs outside it.
    conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,3))', (model_id,))
    snapshot = {slot: [str(garment), str(asset)] for slot, (garment, asset) in items.items()}
    # An uncertain dispatch needs an explicit retry; a fresh click should not silently pay again.
    statuses = ['succeeded', 'processing', 'queued']
    if retry_of is None:
        statuses.append('uncertain')
    hit = conn.execute('''SELECT t.id FROM tryons t
        WHERE t.owner_id=%s AND t.model_id=%s AND t.model_asset_id=%s AND t.status=ANY(%s)
          AND (SELECT jsonb_object_agg(i.category, jsonb_build_array(i.garment_id, i.asset_id))
               FROM tryon_items i WHERE i.tryon_id=t.id) = %s
        ORDER BY array_position(%s::text[], t.status), t.created_at DESC, t.id LIMIT 1''',
        (owner, model_id, model_asset_id, statuses, Jsonb(snapshot), statuses)).fetchone()
    if hit:
        if not preview_only:
            conn.execute('UPDATE tryons SET preview_only=false WHERE id=%s AND preview_only', (hit['id'],))
        conn.execute('''INSERT INTO tryon_reused_requests(operation_key, tryon_id, retry_of)
                        VALUES (%s,%s,%s)''', (key, hit['id'], retry_of))
        return tryon_details(history_row(conn, hit['id'], owner))

    row = conn.execute('''INSERT INTO tryons(operation_key,retry_of,model_id,model_asset_id,generation_model,preview_only,owner_id)
                          VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id''',
                       (key, retry_of, model_id, model_asset_id, generation_model, preview_only, owner)).fetchone()
    for slot, (garment_id, asset_id) in items.items():
        conn.execute('INSERT INTO tryon_items(tryon_id,category,garment_id,asset_id) VALUES (%s,%s,%s,%s)',
                     (row['id'], slot, garment_id, asset_id))
    return tryon_details(history_row(conn, row['id'], owner))


@router.post('/tryons')
def create_tryon(body: Outfit, owner: Owner):
    key = f'{owner}:{body.operation_key}'
    with db.connect() as conn:
        existing, retry_of = find_operation(conn, key, owner)
        if existing:
            ids = {category: str(value) for category, value in body.items.items()}
            if retry_of or existing['model_id'] != body.model_id or existing['items'] != ids:
                raise HTTPException(409, '操作键已用于另一套搭配')
            return tryon_details(existing)
        require_active(body.model_id)
        model = require_row(conn.execute('SELECT asset_id FROM models WHERE id=%s', (body.model_id,)).fetchone(),
                            '模特不存在')
        items = {}
        for category, garment_id in body.items.items():
            item = require_row(conn.execute('''SELECT g.category,coalesce(s.product_id,g.asset_id) AS asset_id,g.audience
                FROM account_garments g LEFT JOIN starter_items s ON s.asset_id=g.asset_id
                WHERE g.id=%s AND g.owner_id=%s FOR SHARE OF g''',
                                            (garment_id, owner)).fetchone(), '单品不存在')
            require_compatible(body.model_id, item['audience'])
            if item['category'] != category:
                raise HTTPException(422, '所选单品与穿搭位置不符')
            items[category] = (garment_id, item['asset_id'])
        return submit_snapshot(conn, key, body.model_id, model['asset_id'], items,
                               db.generation_model(), owner)


@router.get('/tryons')
def tryons(owner: Owner):
    with db.connect() as conn:
        return [tryon_details(row) for row in conn.execute(HISTORY_QUERY + ' WHERE t.owner_id=%s AND NOT t.preview_only ORDER BY t.created_at DESC,t.id', (owner,))]


@router.get('/tryons/{tryon_id}')
def get_tryon(tryon_id: UUID, owner: Owner):
    with db.connect() as conn:
        return tryon_details(history_row(conn, tryon_id, owner))


@router.post('/tryons/{tryon_id}/retry')
def retry(tryon_id: UUID, body: Operation, owner: Owner):
    key = f'{owner}:{body.operation_key}'
    with db.connect() as conn:
        existing, retry_of = find_operation(conn, key, owner)
        if existing:
            if retry_of != tryon_id:
                raise HTTPException(409, '操作键已用于另一任务')
            return tryon_details(existing)
        previous = history_row(conn, tryon_id, owner)
        if previous['status'] not in ('failed', 'uncertain'):
            raise HTTPException(409, '仅失败或结果待确认的试穿支持重试')
        require_active(previous['model_id'])
        rows = conn.execute('''SELECT i.category,i.garment_id,i.asset_id,g.audience FROM tryon_items i
                              JOIN garments g ON g.id=i.garment_id WHERE i.tryon_id=%s FOR SHARE OF g''',
                            (tryon_id,)).fetchall()
        for row in rows:
            require_compatible(previous['model_id'], row['audience'])
        items = {row['category']: (row['garment_id'], row['asset_id']) for row in rows}
        result = submit_snapshot(conn, key, previous['model_id'], previous['model_asset_id'],
                                 items, previous['generation_model'], owner, retry_of=tryon_id)
        conn.execute('UPDATE preview_layers SET source_id=%s WHERE source_id=%s AND layer_asset_id IS NULL',
                     (result['id'], tryon_id))
        return result
