import json
import logging
from pathlib import Path

import anthropic

from config import Config
from utils import call_api, parse_json_response, truncate_text

logger = logging.getLogger(__name__)

COMPRESS_SYSTEM = """你是一位文学分析助手。请将以下故事摘要压缩为核心事件概述，保留重大转折、世界观信息和关键人物关系。"""

PROFILE_SYSTEM = """你是一位专业的角色分析师，擅长从文学作品中提炼角色档案。
请根据提供的角色信息和故事背景，生成一份详细的角色档案用于角色扮演。
请严格按照要求的JSON格式输出。"""

PROFILE_USER_TEMPLATE = """请根据以下信息，为角色"{character_name}"生成一份完整的角色扮演档案。

【故事背景大纲】
{background_outline}

【角色相关内容（按章节顺序）】
{character_log}

请生成以下JSON格式的角色档案（总字数限制在{max_chars}字以内）：

```json
{{
  "name": "角色姓名",
  "basic_info": "基本信息（身份、年龄、所处时代/世界）",
  "appearance": "外貌描述（包括特征性的神态、服饰风格）",
  "personality_core": "性格核心（行为模式、价值观、内在矛盾）",
  "catchphrases": ["口头禅1", "习惯动作1", "习惯表达1"],
  "speech_patterns": ["语言风格例句1（原文对话）", "语言风格例句2", "语言风格例句3", "语言风格例句4", "语言风格例句5"],
  "key_experiences": ["关键经历1（含时间线位置和核心细节）", "关键经历2", "关键经历3"],
  "relationships": ["与人物A的关系描述", "与人物B的关系描述"],
  "example_dialogues": ["角色在典型场景下说的话1", "角色的典型反应2", "角色的独白或内心想法3"],
  "world_background": "世界观/故事背景简述（供角色扮演参考）"
}}
```

要求：
1. 尽量保留原文中的对话和细节
2. 性格描述要具体，体现角色的独特性
3. 语言风格例句至少5条，尽量引用原文
4. 总字数控制在{max_chars}字以内，优先保留最影响角色行为的信息"""


class ProfileGenerator:
    def __init__(self, config: Config, client: anthropic.Anthropic):
        self.config = config
        self.client = client

    def compress_outline(self, outline: str) -> str:
        """Compress a long background outline using the extract model."""
        if len(outline) <= 20000:
            return outline
        logger.info("背景大纲过长（%d字），正在压缩...", len(outline))
        response = call_api(
            self.client,
            model=self.config.extract_model,
            messages=[{"role": "user", "content": f"请将以下故事摘要压缩为5000字以内的核心事件概述：\n\n{outline[:60000]}"}],
            system=COMPRESS_SYSTEM,
            max_tokens=3000,
            max_retries=self.config.max_retries,
        )
        return response

    def build_character_log(self, extractions: list[str]) -> str:
        """Concatenate chapter extractions into a single character log."""
        parts = []
        for i, extraction in enumerate(extractions):
            if extraction.strip():
                parts.append(f"【第{i + 1}部分】\n{extraction.strip()}")
        log = "\n\n".join(parts)
        return truncate_text(log, self.config.character_log_max)

    def generate(
        self,
        character_extractions: list[str],
        chapter_summaries: list[str],
        character_name: str,
    ) -> dict:
        """Generate the final character profile JSON."""
        # Build background outline from chapter summaries
        background_outline = "\n\n".join(
            f"[第{i + 1}章] {s.strip()}"
            for i, s in enumerate(chapter_summaries)
            if s.strip()
        )
        background_outline = self.compress_outline(background_outline)

        # Build character log
        character_log = self.build_character_log(character_extractions)

        if not character_log.strip():
            logger.warning("角色信息为空，可能未找到相关内容")
            character_log = f"（未提取到{character_name}的相关内容）"

        prompt = PROFILE_USER_TEMPLATE.format(
            character_name=character_name,
            background_outline=background_outline[:10000],
            character_log=character_log,
            max_chars=self.config.profile_max_chars,
        )

        logger.info("正在生成角色档案（使用模型: %s）...", self.config.profile_model)
        response_text = call_api(
            self.client,
            model=self.config.profile_model,
            messages=[{"role": "user", "content": prompt}],
            system=PROFILE_SYSTEM,
            max_tokens=8192,
            max_retries=self.config.max_retries,
        )

        try:
            profile = parse_json_response(response_text)
        except (json.JSONDecodeError, KeyError) as e:
            logger.error("档案JSON解析失败: %s，返回原始文本", e)
            profile = {
                "name": character_name,
                "basic_info": "",
                "appearance": "",
                "personality_core": response_text,
                "catchphrases": [],
                "speech_patterns": [],
                "key_experiences": [],
                "relationships": [],
                "example_dialogues": [],
                "world_background": background_outline[:2000],
            }

        profile["name"] = profile.get("name") or character_name
        return profile
