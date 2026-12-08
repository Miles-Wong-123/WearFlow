from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend.core.accounts import Owner
from backend.core import db
from .common import Audience, Category, compatible, asset_url, require_row
from .garments import garment
from .preview_layers import prepare
from .tryons import require_active

router = APIRouter()


Label = Annotated[str, Field(max_length=120)]
MAX_UPLOAD = 20 * 1024 * 1024


def upload_details(conn, upload_id, owner):
    row = require_row(conn.execute('SELECT * FROM uploads WHERE id=%s AND owner_id=%s', (upload_id, owner)).fetchone(),
                      '上传记录不存在')
    candidates = conn.execute('''SELECT c.*, g.id IS NOT NULL AS confirmed FROM candidates c
                                 LEFT JOIN garments g ON g.candidate_id=c.id WHERE c.upload_id=%s
                                 ORDER BY c.ordinal''', (upload_id,))
    return {'id': row['id'], 'status': row['status'], 'mode': row['mode'], 'error': row['error'],
            'created_at': row['created_at'], 'completed_items': row['completed_items'],
            'total_items': row['total_items'], 'original_url': asset_url(row['original_id']), 'candidates': [
                {**{k: candidate[k] for k in ('id', 'category', 'color', 'pattern', 'material', 'audience', 'confirmed')},
                 'image_url': asset_url(candidate['asset_id'])} for candidate in candidates]}


@router.post('/uploads', status_code=201)
def upload(owner: Owner, file: Annotated[UploadFile, File()], mode: Annotated[Literal['auto', 'manual'], Form()] = 'auto',
           preview_model_id: Annotated[str | None, Form()] = None):
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, '图片超过 20 MiB')
    try:
        mime, image = db.decode_image(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with db.connect() as conn:
        if preview_model_id:
            require_active(preview_model_id)
            require_row(conn.execute('SELECT id FROM models WHERE id=%s', (preview_model_id,)).fetchone(), '模特不存在')
        original_id = db.save_asset(conn, data, mime, 'uploads')
        status = 'ready' if mode == 'manual' else 'queued'
        row = conn.execute('''INSERT INTO uploads(original_id,mode,status,preview_model_id,owner_id) VALUES (%s,%s,%s,%s,%s) RETURNING id''',
                           (original_id, mode, status, preview_model_id, owner)).fetchone()
        if mode == 'manual':
            asset_id = db.save_asset(conn, db.jpeg(image), 'image/jpeg', 'candidates')
            conn.execute('''INSERT INTO candidates(upload_id,asset_id,ordinal,category) VALUES (%s,%s,0,'top')''',
                         (row['id'], asset_id))
        return upload_details(conn, row['id'], owner)


@router.get('/uploads/{upload_id}')
def get_upload(upload_id: UUID, owner: Owner):
    with db.connect() as conn:
        return upload_details(conn, upload_id, owner)


class CandidateEdit(BaseModel):
    id: UUID
    category: Category
    audience: Audience = 'unisex'
    color: Label = ''
    pattern: Label = ''
    material: Label | None = None


class Confirmation(BaseModel):
    items: list[CandidateEdit] = Field(min_length=1, max_length=64)


@router.post('/uploads/{upload_id}/confirm')
def confirm(upload_id: UUID, body: Confirmation, owner: Owner):
    if len({item.id for item in body.items}) != len(body.items):
        raise HTTPException(422, '请勿重复选择同一件候选衣物')
    with db.connect() as conn:
        upload_row = require_row(conn.execute('SELECT status,original_id,preview_model_id FROM uploads WHERE id=%s AND owner_id=%s FOR UPDATE',
                                              (upload_id, owner)).fetchone(), '上传记录不存在')
        if upload_row['status'] != 'ready':
            raise HTTPException(409, '候选衣物尚不能入库')
        saved = []
        for item in body.items:
            candidate = require_row(conn.execute('SELECT asset_id FROM candidates WHERE id=%s AND upload_id=%s',
                                                  (item.id, upload_id)).fetchone(), '该照片无此候选衣物')
            values = (item.category, item.color.strip(), item.pattern.strip(), (item.material or '').strip() or None, item.audience)
            row = conn.execute('''INSERT INTO garments(candidate_id,asset_id,category,color,pattern,material,audience)
                                  VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (candidate_id) DO NOTHING RETURNING *''',
                               (item.id, candidate['asset_id'], *values)).fetchone()
            if row:
                conn.execute('UPDATE candidates SET category=%s,color=%s,pattern=%s,material=%s,audience=%s WHERE id=%s',
                             (*values, item.id))
            else:
                row = conn.execute('SELECT * FROM garments WHERE candidate_id=%s', (item.id,)).fetchone()
            if upload_row['preview_model_id'] and compatible(upload_row['preview_model_id'], row['audience']):
                prepare(conn, upload_row['preview_model_id'], row['id'], owner)
            saved.append(garment({**row, 'original_id': upload_row['original_id'], 'upload_id': upload_id}))
        return {'garments': saved}
