from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import db, storage

Category = Literal['top', 'bottom', 'shoes']
Label = Annotated[str, Field(max_length=120)]
Key = Annotated[str, Field(min_length=1, max_length=128, pattern=r'\S')]
CATEGORY_NAMES = {'top': '上装', 'bottom': '下装', 'shoes': '鞋子'}
MAX_UPLOAD = 20 * 1024 * 1024


@asynccontextmanager
async def lifespan(app):
    db.migrate()
    yield


app = FastAPI(title='WearFlow', lifespan=lifespan)


def asset_url(asset_id):
    return f'/api/assets/{asset_id}' if asset_id else None


def require_row(row, detail):
    if not row:
        raise HTTPException(404, detail)
    return row


@app.get('/api/health')
def health():
    with db.connect() as conn:
        conn.execute('SELECT 1')
    return {'status': 'ok'}


@app.get('/api/models')
def models():
    with db.connect() as conn:
        rows = conn.execute('SELECT id,name,asset_id,thumbnail_id FROM models ORDER BY created_at,id')
        return [dict(id=r['id'], name=r['name'], image_url=asset_url(r['asset_id']),
                     thumbnail_url=asset_url(r['thumbnail_id'])) for r in rows]


def garment(row):
    name = ' '.join(part for part in (row['color'], row['pattern'], CATEGORY_NAMES[row['category']]) if part)
    return {**{k: row[k] for k in ('id', 'category', 'color', 'pattern', 'material')},
            'name': name, 'image_url': asset_url(row['asset_id']), 'upload_id': row['upload_id'],
            'original_url': asset_url(row['original_id'])}


@app.get('/api/garments')
def garments(category: Category | None = None):
    with db.connect() as conn:
        rows = conn.execute('''SELECT g.*,c.upload_id,u.original_id FROM garments g
                               JOIN candidates c ON c.id=g.candidate_id JOIN uploads u ON u.id=c.upload_id
                               WHERE (%s::text IS NULL OR g.category=%s) ORDER BY g.created_at DESC,g.id''', (category, category))
        return [garment(row) for row in rows]


@app.get('/api/assets/{asset_id}')
def get_asset(asset_id: UUID, download: bool = False):
    with db.connect() as conn:
        row = require_row(conn.execute('SELECT * FROM assets WHERE id=%s', (asset_id,)).fetchone(),
                          '图片不存在')
    try:
        data = storage.get(row['object_key'])
    except Exception as exc:
        raise HTTPException(503, '图片存储暂不可用') from exc
    headers = {'Cache-Control': 'private, max-age=31536000, immutable', 'X-Content-Type-Options': 'nosniff'}
    if download:
        ext = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}[row['content_type']]
        headers['Content-Disposition'] = f'attachment; filename="wearflow-{asset_id}.{ext}"'
    return Response(data, media_type=row['content_type'], headers=headers)


def upload_details(conn, upload_id):
    row = require_row(conn.execute('SELECT * FROM uploads WHERE id=%s', (upload_id,)).fetchone(),
                      '上传记录不存在')
    candidates = conn.execute('''SELECT c.*, g.id IS NOT NULL AS confirmed FROM candidates c
                                 LEFT JOIN garments g ON g.candidate_id=c.id WHERE c.upload_id=%s
                                 ORDER BY c.ordinal''', (upload_id,))
    return {'id': row['id'], 'status': row['status'], 'mode': row['mode'], 'error': row['error'],
            'created_at': row['created_at'], 'completed_items': row['completed_items'],
            'total_items': row['total_items'], 'original_url': asset_url(row['original_id']), 'candidates': [
                {**{k: candidate[k] for k in ('id', 'category', 'color', 'pattern', 'material', 'confirmed')},
                 'image_url': asset_url(candidate['asset_id'])} for candidate in candidates]}


@app.post('/api/uploads', status_code=201)
def upload(file: Annotated[UploadFile, File()], mode: Annotated[Literal['auto', 'manual'], Form()] = 'auto'):
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, '图片超过 20 MiB')
    try:
        mime, image = db.decode_image(data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with db.connect() as conn:
        original_id = db.save_asset(conn, data, mime, 'uploads')
        status = 'ready' if mode == 'manual' else 'queued'
        row = conn.execute('''INSERT INTO uploads(original_id,mode,status) VALUES (%s,%s,%s) RETURNING id''',
                           (original_id, mode, status)).fetchone()
        if mode == 'manual':
            asset_id = db.save_asset(conn, db.jpeg(image), 'image/jpeg', 'candidates')
            conn.execute('''INSERT INTO candidates(upload_id,asset_id,ordinal,category) VALUES (%s,%s,0,'top')''',
                         (row['id'], asset_id))
        return upload_details(conn, row['id'])


@app.get('/api/uploads/{upload_id}')
def get_upload(upload_id: UUID):
    with db.connect() as conn:
        return upload_details(conn, upload_id)


class CandidateEdit(BaseModel):
    id: UUID
    category: Category
    color: Label = ''
    pattern: Label = ''
    material: Label | None = None


class Confirmation(BaseModel):
    items: list[CandidateEdit] = Field(min_length=1, max_length=64)


@app.post('/api/uploads/{upload_id}/confirm')
def confirm(upload_id: UUID, body: Confirmation):
    if len({item.id for item in body.items}) != len(body.items):
        raise HTTPException(422, '请勿重复选择同一件候选衣物')
    with db.connect() as conn:
        upload_row = require_row(conn.execute('SELECT status,original_id FROM uploads WHERE id=%s FOR UPDATE',
                                              (upload_id,)).fetchone(), '上传记录不存在')
        if upload_row['status'] != 'ready':
            raise HTTPException(409, '候选衣物尚不能入库')
        saved = []
        for item in body.items:
            candidate = require_row(conn.execute('SELECT asset_id FROM candidates WHERE id=%s AND upload_id=%s',
                                                  (item.id, upload_id)).fetchone(), '该照片无此候选衣物')
            values = (item.category, item.color.strip(), item.pattern.strip(), (item.material or '').strip() or None)
            row = conn.execute('''INSERT INTO garments(candidate_id,asset_id,category,color,pattern,material)
                                  VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (candidate_id) DO NOTHING RETURNING *''',
                               (item.id, candidate['asset_id'], *values)).fetchone()
            if row:
                conn.execute('UPDATE candidates SET category=%s,color=%s,pattern=%s,material=%s WHERE id=%s',
                             (*values, item.id))
            else:
                row = conn.execute('SELECT * FROM garments WHERE candidate_id=%s', (item.id,)).fetchone()
            saved.append(garment({**row, 'original_id': upload_row['original_id'], 'upload_id': upload_id}))
        return {'garments': saved}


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


@app.post('/api/tryons')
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


@app.get('/api/tryons')
def tryons():
    with db.connect() as conn:
        return [tryon_details(row) for row in conn.execute(HISTORY_QUERY + ' ORDER BY t.created_at DESC,t.id')]


@app.get('/api/tryons/{tryon_id}')
def get_tryon(tryon_id: UUID):
    with db.connect() as conn:
        return tryon_details(history_row(conn, tryon_id))


@app.post('/api/tryons/{tryon_id}/retry')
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


for static_root in (Path('/app/static'), Path(__file__).resolve().parents[1] / 'web/dist'):
    if (static_root / 'index.html').is_file():
        app.mount('/', StaticFiles(directory=static_root, html=True), name='workbench')
        break
