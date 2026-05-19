from __future__ import annotations
import json, time
from typing import Any, Dict
from app.config import get_data_dir
from app.tools.core.schema import Tool

def cron_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    # 轻量版：只记录计划任务，不启动后台调度器。
    task={"id": f"cron_{int(time.time()*1000)}", "title": args.get("title"), "schedule": args.get("schedule"), "prompt": args.get("prompt"), "created_at": time.time(), "status":"recorded"}
    d=get_data_dir(context["config"]) / "cron"
    d.mkdir(parents=True, exist_ok=True)
    p=d/(task["id"]+".json")
    p.write_text(json.dumps(task, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok":True,"tool":"cron","cron":task,"summary":"已记录定时任务。当前版本不含后台调度器。"}
CRON_TOOL=Tool("cron","记录一个本地定时任务计划。当前轻量实现只保存计划，不自动后台执行。", {"type":"object","properties":{"title":{"type":"string"},"schedule":{"type":"string"},"prompt":{"type":"string"}},"required":["title","schedule","prompt"]}, cron_handler, group="automation", risk_level="medium", write=True, requires_confirmation=True)
