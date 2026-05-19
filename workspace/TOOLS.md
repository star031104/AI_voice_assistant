# TOOLS.md

本项目采用 OpenClaw 风格的 Tool / Skill 分层：

- Tool 是可执行能力，例如读取工作区文件、搜索网页、查询系统信息、管理记忆。
- Skill 是使用方法和工作流，例如天气查询、GPT-SoVITS 排障、博客写作、本地模型部署建议。

## 工具分组

- runtime：exec、process、code_execution。高风险，exec/code_execution 默认禁用。
- fs：read、write、edit、apply_patch。只允许访问配置允许的工作区路径；写入需要确认。
- web：search（统一入口）、web_search/web_fetch/rag_search（底层兼容）。
- memory：memory_search、memory_get、memory_list、memory_update、memory_delete。
- sessions：sessions_list、sessions_history、session_status、session_context、session_search。
- system：system_info、current_time、geolocation、port_checker、process_checker、healthcheck。
- workspace：workspace_read、workspace_edit、workspace_note。
- task：task_plan、task_list、task_update、task_export、task_delete、task_artifact。
- voice：tts_speak、tts_status、tts_cache。
- automation：cron、gateway。
- messaging：message。默认禁用，只创建本地草稿，不对外发送。

## 天气能力

天气由 weather Skill 管理，不注册直接 weather 工具。需要天气时：
1. 若用户提供城市，调用 search 查询该城市天气。
2. 若用户说“我这里/本地/当地”，先调用 geolocation 获取当前位置，再用 search 查询天气。
3. 定位失败时询问用户所在城市，不要猜。

## 安全原则

- 删除、写入、执行命令、发送消息、修改工作区都需要确认。
- 不要把 JSON action、工具日志、traceback 作为最终回复朗读。
