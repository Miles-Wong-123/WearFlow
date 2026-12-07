"""Durable upload and try-on processing. Each claim has its own fencing token."""

import hashlib
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import Event, Thread
from uuid import uuid4

from botocore.exceptions import ClientError
from psycopg import sql
from psycopg.types.json import Jsonb

from backend.core import db, storage
from backend.services import ai, preview

log = logging.getLogger(__name__)
LEASE_SECONDS = 90
POLL_SECONDS = 5


def query_for(table, statement):
    return sql.SQL(statement).format(table=sql.Identifier(table))


def claim(table):
    with db.connect() as conn:
        capacity = True
        if table == 'tryons':
            # Count remote jobs between polls too. Coordinate claimers across worker processes.
            conn.execute('SELECT pg_advisory_xact_lock(730244018)')
            capacity = conn.execute("SELECT count(*) < 2 AS available FROM tryons WHERE status='processing'").fetchone()['available']
        return conn.execute(query_for(table, '''WITH next AS (
                SELECT id FROM {table}
                WHERE (status='queued' AND %s AND (lease_until IS NULL OR lease_until <= now()))
                   OR (status='processing' AND lease_until <= now())
                ORDER BY (status='processing') DESC, created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
            UPDATE {table} j SET status='processing', lease_owner=%s, lease_until=now()+%s*interval '1 second'
            FROM next WHERE j.id=next.id RETURNING j.*'''), (capacity, uuid4(), LEASE_SECONDS)).fetchone()


def update_owned(table, job, assignments, *values):
    with db.connect() as conn:
        result = conn.execute(query_for(table, 'UPDATE {table} SET ' + assignments +
                                        " WHERE id=%s AND lease_owner=%s AND status='processing'"),
                              (*values, job['id'], job['lease_owner']))
        return result.rowcount == 1


