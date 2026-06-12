import re
from dataclasses import dataclass

from config import Config

# Common Chinese chapter heading patterns
CHAPTER_PATTERN = re.compile(
    r"^(第[零一二三四五六七八九十百千万\d]+[章回节卷集篇].*)",
    re.MULTILINE,
)


@dataclass
class Chapter:
    index: int
    title: str
    content: str


def replace_aliases(text: str, aliases: list[str], canonical_name: str) -> str:
    """Replace all alias occurrences with the canonical character name."""
    for alias in aliases:
        alias = alias.strip()
        if alias and alias != canonical_name:
            text = text.replace(alias, canonical_name)
    return text


def segment_by_chapters(text: str) -> list[Chapter]:
    """Split text by Chinese chapter markers."""
    matches = list(CHAPTER_PATTERN.finditer(text))
    if len(matches) < 2:
        return []

    chapters = []
    for i, match in enumerate(matches):
        title = match.group(1).strip()
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        content = text[start:end].strip()
        if content:
            chapters.append(Chapter(index=i, title=title, content=content))
    return chapters


def segment_by_chunks(text: str, chunk_size: int, overlap: int) -> list[Chapter]:
    """Split text into fixed-size chunks with overlap."""
    chunks = []
    start = 0
    idx = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        content = text[start:end].strip()
        if content:
            chunks.append(Chapter(index=idx, title=f"第{idx + 1}段", content=content))
            idx += 1
        if end >= len(text):
            break
        start = end - overlap
    return chunks


class TextProcessor:
    def __init__(self, config: Config):
        self.config = config

    def segment(self, text: str) -> list[Chapter]:
        """Auto-detect chapter structure and segment accordingly."""
        chapters = segment_by_chapters(text)
        if chapters:
            return chapters
        return segment_by_chunks(text, self.config.chunk_size, self.config.chunk_overlap)

    def preprocess(self, text: str, character_name: str, aliases: list[str]) -> str:
        """Replace aliases and normalize whitespace."""
        text = replace_aliases(text, aliases, character_name)
        # Normalize Windows line endings
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        return text
