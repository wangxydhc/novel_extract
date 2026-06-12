# 小说角色档案提取器

从百万字小说中自动提取目标角色信息，生成可直接导入 [SillyTavern](https://github.com/SillyTavern/SillyTavern) 的角色卡 JSON 文件。

## 功能特性

- **自动分章**：识别"第X章/回/节"等中文章节标记；无章节标记时按固定字数切分（支持重叠防止截断）
- **结构化滚动提取**：每章按对话、行为、心理、外貌、关系、成长 6 个维度分别提取，同时维护角色状态快照保持连续性
- **高质量角色档案**：生成含性格触发点、说话习惯、成长弧线、扮演提示的完整档案，直接可用于角色扮演
- **断点续传**：每章处理后立即保存进度，中断后自动从断点继续
- **别名消解**：处理前统一替换角色别名，降低模型歧义
- **测试模式**：`--test` 只处理前5章，快速验证效果后再全量运行
- **SillyTavern V2 格式**：输出符合 Chara Card V2 规范的 JSON，可直接导入
- **OpenAI 兼容接口**：支持 DeepSeek、Azure OpenAI、硅基流动等任意兼容接口

## 安装

**要求：Python 3.10+**

```bash
cd novel-character-extractor
pip install -r requirements.txt
```

## 配置

复制 `.env.example` 为 `.env` 并填写配置：

```bash
cp .env.example .env
```

`.env` 关键配置项：

```env
# OpenAI API Key（或兼容接口的 Key）
OPENAI_API_KEY=sk-your-key-here

# 自定义接口地址（使用第三方兼容接口时填写，否则留空）
OPENAI_BASE_URL=https://your-endpoint.com/v1

# 提取阶段模型（建议用性价比高的模型）
EXTRACT_MODEL=gpt-4o-mini

# 档案生成模型（建议用更强的模型）
PROFILE_MODEL=gpt-4o
```

> 使用第三方兼容接口时，`OPENAI_BASE_URL` 通常需要加 `/v1` 后缀（如 `https://ai.example.com/v1`）。

## 使用方法

### 基本用法

```bash
python main.py --novel 小说.txt --character 林黛玉
```

### 指定别名（推荐）

```bash
python main.py --novel 红楼梦.txt --character 林黛玉 --aliases "黛玉,颦儿,潇湘妃子"
```

### 先测试前5章，验证效果

```bash
python main.py --novel 小说.txt --character 主角 --aliases "别名1,别名2" --test
```

### 全量运行（默认自动断点续传）

```bash
python main.py --novel 小说.txt --character 主角 --aliases "别名1,别名2"
```

### 强制重新开始（忽略已有进度）

```bash
python main.py --novel 小说.txt --character 主角 --no-resume
```

### 临时覆盖模型

```bash
python main.py --novel 小说.txt --character 主角 \
  --extract-model deepseek-v3 \
  --profile-model gpt-4o
```

### 完整参数列表

| 参数 | 说明 | 默认值 |
|---|---|---|
| `--novel` | 小说文本文件路径 | 必填 |
| `--character` | 目标角色正式名称 | 必填 |
| `--aliases` | 角色别名，逗号分隔 | 空 |
| `--output` | 输出目录 | `output` |
| `--test` | 只处理前5章 | 关闭 |
| `--resume` / `--no-resume` | 断点续传开关 | 开启 |
| `--extract-model` | 提取阶段模型 | 见 `.env` |
| `--profile-model` | 档案生成模型 | 见 `.env` |
| `--verbose` / `-v` | 详细日志 | 关闭 |

## 输出文件

运行后在 `output/<小说文件名>/` 目录下生成：

```
output/
└── 红楼梦/
    ├── progress.json          # 每章处理进度（断点续传用）
    ├── background_outline.txt # 故事背景大纲（所有章节摘要拼接）
    ├── 林黛玉_profile.json    # 角色档案原始 JSON
    └── 林黛玉_card.json       # SillyTavern V2 角色卡 ← 导入这个
```

## 角色档案结构

生成的 `_profile.json` 包含以下字段，可直接查阅或进一步编辑：

| 字段 | 内容 |
|---|---|
| `basic_info` | 身份背景（是谁、所处世界/时代） |
| `appearance` | 外貌描述 |
| `personality.core_traits` | 性格核心关键词 |
| `personality.triggers` | 性格触发点（遇到X情境时的反应） |
| `personality.taboos` | 禁忌/逆鳞 |
| `speech_style.tone` | 整体语气风格 |
| `speech_style.patterns` | 说话习惯 |
| `speech_style.sample_lines` | 原文对话例句（≥5条） |
| `key_experiences` | 关键经历（含时间线） |
| `relationships` | 与各角色的关系与相处模式 |
| `arc` | 成长弧线（开始→结局变化） |
| `roleplay_notes` | 扮演提示（2-3条最重要注意事项） |
| `world_background` | 世界观背景 |

## 处理流程

```
小说文本
  │
  ├─ 1. 别名替换（统一称谓）
  ├─ 2. 自动分章/分块
  │
  └─ 逐章处理（顺序执行，每章完成后立即保存）
       ├─ 输入：剧情摘要 + 角色状态快照 + 当前章节
       ├─ 输出：本章摘要、新角色状态、6维度结构化提取
       └─ 更新 progress.json
  │
  ├─ 3. 拼接所有章节摘要 → 背景大纲（过长时自动压缩）
  ├─ 4. 按维度汇总所有提取 → 对话库/行为库/心理库...
  │
  └─ 5. 生成角色档案（面向角色扮演视角）
       └─ 转换为 SillyTavern V2 格式输出
```

## 导入 SillyTavern

1. 打开 SillyTavern
2. 点击右上角角色管理图标
3. 选择「导入角色」→「从文件导入」
4. 选择生成的 `<角色名>_card.json`

## 常见问题

**Q: 小说文本乱码？**
程序会自动尝试 UTF-8 和 GBK 编码，若仍有问题请手动将文本转为 UTF-8。

**Q: 未检测到章节，使用了分块模式？**
程序会提示"共 X 段"，说明未识别到章节标记，已自动按 4000 字切分。如果章节格式特殊（如英文 Chapter 1），可先预处理文本。

**Q: 中途报错，进度丢失了吗？**
不会。每章处理完毕后立即写入 `progress.json`，再次运行默认从断点续传。

**Q: 重新梳理逻辑后，旧的 progress.json 还能用吗？**
可以继续用，程序会自动将旧格式的提取内容迁移到新结构中。但旧数据缺少维度信息，建议重要角色加 `--no-resume` 从头重跑以获得最佳质量。

**Q: 如何使用 DeepSeek 等国内模型？**
```env
OPENAI_BASE_URL=https://api.deepseek.com/v1
OPENAI_API_KEY=sk-your-deepseek-key
EXTRACT_MODEL=deepseek-chat
PROFILE_MODEL=deepseek-chat
```

**Q: 第三方接口连接超时？**
程序已内置 120 秒超时和自动重试（超时、限速、服务器错误均会重试3次）。如仍频繁超时，可在 `.env` 中换用更稳定的接口地址。
