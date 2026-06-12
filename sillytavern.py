import json
from typing import Any

SILLYTAVERN_SPEC = "chara_card_v2"
SILLYTAVERN_SPEC_VERSION = "2.0"


def _get(profile: dict, *keys, default=""):
    """Safe nested get."""
    val = profile
    for k in keys:
        if not isinstance(val, dict):
            return default
        val = val.get(k, default)
    return val if val is not None else default


def _list_to_str(items, sep="\n") -> str:
    if isinstance(items, list):
        return sep.join(f"- {i}" for i in items if str(i).strip())
    return str(items) if items else ""


def _build_description(profile: dict) -> str:
    parts = []

    if profile.get("basic_info"):
        parts.append(f"【基本信息】\n{profile['basic_info']}")

    if profile.get("appearance"):
        parts.append(f"【外貌】\n{profile['appearance']}")

    personality = profile.get("personality", {})
    if isinstance(personality, dict):
        if personality.get("core_traits"):
            parts.append(f"【性格核心】\n{personality['core_traits']}")
        if personality.get("triggers"):
            parts.append(f"【性格触发点】\n{_list_to_str(personality['triggers'])}")
        if personality.get("taboos"):
            parts.append(f"【禁忌/逆鳞】\n{_list_to_str(personality['taboos'])}")
    elif isinstance(personality, str) and personality:
        parts.append(f"【性格】\n{personality}")

    speech = profile.get("speech_style", {})
    if isinstance(speech, dict):
        if speech.get("tone"):
            parts.append(f"【语气风格】\n{speech['tone']}")
        if speech.get("patterns"):
            parts.append(f"【说话习惯】\n{_list_to_str(speech['patterns'])}")

    if profile.get("key_experiences"):
        parts.append(f"【关键经历】\n{_list_to_str(profile['key_experiences'])}")

    if profile.get("relationships"):
        parts.append(f"【人际关系】\n{_list_to_str(profile['relationships'])}")

    if profile.get("arc"):
        parts.append(f"【成长弧线】\n{profile['arc']}")

    if profile.get("roleplay_notes"):
        parts.append(f"【扮演提示】\n{profile['roleplay_notes']}")

    return "\n\n".join(parts)


def _build_mes_example(sample_lines: list, character_name: str) -> str:
    if not sample_lines:
        return ""
    parts = []
    for line in sample_lines:
        line = str(line).strip()
        if not line:
            continue
        parts.append(f"<START>\n{{{{user}}}}: 你好。\n{{{{char}}}}: {line}")
    return "\n".join(parts)


def build_card(profile: dict[str, Any], character_name: str) -> dict[str, Any]:
    """Convert internal profile to SillyTavern V2 character card."""
    name = profile.get("name") or character_name

    description = _build_description(profile)

    # personality: one-line from core_traits
    personality = ""
    p = profile.get("personality", {})
    if isinstance(p, dict):
        personality = str(p.get("core_traits", ""))[:150]
    elif isinstance(p, str):
        personality = p[:150]

    scenario = profile.get("world_background", "")

    # first_mes: first sample line or default greeting
    sample_lines = []
    speech = profile.get("speech_style", {})
    if isinstance(speech, dict):
        sample_lines = speech.get("sample_lines", [])
    first_mes = str(sample_lines[0]).strip() if sample_lines else f"你好，我是{name}。"
    mes_example = _build_mes_example(sample_lines[1:], name) if len(sample_lines) > 1 else ""

    tags = ["小说角色", "Chinese", character_name]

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
