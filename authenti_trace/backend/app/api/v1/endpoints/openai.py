"""Nonstreaming OpenAI Chat Completions vision subset for fixed image classification."""
import base64
import binascii
import hmac
import io
import json
import logging
import os
import time
import uuid
import warnings
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app import security
from app.database.database import get_db
from app.services import model_inference
from app.services.ledger_service import commit_verification
from app.services.media_service import MAX_IMAGE_PIXELS, matches_declared_type

logger = logging.getLogger(__name__)
router = APIRouter()
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_BODY_BYTES = (MAX_IMAGE_BYTES + 2) // 3 * 4 + 65536
MODEL_ID = "authentitrace-image"


class OpenAIError(HTTPException):
    def __init__(self, status, message, code="invalid_request", headers=None):
        super().__init__(status_code=status, detail=message, headers=headers)
        self.code = code


async def error_response(request, exc):
    return JSONResponse(status_code=exc.status_code, headers=exc.headers,
                        content={"error": {"message": exc.detail, "type": "invalid_request_error" if exc.status_code < 500
                                          else "server_error", "param": None, "code": exc.code}})


async def access(request: Request):
    keys = security.api_keys()
    if not keys:
        raise OpenAIError(503, "Configure API_KEYS before serving this endpoint.", "authentication_unconfigured")
    scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
    identity = None
    if scheme.lower() == "bearer" and supplied and len(supplied) <= 4096:
        for key, label in keys.items():
            if hmac.compare_digest(supplied.encode(), key.encode()):
                identity = label
    if identity is None:
        raise OpenAIError(401, "A valid Bearer API key is required.", "invalid_api_key")
    try:
        security._enforce(request, identity, "general", int(os.getenv("RATE_LIMIT_PER_MINUTE", "300")))
        if request.method == "POST":
            security._enforce(request, identity, "uploads", int(os.getenv("RATE_LIMIT_UPLOADS_PER_MINUTE", "30")))
    except HTTPException as exc:
        raise OpenAIError(exc.status_code, "Rate limit exceeded.", "rate_limit_exceeded", exc.headers) from None
    return identity


class ImageURL(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=MAX_BODY_BYTES)
    detail: Literal["auto", "low", "high", "original"] = "auto"


class TextPart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["text"]
    text: str = Field(max_length=8192)


class ImagePart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["image_url"]
    image_url: ImageURL


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "system"]
    content: str | list[TextPart | ImagePart] = Field(max_length=8192)


class CompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: Literal["authentitrace-image"]
    messages: list[Message] = Field(min_length=1, max_length=8)
    stream: Literal[False] = False
    n: Literal[1] = 1
    temperature: Literal[0] | None = None
    response_format: dict | None = None


def decode_image(body):
    try:
        payload = CompletionRequest.model_validate(body)
    except ValidationError:
        raise OpenAIError(400, "Unsupported request. Send one image using the documented nonstreaming vision format.") from None
    if payload.response_format not in (None, {"type": "json_object"}):
        raise OpenAIError(400, "Only response_format type=json_object is supported.")
    images = []
    for message in payload.messages:
        if isinstance(message.content, list):
            if len(message.content) > 16:
                raise OpenAIError(400, "Too many message content parts.")
            for part in message.content:
                if isinstance(part, ImagePart):
                    if message.role != "user":
                        raise OpenAIError(400, "Images must be in a user message.")
                    images.append(part.image_url.url)
    if len(images) != 1:
        raise OpenAIError(400, "Exactly one image is required.")
    header, separator, encoded = images[0].partition(",")
    mime = {"data:image/png;base64": "image/png", "data:image/jpeg;base64": "image/jpeg",
            "data:image/webp;base64": "image/webp"}.get(header)
    if not separator or mime is None:
        raise OpenAIError(400, "Use a base64 PNG, JPEG, or WebP data URL. Remote URLs are unsupported.")
    if len(encoded) > (MAX_IMAGE_BYTES + 2) // 3 * 4:
        raise OpenAIError(413, "Image exceeds the 10 MiB limit.", "image_too_large")
    try:
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise OpenAIError(400, "Invalid image base64.") from None
    if not content or len(content) > MAX_IMAGE_BYTES or not matches_declared_type(mime, content[:16]):
        raise OpenAIError(400, "Image bytes do not match the declared type.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as image:
                if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "n_frames", 1) != 1:
                    raise ValueError("Unsupported dimensions or animation")
                image.verify()
    except Exception:
        raise OpenAIError(400, "Image cannot be decoded or exceeds the pixel limit.") from None
    return content


@router.get("/models")
async def models(_caller=Depends(access)):
    available = model_inference.validated_detector() is not None
    return {"object": "list", "data": [{"id": MODEL_ID, "object": "model", "created": 0,
                                         "owned_by": "authentitrace"}] if available else []}


@router.post("/chat/completions")
async def completion(request: Request, db: AsyncSession = Depends(get_db), caller=Depends(access)):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY_BYTES:
            raise OpenAIError(413, "Request exceeds the body limit.", "request_too_large")
        body.extend(chunk)
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeError, RecursionError):
        raise OpenAIError(400, "Request must contain valid JSON.") from None
    content = decode_image(payload)
    try:
        result = await model_inference.classify(content)
        decision = result["decision"]
        risk = {"APPROVE": "LOW_RISK", "FLAG": "HIGH_RISK", "MANUAL_REVIEW": "UNKNOWN"}[decision]
        record = await commit_verification(
            db, str(uuid.uuid4()), result["file_sha256"], result["p_original"] * 100, risk, decision,
            {"ModelSignal": {"score": result["p_original"] * 100, "confidence": 0.0, "reasoning": result["limitation"],
                             "metadata": {"model_version": result["model_version"]}},
             "_decision": {"reason": "Calibrated image classifier with validation-selected thresholds.",
                           "calibrated": True, "caller": caller}},
            versions={"pipeline": "openai-image-1", "model": result["model_version"]})
        result.update(report_id=record.id, ledger_hash=record.current_hash)
    except model_inference.ModelBusy:
        raise OpenAIError(429, "Inference capacity is busy. Retry later.", "capacity_exceeded", {"Retry-After": "2"}) from None
    except model_inference.ModelUnavailable:
        raise OpenAIError(503, "A validated image detector is unavailable.", "model_unavailable") from None
    except Exception:
        logger.exception("OpenAI-compatible image inference or ledger commit failed")
        raise OpenAIError(503, "Image analysis could not complete.", "analysis_unavailable") from None
    return {"id": "chatcmpl-" + uuid.uuid4().hex, "object": "chat.completion", "created": int(time.time()),
            "model": MODEL_ID, "choices": [{"index": 0, "message": {"role": "assistant", "content": json.dumps(result)},
                                            "finish_reason": "stop"}]}
