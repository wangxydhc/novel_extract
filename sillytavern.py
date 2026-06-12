import json
from typing import Any


SILLYTAVERN_SPEC = "chara_card_v2"
SILLYTAVERN_SPEC_VERSION = "2.0"


def _build_mes_example(dialogues: list[str], character_name: str) -> str:
    """Convert dialogue examples to SillyTavern mes_example format."""
    if not dialogues:
        return ""
    parts = []
    for line in dialogues:
        line = line.strip()
        if not line:
            continue
        # If the line looks like a dialogue, wrap it as character speech
        if line.startswith(character_name) or line.startswith('"') or line.startswith('"'):
            parts.append(f"<START>\n{{{{user}}}}: 你好。\n{{{{char}}}}: {line}")
        else:
            parts.append(f"<START>\n{{{{user}}}}: 请介绍一下自己。\n{{{{char}}}}: {line}")
    return "\n".join(parts)


def build_card(profile: dict[str, Any], character_name: str) -> dict[str, Any]:
    """Convert internal profile dict to SillyTavern V2 character card format."""
    name = profile.get("name") or character_name

    # Build description: appearance + personality
    description_parts = []
    if profile.get("basic_info"):
        description_parts.append(f"【基本信息】\n{profile['basic_info']}")
    if profile.get("appearance"):
        description_parts.append(f"【外貌】\n{profile['appearance']}")
    if profile.get("personality_core"):
        description_parts.append(f"【性格】\n{profile['personality_core']}")
    if profile.get("catchphrases"):
        phrases = profile["catchphrases"]
        if isinstance(phrases, list):
            phrases = "；".join(phrases)
        description_parts.append(f"【口头禅与习惯】\n{phrases}")
    if profile.get("key_experiences"):
        exps = profile["key_experiences"]
        if isinstance(exps, list):
            exps = "\n".join(f"- {e}" for e in exps)
        description_parts.append(f"【关键经历】\n{exps}")
    if profile.get("relationships"):
        rels = profile["relationships"]
        if isinstance(rels, list):
            rels = "\n".join(f"- {r}" for r in rels)
        description_parts.append(f"【人际关系】\n{rels}")
    if profile.get("speech_patterns"):
        sp = profile["speech_patterns"]
        if isinstance(sp, list):
            sp = "\n".join(f"- {s}" for s in sp)
        description_parts.append(f"【语言风格】\n{sp}")

    description = "\n\n".join(description_parts)

    # Personality: one-line summary
    personality = ""
    if profile.get("personality_core"):
        core = profile["personality_core"]
        # Use first sentence as personality summary
        for sep in ("。", "；", "\n"):
            idx = core.find(sep)
            if 0 < idx < 200:
                personality = core[:idx + 1]
                break
        if not personality:
            personality = core[:150]

    scenario = profile.get("world_background", "")

    dialogues = profile.get("example_dialogues", [])
    first_mes = dialogues[0].strip() if dialogues else f"你好，我是{name}。"
    mes_example = _build_mes_example(dialogues[1:], name) if len(dialogues) > 1 else ""

    tags = ["小说角色", "Chinese", character_name]
    if profile.get("novel_title"):
        tags.append(profile["novel_title"])

    return {
        "spec": SILLYTAVERN_SPEC,
        "spec_version": SILLYTAVERN_SPEC_VERSION,
        "data": {
            "name": name,
            "description": description,
            "personality": personality,
            "scenario": scenario,
            "first_mes": first_mes,
            "mes_example": mes_example,
            "creator_notes": f"由 novel-character-extractor 自动生成。原著角色：{name}",
            "system_prompt": "",
            "post_history_instructions": "",
            "tags": tags,
            "creator": "novel-character-extractor",
            "character_version": "1.0",
            "alternate_greetings": [],
            "extensions": {
                "world": scenario,
                "source_profile": profile,
            },
        },
    }
