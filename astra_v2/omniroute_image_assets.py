"""Preproduce immutable image assets through an explicitly configured OmniRoute image endpoint.

Disabled by default. Never falls back to paid providers or marks stories approved.
"""
import argparse
import base64
import hashlib
import hmac
import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import urllib.request
import urllib.error

from PIL import Image, ImageFilter, ImageOps

from astra_v2.character_consistency import (
    conditioning_record,
    reference_image_mime,
    reference_image_sha256,
    validate_seed,
)

MAX_BYTES = 12 * 1024 * 1024


def image_endpoint():
    endpoint = os.getenv("ASTRA_OMNI_IMAGE_ENDPOINT", "").strip()
    model = os.getenv("ASTRA_OMNI_IMAGE_MODEL", "").strip()
    if not endpoint or not model:
        return None
    if not endpoint.startswith("https://"):
        raise ValueError("Image endpoint must use HTTPS")
    if os.getenv("ASTRA_OMNI_IMAGE_ALLOW_PAID", "0") != "0":
        raise ValueError("Paid image generation is not permitted")
    if os.getenv("ASTRA_OMNI_IMAGE_FREE_CONFIRMED") != "1":
        raise ValueError("Explicit free-tier confirmation required")
    return endpoint, model


def _provider_kind(endpoint):
    if endpoint.startswith("https://generativelanguage.googleapis.com/") and ":generateContent" in endpoint:
        return "native_gemini"
    if endpoint.startswith("https://api.cloudflare.com/client/v4/accounts/") and "/ai/run/" in endpoint:
        return "cloudflare"
    return "openai_compatible"


def provider_conditioning_support(config):
    """Which character-conditioning inputs a provider payload can carry.

    Seed: Cloudflare FLUX ``seed``, Gemini ``generationConfig.seed`` and the
    OpenAI-compatible ``seed`` field. Reference image: only native Gemini
    accepts an inline image part here; other providers ignore it and callers
    record that via :func:`conditioning_record` instead of assuming it.
    """
    if not config:
        return {"seed": False, "reference_image": False}
    kind = _provider_kind(config[0])
    return {"seed": True, "reference_image": kind == "native_gemini"}


