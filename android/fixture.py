"""Opt-in local Android test server, run inside a disposable Compose container.

Reuse the backend tests' temporary schema, in-memory object store and synthetic
account. Never call a real mail or image provider from this server.
"""
import os
import threading
from pathlib import Path

import uvicorn

os.environ["WEARFLOW_TEST_DATABASE_URL"] = os.environ["DATABASE_URL"]
os.environ.pop("DASHSCOPE_API_KEY", None)

from test_backend_workflow import BackendWorkflow, ai, worker
from backend.main import app


def process(stop):
    while not stop.wait(0.3):
        worker.run_one("uploads")
        worker.run_one("tryons")


if __name__ == "__main__":
    case = BackendWorkflow()
    stop = threading.Event()
    thread = threading.Thread(target=process, args=(stop,), daemon=True)
    try:
        case.setUp()
        ai.recognize = lambda image: [dict(category="top", color="测试蓝", audience="unisex", bbox=[0, 0, 1, 1])]
        ai.extract = lambda original, item: original
        ai.try_on = lambda *args, **kwargs: Path("/app/backend/starter_media/v1/young-woman.webp").read_bytes()
        thread.start()
        uvicorn.run(app, host="0.0.0.0", port=8093)
    finally:
        stop.set()
        if thread.is_alive():
            thread.join()
        case.doCleanups()
