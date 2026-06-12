#!/usr/bin/env python3
"""
novel-character-extractor — 从百万字小说生成 SillyTavern 角色卡

用法示例：
  python main.py --novel novel.txt --character 林黛玉 --aliases "黛玉,颦儿,潇湘妃子"
  python main.py --novel novel.txt --character 林黛玉 --test
  python main.py --novel novel.txt --character 林黛玉 --resume
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

import openai
from rich.console import Console
from rich.panel import Panel

from config import Config
from extractor import RollingExtractor
from profile_generator import ProfileGenerator
from sillytavern import build_card
from text_processor import TextProcessor
from utils import save_json, setup_logging

console = Console()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="从小说生成 SillyTavern 角色卡",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--novel", required=True, help="小说文本文件路径")
    parser.add_argument("--character", required=True, help="目标角色名称（正式名）")
    parser.add_argument(
        "--aliases",
        default="",
        help="角色的其他称谓，逗号分隔（如: 黛玉,颦儿,潇湘妃子）",
    )
    parser.add_argument("--output", default="output", help="输出目录（默认: output）")
    parser.add_argument(
        "--test",
        action="store_true",
        help="测试模式：只处理前5章/段",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        default=True,
        help="从上次进度继续（默认开启）",
    )
    parser.add_argument(
        "--no-resume",
        action="store_false",
        dest="resume",
        help="忽略上次进度，重新开始",
    )
    parser.add_argument(
        "--extract-model",
        help="提取阶段模型（覆盖配置，默认: gpt-4o-mini）",
    )
    parser.add_argument(
        "--profile-model",
        help="档案生成模型（覆盖配置，默认: gpt-4o）",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="详细日志")
    return parser.parse_args()


def load_novel(path: str) -> str:
    novel_path = Path(path)
    if not novel_path.exists():
        console.print(f"[red]错误：文件不存在: {path}[/red]")
        sys.exit(1)
    try:
        text = novel_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = novel_path.read_text(encoding="gbk")
    return text


def main() -> None:
    args = parse_args()
    setup_logging(args.verbose)
    logger = logging.getLogger(__name__)

    # Load config with environment overrides
    config = Config.from_env()
    if args.extract_model:
        config.extract_model = args.extract_model
    if args.profile_model:
        config.profile_model = args.profile_model
    config.output_dir = args.output

    # Validate API key
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        console.print("[red]错误：未设置 OPENAI_API_KEY 环境变量[/red]")
        console.print("请复制 .env.example 为 .env 并填写 API Key")
        sys.exit(1)

    # Support custom base URL (e.g. for compatible endpoints)
    base_url = os.getenv("OPENAI_BASE_URL")
    client = openai.OpenAI(api_key=api_key, base_url=base_url)

    console.print(
        Panel.fit(
            f"[bold]小说角色档案提取器[/bold]\n"
            f"小说: {args.novel}\n"
            f"目标角色: {args.character}\n"
            f"别名: {args.aliases or '无'}\n"
            f"提取模型: {config.extract_model}\n"
            f"档案模型: {config.profile_model}\n"
            f"{'[yellow]测试模式（前5章）[/yellow]' if args.test else '全量处理'}",
            title="配置信息",
        )
    )

    # Parse aliases
    aliases = [a.strip() for a in args.aliases.split(",") if a.strip()] if args.aliases else []

    # 1. Load and preprocess novel text
    console.print("[blue]正在加载小说文本...[/blue]")
    text = load_novel(args.novel)
    console.print(f"  文本长度: {len(text):,} 字")

    processor = TextProcessor(config)
    text = processor.preprocess(text, args.character, aliases)

    # 2. Segment into chapters/chunks
    console.print("[blue]正在分章...[/blue]")
    chapters = processor.segment(text)
    console.print(f"  共 {len(chapters)} 章/段")

    if not chapters:
        console.print("[red]错误：无法分章，请检查文本格式[/red]")
        sys.exit(1)

    # Setup output directory
    novel_name = Path(args.novel).stem
    output_dir = Path(config.output_dir) / novel_name
    output_dir.mkdir(parents=True, exist_ok=True)

    # 3. Rolling context extraction
    extractor = RollingExtractor(config, args.character, client)

    console.print("[blue]开始逐章提取角色信息...[/blue]")
    progress = extractor.process(
        chapters,
        output_dir,
        test_mode=args.test,
        resume=args.resume,
    )

    # Save background outline
    background_path = output_dir / "background_outline.txt"
    background_outline = "\n\n".join(
        f"[第{i + 1}章] {s.strip()}"
        for i, s in enumerate(progress["chapter_summaries"])
        if s.strip()
    )
    background_path.write_text(background_outline, encoding="utf-8")
    console.print(f"  背景大纲已保存: {background_path}")

    # 4. Generate character profile
    console.print("[blue]正在生成角色档案...[/blue]")
    generator = ProfileGenerator(config, client)
    profile = generator.generate(
        character_extractions=progress["character_extractions"],
        chapter_summaries=progress["chapter_summaries"],
        character_name=args.character,
    )

    # Save raw profile
    profile_path = output_dir / f"{args.character}_profile.json"
    save_json(profile_path, profile)
    console.print(f"  原始档案已保存: {profile_path}")

    # 5. Build and save SillyTavern card
    card = build_card(profile, args.character)
    card_path = output_dir / f"{args.character}_card.json"
    save_json(card_path, card)

    console.print(
        Panel.fit(
            f"[green bold]完成！[/green bold]\n"
            f"角色卡路径: {card_path}\n"
            f"背景大纲: {background_path}\n"
            f"处理章节数: {len(progress['processed_chapters'])}\n"
            f"提取到角色内容的章节数: {sum(1 for e in progress['character_extractions'] if e.strip())}",
            title="生成结果",
        )
    )
    console.print(f"\n[green]将 {card_path} 导入 SillyTavern 即可使用角色卡。[/green]")


if __name__ == "__main__":
    main()
