from app.tools.automation import CRON_TOOL, GATEWAY_TOOL
from app.tools.core.registry import ToolRegistry
from app.tools.fs import APPLY_PATCH_TOOL, EDIT_TOOL, READ_TOOL, WRITE_TOOL
from app.tools.memory import MEMORY_DELETE_TOOL, MEMORY_GET_TOOL, MEMORY_LIST_TOOL, MEMORY_RETRIEVE_TOOL, MEMORY_SEARCH_TOOL, MEMORY_UPDATE_TOOL
from app.tools.messaging import MESSAGE_TOOL
from app.tools.planning import PLANNING_TOOL
from app.tools.session import SESSION_CONTEXT_TOOL, SESSION_SEARCH_TOOL, SESSION_STATUS_TOOL, SESSIONS_HISTORY_TOOL, SESSIONS_LIST_TOOL
from app.tools.summary import SUMMARY_TOOL
from app.tools.system import CURRENT_TIME_TOOL, GEOLOCATION_TOOL, HEALTHCHECK_TOOL, PORT_CHECKER_TOOL, PROCESS_CHECKER_TOOL, SYSTEM_INFO_TOOL
from app.tools.task import TASK_ARTIFACT_TOOL, TASK_CONTINUE_TOOL, TASK_DELETE_TOOL, TASK_EXPORT_TOOL, TASK_LIST_TOOL, TASK_PLAN_TOOL, TASK_UPDATE_TOOL
from app.tools.voice import TTS_CACHE_TOOL, TTS_SPEAK_TOOL, TTS_STATUS_TOOL
from app.tools.web import WEB_FETCH_TOOL
from app.tools.search import SEARCH_TOOL
from app.tools.workspace import WORKSPACE_NOTE_TOOL, WORKSPACE_READ_TOOL, WORKSPACE_EDIT_TOOL
from app.tools.runtime import EXEC_TOOL, PROCESS_TOOL, CODE_EXECUTION_TOOL
from app.tools.skills import SKILL_CREATE_TOOL, SKILL_ENABLE_TOOL, SKILL_INSPECT_TOOL, SKILL_INSTALL_TOOL, SKILL_LIST_TOOL, SKILL_VALIDATE_TOOL, SKILL_UNINSTALL_TOOL
from app.tools.screen import SCREEN_ACTIVE_WINDOW_ANALYZE_TOOL, SCREEN_ANALYZE_TOOL, SCREEN_CAPTURE_TOOL, SCREEN_READ_TEXT_TOOL, SCREEN_WATCH_START_TOOL, SCREEN_WATCH_STATUS_TOOL, SCREEN_WATCH_STOP_TOOL, SCREEN_WINDOW_ANALYZE_TOOL, SCREEN_WINDOW_CAPTURE_TOOL, SCREEN_WINDOW_LIST_TOOL
from app.tools.desktop import DESKTOP_ACCESSIBILITY_TEXT_TOOL, DESKTOP_ACTIVE_WINDOW_TOOL, DESKTOP_CONTENT_SUMMARY_TOOL, DESKTOP_CONTEXT_SUMMARY_TOOL
from app.tools.browser import BROWSER_PAGE_CONTEXT_TOOL, BROWSER_VIDEO_CONTEXT_TOOL


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    # runtime / fs core. exec is kept because the user wants it callable through LLM, but it remains high-risk and confirmation-gated.
    for tool in [EXEC_TOOL, PROCESS_TOOL, CODE_EXECUTION_TOOL, READ_TOOL, WRITE_TOOL, EDIT_TOOL, APPLY_PATCH_TOOL]:
        registry.register(tool)
    # web: canonical search + explicit URL fetch only.
    # Legacy web_search/rag_search entrances are not registered or exposed.
    for tool in [SEARCH_TOOL, WEB_FETCH_TOOL]:
        registry.register(tool)
    # memory
    for tool in [MEMORY_SEARCH_TOOL, MEMORY_GET_TOOL, MEMORY_RETRIEVE_TOOL, MEMORY_LIST_TOOL, MEMORY_DELETE_TOOL, MEMORY_UPDATE_TOOL]:
        registry.register(tool)
    # sessions
    for tool in [SESSION_CONTEXT_TOOL, SESSION_STATUS_TOOL, SESSIONS_LIST_TOOL, SESSIONS_HISTORY_TOOL, SESSION_SEARCH_TOOL]:
        registry.register(tool)
    # workspace: use workspace_note for append and workspace_edit for modifications.
    for tool in [WORKSPACE_READ_TOOL, WORKSPACE_EDIT_TOOL, WORKSPACE_NOTE_TOOL]:
        registry.register(tool)
    # system
    for tool in [SYSTEM_INFO_TOOL, CURRENT_TIME_TOOL, GEOLOCATION_TOOL, PORT_CHECKER_TOOL, PROCESS_CHECKER_TOOL, HEALTHCHECK_TOOL]:
        registry.register(tool)
    # task / summary / planning
    for tool in [PLANNING_TOOL, SUMMARY_TOOL, TASK_PLAN_TOOL, TASK_CONTINUE_TOOL, TASK_LIST_TOOL, TASK_UPDATE_TOOL, TASK_EXPORT_TOOL, TASK_DELETE_TOOL, TASK_ARTIFACT_TOOL]:
        registry.register(tool)
    # skill package manager: Claude/OpenClaw-style skill discovery, validation, install and creation.
    for tool in [SKILL_LIST_TOOL, SKILL_INSPECT_TOOL, SKILL_VALIDATE_TOOL, SKILL_INSTALL_TOOL, SKILL_CREATE_TOOL, SKILL_ENABLE_TOOL, SKILL_UNINSTALL_TOOL]:
        registry.register(tool)
    # desktop context: fast OS-level active-window metadata, no screenshots.
    for tool in [DESKTOP_ACTIVE_WINDOW_TOOL, DESKTOP_CONTEXT_SUMMARY_TOOL, DESKTOP_ACCESSIBILITY_TEXT_TOOL, DESKTOP_CONTENT_SUMMARY_TOOL]:
        registry.register(tool)
    # browser/page/video context: text-first browser and video understanding before screenshots.
    for tool in [BROWSER_PAGE_CONTEXT_TOOL, BROWSER_VIDEO_CONTEXT_TOOL]:
        registry.register(tool)
    # screen observer: explicit screenshot/VLM tools for content-level understanding.
    for tool in [SCREEN_CAPTURE_TOOL, SCREEN_READ_TEXT_TOOL, SCREEN_ANALYZE_TOOL, SCREEN_WINDOW_LIST_TOOL, SCREEN_WINDOW_CAPTURE_TOOL, SCREEN_WINDOW_ANALYZE_TOOL, SCREEN_ACTIVE_WINDOW_ANALYZE_TOOL, SCREEN_WATCH_START_TOOL, SCREEN_WATCH_STOP_TOOL, SCREEN_WATCH_STATUS_TOOL]:
        registry.register(tool)
    # voice / automation / messaging. message stays registered but disabled by policy unless explicitly enabled.
    for tool in [TTS_SPEAK_TOOL, TTS_STATUS_TOOL, TTS_CACHE_TOOL, CRON_TOOL, GATEWAY_TOOL, MESSAGE_TOOL]:
        registry.register(tool)
    return registry
