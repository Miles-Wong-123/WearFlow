import base64
import io
import json

import httpx
import pytest
from PIL import Image

from backend.services import ai


def photo(color="white", size=(72, 108)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def uri(data):
    return "data:image/png;base64," + base64.b64encode(data).decode()


def wrapped(field, value):
    return {"output": {"choices": [{"message": {"content": [{field: value}]}}]}}


def check_jpeg(data):
    with Image.open(io.BytesIO(data)) as image:
        assert image.format == "JPEG"
        image.verify()


@pytest.fixture
def call(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-credential")
    for name in ("DASHSCOPE_ENDPOINT", "DASHSCOPE_IMAGE_MODEL", "DASHSCOPE_VISION_MODEL"):
        monkeypatch.delenv(name, raising=False)
    client = httpx.Client

    def install(handler):
        def make(**kwargs):
            return client(transport=httpx.MockTransport(handler), **kwargs)
        monkeypatch.setattr(ai.httpx, "Client", make)
    return install


def test_recognition_returns_normalized_boxes_and_empty_material(call):
    garment = {"category": "top", "color": "红", "pattern": "格纹",
               "material": "", "bbox": [100, 50, 899, 999]}

    def respond(request):
        body = json.loads(request.content)
        assert body["model"] == "qwen3-vl-plus"
        assert body["input"]["messages"][0]["content"][0]["image"].startswith("data:image/jpeg;base64,")
        assert request.headers["authorization"] == "Bearer test-credential"
        return httpx.Response(200, json=wrapped("text", json.dumps([garment])))
    call(respond)
    result = ai.recognize(photo())
    assert result == [{**garment, "bbox": pytest.approx([100/999, 50/999, 899/999, 1])}]


@pytest.mark.parametrize("value", [
    [{"category": "hat", "bbox": [1, 2, 50, 55]}],
    [{"category": "top", "bbox": [1, 2, 0, 55]}],
    [{"category": "top", "bbox": [1, 2, 50, 1000]}],
    [{"category": "top", "bbox": [1, 2, 50, float("nan")]}],
    [{"category": "top", "bbox": [1, 2, 50, 55]}] * 20,
])
def test_recognition_rejects_invalid_candidates(call, value):
    call(lambda _: httpx.Response(200, json=wrapped("text", json.dumps(value))))
    with pytest.raises(ai.ProviderError):
        ai.recognize(photo())


def test_extract_submits_located_source_and_returns_jpeg(call):
    def respond(request):
        content = json.loads(request.content)["input"]["messages"][0]["content"]
        data = base64.b64decode(content[0]["image"].split(",", 1)[1])
        image = Image.open(io.BytesIO(data))
        assert image.getpixel((image.width // 2, image.height // 2))[0] > 230
        assert image.width < 160
        assert "white" in content[1]["text"]
        return httpx.Response(200, json=wrapped("image", uri(photo())))
    call(respond)
    source = Image.new("RGB", (160, 160), "navy")
    source.paste("red", (40, 40, 120, 120))
    buf = io.BytesIO()
    source.save(buf, format="PNG")
    check_jpeg(ai.extract(buf.getvalue(), {"category": "top", "color": "红", "pattern": "",
                                           "material": "", "bbox": [.25, .25, .75, .75]}))


@pytest.mark.parametrize("model,slots,expected", [
    ("qwen-image-3.0", ["shoes"], 2), ("qwen-image-3.0", ["bottom", "top"], 3),
    ("qwen-image-3.0", ["shoes", "top", "bottom"], 2),
    ("qwen-image-2.1-pro", ["shoes", "top", "bottom"], 4),
])
def test_try_on_maps_all_slots_within_model_limits(call, model, slots, expected):
    def respond(request):
        body = json.loads(request.content)
        assert body["model"] == model
        content = body["input"]["messages"][0]["content"]
        assert len(content) == expected + 1
        assert all("image" in ref for ref in content[:-1])
        assert all(slot in content[-1]["text"] for slot in slots)
        return httpx.Response(200, json=wrapped("image", uri(photo())))
    call(respond)
    check_jpeg(ai.try_on(photo(), {slot: photo("green") for slot in slots}, image_model=model))


def test_generate_model_uses_text_only(call):
    def respond(request):
        body = json.loads(request.content)
        assert body["input"]["messages"][0]["content"] == [{"text": "Full-length fashion model"}]
        assert body["parameters"]["prompt_extend"] is True
        return httpx.Response(200, json=wrapped("image", uri(photo())))
    call(respond)
    check_jpeg(ai.generate_model("Full-length fashion model"))


@pytest.mark.parametrize("host", [
    "cn-beijing.maas.qianwenaiapi.com.invalid.example", "cn-beijing2.maas.qianwenaiapi.com",
    "dashscope.aliyuncs.com.invalid.example",
    "dashscope.aliyuncs.com:8443", "username@dashscope.aliyuncs.com",
])
def test_unverified_endpoint_is_rejected_before_transfer(call, monkeypatch, host):
    monkeypatch.setenv("DASHSCOPE_ENDPOINT", "https://" + host + "/api/v1/services/aigc/multimodal-generation/generation")
    call(lambda _: pytest.fail("Unexpected network access"))
    with pytest.raises(ai.ProviderError):
        ai.generate_model("Full-length model")


@pytest.mark.parametrize("host", ["cn-beijing.maas.qianwenaiapi.com", "dashscope-intl.aliyuncs.com",
                                   "ws-123.cn-beijing.maas.aliyuncs.com",
                                   "ws-456.ap-southeast-1.maas.aliyuncs.com", "ws-789.us-east-1.maas.aliyuncs.com"])
def test_verified_region_is_preserved(call, monkeypatch, host):
    monkeypatch.setenv("DASHSCOPE_ENDPOINT", "https://" + host + "/api/v1/services/aigc/multimodal-generation/generation")
    def respond(request):
        assert request.url.host == host
        return httpx.Response(200, json=wrapped("image", uri(photo())))
    call(respond)
    check_jpeg(ai.generate_model("Full length"))


def test_ambiguous_generation_not_resubmitted(call):
    attempts = []
    def respond(request):
        attempts.append(request)
        raise httpx.ReadTimeout("secret or signed link")
    call(respond)
    with pytest.raises(ai.UncertainGeneration) as result:
        ai.try_on(photo(), {"top": photo()})
    assert len(attempts) == 1
    assert "signed link" not in str(result.value)


def test_rejected_calls_exclude_upstream_body(call):
    call(lambda _: httpx.Response(401, json={"message": "test-credential private detail"}))
    with pytest.raises(ai.ProviderError) as result:
        ai.generate_model("Full length")
    assert not isinstance(result.value, ai.UncertainGeneration)
    assert "401" in str(result.value)
    assert "private detail" not in str(result.value)


def test_invalid_or_empty_try_on_never_calls_provider(call):
    call(lambda _: pytest.fail("Unexpected network access"))
    for slots in ({}, {"hat": photo()}, {"shoes": b"damaged"}):
        with pytest.raises(ai.ProviderError):
            ai.try_on(photo(), slots)


@pytest.mark.parametrize("host", ["dashscope.aliyuncs.com", "cn-beijing.maas.qianwenaiapi.com"])
def test_async_submit_and_recover_by_task_id(call, monkeypatch, host):
    monkeypatch.setenv("DASHSCOPE_ENDPOINT", "https://" + host + "/api/v1/services/aigc/multimodal-generation/generation")
    requests = []
    statuses = iter(["PENDING", "RUNNING", "SUCCEEDED"])
    url = "https://dashscope-result-sz.oss-cn-shenzhen.aliyuncs.com/result.png?Signature=private"
    def respond(request):
        requests.append(request)
        if request.method == "POST":
            assert request.url.host == host
            assert request.url.path.endswith("/image-generation/generation")
            assert request.headers["x-dashscope-async"] == "enable"
            return httpx.Response(200, json={"output": {"task_id": "job-1", "task_status": "PENDING"}})
        if request.url.host.startswith("dashscope-result"):
            assert "authorization" not in request.headers
            return httpx.Response(200, content=photo(), headers={"Content-Type": "image/png"})
        assert request.url.host == host
        assert request.url.path == "/api/v1/tasks/job-1"
        result = wrapped("image", url)
        result["output"].update(task_status=next(statuses), task_id="job-1")
        return httpx.Response(200, json=result)
    call(respond)
    assert ai.submit_try_on(photo(), {"bottom": photo()}) == "job-1"
    assert ai.poll_try_on("job-1") is None
    assert ai.poll_try_on("job-1") is None
    check_jpeg(ai.poll_try_on("job-1"))
    assert len([r for r in requests if r.method == "POST"]) == 1


def test_arbitrary_result_host_is_rejected(call):
    def respond(request):
        assert request.url.host == "dashscope.aliyuncs.com"
        return httpx.Response(200, json=wrapped("image", "https://example.invalid/result.png?Signature=secret"))
    call(respond)
    with pytest.raises(ai.ProviderError) as error:
        ai.generate_model("Full-length")
    assert "Signature" not in str(error.value)


def test_excessive_declared_result_body_rejected(call):
    call(lambda _: httpx.Response(200, headers={"Content-Length": "500000000"}, content=b"{}"))
    with pytest.raises(ai.ProviderError):
        ai.generate_model("Full length")


def test_signed_result_urls_do_not_reach_http_logs(call, caplog):
    url = "https://dashscope-result-sz.oss-cn-shenzhen.aliyuncs.com/image.png?Signature=private-query"
    def respond(request):
        if request.url.host == "dashscope.aliyuncs.com":
            return httpx.Response(200, json=wrapped("image", url))
        return httpx.Response(200, content=photo())
    call(respond)
    with caplog.at_level("INFO"):
        ai.generate_model("Full length")
    assert "private-query" not in caplog.text


@pytest.mark.parametrize("status,uncertain", [("UNKNOWN", True), ("FAILED", False), ("CANCELED", False)])
def test_async_poll_classifies_terminal_status(call, status, uncertain):
    call(lambda _: httpx.Response(200, json={"output": {"task_id": "a1", "task_status": status}}))
    with pytest.raises(ai.ProviderError) as error:
        ai.poll_try_on("a1")
    assert isinstance(error.value, ai.UncertainGeneration) is uncertain


@pytest.mark.parametrize("model,usage", [
    ("qwen-image-3.0", {"input_image_count": 2, "output_image_count": 1}),
    ("qwen-image-2.1-pro", {"image_count": 1, "width": 1024, "height": 1536}),
])
def test_probe_reports_inputs_and_actual_provider_usage(call, tmp_path, monkeypatch, model, usage):
    from scripts.probe_ai import main
    monkeypatch.setenv("DASHSCOPE_IMAGE_MODEL", model)
    reference = tmp_path / "full.png"
    top = tmp_path / "top.png"
    output = tmp_path / "check"
    reference.write_bytes(photo())
    top.write_bytes(photo("red"))
    def respond(request):
        result = wrapped("image", uri(photo("blue")))
        result["request_id"] = "a-test-id"
        result["usage"] = {**usage, "private": "test-credential"}
        return httpx.Response(200, json=result)
    call(respond)
    assert main(["--out", str(output), "try-on", "--model", str(reference), "--top", str(top)]) == 0
    report = json.loads((output / "report.json").read_text())
    assert report["requests"][0]["request_id"] == "a-test-id"
    assert report["requests"][0]["usage"] == usage
    assert [item["slot"] for item in report["inputs"]] == ["model", "top"]
    assert report["reference_image_count"] == 2
    assert report["status"] == "success"
    check_jpeg((output / "comparison.jpg").read_bytes())
    assert "test-credential" not in (output / "report.json").read_text()


def test_submission_throttle_preserves_retry_delay_but_poll_does_not_redispatch(call):
    call(lambda _: httpx.Response(429, headers={'Retry-After':'75'}))
    with pytest.raises(ai.RateLimited) as exc:
        ai.submit_try_on(photo(), {'top':photo()})
    assert exc.value.retry_after == 75
    with pytest.raises(ai.UncertainGeneration):
        ai.poll_try_on('test-job')

@pytest.mark.parametrize('suggestion', ['men', 'women', 'unisex', None, 'unknown'])
def test_recognition_extracts_optional_audience(call, suggestion):
    garment = {'category':'top','bbox':[0,0,999,999],'audience':suggestion}
    call(lambda _: httpx.Response(200,json=wrapped('text',json.dumps([garment]))))
    assert ai.recognize(photo())[0].get('audience') == (None if suggestion=='unknown' else suggestion)
