import json
import logging
import time
from pathlib import Path
from typing import Any

import anthropic
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    before_sleep_log,
)

logger = logging.getLogger(__name__)


def setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, anthropic.RateLimitError):
        return True
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500:
        return True
    return False


def make_retry_decorator(max_retries: int = 3):
    return retry(
        retry=retry_if_exception_type((anthropic.RateLimitError, anthropic.InternalServerError)),
        stop=stop_after_attempt(max_retries),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )


def call_api(
    client: anthropic.Anthropic,
    model: str,
    messages: list[dict],
    system: str,
    max_tokens: int = 4096,
    max_retries: int = 3,
) -> str:
    """Call the API with retry logic, returns response text."""

    @make_retry_decorator(max_retries)
    def _call():
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
        )
        return response.content[0].text

    return _call()


def parse_json_response(text: str) -> dict[str, Any]:
    """Parse JSON from model response, handling markdown code fences."""
    text = text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first and last fence lines
        start = 1
        end = len(lines)
        for i in range(len(lines) - 1, 0, -1):
            if lines[i].strip() == "```":
                end = i
                break
        text = "\n".join(lines[start:end])
    return json.loads(text.strip())


def truncate_text(text: str, max_chars: int) -> str:
    """Truncate text to max_chars, cutting at a sentence boundary if possible."""
    if len(text) <= max_chars:
        return text
    truncated = text[:max_chars]
    # Try to cut at last sentence-ending punctuation
    for punct in ("。", "！", "？", "\n"):
        idx = truncated.rfind(punct)
        if idx > max_chars * 0.8:
            return truncated[: idx + 1]
    return truncated


def build_accumulated_summary(chapter_summaries: list[str], max_chars: int) -> str:
    """Build accumulated summary from most recent chapters that fit within max_chars."""
    if not chapter_summaries:
        return ""
    result = []
    total = 0
    for summary in reversed(chapter_summaries):
        entry = summary.strip()
        if total + len(entry) + 1 > max_chars:
            break
        result.insert(0, entry)
        total += len(entry) + 1
    return "\n".join(result)


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
