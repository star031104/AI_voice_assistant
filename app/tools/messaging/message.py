from __future__ import annotations
import json, time
from typing import Any, Dict
from app.config import get_data_dir
from app.tools.core.schema import Tool

def message_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    # 安全版：只写入本地 outbox，不真正发送到外部平台。
    msg={"id":f"msg_{int(time.time()*1000)}","to":args.get("to","self"),"content":args.get("content",""),"created_at":time.time(),"status":"draft"}
    d=get_data_dir(context["config"]) / "messages"
    d.mkdir(parents=True, exist_ok=True)
    p=d/(msg["id"]+".json")
    p.write_text(json.dumps(msg, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok":True,"tool":"message","message":msg,"summary":"已创建本地消息草稿，没有对外发送。"}
MESSAGE_TOOL=Tool("message","创建本地消息草稿。默认不对外发送，真正发送应接入渠道并二次确认。", {"type":"object","properties":{"to":{"type":"string"},"content":{"type":"string"}},"required":["content"]}, message_handler, group="messaging", risk_level="high", write=True, requires_confirmation=True, default_enabled=False)
