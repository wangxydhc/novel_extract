# Changelog

## v0.3.0 — 2026-06-12

### 提取质量重构

**extractor.py**
- 提取格式从自由文本升级为 7 维度结构化 JSON：`chapter_summary`、`character_state`、`dialogues`、`behaviors`、`psychology`、`appearance`、`relationships`、`growth`
- 新增 `character_state` 字段：每章结束后记录角色当前处境与心态，滚动传入下一章作为上下文，让模型理解角色连续性
- 提取 prompt 明确按维度要求，避免模型泛泛而谈
- 旧版 `progress.json`（自由文本格式）加载时自动迁移，不丢失已有进度

**profile_generator.py**
- `build_character_log` 改为按维度汇总（`_merge_extractions`），对话、行为、心理分区呈现，替代原来直接拼接的方式
- `PROFILE_USER_TEMPLATE` 完全重写，面向角色扮演视角，新增字段：
  - `personality.triggers`：性格触发点（什么情境触发什么反应）
  - `personality.taboos`：禁忌/逆鳞
  - `speech_style`：语气风格 + 说话习惯 + 原文对话例句
  - `arc`：成长弧线
  - `roleplay_notes`：扮演提示
- 档案生成时输出素材统计日志（对话/行为/心理/外貌/关系/成长各维度数量）

**sillytavern.py**
- 映射逻辑更新，适配新的 `personality` / `speech_style` 嵌套结构
- `mes_example` 从 `speech_style.sample_lines` 中提取

---

## v0.2.0 — 2026-06-12

### JSON 解析容错

**utils.py**
- `parse_json_response` 新增三重容错：
  1. 标准 `json.loads`
  2. 替换中文弯引号后重试
  3. 正则逐字段提取（兜底，完全忽略 JSON 结构）
- 新增 `import re`

**extractor.py**
- 提取 prompt 新增明确约束：禁止在 JSON 值中使用英文双引号，对话改用「」书名号
- 修复因小说原文含引号导致的 JSON 解析失败问题

### API 稳定性

**utils.py**
- 重试白名单新增 `APITimeoutError` 和 `APIConnectionError`
- 重试等待时间调整：min=3s，max=60s，multiplier=2
- API 调用新增 `timeout=120`，解决第三方接口 SSL 握手慢导致的超时

**main.py / .env**
- `OPENAI_BASE_URL` 修正为需要加 `/v1` 后缀（OpenAI SDK 不对第三方接口自动补全路径）

---

## v0.1.0 — 2026-06-12

### 初始版本

- 项目创建，从 Anthropic SDK 迁移至 OpenAI 兼容 SDK
- 支持中文章节自动识别（`第X章/回/节`）和固定字数分块两种模式
- 滚动上下文提取：累积摘要 + 逐章处理 + 立即持久化
- 断点续传：`progress.json` 每章写入一次
- 别名替换预处理
- SillyTavern Chara Card V2 格式输出
- CLI 支持：`--test`（前5章）、`--resume` / `--no-resume`、模型覆盖
- 支持 UTF-8 / GBK 自动检测