def generate_image(prompt, *, requester=None, config=None, api_key=None,
                   seed=None, reference_image=None):
    """Generate one image. ``seed``/``reference_image`` are opt-in character
    conditioning: omitted (the default) the payload is exactly as before;
    supplied, they are threaded where the provider supports them and ignored
    (for the caller to record) where it does not."""
    validate_seed(seed)
    reference_mime = reference_image_mime(reference_image)
    if reference_image is not None and len(reference_image) > MAX_BYTES:
        raise ValueError("Reference image too large")
    config = image_endpoint() if config is None else config
    if config is None:
        return None
    endpoint, model = config
    kind = _provider_kind(endpoint)
    native_gemini = kind == "native_gemini"
    cloudflare = kind == "cloudflare"
    if cloudflare:
        if model != "@cf/black-forest-labs/flux-1-schnell" or not endpoint.endswith("/ai/run/" + model):
            raise ValueError("Cloudflare endpoint/model mismatch or unsupported model")
        if len(prompt) > 2048:
            raise ValueError("Cloudflare image prompt exceeds 2048 characters; refusing silent truncation")
        body = {"prompt": prompt, "steps": 4}
        if seed is not None:
            body["seed"] = seed
        payload = json.dumps(body).encode()
    elif native_gemini:
        parts = []
        if reference_image is not None:
            parts.append({"inlineData": {
                "mimeType": reference_mime,
                "data": base64.b64encode(bytes(reference_image)).decode()}})
        parts.append({"text": prompt})
        generation_config = {"responseModalities": ["IMAGE"],
                             "imageConfig": {"aspectRatio": "9:16"}}
        if seed is not None:
            generation_config["seed"] = seed
        payload = json.dumps({"contents": [{"parts": parts}],
                              "generationConfig": generation_config}).encode()
    else:
        body = {"model": model, "prompt": prompt, "size": "1024x1536",
                "response_format": "b64_json"}
        if seed is not None:
            body["seed"] = seed
        payload = json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    key = os.getenv("ASTRA_OMNI_IMAGE_API_KEY", "") if api_key is None else api_key
    if key:
        headers["x-goog-api-key" if native_gemini else "Authorization"] = key if native_gemini else "Bearer " + key
    request = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
    if requester is None:
        def requester(req):
            with urllib.request.urlopen(req, timeout=90) as response:
                return response.read(MAX_BYTES + 1)
    try:
        raw = requester(request)
    except urllib.error.HTTPError as exc:
        # Preserve safe status information without logging API keys or prompts.
        # Persist numeric status codes only, never provider text or credentials.
        code = ""
        if cloudflare:
            try:
                details = json.loads(exc.read(4096))
                errors = details.get("errors", [])
                numeric = [str(e["code"]) for e in errors if isinstance(e, dict)
                           and isinstance(e.get("code"), int)]
                if numeric:
                    code = " Cloudflare code=" + ",".join(numeric[:3])
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
        raise ValueError(f"Image provider HTTP {exc.code}" + code) from exc
    if len(raw) > MAX_BYTES:
        raise ValueError("Image response too large")
    # Some compatible image endpoints return image bytes directly instead of JSON.
    # Accept only validated PNG/JPEG signatures; all other responses remain JSON.
    if not native_gemini and (raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8\xff")):
        with Image.open(io.BytesIO(raw)) as source:
            source.verify()
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in ("PNG", "JPEG"):
                raise ValueError("Unsupported direct image response")
            if source.format == "PNG":
                return raw
            output = io.BytesIO()
            source.convert("RGB").save(output, format="PNG")
            decoded = output.getvalue()
            if len(decoded) > MAX_BYTES:
                raise ValueError("Normalized PNG image too large")
            return decoded
    response = json.loads(raw)
    if cloudflare:
        if not response.get("success", False) or not isinstance(response.get("result"), dict):
            errors = response.get("errors", [])
            numeric = [str(e["code"]) for e in errors if isinstance(e, dict)
                       and isinstance(e.get("code"), int)] if isinstance(errors, list) else []
            raise ValueError("Cloudflare image generation unsuccessful"
                             + (" code=" + ",".join(numeric[:3]) if numeric else ""))
        encoded = response["result"].get("image")
        if not isinstance(encoded, str):
            raise ValueError("Cloudflare did not return base64 image")
        decoded = base64.b64decode(encoded, validate=True)
        if len(decoded) > MAX_BYTES:
            raise ValueError("Cloudflare image too large")
        with Image.open(io.BytesIO(decoded)) as source:
            source.verify()
        with Image.open(io.BytesIO(decoded)) as source:
            if source.format not in ("JPEG", "PNG"):
                raise ValueError("Cloudflare image format unsupported")
            output = io.BytesIO()
            source.convert("RGB").save(output, format="PNG")
            normalized = output.getvalue()
        if len(normalized) > MAX_BYTES:
            raise ValueError("Cloudflare normalized image too large")
        return normalized
    if native_gemini:
        parts = [part for candidate in response.get("candidates", [])
                 for part in candidate.get("content", {}).get("parts", [])
                 if isinstance(part, dict)]
        images = [part["inlineData"] for part in parts
                  if isinstance(part.get("inlineData"), dict)
                  and part["inlineData"].get("mimeType") in ("image/png", "image/jpeg")
                  and isinstance(part["inlineData"].get("data"), str)]
        if len(images) != 1:
            raise ValueError("Gemini did not return exactly one supported image")
        encoded = images[0]["data"]
        image_mime = images[0]["mimeType"]
    else:
        data = response.get("data", [])
        if not isinstance(data, list) or not data or not isinstance(data[0], dict) or not isinstance(data[0].get("b64_json"), str):
            raise ValueError("Provider did not return base64 image")
        encoded = data[0]["b64_json"]
    if len(encoded) > MAX_BYTES:
        raise ValueError("Encoded image too large")
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError("Provider returned invalid base64 image") from exc
    if len(decoded) > MAX_BYTES:
        raise ValueError("Decoded image too large")
    if native_gemini and image_mime == "image/jpeg":
        # Gemini may return JPEG; Studio's immutable asset warehouse requires PNG.
        with Image.open(io.BytesIO(decoded)) as source:
            source.verify()
        with Image.open(io.BytesIO(decoded)) as source:
            if source.format != "JPEG":
                raise ValueError("Gemini image MIME does not match its content")
            output = io.BytesIO()
            source.convert("RGB").save(output, format="PNG")
            decoded = output.getvalue()
        if len(decoded) > MAX_BYTES:
            raise ValueError("Normalized PNG image too large")
    return decoded


def configured_free_image_providers():
    """Only explicitly confirmed HTTPS free providers; never auto-discover paid endpoints."""
    providers = []
    primary = image_endpoint()
    if primary:
        providers.append((primary, os.getenv("ASTRA_OMNI_IMAGE_API_KEY", "")))
    endpoint = os.getenv("ASTRA_OMNI_IMAGE_FALLBACK_ENDPOINT", "").strip()
    model = os.getenv("ASTRA_OMNI_IMAGE_FALLBACK_MODEL", "").strip()
    if endpoint or model:
        if os.getenv("ASTRA_OMNI_IMAGE_ALLOW_PAID", "0") != "0":
            raise ValueError("Paid image generation is not permitted")
        if os.getenv("ASTRA_OMNI_IMAGE_FALLBACK_FREE_CONFIRMED") != "1":
            raise ValueError("Fallback free-tier confirmation required")
        if not endpoint.startswith("https://") or not model:
            raise ValueError("Fallback image provider requires HTTPS endpoint and model")
        providers.append(((endpoint, model), os.getenv("ASTRA_OMNI_IMAGE_FALLBACK_API_KEY", "")))
    return providers



def _cooldown_path(root):
    return Path(root) / "requests" / "provider_cooldowns.json"


def _provider_cooldown_key(config):
    # Store only hashed provider identity, never credentials or prompts.
    return hashlib.sha256(json.dumps(list(config), separators=(",", ":")).encode()).hexdigest()


def _load_cooldowns(root, *, now=None):
    now = now or datetime.now(timezone.utc)
    path = _cooldown_path(root)
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            return {}
        return {key: until for key, until in data.items()
                if isinstance(key, str) and isinstance(until, str)
                and _valid_future_cooldown(until, now)}
    except (OSError, ValueError, TypeError):
        return {}


def _valid_future_cooldown(until, now):
    try:
        expiry = datetime.fromisoformat(until)
        return expiry.tzinfo is not None and now < expiry <= now + timedelta(days=2)
    except (ValueError, TypeError):
        return False


def _save_cooldowns(root, data):
    path = _cooldown_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(data, sort_keys=True))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _conditioning_kwargs(seed, reference_image):
    # Omit unset conditioning entirely so default calls are unchanged.
    kwargs = {}
    if seed is not None:
        kwargs["seed"] = seed
    if reference_image is not None:
        kwargs["reference_image"] = reference_image
    return kwargs


