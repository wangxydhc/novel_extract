import json
import logging
from pathlib import Path

import openai

from config import Config
from text_processor import Chapter
from utils import (
    build_accumulated_summary,
    call_api,
    load_json,
    parse_json_response,
    save_json,
    truncate_text,
)

logger = logging.getLogger(__name__)

EXTRACT_SYSTEM = """你是一位专业的文学分析助手。你的任务是从小说章节中提取关于目标角色的信息，并更新故事摘要。
请严格按照要求的JSON格式输出，不要添加任何额外说明。"""

EXTRACT_USER_TEMPLATE = """小说信息：
- 目标角色：{character_name}

前情摘要（前文已发生的事件）：
{accumulated_summary}

当前章节（{chapter_title}）：
{chapter_content}

请完成以下两项任务，以JSON格式输出：

【重要】输出规则：
1. 所有文字内容中不得出现英文双引号（"）。若需引用对话，请使用中文书名号或直接描述，例如：他说道「你好」，而非 "你好"。
2. 严格输出JSON，不要有任何额外说明。

```json
{{
  "chapter_summary": "本章约200字摘要，重点记录重大事件、关键信息和故事发展",
  "character_extraction": "本章中与{character_name}相关的所有内容：对话用「」标注原文、行为动作、心理活动、外貌描写、与其他角色的互动。若本章无目标角色相关内容，返回空字符串。"
}}
```"""


class RollingExtractor:
    def __init__(self, config: Config, character_name: str, client: openai.OpenAI):
        self.config = config
        self.character_name = character_name
        self.client = client

    def _load_progress(self, progress_path: Path) -> dict:
        if progress_path.exists():
            return load_json(progress_path)
        return {
            "processed_chapters": [],
            "chapter_summaries": [],
            "character_extractions": [],
        }

    def _save_progress(self, progress_path: Path, progress: dict) -> None:
        save_json(progress_path, progress)

    def _extract_chapter(
        self, chapter: Chapter, accumulated_summary: str
    ) -> tuple[str, str]:
        """Extract chapter summary and character info. Returns (summary, extraction)."""
        content = truncate_text(chapter.content, self.config.max_chapter_chars)
        if len(chapter.content) > self.config.max_chapter_chars:
            logger.warning(
                "章节 '%s' 内容已截断至 %d 字（原始 %d 字）",
                chapter.title,
                self.config.max_chapter_chars,
                len(chapter.content),
            )

        summary_section = accumulated_summary if accumulated_summary else "（无前情摘要，这是第一章）"
        prompt = EXTRACT_USER_TEMPLATE.format(
            character_name=self.character_name,
            accumulated_summary=summary_section,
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
            chapter_summary = data.get("chapter_summary", "").strip()
            character_extraction = data.get("character_extraction", "").strip()
        except (json.JSONDecodeError, KeyError) as e:
            logger.warning("章节 '%s' JSON解析失败: %s，使用原始响应", chapter.title, e)
            chapter_summary = response_text[:500]
            character_extraction = ""

        return chapter_summary, character_extraction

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

                accumulated = build_accumulated_summary(
                    progress["chapter_summaries"],
                    self.config.accumulated_summary_max,
                )

                chapter_summary, character_extraction = self._extract_chapter(
                    chapter, accumulated
                )

                progress["processed_chapters"].append(chapter.index)
                progress["chapter_summaries"].append(chapter_summary)
                progress["character_extractions"].append(character_extraction)

                # Persist immediately after each chapter
                self._save_progress(progress_path, progress)
                logger.debug("章节 '%s' 处理完成，已保存进度", chapter.title)

                bar.advance(task_id)

        return progress
