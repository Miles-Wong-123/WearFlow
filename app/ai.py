"""DashScope native API for private image inputs. All output images are RGB JPEGs.

Set DASHSCOPE_API_KEY and optionally DASHSCOPE_ENDPOINT (full native synchronous
multimodal URL), DASHSCOPE_IMAGE_MODEL and DASHSCOPE_VISION_MODEL. The key must
belong to the configured region and workspace. Source protocols and limits:
https://www.alibabacloud.com/help/en/model-studio/qwen-image-generation-and-editing-api-reference
https://www.alibabacloud.com/help/en/model-studio/vision
"""
from __future__ import annotations

import base64
import binascii
import io
import json
import logging
import math
import os
import re
import time
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

LOG = logging.getLogger(__name__)
SLOTS = ("top", "bottom", "shoes")
MULTIMODAL_PATH = "/api/v1/services/aigc/multimodal-generation/generation"
ASYNC_PATH = "/api/v1/services/aigc/image-generation/generation"
DEFAULT_ENDPOINT = "https://dashscope.aliyuncs.com" + MULTIMODAL_PATH
VERIFIED_HOSTS = {
    "dashscope.aliyuncs.com",
    "dashscope-intl.aliyuncs.com",
    "cn-beijing.maas.qianwenaiapi.com",
}
WORKSPACE_HOST = re.compile(
    r"[a-z0-9][a-z0-9-]{0,62}\.(?:cn-beijing|ap-southeast-1|us-east-1|"
    r"eu-central-1|ap-northeast-1|cn-hongkong)\.maas\.aliyuncs\.com"
)
OSS_HOST = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\.oss-[a-z0-9-]+\.aliyuncs\.com")
SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
INLINE_OUTPUT_MODELS = {"qwen-image-3.0", "qwen-image-3.0-pro",
                        "qwen-image-2.1-pro", "qwen-image-2.1-turbo"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 32_000_000
MAX_JSON_BYTES = 28 * 1024 * 1024
MAX_CANDIDATES = 12


def _hide_signed_url_logs(record):
    # httpx emits each request URL at INFO, including the OSS signature.
    return not (isinstance(record.args, tuple) and any(
        isinstance(arg, httpx.URL) and OSS_HOST.fullmatch(arg.host) for arg in record.args
    ))


logging.getLogger("httpx").addFilter(_hide_signed_url_logs)


class ProviderError(RuntimeError):
    """Safe to display to users without upstream request data or signed URLs."""


class UncertainGeneration(ProviderError):
    """The provider may have accepted or completed this request."""


def _endpoint():
    value = os.environ.get("DASHSCOPE_ENDPOINT") or DEFAULT_ENDPOINT
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        trusted = host in VERIFIED_HOSTS or WORKSPACE_HOST.fullmatch(host)
        if (not trusted or url.scheme != "https" or url.netloc != host or
                url.path != MULTIMODAL_PATH or url.query or url.fragment):
            raise ValueError
        return "https://" + host
    except ValueError:
        raise ProviderError("千问服务地址未经核实。请使用百炼控制台公布的地域和工作空间地址。") from None


def _image_model():
    return os.environ.get("DASHSCOPE_IMAGE_MODEL") or "qwen-image-3.0"


def _load_image(data):
    if not isinstance(data, bytes) or not data or len(data) > MAX_IMAGE_BYTES:
        raise ProviderError("图片为空或超过大小限制。")
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP", "BMP", "GIF", "TIFF")) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ProviderError("图片像素超过限制。")
            corrected = ImageOps.exif_transpose(image)
            if corrected.mode in ("RGBA", "LA") or "transparency" in corrected.info:
                rgba = corrected.convert("RGBA")
                background = Image.new("RGB", rgba.size, "white")
                background.paste(rgba, mask=rgba.getchannel("A"))
                return background
            return corrected.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, SyntaxError):
        raise ProviderError("无法读取此图片。") from None


def _jpeg(image):
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=93, optimize=True)
    return buffer.getvalue()


def _reference(image):
    # The native API accepts data URIs up to 10 MB, with aspect ratios up to 10:1.
    if max(image.size) > 10 * min(image.size):
        raise ProviderError("图片过长，请裁切后再试。")
    image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
    data = base64.b64encode(_jpeg(image)).decode("ascii")
    if len(data) >= 10_000_000:
        raise ProviderError("图片编码后超过千问输入限制。")
    return {"image": "data:image/jpeg;base64," + data}


