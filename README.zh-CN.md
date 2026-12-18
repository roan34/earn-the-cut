# Earn the Cut（中文版）

`Earn the Cut` 是面向 AI 生成短视频的 `plan` / `generate` / `deliver` 证据检查命令行工具与 agent 技能，用于防止 AI 生成的视频仅仅是“动态墙纸”。它不是提示词集合，不依赖任何特定 agent、模型、本地技能或生成平台，也不调用生成 API。v0.1 侧重 AI 生成短视频；代码视频和真人拍摄共享通用字段，且仅有实验性适配器说明，未经完整验证。No story, no shot. No evidence, no delivery.

## 快速开始

所有命令均在仓库根目录运行，无需安装（`python3 -m earn_the_cut` 直接从当前目录导入包）。可选 `pip install .` 安装 `earn-the-cut` 控制台脚本。

### 1. 创建项目模板

```
$ python3 -m earn_the_cut init my-video.json
created my-video.json
```

编辑 `my-video.json`，填写标题、时长、宽高比、后端、音频策略、故事、镜头、审批、复核和交付字段。同一路径重复执行 `init` 会被拒绝，除非显式加上 `--force`。

### 2. 检查可通过的项目（plan + generate）

```
$ python3 -m earn_the_cut check examples/lighthouse-keeper/plan.json --stage plan
earn-the-cut 0.1.0 — gate: plan
project: examples/lighthouse-keeper/plan.json
result: PASS — 0 issue(s)

$ python3 -m earn_the_cut check examples/lighthouse-keeper/plan.json --stage generate
earn-the-cut 0.1.0 — gate: generate
project: examples/lighthouse-keeper/plan.json
result: PASS — 0 issue(s)
```

### 3. 检查动态墙纸失败案例

```
$ python3 -m earn_the_cut check examples/moving-wallpaper/plan.json --stage plan
earn-the-cut 0.1.0 — gate: plan
project: examples/moving-wallpaper/plan.json
result: FAIL — 15 issue(s)
```

上述输出为缩写展示（实际运行会列出全部 15 个问题，不只第一条），每条都指明要修改的字段，例如 `intake.title`、`story.event`、`story.danger_or_turn`、`shots[0].*` 等镜头字段、`shots[1].id` 重复，以及镜头总时长与 `intake.duration_seconds` 不匹配。完整输出与英文 README 一致，不省略任何字段。

### 4. 机器可读输出

```
$ python3 -m earn_the_cut check examples/lighthouse-keeper/plan.json --stage generate --json
{
  "schema_version": 1,
  "tool": "earn-the-cut",
  "version": "0.1.0",
  "gate": "generate",
  "project": "examples/lighthouse-keeper/plan.json",
  "passed": true,
  "issue_count": 0,
  "issues": [],
  "notes": [],
  "media": null
}
```

退出码：0 表示检查通过，1 表示检查失败，2 表示用法错误、文件缺失/不可读或 JSON 无效。

### 5. 交付（媒体结构证据）

`deliver` 检查在 `generate` 之上增加复核证据（`frames_checked`、确切的 `pass` 评决、全部已解决的缺陷）和交付声明；当提供 `delivery.path` 时，用仅标准库解析 MP4 顶层 box，要求 `moov` 在 `mdat` 之前。这只是快速启动结构证据，不是播放或编解码验证；不存在可播放视频的示例文件。

## 三道检查门

- **plan**：结构与 `intake`（标题、正有限时长、W:H 宽高比、允许的后端、非占位音频策略、布尔型 `identity_lock`）、`story`（事件、危险或转折、结局变化）、`shots`（非空列表、唯一非占位 ID、正有限时长、完整镜头字段、首镜头开场动作或冲突、超过 5 秒的镜头需 `long_take_reason`、总时长在 `max(0.5s, 2%)` 容差内匹配目标）。
- **generate**：plan 的全部内容，另外对 `ai-video` 要求已批准的首帧引用、`identity_lock` 为 true 时已批准的身份参考，以及每个镜头的提示词必须非空且 `approved` / `locked` 为 true。`code-video` / `live-action` 的后端特定审批在 v0.1 中为实验性，不强制执行。
- **deliver**：generate 的全部内容，另外要求复核证据（正整数 `frames_checked`、确切的 `pass`、缺陷全部已解决）和交付声明；提供 `delivery.path` 时，文件必须存在、非空且为可解析的 MP4 且 moov 在 mdat 之前。

## 成熟度与局限

v0.1，AI 短视频优先；其他后端为实验性适配器说明。工具只检查显式证据和完整性，不能评判艺术质量，通过检查也不等于效果证明或生产就绪证明。MP4 box 顺序不是播放或编解码验证；不使用 ffprobe，也不调用生成 API；不作任何平台、平台参数、用户数或兼容性声明。

## 作为 Markdown 技能使用

`SKILL.md` 是 agent 使用的 Markdown 技能说明，编码了上述的入场、故事板、镜头、审批、复核和交付规则，并指向本 CLI 进行验证。它不对任何生成平台做声明。

英文说明以 `README.md` 为准。