def _free_image_with_cooldown(prompt, root, *, max_attempts, attempt_counter,
                              seed=None, reference_image=None):
    """Fail closed on quota exhaustion; cooldown survives runs if root is persisted."""
    providers = configured_free_image_providers()
    if not providers:
        return None
    cooldowns = _load_cooldowns(root)
    remaining = 0
    for config, key in providers:
        identity = _provider_cooldown_key(config)
        if identity in cooldowns:
            continue
        if remaining >= max_attempts:
            raise ValueError("Image provider request budget exhausted")
        remaining += 1
        attempt_counter.append(1)
        try:
            return generate_image(prompt, config=config, api_key=key,
                                  **_conditioning_kwargs(seed, reference_image))
        except ValueError as exc:
            if not str(exc).startswith("Image provider HTTP 429"):
                raise
            cooldowns[identity] = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
            _save_cooldowns(root, cooldowns)
    raise ValueError("Image provider HTTP 429 (all configured free providers in cooldown)")


def generate_free_image_with_failover(prompt, *, requester=None, max_attempts=None, attempt_counter=None,
                                      seed=None, reference_image=None):
    """Attempt the next explicitly free provider only on HTTP 429."""
    providers = configured_free_image_providers()
    if not providers:
        return None
    for index, (config, key) in enumerate(providers):
        if max_attempts is not None and index >= max_attempts:
            raise ValueError("Image provider request budget exhausted")
        if attempt_counter is not None:
            attempt_counter.append(1)
        try:
            return generate_image(prompt, requester=requester, config=config, api_key=key,
                                  **_conditioning_kwargs(seed, reference_image))
        except ValueError as exc:
            if not str(exc).startswith("Image provider HTTP 429") or index == len(providers) - 1:
                raise
    return None


