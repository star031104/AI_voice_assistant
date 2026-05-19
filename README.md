<div align="center">

# 浅梦 AI 助手 Runtime

**一个面向 Windows 本地场景的语音桌面 AI 助手框架**  
**Local LLM · FunASR Voice Input · GPT-SoVITS TTS · Desktop Agent · Search/RAG · Skill Package**

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](#安装) [![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Local%20Runtime-lightgrey.svg)](#环境要求) [![LLM](https://img.shields.io/badge/LLM-OpenAI--Compatible-green.svg)](#本地模型服务) [![ASR](https://img.shields.io/badge/ASR-FunASR-orange.svg)](#语音输入) [![TTS](https://img.shields.io/badge/TTS-GPT--SoVITS-purple.svg)](#语音输出) [![UI](https://img.shields.io/badge/UI-Tkinter%20%7C%20Gradio-ff69b4.svg)](#启动方式)

**简体中文** | English Coming Soon

[特性](#特性) ｜ [最新变化](#最新变化) ｜ [安装](#安装) ｜ [快速开始](#快速开始) ｜ [运行时架构](#运行时架构) ｜ [配置说明](#配置说明) ｜ [Skill Package](#skill-package) ｜ [语音能力](#语音能力) ｜ [搜索与RAG](#搜索与-rag) ｜ [WebUI](#webui-控制台) ｜ [故障排查](#故障排查) ｜ [开发指南](#开发指南)

</div>

---

## 项目简介

**浅梦 AI 助手 Runtime** 是一个以本地大语言模型为核心的个人桌面 AI 助手框架。项目将本地 LLM 对话、语音输入、语音合成、桌面弹窗、浏览器上下文、屏幕视觉分析、长期记忆、联网搜索、RAG、工具调用和 Skill Package 组织成一个可扩展的 Runtime。

项目目标不是做一个单一的聊天窗口，而是提供一个可以长期迭代的本地智能助手底座：

- 面向个人电脑场景，支持桌面弹窗、CLI 和 Gradio WebUI；
- 面向本地模型部署，默认接入 OpenAI-compatible API，例如 llama.cpp server；
- 面向语音交互，集成 FunASR 实时语音识别与 GPT-SoVITS 语音合成；
- 面向复杂任务，提供工具注册、权限确认、Skill 工作流、搜索/RAG、记忆管理等能力；
- 面向安全使用，对命令执行、文件写入、屏幕读取等高风险能力进行权限控制。

一句话概括：

> 浅梦 AI 助手 Runtime 是一个可本地部署、可语音交互、可观察桌面、可联网检索、可扩展技能的个人 AI Agent 框架。

---

## 特性

### 本地模型优先

- 支持 OpenAI-compatible API 接入本地大模型；
- 默认主模型服务端口为 `8000`；
- 支持视觉模型服务，用于屏幕截图和当前窗口分析；
- 支持独立 Embedding 与 Reranker 服务，用于本地 RAG 排序；
- 适配 llama.cpp server 的本地部署方式。

### 多入口交互

- 桌面弹窗模式：适合日常悬浮使用；
- 桌宠启动器：支持迷你窗口、置顶、透明度和快捷键；
- CLI 模式：适合调试模型、搜索、工具调用；
- Gradio WebUI：适合观察记忆、RAG、日志、任务、配置和运行状态；
- 语音输入服务：支持麦克风实时识别和最终文本输出。

### 语音输入与语音输出

- 基于 FunASR AutoModel 的本地语音输入；
- 支持流式识别模型 `paraformer-zh-streaming`；
- 支持最终识别模型 `paraformer-zh`；
- 支持标点恢复模型 `ct-punc-c`；
- 支持语音活动检测模型 `fsmn-vad`；
- 支持声纹画像与说话人校验；
- 支持 GPT-SoVITS 语音合成；
- 支持异步 TTS：文字先返回，语音后台生成和播放；
- 支持 TTS 播放期间抑制麦克风输入，减少 AI 听到自己声音的问题。

### 搜索与 RAG

- 支持 SearXNG 和 DDGS 搜索 Provider；
- 支持查询改写、二次搜索、证据质量判断；
- 支持网页抓取、切块、BM25、Embedding、Reranker 混合排序；
- 支持搜索结果缓存与答案缓存；
- 支持搜索总结超时后的证据兜底；
- 支持本地 Embedding/Reranker 服务。

### Skill Package 机制

- 支持类似 Agent 技能包的目录结构；
- 每个 Skill 可包含说明文档、workflow 和可选脚本；
- 支持 Skill 启用、禁用、校验、安装和卸载；
- 支持内置技能：搜索、记忆、天气、PPT、论文助手、OpenClaw、本地模型部署、博客写作等；
- 支持工作流式任务执行，便于沉淀复杂能力。

### 安全与权限

- Tool Registry 统一管理工具启用状态、风险等级和确认策略；
- 文件写入、补丁应用、任务删除、命令执行等能力默认需要用户确认；
- `code_execution` 和消息发送类能力默认禁用；
- 屏幕观察默认需要明确启动，不做主动窥探；
- 支持运行时日志、工具调用日志和性能日志；
- 提供隐私清理脚本，便于发布前移除个人运行数据。

---

## 最新变化

> 该部分可用于记录项目版本更新。当前压缩包版本以本地工程状态为准。

- 支持桌面弹窗、CLI、WebUI 多入口统一接入 Session Runner；
- 增强搜索链路的超时兜底，搜索总结失败时保留证据结果；
- 优化 GPT-SoVITS 异步播放流程，减少 UI 阻塞；
- 增加 FunASR 本地语音输入服务和声纹画像配置；
- 增加本地模型启动脚本：LLM、VLM、Embedding、Reranker；
- 增加 Skill Package 体系，支持多个内置技能；
- 增加运行诊断、工具权限检查和本地搜索栈检查脚本。

---

## 目录结构

```text
AI_voice_assistant_chatgpt_search_optimized/
├─ main.py                         # 主入口：默认启动桌面弹窗，--cli 启动命令行模式
├─ popup.py                        # 桌面弹窗兼容入口
├─ webui.py                        # Gradio WebUI 入口
├─ voice_service.py                # 独立语音输入服务入口
├─ config.yaml                     # 主配置文件，include configs/*.yaml
├─ requirements.txt                # Python 依赖
├─ settings.yml                    # SearXNG 配置示例
│
├─ configs/                        # 分模块配置
│  ├─ agent.yaml                   # Agent、日志、诊断、桌宠 UI
│  ├─ environment.yaml             # 定位、天气、环境感知
│  ├─ memory.yaml                  # 长期记忆和会话状态
│  ├─ rag.yaml                     # 搜索、网页抓取、RAG、Embedding、Rerank
│  ├─ screen.yaml                  # 屏幕、窗口、视觉模型、桌面上下文
│  ├─ skills.yaml                  # Skill Package 选择、执行、安装
│  ├─ tools.yaml                   # 工具权限、风险等级、模型可见工具
│  ├─ tts.yaml                     # GPT-SoVITS 语音合成
│  ├─ voice_input.yaml             # FunASR 语音输入、VAD、声纹配置
│  └─ workspace.yaml               # Workspace 和 Skill 目录
│
├─ app/                            # 核心代码
│  ├─ agent/                       # Agent 主循环、意图路由、工具阶段、最终回复
│  ├─ runtime/                     # Session Runner、pending action、运行状态、诊断
│  ├─ clients/                     # LLM、TTS、Embedding、Reranker 客户端
│  ├─ tools/                       # Tool Registry 与各类工具实现
│  ├─ skills/                      # Skill 加载、选择、执行、状态管理
│  ├─ search/                      # 搜索 Provider、深度搜索、结果处理
│  ├─ rag/                         # 网页抓取、证据构建、排序和缓存
│  ├─ memory/                      # 长期记忆、冲突处理、记忆门控
│  ├─ screen/                      # 屏幕截图、窗口捕获、视觉分析、观察器
│  ├─ desktop_context/             # 当前窗口、桌面活动理解
│  ├─ browser_context/             # 浏览器页面/视频上下文读取
│  ├─ voice_input/                 # FunASR 语音输入服务
│  ├─ audio/                       # 音频播放、TTS 状态和清理
│  ├─ popup/                       # Tkinter 桌面弹窗和快捷键
│  └─ webui/                       # Gradio WebUI 控制台
│
├─ workspace/                      # 工作区与技能包
│  ├─ AGENTS.md                    # Agent 行为说明
│  ├─ USER.md                      # 用户偏好资料
│  ├─ PROJECT.md                   # 项目背景
│  ├─ TASKS.md                     # 任务记录
│  ├─ KNOWLEDGE.md                 # 知识积累
│  └─ skills/                      # Skill Package 目录
│
├─ scripts/                        # 维护脚本
│  ├─ doctor.py                    # 运行诊断
│  ├─ check_local_search_stack.py  # 搜索/RAG 服务检查
│  ├─ check_tool_policy.py         # 工具权限检查
│  ├─ clean_private_data.py        # 发布前隐私清理
│  ├─ list_audio_devices.py        # 麦克风设备列表
│  ├─ manage_voice_profile.py      # 声纹画像管理
│  ├─ reset_runtime.py             # 重置运行时状态
│  └─ local_models/                # llama.cpp 本地模型启动脚本
│
├─ assets/                         # 资源文件
│  └─ voices/1.wav                 # GPT-SoVITS 参考音频
├─ data/                           # 运行时数据、缓存、记忆、任务
└─ logs/                           # 日志目录
```

---

## 运行时架构

浅梦 AI 助手采用分层式 Runtime 架构。所有入口统一进入 Session Runner，再由意图路由、Skill 工作流和工具系统完成任务。

```mermaid
flowchart TD
    U[用户输入] --> I{输入入口}
    I --> P[桌面弹窗 Popup]
    I --> C[CLI]
    I --> W[WebUI]
    I --> V[Voice Service]

    P --> S[Session Runner]
    C --> S
    W --> S
    V --> S

    S --> R[Intent Router]
    R -->|确定性任务| F[Direct Tool Fast Path]
    R -->|专项流程| K[Skill Workflow]
    R -->|复杂任务| A[LLM Agent Loop]

    F --> T[Tool Registry]
    K --> T
    A --> T

    T --> M[Memory]
    T --> Q[Search / RAG]
    T --> D[Desktop / Screen]
    T --> B[Browser Context]
    T --> Y[GPT-SoVITS TTS]
    T --> X[Workspace / Tasks]

    M --> O[最终回复]
    Q --> O
    D --> O
    B --> O
    X --> O
    A --> O
    O --> Y
```

核心模块说明：

| 模块 | 说明 |
|---|---|
| `Session Runner` | 统一处理一轮用户输入、pending confirmation、记忆、TTS 和输出。 |
| `Intent Router` | 判断用户意图，决定走工具快路径、Skill 工作流还是 Agent 循环。 |
| `LLM Agent Loop` | 让模型输出 action，调用工具，接收 observation，再生成最终回复。 |
| `Tool Registry` | 统一注册工具、控制风险等级、处理确认、超时和结果压缩。 |
| `Skill Package` | 将专项能力沉淀成可管理的技能包和工作流。 |
| `Memory` | 维护长期记忆、短期会话摘要和冲突处理。 |
| `Search / RAG` | 联网搜索、网页抓取、证据排序、二次检索和答案缓存。 |
| `Screen / Desktop` | 当前窗口、屏幕截图、视觉模型分析和桌面活动理解。 |
| `Voice Input` | 基于 FunASR 的麦克风实时识别、VAD 和声纹校验。 |
| `TTS` | GPT-SoVITS 异步语音合成和播放。 |

---

## 环境要求

### 推荐环境

| 项目 | 推荐配置 |
|---|---|
| 操作系统 | Windows 10 / Windows 11 |
| Python | 3.10 或 3.11 |
| GPU | NVIDIA GPU，建议 6GB+ 显存，8GB+ 更佳 |
| 本地模型服务 | llama.cpp server 或其他 OpenAI-compatible server |
| 语音识别 | FunASR + ModelScope |
| 语音合成 | GPT-SoVITS API 服务 |
| 搜索服务 | SearXNG，可选 DDGS 兜底 |

### 平台说明

- Windows 是主要支持平台；
- CLI、LLM、搜索和部分 RAG 能力可以在其他平台运行；
- 桌面弹窗、窗口捕获、全局快捷键、Windows 定位和 UI Automation 相关能力依赖 Windows；
- CUDA 版 PyTorch 建议按 PyTorch 官方安装命令单独安装，避免 CPU 版覆盖 CUDA 版。

---

## 安装

### 1. 克隆或解压项目

如果你已经拿到压缩包，直接解压后进入项目根目录：

```powershell
cd AI_voice_assistant_chatgpt_search_optimized
```

如果你使用 Git 管理项目：

```bash
git clone <your-repository-url>
cd AI_voice_assistant_chatgpt_search_optimized
```

### 2. 创建 Python 虚拟环境

使用 venv：

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
```

或使用 Conda：

```powershell
conda create -n qianmeng-ai python=3.11 -y
conda activate qianmeng-ai
python -m pip install --upgrade pip
```

### 3. 安装依赖

```powershell
pip install -r requirements.txt
```

如果你需要 CUDA 版 `torch` 和 `torchaudio`，建议先按你的 CUDA 版本安装 PyTorch，再安装项目依赖：

```powershell
# 示例：请按你的 CUDA 版本替换为对应命令
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu121
pip install -r requirements.txt
```

### 4. 准备本地模型服务

项目默认通过 OpenAI-compatible API 访问本地模型。推荐使用 llama.cpp server。

默认端口如下：

| 服务 | 默认端口 | 用途 |
|---|---:|---|
| 主语言模型 | `8000` | 对话、意图判断、Agent 决策、最终回复 |
| 视觉模型 | `8001` | 屏幕截图和当前窗口视觉分析 |
| Embedding | `8010` | RAG 向量召回 |
| Reranker | `8011` | RAG 结果重排 |
| SearXNG | `8080` | 搜索服务 |
| GPT-SoVITS | `9880` | 语音合成 |

---

## 本地模型服务

项目提供了 llama.cpp 启动脚本：

```text
scripts/local_models/
├─ language_model.bat
├─ vision_model.bat
├─ embedding.bat
└─ reranker.bat
```

### 主语言模型

默认脚本：

```powershell
scripts\local_models\language_model.bat
```

默认配置：

```text
端口：8000
上下文：8192
GPU offload：-ngl auto
线程：10
API：OpenAI-compatible /v1
```

启动后检查：

```powershell
curl http://127.0.0.1:8000/v1/models
```

### 视觉模型

默认脚本：

```powershell
scripts\local_models\vision_model.bat
```

默认配置：

```text
端口：8001
模型：Qwen3VL-2B-Instruct-Q4_K_M.gguf
mmproj：mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf
```

检查：

```powershell
curl http://127.0.0.1:8001/v1/models
```

### Embedding 服务

默认脚本：

```powershell
scripts\local_models\embedding.bat
```

默认配置：

```text
端口：8010
模型：Qwen3-Embedding-4B-Q4_K_M.gguf
模式：--embedding --pooling last
```

检查：

```powershell
curl http://127.0.0.1:8010/v1/models
```

### Reranker 服务

默认脚本：

```powershell
scripts\local_models\reranker.bat
```

默认配置：

```text
端口：8011
模型：Qwen3-Reranker-4B-q4_k_m.gguf
模式：--embedding --reranking --pooling rank
```

检查：

```powershell
curl http://127.0.0.1:8011/v1/models
```

### 路径修改

脚本里默认使用本机路径，例如：

```bat
cd /d E:\LLM\llama.cpp\build\bin\Release
set MODEL_DIR=E:\LLM\models\Qwen3.5
```

如果你的模型不在该目录，请修改 `.bat` 中的 `cd` 路径和 `MODEL_DIR`。

---

## 快速开始

### 场景一：只启动文字对话

适合先检查主模型是否能用。

```powershell
scripts\local_models\language_model.bat
python main.py --cli
```

输入：

```text
你好，介绍一下你自己
```

如果模型服务正常，CLI 会返回自然语言回复。

### 场景二：启动桌面弹窗

```powershell
python main.py
```

桌面弹窗默认标题为：

```text
浅梦 AI 助手
```

支持：

- 普通文本对话；
- 置顶窗口；
- 右下角缩放；
- 桌宠迷你窗口；
- 全局快捷键；
- 自动接入语音服务。

### 场景三：启动 WebUI 控制台

```powershell
python webui.py
```

WebUI 用于调试和观察：

- Chat；
- Memory；
- RAG；
- Runtime；
- Performance；
- Config；
- TTS；
- Logs；
- Diagnostics；
- Tasks；
- Workflow；
- Screen。

### 场景四：单独启动语音输入服务

```powershell
python voice_service.py
```

也可以使用脚本：

```powershell
python scripts\run_voice_service.py
```

列出麦克风设备：

```powershell
python scripts\list_audio_devices.py
```

管理声纹画像：

```powershell
python scripts\manage_voice_profile.py
```

重置声纹画像：

```powershell
python scripts\reset_voice_profile.py
```

---

## 配置说明

项目使用一个主配置文件加多个模块配置文件：

```yaml
include_configs:
  - configs/agent.yaml
  - configs/memory.yaml
  - configs/workspace.yaml
  - configs/environment.yaml
  - configs/skills.yaml
  - configs/tts.yaml
  - configs/rag.yaml
  - configs/tools.yaml
  - configs/screen.yaml
  - configs/voice_input.yaml
```

### 主 LLM 配置

位于 `config.yaml`：

```yaml
llm:
  base_url: http://127.0.0.1:8000/v1
  api_key: local
  model: Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf
  temperature: 0.45
  max_tokens: 1000
  request_timeout: 240
  enable_thinking: false
```

常用修改：

| 配置项 | 说明 |
|---|---|
| `base_url` | 本地 LLM 服务地址。 |
| `model` | 模型名称，应与服务端返回模型名保持一致。 |
| `temperature` | 回复随机性，越低越稳定。 |
| `request_timeout` | 本地模型慢时可调大。 |
| `enable_thinking` | 是否开启模型思考模式，当前默认关闭。 |

### Agent 配置

位于 `configs/agent.yaml`：

```yaml
agent:
  max_steps: 4
  max_tool_calls: 3
  max_tool_retries: 1
  request_timeout: 240
```

| 配置项 | 建议 |
|---|---|
| `max_steps` | 复杂任务可以调大，日常对话保持 4 即可。 |
| `max_tool_calls` | 控制单轮最多调用多少个工具。 |
| `request_timeout` | 本地模型慢时建议保持较大值。 |

### TTS 配置

位于 `configs/tts.yaml`：

```yaml
tts:
  url: http://127.0.0.1:9880/tts
  ref_audio_path: assets/voices/1.wav
  text_lang: zh
  async_pipeline: true
  block_turn_until_done: false
  cache_enabled: true
```

如果暂时不使用语音合成，可以在 `config.yaml` 中关闭：

```yaml
runtime:
  enable_tts: false
```

### 屏幕视觉配置

位于 `configs/screen.yaml`：

```yaml
screen:
  vlm:
    enabled: true
    base_url: http://127.0.0.1:8001/v1
```

如果暂时不使用截图和视觉分析，可以关闭视觉能力：

```yaml
screen:
  vlm:
    enabled: false
```

### 搜索与 RAG 配置

位于 `configs/rag.yaml`：

```yaml
rag:
  enable_search: true
  search:
    providers:
      - searxng
      - ddgs
    searxng_url: http://127.0.0.1:8080
  embedding:
    url: http://127.0.0.1:8010/v1/embeddings
  rerank:
    url: http://127.0.0.1:8011/v1/rerank
```

如果只想测试基础聊天，可以先关闭搜索：

```yaml
rag:
  enable_search: false
```

---

## 语音能力

### 语音输入

语音输入配置位于 `configs/voice_input.yaml`。

默认模型：

```yaml
voice_input:
  asr:
    streaming_model: paraformer-zh-streaming
    final_model: paraformer-zh
    punc_model: ct-punc-c
    vad_model: fsmn-vad
    device: auto
    asr_chunk_size: [0, 8, 4]
```

能力说明：

| 能力 | 说明 |
|---|---|
| 流式识别 | 低延迟输出 partial 文本。 |
| 最终识别 | 对完整语音片段进行更稳定的最终转写。 |
| 标点恢复 | 使用 `ct-punc-c` 对文本进行标点补全。 |
| VAD | 使用 `fsmn-vad` 或谱特征 VAD 判断人声片段。 |
| 声纹画像 | 使用 CAM++ embedding 或 MFCC 进行说话人校验。 |
| 打断检测 | TTS 播放期间识别用户插话并发送 barge-in 事件。 |

### 声纹配置

```yaml
voice_input:
  speaker:
    enabled: true
    auto_enroll: true
    speaker_embedding_backend: auto
    enroll_count: 5
    enroll_seconds: 6.0
```

首次使用时，项目可以根据配置自动注册声纹画像。声纹文件默认保存到：

```text
profiles/my_voice/speaker_profile.npz
```

注意：

- 声纹画像保存的是 embedding，不是每次录音；
- 嘈杂环境下建议重新注册；
- 如果语音输入误拒绝，可以临时设置 `allow_without_profile: true` 排查。

### 语音输出

语音输出基于 GPT-SoVITS API：

```yaml
tts:
  url: http://127.0.0.1:9880/tts
  ref_audio_path: assets/voices/1.wav
  prompt_text: 你好你好，我是花火！你要是有什么危险的差事要办，尽管来找我。
```

特性：

- 支持分段播放；
- 支持异步生成；
- 支持 TTS 缓存；
- 支持播完自动清理输出文件；
- 支持超时和失败保留任务。

---

## 搜索与 RAG

项目内置一套面向本地模型的搜索/RAG链路。

```mermaid
flowchart LR
    Q[用户问题] --> P[查询规划/改写]
    P --> S1[SearXNG]
    P --> S2[DDGS]
    S1 --> C[候选结果]
    S2 --> C
    C --> F[网页抓取]
    F --> CH[文本切块]
    CH --> B[BM25]
    CH --> E[Embedding]
    B --> R[Reranker]
    E --> R
    R --> J[证据质量判断]
    J -->|不足| P2[二次搜索]
    J -->|足够| A[生成答案]
    P2 --> C
```

### 默认服务

| 服务 | 地址 |
|---|---|
| SearXNG | `http://127.0.0.1:8080` |
| Embedding | `http://127.0.0.1:8010/v1/embeddings` |
| Reranker | `http://127.0.0.1:8011/v1/rerank` |

### 检查搜索栈

```powershell
python scripts\check_local_search_stack.py
```

### 常见搜索问题

如果问天气、新闻、资料查询时只返回“好的，我已经处理好了”，通常说明：

- 天气接口失败；
- SearXNG 没启动；
- Embedding/Reranker 服务不可用；
- 主模型总结超时；
- 工具结果没有成功进入最终回复阶段。

建议检查：

```powershell
Get-Content logs\debug\tool_calls.log -Tail 50
Get-Content logs\debug\agent.log -Tail 50
```

---

## Skill Package

Skill Package 用于把专项能力沉淀为可复用模块。

### 目录结构

```text
workspace/skills/<skill_name>/
├─ SKILL.md          # 技能说明、触发条件、使用边界
├─ workflow.yaml     # 工作流定义
└─ scripts/          # 可选：技能自带脚本
```

### 内置技能

当前项目包含以下技能：

| Skill | 作用 |
|---|---|
| `search` | 联网搜索与资料查询。 |
| `rag_search` | RAG 增强检索。 |
| `memory` | 长期记忆查询、维护与更新。 |
| `weather` | 天气查询和本地位置天气。 |
| `time` | 时间与日期查询。 |
| `tts` | TTS 语音播放与状态排查。 |
| `gptsovits` | GPT-SoVITS 服务相关操作。 |
| `screen_observer` | 屏幕观察和当前窗口分析。 |
| `browser_video` | 浏览器页面和视频上下文读取。 |
| `summarize` | 文本总结、归纳和提炼。 |
| `planning` | 复杂任务规划。 |
| `workspace` | Workspace 文件读写与维护。 |
| `session_logs` | 会话日志查询。 |
| `healthcheck` | 运行健康检查。 |
| `local_llm` | 本地模型服务检查和部署辅助。 |
| `model_deployment` | 模型部署相关流程。 |
| `openclaw` | OpenClaw 相关集成辅助。 |
| `ppt_master` | PPT Master 项目辅助。 |
| `paper_assistant` | 论文阅读、总结和写作辅助。 |
| `blog_writer` | 博客写作和内容发布辅助。 |
| `github_research` | GitHub 项目分析。 |
| `project_refactor` | 项目重构和代码整理。 |
| `skill_creator` | 创建新 Skill Package。 |
| `valorant_vlr` | VLR/Valorant 赛事数据分析。 |

### Skill 管理

在对话中可以使用类似指令：

```text
列出当前所有技能
检查 weather 技能
验证 search 技能
启用 screen_observer 技能
禁用某个技能
```

也可以通过 WebUI 的 Workflow / Runtime 页面观察技能执行情况。

### 创建新 Skill

推荐结构：

```text
workspace/skills/my_skill/
├─ SKILL.md
├─ workflow.yaml
└─ scripts/
```

`SKILL.md` 示例：

```markdown
# my_skill

## 适用场景

当用户需要完成某类固定流程任务时触发。

## 输入

- 用户自然语言需求
- 可选上下文

## 输出

- 简洁结论
- 步骤结果
- 必要文件或日志

## 边界

- 不执行未授权的写入操作
- 不读取敏感路径
```

---

## 工具系统与权限

工具由 `Tool Registry` 统一管理。配置位于 `configs/tools.yaml`。

典型工具类型：

- 文件读取与写入；
- patch 应用；
- 命令执行；
- 系统进程查看；
- 搜索和网页抓取；
- 记忆查询和维护；
- 屏幕截图与当前窗口分析；
- 浏览器上下文读取；
- TTS 播放；
- 任务管理；
- Skill 管理；
- Workspace 管理。

风险控制：

| 风险等级 | 示例 | 默认策略 |
|---|---|---|
| 低风险 | 搜索、读取状态、查看记忆 | 可直接执行 |
| 中风险 | 写文件、更新任务、应用 patch | 需要确认 |
| 高风险 | 执行 shell 命令 | 需要确认，建议谨慎开启 |

默认禁用：

```yaml
deny:
  - code_execution
  - message
```

建议：如果只是日常聊天和语音助手，可将 `exec.enabled` 设置为 `false`，需要时再临时打开。

---

## 桌面弹窗

桌面弹窗配置位于 `configs/agent.yaml` 的 `ui.popup` 部分。

默认配置：

```yaml
ui:
  popup:
    title: 浅梦 AI 助手
    width: 460
    height: 680
    topmost: true
    opacity: 0.98
```

快捷键：

| 快捷键 | 功能 |
|---|---|
| `Ctrl + Alt + A` | 显示/隐藏弹窗 |
| `Ctrl + Alt + S` | 分析当前窗口 |
| `Ctrl + Alt + D` | 询问当前在做什么 |
| `Ctrl + Alt + O` | 开启/关闭观察 |

如果快捷键与游戏、IDE 或系统工具冲突，可以在配置中修改。

---

## WebUI 控制台

启动：

```powershell
python webui.py
```

WebUI 适合开发和排错，不建议长期暴露到公网。

主要页面：

| 页面 | 用途 |
|---|---|
| Chat | 对话测试。 |
| Memory | 查看长期记忆。 |
| RAG | 检查搜索和证据链。 |
| Pending | 查看待确认动作。 |
| Runtime | 查看运行状态。 |
| Performance | 查看耗时统计。 |
| Config | 查看配置。 |
| TTS | 测试语音合成。 |
| Logs | 查看日志。 |
| Diagnostics | 运行诊断。 |
| Tasks | 管理任务。 |
| Workflow | 查看 Skill 工作流。 |
| Screen | 测试截图和视觉分析。 |

---

## 运行诊断

### 综合诊断

```powershell
python scripts\doctor.py --query "测试搜索和模型是否可用" --json
```

### 工具权限检查

```powershell
python scripts\check_tool_policy.py
```

### 搜索栈检查

```powershell
python scripts\check_local_search_stack.py
```

### 重置运行状态

```powershell
python scripts\reset_runtime.py
```

### 清理发布隐私数据

```powershell
python scripts\clean_private_data.py
```

---

## 日志说明

日志目录：

```text
logs/
└─ debug/
   ├─ agent.log
   ├─ tool_calls.log
   ├─ performance.log
   └─ ...
```

常用排查命令：

```powershell
Get-Content logs\debug\agent.log -Tail 80
Get-Content logs\debug\tool_calls.log -Tail 80
Get-Content logs\debug\performance.log -Tail 80
```

如果出现模型无响应、搜索失败、TTS 没声音、工具没有结果，优先查看 `tool_calls.log` 和 `agent.log`。

---

## 故障排查

### 1. 回复总是“好的，我已经处理好了”

可能原因：

- 工具执行成功但最终回复为空；
- 主模型总结阶段超时；
- 搜索或天气工具没有拿到有效结果；
- Skill workflow 输出没有进入 final answer；
- LLM 返回了无法解析的 action。

排查：

```powershell
Get-Content logs\debug\agent.log -Tail 80
Get-Content logs\debug\tool_calls.log -Tail 80
curl http://127.0.0.1:8000/v1/models
```

### 2. 天气查询失败

检查：

```powershell
curl http://127.0.0.1:8080
curl https://wttr.in/Guangzhou?format=j1&lang=zh
```

如果 SearXNG 没启动，天气兜底搜索可能失败。

### 3. TTS 没声音

检查：

```powershell
curl http://127.0.0.1:9880/tts
```

同时确认：

- `configs/tts.yaml` 中 `url` 正确；
- `assets/voices/1.wav` 存在；
- `prompt_text` 与参考音频内容一致；
- 播放器依赖 `playsound==1.2.2` 已安装；
- `runtime.enable_tts` 为 `true`。

### 4. 语音输入没有反应

检查麦克风：

```powershell
python scripts\list_audio_devices.py
```

检查 FunASR 依赖：

```powershell
python -c "import funasr, modelscope, sounddevice; print('ok')"
```

如果声纹未注册，可临时关闭声纹校验：

```yaml
voice_input:
  speaker:
    enabled: false
```

或允许无画像运行：

```yaml
voice_input:
  speaker:
    allow_without_profile: true
```

### 5. 搜索很慢

可以尝试：

```yaml
rag:
  max_search_results: 6
  max_pages: 3
  max_chunks: 5
  search:
    parallel_providers: true
```

如果本地 Embedding/Reranker 没启动，可以先临时关闭 dense/rerank，使用 BM25 兜底。

### 6. 本地模型超时

检查：

```powershell
curl http://127.0.0.1:8000/v1/models
```

建议：

- 降低上下文长度 `-c`；
- 减少同时启动的模型服务；
- 降低 RAG 检索页数；
- 增大 `request_timeout`；
- 在 8GB 显存机器上优先使用 Q4 量化模型。

### 7. 屏幕分析失败

检查：

```powershell
curl http://127.0.0.1:8001/v1/models
```

并确认：

- `mss` 已安装；
- 视觉模型服务已启动；
- `mmproj` 路径正确；
- 弹窗不会遮挡目标窗口，必要时先隐藏弹窗。

---

## 开发指南

### 添加新工具

推荐流程：

1. 在 `app/tools/` 下新增工具实现；
2. 在 Tool Registry 中注册工具；
3. 在 `configs/tools.yaml` 中添加权限配置；
4. 为工具设置风险等级和是否需要确认；
5. 在 WebUI 或 CLI 中测试；
6. 补充日志和异常处理。

工具设计建议：

- 输入输出尽量结构化；
- 不要直接返回超长文本；
- 对外部请求设置超时；
- 写入和删除操作必须可确认；
- 失败时返回明确错误信息，而不是静默失败。

### 添加新 Skill

推荐流程：

1. 创建 `workspace/skills/<skill_name>/`；
2. 编写 `SKILL.md`；
3. 编写 `workflow.yaml`；
4. 如需脚本，放入 `scripts/`；
5. 通过 Skill 校验工具检查；
6. 在对话中测试触发条件。

### 修改 UI

桌面弹窗代码位于：

```text
app/popup/
```

WebUI 代码位于：

```text
app/webui/
```

修改建议：

- UI 层不要直接访问底层工具；
- 所有对话请求尽量通过 Session Runner；
- 长耗时操作放后台线程或异步队列；
- 异常要写日志，避免 UI 无提示卡住。

### 修改搜索链路

搜索和 RAG 代码位于：

```text
app/search/
app/rag/
```

修改建议：

- Provider 层只负责拿结果；
- Evidence 层负责清洗和排序；
- Answer 层负责组织最终回复；
- 对搜索失败、抓取失败、LLM 总结失败分别兜底。

---

## FAQ

### Q1：这个项目必须联网吗？

不必须。基础对话、语音输入、TTS、桌面弹窗和本地记忆可以本地运行。天气、联网搜索、网页抓取需要网络。

### Q2：必须使用 llama.cpp 吗？

不必须。只要服务提供 OpenAI-compatible API，并且配置中的 `base_url` 和 `model` 对应即可。

### Q3：必须使用 GPT-SoVITS 吗？

不必须。可以关闭 TTS，也可以在 `app/clients/tts.py` 中适配其他 TTS 服务。

### Q4：必须使用 FunASR 官方 Runtime 吗？

不需要。当前项目通过 Python 依赖中的 FunASR AutoModel 做本地语音输入，不要求单独启动 FunASR 官方 Runtime。

### Q5：为什么本地模型有时很慢？

常见原因包括模型过大、上下文过长、RAG 检索内容过多、Embedding/Reranker 并发占用资源、同时启动多个模型服务。可以降低上下文长度、减少搜索页数或使用更小量化模型。

### Q6：如何关闭语音输入？

修改 `configs/voice_input.yaml`：

```yaml
voice_input:
  enabled: false
```

### Q7：如何关闭语音输出？

修改 `config.yaml`：

```yaml
runtime:
  enable_tts: false
```

### Q8：如何避免 AI 读取屏幕？

保持屏幕观察功能关闭，并在 `configs/screen.yaml` 中禁用相关能力。屏幕分析应只在明确触发时运行。

---

<div align="center">

**浅梦 AI 助手 Runtime**  
为本地模型、语音交互和个人桌面自动化而设计。

</div>
