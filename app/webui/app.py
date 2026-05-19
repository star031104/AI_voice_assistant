from __future__ import annotations

import gradio as gr

from app.webui.tabs.chat_tab import build_chat_tab
from app.webui.tabs.memory_tab import build_memory_tab
from app.webui.tabs.rag_tab import build_rag_tab
from app.webui.tabs.pending_tab import build_pending_tab
from app.webui.tabs.runtime_tab import build_runtime_tab
from app.webui.tabs.performance_tab import build_performance_tab
from app.webui.tabs.config_tab import build_config_tab
from app.webui.tabs.tts_tab import build_tts_tab
from app.webui.tabs.logs_tab import build_logs_tab
from app.webui.tabs.diagnostics_tab import build_diagnostics_tab
from app.webui.tabs.tasks_tab import build_tasks_tab
from app.webui.tabs.workflow_tab import build_workflow_tab
from app.webui.tabs.screen_tab import build_screen_tab


def launch() -> None:
    with gr.Blocks(title="GPT-SoVITS Agent 控制台") as demo:
        gr.Markdown("# GPT-SoVITS 个人 Agent 控制台")
        build_chat_tab()
        build_memory_tab()
        build_rag_tab()
        build_pending_tab()
        build_runtime_tab()
        build_performance_tab()
        build_config_tab()
        build_tts_tab()
        build_logs_tab()
        build_diagnostics_tab()
        build_tasks_tab()
        build_workflow_tab()
        build_screen_tab()
    demo.launch()


if __name__ == "__main__":
    launch()