@contextmanager
def heartbeat(table, job):
    stopped = Event()

    def renew():
        while not stopped.wait(LEASE_SECONDS / 3):
            try:
                if not update_owned(table, job, "lease_until=now()+%s*interval '1 second'", LEASE_SECONDS):
                    break
            except Exception as exc:
                log.warning('Lease renewal failed for %s (%s)', job['id'], type(exc).__name__)

    thread = Thread(target=renew, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join(timeout=2)


def finish_error(table, job, status, message):
    update_owned(table, job, 'status=%s,error=%s,lease_owner=NULL,lease_until=NULL', status, message)


def dispatch(table, job):
    return update_owned(table, job, 'dispatched=true')


def owned(conn, table, job):
    return conn.execute(query_for(table, '''SELECT id FROM {table} WHERE id=%s AND lease_owner=%s
                                            AND status='processing' FOR UPDATE'''),
                        (job['id'], job['lease_owner'])).fetchone()


class InvalidInputImage(Exception):
    """A stored input is missing or its bytes differ from the recorded image."""


def missing_object(exc):
    return exc.response.get('Error', {}).get('Code') in ('NoSuchKey', 'NotFound', '404')


def asset_bytes(asset_id):
    with db.connect() as conn:
        row = conn.execute('SELECT object_key,sha256 FROM assets WHERE id=%s', (asset_id,)).fetchone()
    try:
        data = storage.get(row['object_key'])
    except ClientError as exc:
        if missing_object(exc):
            raise InvalidInputImage('参考图片已缺失，请恢复图片或重新上传。') from exc
        raise
    if hashlib.sha256(data).hexdigest() != row['sha256']:
        raise InvalidInputImage('参考图片校验失败，请恢复图片或重新上传。')
    return data


def process_upload(job):
    if job['dispatched']:
        finish_error('uploads', job, 'uncertain', '处理已中断。请补传清晰单品照，或重新上传原图。')
        return
    try:
        original = db.jpeg(db.decode_image(asset_bytes(job['original_id']))[1])
    except (InvalidInputImage, ValueError) as exc:
        finish_error('uploads', job, 'failed', str(exc))
        return
    if not dispatch('uploads', job):
        return
    try:
        detections = ai.recognize(original)
        if not detections:
            finish_error('uploads', job, 'failed', '未识别出可用衣物，请补传清晰单品照。')
            return
        if not update_owned('uploads', job, 'total_items=%s, completed_items=0', len(detections)):
            return
        previews = {}
        # Admit at most two billable calls at once. Later pairs wait for this pair to succeed.
        batch_size = 1 if os.getenv('WEARFLOW_EXTRACTION_CONCURRENCY') == '1' else 2
        with ThreadPoolExecutor(max_workers=batch_size) as pool:
            for start in range(0, len(detections), batch_size):
                batch = detections[start:start + batch_size]
                indices = {pool.submit(ai.extract, original, item): index
                           for index, item in enumerate(batch, start)}
                for future in as_completed(indices):
                    index = indices[future]
                    data = future.result()
                    mime, _ = db.decode_image(data)
                    previews[index] = (data, mime)
                    if not update_owned('uploads', job, 'completed_items=%s', len(previews)):
                        return
    except ai.UncertainGeneration:
        finish_error('uploads', job, 'uncertain', '服务未确认图片处理结果。可补传清晰单品照。')
        return
    except ai.ProviderError as exc:
        finish_error('uploads', job, 'failed', str(exc))
        return
    except Exception as exc:
        log.warning('Upload processing failed for %s (%s)', job['id'], type(exc).__name__)
        finish_error('uploads', job, 'failed', '识别或提取失败，请检查模型配置或补传清晰单品照。')
        return
    with db.connect() as conn:
        if not owned(conn, 'uploads', job):
            return
        for ordinal, candidate in enumerate(detections):
            data, mime = previews[ordinal]
            asset = db.save_asset(conn, data, mime, 'candidates')
            conn.execute('''INSERT INTO candidates(upload_id,ordinal,asset_id,bbox,category,color,pattern,material,audience)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                         (job['id'], ordinal, asset, Jsonb(candidate['bbox']), candidate['category'],
                          candidate.get('color') or '', candidate.get('pattern') or '', candidate.get('material') or None,
                          candidate.get('audience')))
        conn.execute("UPDATE uploads SET status='ready',lease_owner=NULL,lease_until=NULL WHERE id=%s", (job['id'],))


def result_key(job):
    return f"tryons/{job['id']}/result.jpg"


def recover_result(job):
    """Only confirmed absence permits a decision about contacting the provider."""
    try:
        data = storage.get(result_key(job))
    except ClientError as exc:
        if missing_object(exc):
            return False
        raise
    try:
        mime, _ = db.decode_image(data)
    except ValueError:
        finish_error('tryons', job, 'failed', '已保存的结果图片损坏，请重新生成。')
        return True
    with db.connect() as conn:
        if owned(conn, 'tryons', job):
            result = db.record_asset(conn, result_key(job), data, mime)
            conn.execute("""UPDATE tryons SET result_id=%s,status='succeeded',error=NULL,lease_owner=NULL,
                            lease_until=NULL WHERE id=%s""", (result, job['id']))
    return True


def schedule_poll(job, task_id):
    if job['poll_deadline'] and datetime.now(timezone.utc) >= job['poll_deadline']:
        finish_error('tryons', job, 'uncertain', '上游任务超过 24 小时仍未返回可用结果。可主动重试。')
        return
    update_owned('tryons', job, """provider_task_id=%s,lease_owner=NULL,
                 poll_deadline=COALESCE(poll_deadline,now()+interval '24 hours'),
                 lease_until=now()+%s*interval '1 second'""", task_id, POLL_SECONDS)


def process_tryon(job):
    if job['dispatched']:
        if recover_result(job):
            return
        if not job['provider_task_id']:
            finish_error('tryons', job, 'uncertain', '生成已提交，但服务未确认结果。可主动重试。')
            return
    task_id = job['provider_task_id']
    if not task_id:
        with db.connect() as conn:
            rows = conn.execute('SELECT category,asset_id FROM tryon_items WHERE tryon_id=%s',
                                (job['id'],)).fetchall()
        try:
            model = asset_bytes(job['model_asset_id'])
            items = {row['category']: asset_bytes(row['asset_id']) for row in rows}
        except InvalidInputImage as exc:
            finish_error('tryons', job, 'failed', str(exc))
            return
        if not dispatch('tryons', job):
            return
    try:
        if task_id:
            data = ai.poll_try_on(task_id)
        elif os.getenv('DASHSCOPE_TRYON_MODE', 'async') == 'async':
            task_id = ai.submit_try_on(model, items, image_model=job['generation_model'])
            data = None
        else:
            data = ai.try_on(model, items, image_model=job['generation_model'])
    except ai.RateLimited as exc:
        retries = job['throttle_retries']
        if retries >= 4:
            finish_error('tryons', job, 'failed', ai.THROTTLE_EXHAUSTED)
        else:
            delay = max(15 * 2**retries, exc.retry_after)
            update_owned('tryons', job, """status='queued', dispatched=false, lease_owner=NULL,
                         lease_until=now()+%s*interval '1 second', throttle_retries=throttle_retries+1""", delay)
        return
    except ai.UncertainGeneration:
        if task_id:
            schedule_poll(job, task_id)
        else:
            finish_error('tryons', job, 'uncertain', '上游受理状态未知，请确认后主动重试。')
        return
    except ai.ProviderError as exc:
        finish_error('tryons', job, 'failed', str(exc))
        return
    except Exception as exc:
        log.warning('Try-on provider failed for %s (%s)', job['id'], type(exc).__name__)
        finish_error('tryons', job, 'failed', '生成服务未能完成试穿。请检查服务配置或重试。')
        return
    if data is None:
        schedule_poll(job, task_id)
        return
    mime, _ = db.decode_image(data)
    with db.connect() as conn:
        if not owned(conn, 'tryons', job):
            return
        storage.put(result_key(job), data, mime)
    # Verify object readability before publishing it. On interruption the next
    # lease holder follows the very same path, without requesting another image.
    if not recover_result(job):
        raise RuntimeError('Result upload is not yet readable')


def run_one(table):
    job = claim(table)
    if job is None:
        return False
    with heartbeat(table, job):
        if table == 'tryons':
            process_tryon(job)
        else:
            process_upload(job)
    return True


def prepare_one_layer():
    # Lock only the layer row. No paid calls are made here; a crash permits a local recompute.
    with db.connect() as conn:
        layer = conn.execute('''SELECT l.*,t.result_id FROM preview_layers l JOIN tryons t ON t.id=l.source_id
            WHERE l.layer_asset_id IS NULL AND l.error IS NULL AND t.status='succeeded'
            ORDER BY t.created_at LIMIT 1 FOR UPDATE OF l SKIP LOCKED''').fetchone()
        if not layer:
            return False
        try:
            image = preview.make_layer(asset_bytes(layer['model_asset_id']), asset_bytes(layer['result_id']),
                                       layer['category'])
        except (InvalidInputImage, ValueError, OSError) as exc:
            conn.execute('UPDATE preview_layers SET error=%s WHERE id=%s', (str(exc), layer['id']))
            return True
        digest = hashlib.sha256(image).hexdigest()
        key = f"preview-layers/{layer['id']}/{digest}.png"
        storage.put(key, image, 'image/png')
        asset = db.record_asset(conn, key, image, 'image/png')
        conn.execute('UPDATE preview_layers SET layer_asset_id=%s WHERE id=%s', (asset, layer['id']))
    return True


def main():
    logging.basicConfig(level=logging.INFO)
    db.migrate()
    log.info('WearFlow worker ready')
    while True:
        worked = False
        for table in ('tryons', 'uploads'):
            try:
                worked = run_one(table) or worked
            except Exception as exc:
                # An unavailable database/object store may recover. Keep the lease
                # and let expiry drive recovery instead of invoking generation again.
                log.warning('Worker could not finish %s (%s)', table, type(exc).__name__)
        try:
            worked = prepare_one_layer() or worked
        except Exception as exc:
            log.warning('Could not prepare preview layer (%s)', type(exc).__name__)
        if not worked:
            time.sleep(1)


if __name__ == '__main__':
    main()
