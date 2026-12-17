from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core.accounts import Owner
from backend.core import db, starter
from .common import Audience, Category, MODEL_AUDIENCES, asset_url, require_row

router = APIRouter()


CATEGORY_NAMES = {'top': '上装', 'bottom': '下装', 'shoes': '鞋子'}


def garment(row):
    name = ' '.join(part for part in (row['color'], row['pattern'], CATEGORY_NAMES[row['category']]) if part)
    data = {**{k: row[k] for k in ('id', 'category', 'color', 'pattern', 'material', 'audience')},
            'name': name, 'image_url': asset_url(row.get('product_id') or row['asset_id']), 'upload_id': row['upload_id'],
            'original_url': asset_url(row['original_id'])}
    if row.get('starter_name'):
        if row.get('community_key'):
            data['community_key'] = row['community_key']
        data.update(name=row['starter_name'], original_url=None,
                    previews={asset_url(model): url for model, url in row['previews'].items()})
    return data


@router.get('/garments')
def garments(owner: Owner, category: Category | None = None, model_id: str | None = None):
    if model_id is not None and model_id not in MODEL_AUDIENCES:
        raise HTTPException(422, '无效的模特')
    audience = MODEL_AUDIENCES.get(model_id)
    return wardrobe(owner, category, audience)


class CommunitySelection(BaseModel):
    keys: list[str] = Field(min_length=1, max_length=3)


@router.post('/garments/community')
def add_community(body: CommunitySelection, owner: Owner):
    slots = {starter.COMMUNITY_ITEMS[k][1] for k in body.keys if k in starter.COMMUNITY_ITEMS}
    if len(slots) != len(body.keys):
        raise HTTPException(422, '请选择有效的社区单品，每个部位限一件')
    return {'garments': wardrobe(owner, keys=body.keys)}


def wardrobe(owner, category=None, audience=None, keys=()):
    with db.connect() as conn:
        starter.provision(conn, owner, keys)
        rows = conn.execute('''SELECT g.*,c.upload_id,u.original_id,s.name AS starter_name,s.community_key,s.product_id,
                               (SELECT jsonb_object_agg(l.model_asset_id,l.image_url) FROM starter_layers l
                                WHERE l.garment_asset_id=s.asset_id) AS previews FROM garments g
                               JOIN candidates c ON c.id=g.candidate_id JOIN uploads u ON u.id=c.upload_id
                               LEFT JOIN starter_items s ON s.asset_id=u.starter_asset_id
                               WHERE u.owner_id=%s AND (%s::text IS NULL OR g.category=%s) AND (%s::text IS NULL OR g.audience IN ('unisex', %s))
                               ORDER BY (s.asset_id IS NOT NULL),g.created_at DESC,s.name,g.id''', (owner, category, category, audience, audience))
        return [garment(row) for row in rows]

class AudienceEdit(BaseModel):
    audience: Audience


@router.patch('/garments/{garment_id}')
def edit_audience(garment_id: UUID, body: AudienceEdit, owner: Owner):
    with db.connect() as conn:
        row = require_row(conn.execute('UPDATE garments SET audience=%s WHERE id=%s AND id IN (SELECT id FROM account_garments WHERE owner_id=%s) RETURNING candidate_id',
                                      (body.audience, garment_id, owner)).fetchone(), '单品不存在')
        conn.execute('UPDATE candidates SET audience=%s WHERE id=%s', (body.audience, row['candidate_id']))
        return {'id': garment_id, 'audience': body.audience}
