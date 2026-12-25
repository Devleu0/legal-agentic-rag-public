"""A document the person uploaded to ask about ("내 문서로 묻기", D-68).

Contracts, notices and demand letters hold names, addresses and amounts, so the
document is handled like the contract check's text (D-47): read in the browser when it
has a text layer (PDF, .txt, .docx), by Claude's vision (llm.read_image) when it is a
photo or a scan, masked (masking.mask), capped, and never kept: not on disk, not in the
audit log (only its length and file count, main._record), not in the browser's storage.

It is evidence of the facts of the person's case, never a legal source: it is not
searched, not cited and not shown as a source card. The answer prompt marks it as
facts (prompts.answer_prompt) and the number check lets its dates and amounts stand
as facts (answer_writer.write_checked).
"""

import base64
import binascii
from dataclasses import dataclass
from typing import Any

from legal_agentic_rag import llm
from legal_agentic_rag.masking import mask

MAX_DOCUMENT_CHARS = 30000
MAX_FILES = 3
MAX_IMAGES = 5
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = ("image/png", "image/jpeg", "image/webp")

# Words a housing lease carries; three of them make the screen offer the contract check.
LEASE_WORDS = ("임대인", "임차인", "보증금", "계약기간", "임대차", "차임", "월세", "전세")
LEASE_WORDS_NEEDED = 3

READ_SYSTEM = (
    "당신은 문서 사진·스캔본의 글자를 옮겨 적는 도구입니다. 이미지에 보이는 한국어 글을 "
    "보이는 그대로, 위에서 아래로 한 글자도 바꾸거나 빼지 말고 옮겨 적으세요. 요약·설명·해석·"
    "맞춤법 고치기를 하지 마세요. 글자가 흐려 읽을 수 없는 곳은 [판독 불가]라고 적으세요. "
    "옮긴 글만 답하고 다른 말은 덧붙이지 마세요."
)
READ_PROMPT = "이 문서의 글을 그대로 옮겨 적어 주세요."


class InvalidImage(ValueError):
    """An image that is the wrong type, not base64, empty or too big."""


@dataclass(frozen=True)
class Prepared:
    text: str
    truncated: bool


def prepare(text: str) -> Prepared:
    """The text as it may leave the server: personal numbers hidden, at most
    MAX_DOCUMENT_CHARS long (masking first, so a number cut in half is not left)."""
    masked = mask(text or "").strip()
    return Prepared(masked[:MAX_DOCUMENT_CHARS], len(masked) > MAX_DOCUMENT_CHARS)


def looks_like_lease(text: str) -> bool:
    """A housing lease by its words (not a model's guess), to offer the contract check."""
    return sum(word in text for word in LEASE_WORDS) >= LEASE_WORDS_NEEDED


def check_image(media_type: str, data: str) -> None:
    """Raises InvalidImage unless this is a PNG, JPEG or WebP in base64 of 1 byte to MAX_IMAGE_BYTES."""
    if media_type not in IMAGE_TYPES:
        raise InvalidImage("type")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as error:
        raise InvalidImage("base64") from error
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise InvalidImage("size")


def read_images(client: Any, model: str, images: list[tuple[str, str]]) -> Prepared:
    """The text of up to MAX_IMAGES page images, one page after another, masked."""
    if not 1 <= len(images) <= MAX_IMAGES:
        raise InvalidImage("count")
    for media_type, data in images:
        check_image(media_type, data)
    pages = [llm.read_image(client, model, media_type, data, READ_SYSTEM, READ_PROMPT) for media_type, data in images]
    return prepare("\n\n".join(page for page in pages if page))
