from __future__ import annotations

from app.clients.tts import check_tts_service
from app.config import get_llm_api_key, load_config
from app.memory.manager import init_memory_files
from app.runtime.diagnostics import run_startup_diagnostics
from app.runtime.interrupts import InterruptController
from app.runtime.session_runner import SessionRunner
from app.tools.defaults import build_default_registry
from app.utils.logging import user_notice
from app.workspace.memory import ensure_workspace_memory_files


def _run_startup_checks(config: dict) -> bool:
    diag_cfg = config.get("diagnostics", {}) or {}
    if not diag_cfg.get("enabled", True):
        return True
    report = run_startup_diagnostics(config, network=diag_cfg.get("check_network_apis", True))
    report.print()
    if report.has_errors and diag_cfg.get("strict", False):
        print("【配置错误】启动自检存在 ERROR，diagnostics.strict=true，已停止启动。")
        return False
    return True


def _print_turn(result, config: dict) -> None:
    runtime_config = config.get("runtime", {}) or {}
    debug = bool(runtime_config.get("debug", True))
    verbose_tool_logs = bool(runtime_config.get("verbose_tool_logs", False))

    if result.handled_pending_only:
        print(f"\nAI：{result.reply}")
        return

    if debug:
        print(f"【Agent话题】{result.topic}")
        print(f"【计划】{result.debug.get('plan', '本轮没有显式计划。')}")
        print(f"【工具调用次数】{len(result.tool_calls)}")
        if verbose_tool_logs:
            for item in result.tool_calls:
                print(f"【工具结果】{item.get('tool')} | ok={item.get('ok')} | {item.get('summary') or item.get('error', '')}")
            for obs in result.debug.get('observations', []) or []:
                print(f"【观察】{str(obs).splitlines()[0] if obs else ''}")
            if getattr(result, "debug_reply", ""):
                print("【调试说明】" + str(result.debug_reply).splitlines()[0])
        elif result.tool_calls:
            ok_count = sum(1 for x in result.tool_calls if x.get("ok"))
            print(f"【工具】已完成 {ok_count}/{len(result.tool_calls)} 个工具步骤")
        if result.memory_updates:
            print(f"【记忆】已更新 {len(result.memory_updates)} 条")
        if result.tts_status.get("played"):
            print("【TTS】播放完成")
        elif result.tts_status.get("skipped"):
            print(f"【TTS跳过】{result.tts_status.get('reason')}")
        elif result.tts_status.get("error"):
            print(f"【TTS失败】{result.tts_status.get('error')}")

    print(f"\nAI：{result.reply}")


def main() -> None:
    config = load_config()
    if not _run_startup_checks(config):
        return

    get_llm_api_key(config.get("llm", {}))
    init_memory_files(config)
    ensure_workspace_memory_files(config)

    interrupt = InterruptController()
    runner = SessionRunner(config=config, registry=build_default_registry(), interrupt=interrupt)

    runtime_config = config.get("runtime", {}) or {}
    tts_config = config.get("tts", {}) or {}
    if runtime_config.get("enable_tts", True) and tts_config.get("check_service_on_startup", True):
        if not check_tts_service(tts_config):
            print("【TTS错误】GPT-SoVITS 服务未启动，本轮将只输出文本。")
            user_notice("【TTS】GPT-SoVITS 服务未启动，本次只输出文本", config, "tts")

    print("动漫语音助手已启动。输入 exit 退出。")
    while True:
        try:
            user_text = input("\n你：").strip()
        except KeyboardInterrupt:
            interrupt.request_interrupt()
            print("\n已收到中断。输入 exit 可退出，或继续输入新问题。")
            continue

        interrupt.reset()
        if user_text.lower() in ["exit", "quit", "q"]:
            print("已退出。")
            break
        if not user_text:
            continue

        try:
            result = runner.run_user_turn(user_text)
            _print_turn(result, config)
        except KeyboardInterrupt:
            interrupt.request_interrupt()
            print("\n【中断】已停止当前轮。")
        except Exception as exc:
            print(f"【运行错误】{exc}")


if __name__ == "__main__":
    main()