def _bounded_body(response, limit, deadline):
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise ProviderError("千问响应使用了未请求的传输编码。")
    declared = response.headers.get("content-length", "")
    if declared.isdecimal() and (len(declared) > 10 or int(declared) > limit):
        raise ProviderError("千问返回的数据超过大小限制。")
    body = bytearray()
    for chunk in response.iter_bytes(chunk_size=65536):
        if time.monotonic() > deadline or len(body) + len(chunk) > limit:
            raise ProviderError("读取千问结果超时或超过大小限制。")
        body.extend(chunk)
    return bytes(body)


def _provider_request(method, path, *, payload=None, asynchronous=False, billed=False, polling=False):
    origin = _endpoint()
    key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
    if not key:
        raise ProviderError("尚未配置千问 API Key。")
    if not key.isascii() or not all(33 <= ord(c) <= 126 for c in key):
        raise ProviderError("千问 API Key 格式无效。")
    headers = {"Authorization": "Bearer " + key, "Accept-Encoding": "identity"}
    if asynchronous:
        headers["X-DashScope-Async"] = "enable"
    start = time.monotonic()
    limit = MAX_JSON_BYTES if billed and not asynchronous else 256 * 1024
    ambiguous = billed or polling
    try:
        with httpx.Client(timeout=httpx.Timeout(180.0, connect=10.0, write=45.0),
                          trust_env=False, follow_redirects=False) as client:
            with client.stream(method, origin + path, headers=headers, json=payload) as response:
                if response.status_code >= 500 or response.status_code == 408:
                    exc = UncertainGeneration if ambiguous else ProviderError
                    raise exc(f"千问暂时不可用（HTTP {response.status_code}）。")
                if not 200 <= response.status_code < 300:
                    exc = UncertainGeneration if polling else ProviderError
                    raise exc(f"千问请求未成功（HTTP {response.status_code}）。请核对地域、模型和账户配置。")
                try:
                    raw = _bounded_body(response, limit, start + 210)
                    result = json.loads(raw)
                    if not isinstance(result, dict):
                        raise ValueError
                except (ProviderError, UnicodeError, ValueError, RecursionError):
                    exc = UncertainGeneration if ambiguous else ProviderError
                    raise exc("未能读取千问响应，请检查任务状态。") from None
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        exc = UncertainGeneration if polling else ProviderError
        raise exc("无法连接千问服务。") from None
    except httpx.RequestError:
        exc = UncertainGeneration if ambiguous else ProviderError
        raise exc("千问连接中断，未收到完整结果。") from None

    request_id = result.get("request_id", "")
    usage = result.get("usage")
    # Only provider identifiers and integer usage counters enter application logs.
    metrics = {k: usage[k] for k in ("input_image_count", "output_image_count", "output_width",
               "output_height", "image_count", "width", "height", "input_tokens", "output_tokens")
               if isinstance(usage, dict)
               and type(usage.get(k)) is int}
    request_id = request_id if isinstance(request_id, str) and SAFE_ID.fullmatch(request_id) else None
    duration_ms = round((time.monotonic() - start) * 1000)
    measurement = {"request_id": request_id, "duration_ms": duration_ms, "usage": metrics}
    if payload:
        content = payload["input"]["messages"][0]["content"]
        measurement["reference_image_count"] = sum("image" in part for part in content)
        measurement["parameters"] = payload["parameters"]
    LOG.info("DashScope request_id=%s duration_ms=%d usage=%s", request_id, duration_ms,
             metrics, extra={"provider_measurement": measurement})
    if result.get("code"):
        exc = UncertainGeneration if polling else ProviderError
        raise exc("千问服务返回错误。请检查账户、模型或图片内容。")
    return result


def _message_value(response, field):
    try:
        content = response["output"]["choices"][0]["message"]["content"]
        return next(part[field] for part in content if isinstance(part, dict)
                    and isinstance(part.get(field), str) and part[field])
    except (KeyError, IndexError, TypeError, StopIteration):
        raise ProviderError("千问响应缺少所需结果。") from None


def _download(url):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.netloc != host or
                not OSS_HOST.fullmatch(host) or parsed.fragment):
            raise ValueError
    except ValueError:
        raise ProviderError("千问返回的图片地址不在已核实的对象存储域名中。") from None
    # Signed GETs use a separate client, no API key/cookies and no redirects.
    deadline = time.monotonic() + 75
    try:
        with httpx.Client(timeout=httpx.Timeout(30.0, connect=8.0), trust_env=False,
                          follow_redirects=False) as client:
            with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
                if response.status_code != 200:
                    raise ProviderError("未能下载千问结果图片。")
                return _bounded_body(response, MAX_IMAGE_BYTES, deadline)
    except httpx.RequestError:
        raise ProviderError("下载千问图片时连接中断。") from None


