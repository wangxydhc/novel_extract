import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import openai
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


def make_retry_decorator(max_retries: int = 3):
    return retry(
        retry=retry_if_exception_type((
            openai.RateLimitError,
            openai.InternalServerError,
            openai.APITimeoutError,
            openai.APIConnectionError,
        )),
        stop=stop_after_attempt(max_retries),
        wait=wait_exponential(multiplier=2, min=3, max=60),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )


def call_api(
    client: openai.OpenAI,
    model: str,
    messages: list[dict],
    system: str,
    max_tokens: int = 4096,
    max_retries: int = 3,
) -> str:
    """Call the OpenAI API with retry logic, returns response text."""

    @make_retry_decorator(max_retries)
    def _call():
        full_messages = [{"role": "system", "content": system}] + messages
        response = client.chat.completions.create(
            model=model,
            max_tokens=max_tokens,
            messages=full_messages,
            timeout=120,
        )
        return response.choices[0].message.content

    return _call()


def _strip_code_fence(text: str) -> str:
    """Remove markdown code fences from a string."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        start = 1
        end = len(lines)
        for i in range(len(lines) - 1, 0, -1):
            if lines[i].strip() == "```":
                end = i
                break
        text = "\n".join(lines[start:end])
    return text.strip()


def _extract_field_by_regex(text: str, field: str) -> str:
    """
    Fallback: extract a JSON string field value by regex when json.loads fails.
    Handles cases where the value contains unescaped quotes.
    Looks for: "field": "...value..." where value ends before the next field key.
    """
    # Match "field": "<value>" — value captured up to the closing quote before next key or end
    # Strategy: find the field start, then collect everything up to the next JSON key or closing brace
    pattern = re.compile(
        r'"' + re.escape(field) + r'"\s*:\s*"(.*?)(?<!\\)"(?:\s*[,}])',
        re.DOTALL,
    )
    m = pattern.search(text)
    if m:
        return m.group(1).replace('\\"', '"')

    # Second attempt: grab everything between the field's opening quote and the next field
    pattern2 = re.compile(
        r'"' + re.escape(field) + r'"\s*:\s*"(.*)',
        re.DOTALL,
    )
    m2 = pattern2.search(text)
    if m2:
        raw = m2.group(1)
        # Cut at the next JSON key pattern: ", "next_key":
        cut = re.search(r'",\s*"[a-zA-Z_]+":', raw)
        if cut:
            return raw[: cut.start()].rstrip('"')
        # Cut at closing brace
        cut2 = re.search(r'"\s*\}', raw)
        if cut2:
            return raw[: cut2.start()]
    return ""


def parse_json_response(text: str) -> dict[str, Any]:
    """Parse JSON from model response, with regex fallback for malformed JSON."""
    text = _strip_code_fence(text)

    # Attempt 1: standard json.loads
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Attempt 2: replace curly/straight Chinese quotes that break JSON
    cleaned = text.replace("“", "「").replace("”", "」")
    cleaned = cleaned.replace("‘", "「").replace("’", "」")
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Attempt 3: regex field extraction — tolerates unescaped quotes inside values
    result = {}
    for field in ("chapter_summary", "character_extraction"):
        result[field] = _extract_field_by_regex(text, field)
    if result.get("chapter_summary") or result.get("character_extraction"):
        return result

    raise json.JSONDecodeError("All parse attempts failed", text, 0)


def truncate_text(text: str, max_chars: int) -> str:
    """Truncate text to max_chars, cutting at a sentence boundary if possible."""
    if len(text) <= max_chars:
        return text
    truncated = text[:max_chars]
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