def validate_png(image_bytes, kind):
    if not image_bytes:
        raise ValueError("Empty image")
    if len(image_bytes) > MAX_BYTES:
        raise ValueError("Image too large")
    with Image.open(io.BytesIO(image_bytes)) as im:
        im.verify()
    with Image.open(io.BytesIO(image_bytes)) as im:
        if im.format != "PNG":
            raise ValueError("Only PNG assets are accepted")
        width, height = im.size
        if width < 512 or height < 512:
            raise ValueError("Image resolution too small")
        if kind == "scene" and height <= width:
            raise ValueError("Scenes must be portrait")
        if kind in ("character", "prop") and ("A" not in im.getbands()
                or im.getchannel("A").getextrema()[0] == 255):
            raise ValueError("Character and prop images require transparency")
    return {"width": width, "height": height}



def image_quality_report(image_bytes, kind):
    """Conservative pixel checks, not semantic or character-continuity approval."""
    validate_png(image_bytes, kind)
    with Image.open(io.BytesIO(image_bytes)) as source:
        sample = source.convert("RGB")
        sample.thumbnail((96, 96))
        colors = list(sample.getdata())
    count = len(colors)
    luminance = [sum(pixel) / 3 for pixel in colors]
    average = sum(luminance) / count
    variance = sum((value - average) ** 2 for value in luminance) / count
    issues = []
    if average < 18:
        issues.append("nearly_black")
    if average > 248:
        issues.append("nearly_white")
    if variance < 20 or len(set(colors)) < 12:
        issues.append("low_information")
    return {"passed": not issues, "issues": issues,
            "average_brightness": round(average, 2),
            "luminance_variance": round(variance, 2),
            "semantic_match": "not_verified",
            "character_continuity": "not_verified"}