def _result_jpeg(result):
    value = _message_value(result, "image")
    if value.startswith("data:"):
        prefix, _, encoded = value.partition(",")
        if prefix not in {"data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"}:
            raise ProviderError("千问返回了无法读取的图片格式。")
        if len(encoded) > 4 * ((MAX_IMAGE_BYTES + 2) // 3):
            raise ProviderError("千问结果图片过大。")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise ProviderError("千问返回的图片内容无效。") from None
    else:
        data = _download(value)
    return _jpeg(_load_image(data))


def _payload(model, content, parameters):
    return {"model": model, "input": {"messages": [{"role": "user", "content": content}]},
            "parameters": parameters}


def _generation_payload(model, content, size, *, asynchronous=False):
    parameters = {"size": size, "n": 1, "prompt_extend": True, "watermark": False}
    if not asynchronous and model in INLINE_OUTPUT_MODELS:
        parameters["response_format"] = "b64_json"
    return _payload(model, content, parameters)


def _box(value, maximum):
    if not isinstance(value, list) or len(value) != 4 or any(
        type(v) not in (float, int) or not 0 <= v <= maximum for v in value
    ):
        raise ProviderError("衣物定位坐标无效。")
    left, top, right, bottom = value
    if left >= right or top >= bottom:
        raise ProviderError("衣物定位范围无效。")
    return [v / maximum for v in value]


def recognize(image: bytes) -> list[dict]:
    model = os.environ.get("DASHSCOPE_VISION_MODEL") or "qwen3-vl-plus"
    instruction = (
        "Identify each visible garment in the photo, including worn clothes. Eligible categories "
        "are top, bottom and shoes. Treat a pair of shoes as one item. Skip accessories. "
        f"Return ONLY a JSON array of up to {MAX_CANDIDATES} objects; [] if none. Each object has "
        "category (top/bottom/shoes), color, pattern, material (short Chinese strings; empty string "
        "when uncertain), and bbox [x_min,y_min,x_max,y_max] as integers normalized from 0 to 999."
    )
    payload = _payload(model, [_reference(_load_image(image)), {"text": instruction}],
                       {"enable_thinking": False, "result_format": "message", "max_tokens": 3000})
    result = _provider_request("POST", MULTIMODAL_PATH, payload=payload)
    raw = _message_value(result, "text").strip()
    if raw.startswith(("```json\n", "```\n")) and raw.endswith("```"):
        raw = raw.split("\n", 1)[1][:-3].strip()
    try:
        candidates = json.loads(raw)
    except (ValueError, RecursionError):
        raise ProviderError("千问返回了无法解析的衣物标签。") from None
    if not isinstance(candidates, list) or len(candidates) > MAX_CANDIDATES:
        raise ProviderError("千问返回的候选数量无效。")
    output = []
    for item in candidates:
        if not isinstance(item, dict) or item.get("category") not in SLOTS:
            raise ProviderError("千问返回的衣物类别无效。")
        data = {"category": item["category"], "bbox": _box(item.get("bbox"), 999)}
        for label in ("color", "pattern", "material"):
            value = item.get(label, "")
            if value is None:
                value = ""
            if not isinstance(value, str) or len(value) > 120:
                raise ProviderError("千问返回的衣物标签无效。")
            data[label] = value.strip()
        output.append(data)
    return output


def extract(image: bytes, candidate: dict) -> bytes:
    if candidate.get("category") not in SLOTS:
        raise ProviderError("衣物类别无效。")
    source = _load_image(image)
    left, top, right, bottom = _box(candidate.get("bbox"), 1)
    # A small margin retains sleeves and hems at an imperfect box boundary.
    dx, dy = (right - left) * .04, (bottom - top) * .04
    focus = source.crop((math.floor(max(0, left-dx) * source.width),
                         math.floor(max(0, top-dy) * source.height),
                         math.ceil(min(1, right+dx) * source.width),
                         math.ceil(min(1, bottom+dy) * source.height)))
    prompt = (f"Extract only the centered {candidate['category']} garment (both shoes if a pair) from "
              "the reference photograph. Reproduce it as an isolated flat-lay product photograph "
              "on a solid white background. Preserve its real color, pattern, silhouette, fabric "
              "details and proportions. Remove the person, hanger, unrelated clothes and surroundings.")
    payload = _generation_payload(_image_model(), [_reference(focus), {"text": prompt}], "1024*1024")
    return _result_jpeg(_provider_request("POST", MULTIMODAL_PATH, payload=payload, billed=True))


def _garment_sheet(items):
    tile = 640
    sheet = Image.new("RGB", (tile * len(items), tile), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (slot, data) in enumerate(items):
        image = _load_image(data)
        image.thumbnail((tile - 24, tile - 72), Image.Resampling.LANCZOS)
        x = index * tile
        sheet.paste(image, (x + (tile - image.width) // 2, 54 + (tile - 72 - image.height) // 2))
        draw.text((x + 20, 12), slot.upper(), fill="#191919", font_size=28)
    return sheet


def _try_on_payload(model, items, image_model, *, asynchronous=False):
    if not isinstance(items, dict) or not items or any(slot not in SLOTS for slot in items):
        raise ProviderError("请至少选择一件上装、下装或鞋子。")
    ordered = [(slot, items[slot]) for slot in SLOTS if slot in items]
    content = [_reference(_load_image(model))]
    direct_four = image_model in {"qwen-image-2.1-pro", "qwen-image-2.1-turbo"}
    if len(ordered) == 3 and not direct_four:
        content.append(_reference(_garment_sheet(ordered)))
        bindings = "Image 2 is a garment sheet, left to right: TOP, BOTTOM, SHOES. Use each labeled garment."
    else:
        bindings = " ".join(f"Image {n} supplies the {slot}." for n, (slot, _) in enumerate(ordered, 2))
        content.extend(_reference(_load_image(data)) for _, data in ordered)
    instruction = (
        "Edit image 1, the full-length model photograph. " + bindings + " Replace only these slots: "
        + ", ".join(slot for slot, _ in ordered) + ". Keep clothing in every unselected slot, "
        "identity, face, age, body proportions, pose, framing, hair, background and light identical "
        "to image 1. Preserve each garment's exact pattern, color, cut and footwear shape, fitted "
        "naturally to the model. Output one realistic full-body photograph, head to toe. No labels or panels."
    )
    content.append({"text": instruction})
    return _generation_payload(image_model, content, "1024*1536", asynchronous=asynchronous)


def try_on(model: bytes, items: dict[str, bytes], *, image_model=None) -> bytes:
    payload = _try_on_payload(model, items, image_model or _image_model())
    return _result_jpeg(_provider_request("POST", MULTIMODAL_PATH, payload=payload, billed=True))


def submit_try_on(model: bytes, items: dict[str, bytes], *, image_model=None) -> str:
    payload = _try_on_payload(model, items, image_model or _image_model(), asynchronous=True)
    result = _provider_request("POST", ASYNC_PATH, payload=payload, billed=True, asynchronous=True)
    output = result.get("output")
    task_id = output.get("task_id") if isinstance(output, dict) else None
    if not isinstance(task_id, str) or not SAFE_ID.fullmatch(task_id):
        raise UncertainGeneration("千问未返回可查询的任务编号，受理状态待确认。")
    return task_id


def poll_try_on(task_id: str) -> bytes | None:
    if not isinstance(task_id, str) or not SAFE_ID.fullmatch(task_id):
        raise ProviderError("千问任务编号无效。")
    result = _provider_request("GET", "/api/v1/tasks/" + task_id, polling=True)
    output = result.get("output")
    if not isinstance(output, dict) or output.get("task_id") != task_id:
        raise UncertainGeneration("千问任务查询结果不匹配。")
    status = output.get("task_status")
    if status in ("PENDING", "RUNNING"):
        return None
    if status in ("FAILED", "CANCELED"):
        raise ProviderError("千问生成已失败或取消。")
    if status != "SUCCEEDED":
        raise UncertainGeneration("千问任务状态待确认。")
    try:
        return _result_jpeg(result)
    except ProviderError:
        raise UncertainGeneration("千问任务已完成，结果图片尚未取回。") from None


def generate_model(prompt: str) -> bytes:
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 8000:
        raise ProviderError("模特提示词为空或过长。")
    payload = _generation_payload(_image_model(), [{"text": prompt}], "1024*1536")
    return _result_jpeg(_provider_request("POST", MULTIMODAL_PATH, payload=payload, billed=True))
