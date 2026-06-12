import json
import logging

import openai

from config import Config
from utils import call_api, parse_json_response, truncate_text

logger = logging.getLogger(__name__)

COMPRESS_SYSTEM = """你是一位文学分析助手。请将故事摘要压缩为核心事件概述，保留重大转折、世界观和关键人物关系。"""

PROFILE_SYSTEM = """你是一位专业的角色扮演档案撰写师，擅长将文学作品中的角色转化为可供真实扮演的角色档案。
你的目标是让扮演者读完档案后，能够准确模拟该角色的说话方式、思维模式和行为反应。
请严格按照要求的JSON格式输出，字符串值中不得出现英文双引号，引用对话请用「」。"""

PROFILE_USER_TEMPLATE = """请为角色「{character_name}」生成一份高质量的角色扮演档案。

━━━ 故事背景 ━━━
{background_outline}

━━━ 角色原始素材（按维度整理） ━━━

【对话记录（原文）】
{dialogues_text}

【行为动作】
{behaviors_text}

【心理活动与内心独白】
{psychology_text}

【外貌描写】
{appearance_text}

【人际互动】
{relationships_text}

【成长与转变】
{growth_text}

━━━ 输出要求 ━━━
请生成以下JSON档案，总字数控制在 {max_chars} 字以内。
优先级：说话方式 > 性格反应 > 关键经历 > 外貌 > 背景。

```json
{{
  "name": "角色姓名",
  "basic_info": "身份背景（1-2句：是谁、所处世界/时代、核心处境）",
  "appearance": "外貌描述（抓住最具辨识度的特征，100字以内）",
  "personality": {{
    "core_traits": "性格核心（3-5个关键词+简要解释，体现内在矛盾）",
    "triggers": [
      "触发点描述：遇到【情境】时，会【具体反应】"
    ],
    "taboos": [
      "禁忌/逆鳞：绝不接受的事情或话题"
    ]
  }},
  "speech_style": {{
    "tone": "整体语气特征（简洁/繁复/冷淡/热情等）",
    "patterns": [
      "说话习惯1（如：喜欢反问、常用某类词汇、说话节奏等）"
    ],
    "sample_lines": [
      "原文对话例句1（保留原文，附场景说明）",
      "原文对话例句2",
      "原文对话例句3",
      "原文对话例句4",
      "原文对话例句5"
    ]
  }},
  "key_experiences": [
    "【时间点/阶段】经历描述（含当时心态与影响，保留关键细节）"
  ],
  "relationships": [
    "【人物名】关系性质：相处模式与情感态度"
  ],
  "arc": "成长弧线（从故事开始到结尾的变化轨迹，一段话）",
  "roleplay_notes": "扮演提示（最重要的2-3点注意事项，帮助扮演者快速进入状态）",
  "world_background": "世界观背景（供对话参考，200字以内）"
}}
```"""


def _merge_extractions(extractions: list) -> dict:
    """Merge structured extraction dicts across all chapters into dimension lists."""
    merged = {
        "dialogues": [],
        "behaviors": [],
        "psychology": [],
        "appearance": [],
        "relationships": [],
        "growth": [],
    }
    for ext in extractions:
        if not isinstance(ext, dict):
            continue
        for key in ("dialogues", "behaviors", "psychology", "relationships"):
            items = ext.get(key, [])
            if isinstance(items, list):
                merged[key].extend(i for i in items if str(i).strip())
        for key in ("appearance", "growth"):
            val = str(ext.get(key, "")).strip()
            if val:
                merged[key].append(val)
    return merged


def _format_list(items: list, max_items: int = 60) -> str:
    """Format a list for insertion into the prompt."""
    items = [str(i).strip() for i in items if str(i).strip()]
    if not items:
        return "（无）"
    sample = items[:max_items]
    text = "\n".join(f"- {item}" for item in sample)
    if len(items) > max_items:
        text += f"\n（共 {len(items)} 条，已截取前 {max_items} 条）"
    return text


class ProfileGenerator:
    def __init__(self, config: Config, client: openai.OpenAI):
        self.config = config
        self.client = client

    def compress_outline(self, outline: str) -> str:
        if len(outline) <= 20000:
            return outline
        logger.info("背景大纲过长（%d字），正在压缩...", len(outline))
        return call_api(
            self.client,
            model=self.config.extract_model,
            messages=[{"role": "user", "content": f"请将以下故事摘要压缩为5000字以内的核心事件概述：\n\n{outline[:60000]}"}],
            system=COMPRESS_SYSTEM,
            max_tokens=3000,
            max_retries=self.config.max_retries,
        )

    def generate(
        self,
        character_extractions: list,
        chapter_summaries: list[str],
        character_name: str,
    ) -> dict:
        # Build background outline
        background_outline = "\n".join(
            f"[第{i + 1}章] {s.strip()}"
            for i, s in enumerate(chapter_summaries)
            if s.strip()
        )
        background_outline = self.compress_outline(background_outline)

        # Merge extractions by dimension
        merged = _merge_extractions(character_extractions)

        # Build prompt with per-dimension sections
        dialogues_text = _format_list(merged["dialogues"], max_items=80)
        behaviors_text = _format_list(merged["behaviors"], max_items=50)
        psychology_text = _format_list(merged["psychology"], max_items=50)
        appearance_text = _format_list(merged["appearance"], max_items=20)
        relationships_text = _format_list(merged["relationships"], max_items=40)
        growth_text = _format_list(merged["growth"], max_items=30)

        # Log dimension counts for debugging
        logger.info(
            "素材统计 | 对话:%d 行为:%d 心理:%d 外貌:%d 关系:%d 成长:%d",
            len(merged["dialogues"]), len(merged["behaviors"]),
            len(merged["psychology"]), len(merged["appearance"]),
            len(merged["relationships"]), len(merged["growth"]),
        )

        prompt = PROFILE_USER_TEMPLATE.format(
            character_name=character_name,
            background_outline=background_outline[:8000],
            dialogues_text=truncate_text(dialogues_text, 15000),
            behaviors_text=truncate_text(behaviors_text, 8000),
            psychology_text=truncate_text(psychology_text, 8000),
            appearance_text=truncate_text(appearance_text, 2000),
            relationships_text=truncate_text(relationships_text, 5000),
            growth_text=truncate_text(growth_text, 3000),
            max_chars=self.config.profile_max_chars,
        )

        logger.info("正在生成角色档案（模型: %s）...", self.config.profile_model)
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
            logger.error("档案JSON解析失败: %s", e)
            profile = {
                "name": character_name,
                "basic_info": "",
                "appearance": "",
                "personality": {"core_traits": response_text[:500], "triggers": [], "taboos": []},
                "speech_style": {"tone": "", "patterns": [], "sample_lines": []},
                "key_experiences": [],
                "relationships": [],
                "arc": "",
                "roleplay_notes": "",
                "world_background": background_outline[:1000],
            }

        profile["name"] = profile.get("name") or character_name
        return profile