def pad_square_scene_for_review(image_bytes, root):
    """Opt-in, lossless-center portrait framing of a square provider scene.

    Keep the exact source PNG in a separate review-only request directory.
    The original subject is neither cropped nor stretched; a heavily blurred
    copy fills the surrounding canvas. This is NOT semantic approval.
    """
    with Image.open(io.BytesIO(image_bytes)) as probe:
        probe.verify()
    with Image.open(io.BytesIO(image_bytes)) as source:
        if source.format != "PNG":
            raise ValueError("Square scene source must be PNG")
        width, height = source.size
        if width != height:
            return image_bytes, {}
        if width < 512 or width > 2048:
            raise ValueError("Square scene dimensions unsupported")
        original = source.convert("RGB")
    root = Path(root)
    digest = hashlib.sha256(image_bytes).hexdigest()
    source_dir = root / "requests" / "square_sources"
    source_dir.mkdir(parents=True, exist_ok=True)
    source_path = source_dir / (digest + ".png")
    if source_path.exists():
        if hashlib.sha256(source_path.read_bytes()).hexdigest() != digest:
            raise ValueError("Stored square scene source corruption")
    else:
        temporary = source_path.with_suffix(".tmp")
        try:
            temporary.write_bytes(image_bytes)
            temporary.replace(source_path)
        finally:
            temporary.unlink(missing_ok=True)
    # Keep the original 1:1 scene fully visible, with no interpolation.
    canvas_height = max(width + 16, round(width * 16 / 9 / 16) * 16)
    backdrop = ImageOps.fit(original, (width, canvas_height),
                            method=Image.Resampling.BICUBIC)
    backdrop = backdrop.filter(ImageFilter.GaussianBlur(radius=max(24, width // 12)))
    backdrop.paste(original, (0, (canvas_height - height) // 2))
    buffer = io.BytesIO()
    backdrop.save(buffer, format="PNG")
    framed = buffer.getvalue()
    if len(framed) > MAX_BYTES:
        raise ValueError("Portrait review frame too large")
    validate_png(framed, "scene")
    return framed, {"adaptation": "square_to_portrait_review_padding_v1",
                    "source_sha256": digest,
                    "source_path": str(source_path.relative_to(root)),
                    "source_dimensions": {"width": width, "height": height}}



def _call_generator(generator, prompt, *, seed=None, reference_image=None):
    """Call an injected generator, threading conditioning only if it accepts it.

    Returns ``(image, seed_applied, reference_applied)``. A legacy
    prompt-only generator is called exactly as before and the conditioning
    is reported as not applied rather than silently assumed.
    """
    if seed is None and reference_image is None:
        return generator(prompt), False, False
    import inspect
    parameters = inspect.signature(generator).parameters
    accepts_kwargs = any(p.kind is inspect.Parameter.VAR_KEYWORD
                         for p in parameters.values())
    kwargs = {}
    if seed is not None and (accepts_kwargs or "seed" in parameters):
        kwargs["seed"] = seed
    if reference_image is not None and (accepts_kwargs or "reference_image" in parameters):
        kwargs["reference_image"] = reference_image
    return generator(prompt, **kwargs), "seed" in kwargs, "reference_image" in kwargs


def store_asset(image_bytes, root, *, kind, prompt, source="omniroute", conditioning=None):
    if kind not in ("scene", "character", "prop", "background", "thumbnail"):
        raise ValueError("Unsupported asset kind")
    dimensions = validate_png(image_bytes, kind)
    quality = image_quality_report(image_bytes, kind)
    if not quality["passed"]:
        raise ValueError("Image failed pixel quality checks: " + ",".join(quality["issues"]))
    digest = hashlib.sha256(image_bytes).hexdigest()
    root = Path(root)
    location = root / "sha256" / digest[:2] / (digest + ".png")
    location.parent.mkdir(parents=True, exist_ok=True)
    if location.exists():
        if hashlib.sha256(location.read_bytes()).hexdigest() != digest:
            raise ValueError("Stored asset corruption")
    else:
        temporary = location.with_name(location.name + ".tmp")
        try:
            temporary.write_bytes(image_bytes)
            temporary.replace(location)
        finally:
            temporary.unlink(missing_ok=True)
    asset = {"sha256": digest, "path": str(location.relative_to(root)),
             "kind": kind, "source": source, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
             "dimensions": dimensions, "quality": quality, "approved": False, "production_ready": False}
    if conditioning is not None:
        # Reproducibility only: seed + reference hash, never approval.
        asset["character_conditioning"] = conditioning
    return asset


def preproduce(queue, root, *, generator=generate_free_image_with_failover, limit=3,
               character_seed=None, reference_image=None):
    """Bound provider calls while retaining every scene and resuming cached work.

    Cache keys include the full narrative, bible, scene and provider/model. This
    does not assert that repeated text prompts guarantee visual consistency.

    ``character_seed``/``reference_image`` (or a per-request ``character_seed``
    from art direction) condition every scene on the same character where the
    provider supports it; omitted, behaviour and cache keys are unchanged.
    """
    from astra_v2.story_art_direction import illustration_requests
    if not isinstance(limit, int) or not 1 <= limit <= 10:
        raise ValueError("Invalid generation limit")
    validate_seed(character_seed)
    reference_sha256 = reference_image_sha256(reference_image)
    root = Path(root).resolve()
    cache = root / "requests"
    cache.mkdir(parents=True, exist_ok=True)
    output, calls = [], 0
    provider_missing = False
    provider_quota_exhausted = False
    for item in queue.get("rewrites", []):
        if item.get("status") != "awaiting_independent_editorial_approval":
            continue
        story = item.get("story") or {}
        # Validate the repair scope before art direction. A malformed filter
        # must be reported as such even when the story plan is also incomplete.
        # An explicitly empty list is a successful no-op: do not inspect or
        # regenerate any scene from a complete story.
        allowed = None
        if "gap_scene_ids" in item:
            selected = item.get("gap_scene_ids")
            if (not isinstance(selected, list)
                    or any(not isinstance(scene_id, str) or not scene_id for scene_id in selected)):
                output.append({"story_content_id": story.get("content_id"),
                               "status": "invalid_scene_filter", "approved": False,
                               "production_ready": False})
                continue
            if not selected:
                continue
            allowed = set(selected)
        try:
            requests = illustration_requests(story)
        except (ValueError, TypeError) as exc:
            output.append({"story_content_id": story.get("content_id"),
                           "status": "invalid_visual_plan", "error": str(exc),
                           "approved": False, "production_ready": False})
            continue
        if allowed is not None:
            requests = [request for request in requests if request.get("scene_id") in allowed]
        for request in requests:
            prompt = request.pop("prompt")
            seed = validate_seed(request.get("character_seed", character_seed))
            providers = configured_free_image_providers()
            provider = [[config[0], config[1]] for config, _ in providers]
            key_material = [provider, prompt]
            if seed is not None or reference_sha256 is not None:
                key_material.append({"character_seed": seed,
                                     "reference_image_sha256": reference_sha256})
            key = hashlib.sha256(json.dumps(key_material).encode()).hexdigest()
            record = cache / (key + ".json")
            row = {**request, "request_sha256": key,
                   "approved": False, "production_ready": False}
            # Requested conditioning is recorded even before generation;
            # applied flags are only set once a provider consumes it.
            conditioning = conditioning_record(
                seed=seed, reference_sha256=reference_sha256)
            if conditioning is not None:
                row["character_conditioning"] = conditioning
            try:
                if record.is_file():
                    saved = json.loads(record.read_text())
                    location = (root / saved["path"]).resolve()
                    if not location.is_relative_to(root):
                        raise ValueError("Unsafe cached asset path")
                    raw = location.read_bytes()
                    if hashlib.sha256(raw).hexdigest() != saved["sha256"]:
                        raise ValueError("Cached asset corruption")
                    quality = image_quality_report(raw, "scene")
                    if not quality["passed"]:
                        raise ValueError("Cached asset failed pixel quality checks")
                    if saved.get("prompt_sha256") != hashlib.sha256(prompt.encode()).hexdigest():
                        raise ValueError("Cached asset prompt mismatch")
                    if saved.get("kind") != "scene":
                        raise ValueError("Cached asset kind mismatch")
                    saved_conditioning = saved.get("character_conditioning")
                    if conditioning is not None and (
                            not isinstance(saved_conditioning, dict)
                            or saved_conditioning.get("character_seed") != seed
                            or saved_conditioning.get("reference_image_sha256") != reference_sha256):
                        raise ValueError("Cached asset conditioning mismatch")
                    if saved.get("adaptation"):
                        if saved["adaptation"] != "square_to_portrait_review_padding_v1":
                            raise ValueError("Unknown cached scene adaptation")
                        source_path = (root / saved["source_path"]).resolve()
                        if not source_path.is_relative_to((root / "requests" / "square_sources").resolve()):
                            raise ValueError("Unsafe cached square source path")
                        if hashlib.sha256(source_path.read_bytes()).hexdigest() != saved["source_sha256"]:
                            raise ValueError("Cached square source corruption")
                        with Image.open(source_path) as original:
                            if original.format != "PNG" or original.width != original.height or original.width < 512:
                                raise ValueError("Cached square source dimensions invalid")
                            if saved.get("source_dimensions") != {"width": original.width, "height": original.height}:
                                raise ValueError("Cached square source metadata mismatch")
                    row.update({k: saved[k] for k in ("sha256", "path", "kind", "source", "prompt_sha256", "dimensions",
                                                      "adaptation", "source_sha256", "source_path", "source_dimensions",
                                                      "character_conditioning") if k in saved})
                    row["quality"] = quality
                    # A cache entry cannot grant production approval.
                    row.update(approved=False, production_ready=False,
                               continuity_status="not_verified", status="cached_review_only")
                elif calls >= limit or provider_missing or provider_quota_exhausted:
                    row["status"] = ("provider_quota_exhausted" if provider_quota_exhausted else
                                     "provider_not_configured" if provider_missing else "pending_budget")
                else:
                    seed_applied = reference_applied = False
                    if generator is generate_free_image_with_failover:
                        attempts = []
                        try:
                            image = _free_image_with_cooldown(
                                prompt, root, max_attempts=limit - calls,
                                attempt_counter=attempts, seed=seed,
                                reference_image=reference_image)
                        finally:
                            calls += len(attempts)
                        if image is not None and providers:
                            # Conservative: applied only if every configured
                            # provider (incl. failover) can consume it.
                            support = [provider_conditioning_support(config)
                                       for config, _ in providers]
                            seed_applied = all(s["seed"] for s in support)
                            reference_applied = all(s["reference_image"] for s in support)
                    else:
                        calls += 1
                        image, seed_applied, reference_applied = _call_generator(
                            generator, prompt, seed=seed,
                            reference_image=reference_image)
                    if image is None:
                        provider_missing = True
                        row["status"] = "provider_not_configured"
                    else:
                        conditioning = conditioning_record(
                            seed=seed, reference_sha256=reference_sha256,
                            seed_applied=seed_applied,
                            reference_applied=reference_applied)
                        adaptation = {}
                        if os.getenv("ASTRA_OMNI_IMAGE_SQUARE_REVIEW_PAD", "0") == "1":
                            image, adaptation = pad_square_scene_for_review(image, root)
                        asset = store_asset(image, root, kind="scene", prompt=prompt,
                                            conditioning=conditioning)
                        asset.update(adaptation)
                        row.update(asset, status="review_only")
                        temporary = record.with_suffix(".tmp")
                        temporary.write_text(json.dumps(asset, sort_keys=True))
                        temporary.replace(record)
            except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
                # Whitelist only provider codes, never arbitrary exception text.
                diagnostic = str(exc) if isinstance(exc, ValueError) else ""
                if diagnostic == "Scenes must be portrait":
                    # Preserve rejection; report provider output shape without
                    # retaining prompts, credentials, or unapproved image bytes.
                    try:
                        with Image.open(io.BytesIO(image)) as rejected:
                            row["rejected_dimensions"] = {"width": rejected.width, "height": rejected.height}
                    except (UnboundLocalError, OSError, TypeError, ValueError):
                        pass
                if not (diagnostic.startswith("Image provider HTTP ")
                        or diagnostic.startswith("Cloudflare image generation unsuccessful")
                        or diagnostic in ("Cloudflare did not return base64 image",
                                          "Cloudflare image format unsupported",
                                          "Image resolution too small",
                                          "Scenes must be portrait")):
                    diagnostic = type(exc).__name__
                if diagnostic.startswith("Image provider HTTP 429"):
                    provider_quota_exhausted = True
                row.update(status="generation_failed", error=type(exc).__name__,
                           error_detail=diagnostic[:120])
            output.append(row)
    return {"status": ("provider_quota_exhausted" if provider_quota_exhausted else
                       "provider_not_configured" if provider_missing else "review_only"),
            "provider_calls": calls, "assets": output,
            "production_ready": False, "continuity_status": "not_verified"}



def export_reviewed_render_manifest(preproduction, root, signed_reviews, destination,
                                     trusted_public_key=None):
    """Export only independently Ed25519-signed, exact-scene artwork decisions.

    signed_reviews maps request_sha256 to a {record, signature_ed25519} document.
    The trusted public key is configured out-of-band; the producer never signs.
    """
    from astra_v2.artwork_review_contract import (
        signed_document_sha256, trusted_public_key as get_trusted_key,
        verify_artwork_review,
    )
    if not isinstance(signed_reviews, dict):
        raise ValueError("Signed artwork reviews must be an object")
    public_key = get_trusted_key(trusted_public_key)
    root = Path(root).resolve()
    destination = Path(destination)
    assets = []
    for row in preproduction.get("assets", []):
        if row.get("status") not in ("review_only", "cached_review_only"):
            continue
        request_id = row.get("request_sha256")
        document = signed_reviews.get(request_id)
        if document is None:
            continue
        content_id, scene_id = row.get("story_content_id"), row.get("scene_id")
        if not content_id or not scene_id:
            raise ValueError("Approved scene identity missing")
        expected = {"request_sha256": request_id, "asset_sha256": row.get("sha256"),
                    "story_content_id": content_id, "scene_id": scene_id}
        record = verify_artwork_review(document, public_key_b64=public_key, expected=expected)
        location = (root / row["path"]).resolve()
        if not location.is_relative_to(root):
            raise ValueError("Unsafe image path")
        raw = location.read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("Reviewed image digest mismatch")
        quality = image_quality_report(raw, "scene")
        if not quality["passed"]:
            raise ValueError("Reviewed image failed quality checks")
        assets.append({
            "id": "reviewed-" + request_id, "path": str(location),
            "category": "background", "tags": [], "status": "approved",
            "source": row.get("source", "omniroute"),
            "story_content_id": content_id, "scene_id": scene_id,
            "request_sha256": request_id, "sha256": row["sha256"], "review_status": "approved",
            "review_receipt_sha256": signed_document_sha256(document),
            "review_record": record,
            "review_signature_ed25519": document["signature_ed25519"],
        })
    if not assets:
        raise ValueError("No independently signed artwork reviews")
    render_root = destination.parent.parent.resolve()
    for asset in assets:
        location = Path(asset["path"])
        if not location.is_relative_to(render_root):
            raise ValueError("Approved image is outside renderer asset root")
        asset["path"] = location.relative_to(render_root).as_posix()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps({"assets": assets}, indent=2) + "\n")
    return {"manifest": str(destination), "assets": len(assets)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--queue", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.limit <= 10:
        raise ValueError("Invalid generation limit")
    queue = json.loads(Path(args.queue).read_text())
    result = preproduce(queue, args.root, limit=args.limit)
    Path(args.manifest).write_text(json.dumps(result, indent=2) + "\n")
    print("ASTRA_OMNI_IMAGE_RESULT=" + json.dumps({"status": result["status"],
        "assets": len(result["assets"])}))


if __name__ == "__main__":
    main()
