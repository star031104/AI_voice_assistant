AI Voice Assistant - cleaned/resizable UI + timeout fixed package

启动前：
1. 启动语言模型服务：8000
2. 启动视觉模型服务：8001
3. 启动 SearXNG：8080
4. 启动 Embedding：8010
5. 启动 Reranker：8011
6. 安装依赖：pip install -r requirements.txt

关键检查：
- python scripts/check_tool_policy.py --tool search
- python scripts/check_tool_policy.py --tool browser_page_context
- python scripts/check_local_search_stack.py
- python scripts/doctor.py --query "2026年羽毛球泰国公开赛男单冠军是谁" --json

本版重点修复：
- 主弹窗右下角可拖拽缩放，标题栏可拖动。
- 隐藏后的迷你窗口不再固定左上角，可拖动，也可右下角缩放。
- 主 LLM 8000 的 request_timeout 从 90 秒提高到 240 秒。
- browser_page_context / browser_video_context 不再把 LLM 总结强行限制到 45 秒；工具超时配置也提高到 240 秒。
- 搜索链路如果最后 LLM 总结超时，不再把整个搜索误报为失败，会用证据候选做兜底回答。
- 清理了无运行作用的历史重构说明、self-check JSON、旧会话和运行状态文件。

本地模型 bat：
- scripts/local_models/language_model.bat
- scripts/local_models/vision_model.bat
- scripts/local_models/embedding.bat
- scripts/local_models/reranker.bat
