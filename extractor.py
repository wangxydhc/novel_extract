import json
import logging
from pathlib import Path

import openai

from config import Config
from text_processor import Chapter
from utils import (
    call_api,
    load_json,
    parse_json_response,
    save_json,
    truncate_text,
)

logger = logging.getLogger(__name__)

EXTRACT_SYSTEM = """你是一位专业的文学分析助手，擅长从小说中精准提取角色信息。
请严格按照要求的JSON格式输出，不要添加任何额外说明。
输出的所有字符串值中不得出现英文双引号（"），对话引用请用「」书名号。"""

EXTRACT_USER_TEMPLATE = """目标角色：{character_name}

【前情摘要】（已发生的剧情）
{accumulated_summary}

【角色近况】（角色当前处境与心态）
{character_state}

【当前章节：{chapter_title}】
{chapter_content}

请完成以下提取任务，输出JSON。若某项本章无内容则返回空列表或空字符串。

```json
{{
  "chapter_summary": "本章剧情摘要（约150字，聚焦推动故事发展的关键事件）",
  "character_state": "本章结束时{character_name}的处境与心态（一句话，供下章参考）",
  "dialogues": [
    "（场景描述）{character_name}：「对话原文」"
  ],
  "behaviors": [
    "具体行为动作描述（保留细节，如：他缓缓放下茶杯，转身离开）"
  ],
  "psychology": [
    "内心想法或情绪描写原文"
  ],
  "appearance": "本章出现的外貌/服饰描写（无则空字符串）",
  "relationships": [
    "与【人物名】：本章互动要点及关系变化"
  ],
  "growth": "本章角色的成长或转变（无明显变化则空字符串）"
}}
```"""


def _normalize_extraction(raw) -> dict:
    """Normalize extraction — handles both old string format and new dict format."""
    if isinstance(raw, dict):
        return raw
    # Legacy: plain string from old format → treat as dialogues
    if isinstance(raw, str) and raw.strip():
        return {
            "dialogues": [raw.strip()],
            "behaviors": [],
            "psychology": [],
            "appearance": "",
            "relationships": [],
            "growth": "",
        }
    return {
        "dialogues": [],
        "behaviors": [],
        "psychology": [],
        "appearance": "",
        "relationships": [],
        "growth": "",
    }


def _build_context(chapter_summaries: list[str], character_states: list[str], max_chars: int) -> tuple[str, str]:
    """Build accumulated_summary and character_state for the next chapter."""
    # Accumulated summary: most recent summaries fitting within max_chars
    summary_parts = []
    total = 0
    for s in reversed(chapter_summaries):
        s = s.strip()
        if not s:
            continue
        if total + len(s) + 1 > max_chars:
            break
        summary_parts.insert(0, s)
        total += len(s) + 1
    accumulated = "\n".join(summary_parts) if summary_parts else "（无前情摘要，这是第一章）"

    # Character state: last non-empty state
    state = "（尚未建立角色状态）"
    for s in reversed(character_states):
        if s.strip():
            state = s.strip()
            break

    return accumulated, state


class RollingExtractor:
    def __init__(self, config: Config, character_name: str, client: openai.OpenAI):
        self.config = config
        self.character_name = character_name
        self.client = client

    def _load_progress(self, progress_path: Path) -> dict:
        if progress_path.exists():
            data = load_json(progress_path)
            # Migrate old format: ensure character_states exists
            if "character_states" not in data:
                data["character_states"] = [""] * len(data.get("chapter_summaries", []))
            # Migrate old format: normalize extractions
            data["character_extractions"] = [
                _normalize_extraction(e) for e in data.get("character_extractions", [])
            ]
            return data
        return {
            "processed_chapters": [],
            "chapter_summaries": [],
            "character_states": [],
            "character_extractions": [],
        }

    def _save_progress(self, progress_path: Path, progress: dict) -> None:
        save_json(progress_path, progress)

    def _extract_chapter(
        self, chapter: Chapter, accumulated_summary: str, character_state: str
    ) -> tuple[str, str, dict]:
        """Extract from one chapter. Returns (summary, character_state, extraction_dict)."""
        content = truncate_text(chapter.content, self.config.max_chapter_chars)
        if len(chapter.content) > self.config.max_chapter_chars:
            logger.warning(
                "章节 '%s' 已截断至 %d 字（原 %d 字）",
                chapter.title, self.config.max_chapter_chars, len(chapter.content),
            )

        prompt = EXTRACT_USER_TEMPLATE.format(
            character_name=self.character_name,
            accumulated_summary=accumulated_summary,
            character_state=character_state,
            chapter_title=chapter.title,
            chapter_content=content,
        )

        response_text = call_api(
            self.client,
            model=self.config.extract_model,
            messages=[{"role": "user", "content": prompt}],
            system=EXTRACT_SYSTEM,
            max_tokens=2048,
            max_retries=self.config.max_retries,
        )

        try:
            data = parse_json_response(response_text)
            chapter_summary = str(data.get("chapter_summary", "")).strip()
            new_state = str(data.get("character_state", "")).strip()
            extraction = {
                "dialogues": data.get("dialogues", []),
                "behaviors": data.get("behaviors", []),
                "psychology": data.get("psychology", []),
                "appearance": str(data.get("appearance", "")).strip(),
                "relationships": data.get("relationships", []),
                "growth": str(data.get("growth", "")).strip(),
            }
        except (json.JSONDecodeError, KeyError) as e:
            logger.warning("章节 '%s' JSON解析失败: %s", chapter.title, e)
            chapter_summary = response_text[:300]
            new_state = ""
            extraction = _normalize_extraction(response_text)

        return chapter_summary, new_state, extraction

    def process(
        self,
        chapters: list[Chapter],
        output_dir: Path,
        test_mode: bool = False,
        resume: bool = True,
    ) -> dict:
        """Process all chapters with rolling context. Returns progress dict."""
        from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, MofNCompleteColumn

        progress_path = output_dir / "progress.json"
        progress = self._load_progress(progress_path) if resume else {
            "processed_chapters": [],
            "chapter_summaries": [],
            "character_states": [],
            "character_extractions": [],
        }

        already_done = set(progress["processed_chapters"])
        chapters_to_process = chapters[:5] if test_mode else chapters
        pending = [ch for ch in chapters_to_process if ch.index not in already_done]

        if not pending:
            logger.info("所有章节已处理完毕（从断点恢复）")
            return progress

        logger.info("共 %d 章待处理（已完成 %d 章）", len(pending), len(already_done))
        output_dir.mkdir(parents=True, exist_ok=True)

        with Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            transient=True,
        ) as bar:
            task_id = bar.add_task("提取角色信息", total=len(pending))

            for chapter in pending:
                bar.update(task_id, description=f"处理: {chapter.title[:20]}")

                accumulated, state = _build_context(
                    progress["chapter_summaries"],
                    progress["character_states"],
                    self.config.accumulated_summary_max,
                )

                chapter_summary, new_state, extraction = self._extract_chapter(
                    chapter, accumulated, state
                )

                progress["processed_chapters"].append(chapter.index)
                progress["chapter_summaries"].append(chapter_summary)
                progress["character_states"].append(new_state)
                progress["character_extractions"].append(extraction)

                self._save_progress(progress_path, progress)
                logger.debug("章节 '%s' 处理完成", chapter.title)
                bar.advance(task_id)

        return progress
