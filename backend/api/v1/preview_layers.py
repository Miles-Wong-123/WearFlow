from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import BaseModel

from backend.core.accounts import Owner
from backend.core import db, starter
from backend.services.ai import THROTTLE_EXHAUSTED
from .common import asset_url, require_compatible, require_row
from .tryons import require_active, submit_snapshot

router = APIRouter()


class Selection(BaseModel):
    model_id: str
    garment_id: UUID


def details(conn, layer_id, owner):
    row = require_row(conn.execute('''SELECT l.id,l.layer_asset_id,l.error,t.status,t.throttle_retries,t.error AS source_error
        FROM preview_layers l JOIN tryons t ON t.id=l.source_id WHERE l.id=%s AND t.owner_id=%s''', (layer_id, owner)).fetchone(),
        '预览图层不存在')
    status = row['status']
    if row['layer_asset_id']:
        status = 'ready'
    elif row['error']:
        status = 'failed'
    elif status == 'succeeded':
        status = 'processing'
    return {'id': row['id'], 'status': status, 'image_url': asset_url(row['layer_asset_id']),
            'error': row['error'] or row['source_error'],
            'throttled': status == 'queued' and row['throttle_retries'] > 0,
            'can_retry': status == 'failed' and row['source_error'] == THROTTLE_EXHAUSTED}


def prepare(conn, model_id, garment_id, owner):
    require_active(model_id)
    # Always take the canonical lock first for a shared pose. Resolve versions under
    # the model locks so simultaneous requests from both tabs queue at most one job.
    for mid in sorted({model_id, 'young-man'}):
        conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,3))', (mid,))
    models = {r['id']: r for r in conn.execute("""SELECT m.id,m.asset_id,a.object_key
        FROM models m JOIN assets a ON a.id=m.asset_id WHERE m.id=ANY(%s)""", (list(starter.STANDING_ASSETS),))}
    model = require_row(models.get(model_id), '模特不存在')
    garment = require_row(conn.execute('SELECT asset_id,category,audience FROM account_garments WHERE id=%s AND owner_id=%s FOR SHARE',
                                       (garment_id, owner)).fetchone(), '单品不存在')
    require_compatible(model_id, garment['audience'])
    preset = conn.execute('SELECT id,image_url FROM starter_layers WHERE model_asset_id=%s AND garment_asset_id=%s',
                          (model['asset_id'], garment['asset_id'])).fetchone()
    if preset:
        return {**preset, 'status': 'ready', 'error': None, 'throttled': False, 'can_retry': False}
    if garment['audience'] == 'unisex' and all(
            models.get(mid, {}).get('object_key') == key for mid, key in starter.STANDING_ASSETS.items()):
        model_id = 'young-man'
        model = models[model_id]
    versions = (model_id, model['asset_id'], garment_id, garment['asset_id'], garment['category'])
    layer = conn.execute('''SELECT id FROM preview_layers WHERE model_id=%s AND model_asset_id=%s
        AND garment_id=%s AND garment_asset_id=%s AND category=%s''', versions).fetchone()
    if not layer:
        source = submit_snapshot(conn, str(uuid4()), model_id, model['asset_id'],
                                 {garment['category']: (garment_id, garment['asset_id'])},
                                 db.generation_model(), owner, preview_only=True)
        layer = conn.execute('''INSERT INTO preview_layers(model_id,model_asset_id,garment_id,garment_asset_id,
            category,source_id) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id''', (*versions, source['id'])).fetchone()
    return details(conn, layer['id'], owner)


@router.post('/preview-layers')
def prepare_layer(body: Selection, owner: Owner):
    with db.connect() as conn:
        return prepare(conn, body.model_id, body.garment_id, owner)


@router.get('/preview-layers/{layer_id}')
def get_layer(layer_id: UUID, owner: Owner):
    with db.connect() as conn:
        preset = conn.execute('SELECT id,image_url FROM starter_layers WHERE id=%s', (layer_id,)).fetchone()
        if preset:
            return {**preset, 'status': 'ready', 'error': None, 'throttled': False, 'can_retry': False}
        return details(conn, layer_id, owner)

@router.post('/preview-layers/{layer_id}/retry')
def retry_throttled_layer(layer_id: UUID, owner: Owner):
    with db.connect() as conn:
        row = require_row(conn.execute('''SELECT l.model_id,g.audience FROM preview_layers l
            JOIN account_garments g ON l.garment_id=g.id WHERE l.id=%s AND g.owner_id=%s FOR SHARE OF g''', (layer_id, owner)).fetchone(), '预览图层不存在')
        require_compatible(row['model_id'], row['audience'])
        conn.execute('''UPDATE tryons t SET status='queued', dispatched=false, error=NULL, lease_until=NULL,
                        throttle_retries=0 FROM preview_layers l
                        WHERE l.id=%s AND l.source_id=t.id AND l.layer_asset_id IS NULL AND l.error IS NULL
                          AND t.status='failed' AND t.error=%s AND t.provider_task_id IS NULL''',
                     (layer_id, THROTTLE_EXHAUSTED))
        return details(conn, layer_id, owner)
