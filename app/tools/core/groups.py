from __future__ import annotations

TOOL_GROUPS = {
    "runtime": ["exec", "process", "code_execution"],
    "fs": ["read", "write", "edit", "apply_patch"],
    "sessions": ["sessions_list", "sessions_history", "session_status", "session_context", "session_search"],
    "memory": ["memory_search", "memory_get", "memory_list", "memory_retrieve", "memory_update", "memory_delete"],
    "web": ["search", "web_fetch"],
    "system": ["system_info", "current_time", "geolocation", "port_checker", "process_checker", "healthcheck"],
    "desktop": ["desktop_active_window", "desktop_context_summary", "desktop_accessibility_text", "desktop_content_summary"],
    "browser": ["browser_page_context", "browser_video_context"],
    "workspace": ["workspace_read", "workspace_edit", "workspace_note"],
    "task": ["planning", "summarize", "task_plan", "task_list", "task_update", "task_export", "task_delete", "task_artifact"],
    "skills": ["skill_list", "skill_inspect", "skill_validate", "skill_install", "skill_create", "skill_enable", "skill_uninstall"],
    "voice": ["tts_speak", "tts_status", "tts_cache"],
    "screen": ["screen_capture", "screen_read_text", "screen_analyze", "screen_active_window_analyze", "screen_window_list", "screen_window_capture", "screen_window_analyze", "screen_watch_start", "screen_watch_stop", "screen_watch_status"],
    "automation": ["cron", "gateway"],
    "messaging": ["message"],
}


def tools_in_group(group_name: str) -> list[str]:
    name = str(group_name or "").replace("group:", "")
    return list(TOOL_GROUPS.get(name, []))
