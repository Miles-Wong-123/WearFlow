"""Run one paid, synchronous provider probe and retain a local visual comparison.

python -m scripts.probe_ai --out .runtime/probe-top try-on --model person.jpg --top shirt.jpg
python -m scripts.probe_ai --out .runtime/probe-full try-on --model person.jpg --top shirt.jpg --bottom pants.jpg --shoes shoes.jpg
python -m scripts.probe_ai --out .runtime/probe-recognize recognize --source outfit.jpg
"""
import argparse
import hashlib
import json
import logging
import os
import time
from pathlib import Path

from PIL import Image, ImageDraw

from backend.services import ai


class _Measurements(logging.Handler):
    def __init__(self):
        super().__init__()
        self.calls = []

    def emit(self, record):
        if hasattr(record, "provider_measurement"):
            self.calls.append(record.provider_measurement)


def _comparison(pictures, path):
    width, height = 380, 560
    sheet = Image.new("RGB", (len(pictures) * width, height), "white")
    draw = ImageDraw.Draw(sheet)
    for i, (label, data) in enumerate(pictures):
        image = ai._load_image(data)
        image.thumbnail((width - 16, height - 50), Image.Resampling.LANCZOS)
        x = i * width
        draw.text((x + 8, 6), label.upper(), fill="black", font_size=22)
        sheet.paste(image, (x + (width - image.width)//2, 38 + (height - 48 - image.height)//2))
    sheet.save(path, "JPEG", quality=92)


def main(argv=None):
    parser = argparse.ArgumentParser(description="向配置的千问服务提交一次付费样图验证并保存对照图与调用记录。")
    parser.add_argument("--out", type=Path, required=True, help="新的本地输出目录")
    sub = parser.add_subparsers(dest="mode", required=True)
    tryon = sub.add_parser("try-on")
    tryon.add_argument("--model", type=Path, required=True)
    for slot in ai.SLOTS:
        tryon.add_argument("--" + slot, type=Path)
    recognize = sub.add_parser("recognize")
    recognize.add_argument("--source", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.mode == "try-on":
        paths = [(slot, getattr(args, slot)) for slot in ("model", *ai.SLOTS) if getattr(args, slot)]
        if len(paths) < 2:
            parser.error("请至少指定一个单品。")
        model_name = ai._image_model()
    else:
        paths = [("source", args.source)]
        model_name = os.environ.get("DASHSCOPE_VISION_MODEL") or "qwen3-vl-plus"
    for _, source in paths:
        if not source.is_file() or source.stat().st_size > ai.MAX_IMAGE_BYTES:
            parser.error("参考图不存在或超过图片大小限制。")
    if args.out.exists():
        parser.error("请指定一个新的输出目录，以保留之前的结果。")
    args.out.mkdir(parents=True)
    photos = []
    started = time.monotonic()
    capture = _Measurements()
    previous = ai.LOG.level
    ai.LOG.addHandler(capture)
    ai.LOG.setLevel(logging.INFO)
    report = {"mode": args.mode, "provider_model": model_name, "inputs": [], "requests": capture.calls,
              "billing_reference": "https://www.alibabacloud.com/help/en/model-studio/models"}
    if model_name == "qwen-image-3.0":
        report["billing_reference"] = "https://www.alibabacloud.com/help/en/model-studio/qwen-image-3-0"
    try:
        report["provider_origin"] = ai._endpoint()
        for slot, path in paths:
            data = path.read_bytes()
            image = ai._load_image(data)
            image.save(args.out / f"input-{slot}.jpg", "JPEG", quality=93)
            photos.append((slot, data))
            report["inputs"].append({"slot": slot, "source_sha256": hashlib.sha256(data).hexdigest()})
        if args.mode == "try-on":
            data = dict(photos)
            person = data.pop("model")
            result = ai.try_on(person, data, image_model=model_name)
            (args.out / "result.jpg").write_bytes(result)
            photos.append(("result", result))
            report["reference_image_count"] = capture.calls[-1]["reference_image_count"]
        else:
            garment_data = ai.recognize(photos[0][1])
            report["candidates"] = garment_data
            image = ai._load_image(photos[0][1])
            draw = ImageDraw.Draw(image)
            for candidate in garment_data:
                left, top, right, bottom = candidate["bbox"]
                box = (left*image.width, top*image.height, right*image.width, bottom*image.height)
                draw.rectangle(box, outline="#e31b2b", width=3)
                draw.text(box[:2], candidate["category"], fill="white", stroke_width=2, stroke_fill="black")
            photos.append(("detections", ai._jpeg(image)))
        report["status"] = "success"
    except ai.ProviderError as error:
        report["status"] = "uncertain" if isinstance(error, ai.UncertainGeneration) else "failed"
        report["error"] = str(error)
    finally:
        ai.LOG.removeHandler(capture)
        ai.LOG.setLevel(previous)
        if photos:
            _comparison(photos, args.out / "comparison.jpg")
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.out / "report.json")
    return 0 if report["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
