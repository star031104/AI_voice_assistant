from __future__ import annotations

import gradio as gr
from app.webui.services.status_service import refresh_location_ui, runtime_state_text, set_browser_location_json_ui, set_manual_location_ui


def build_runtime_tab():
    with gr.Tab("6. Runtime State"):
        state_box = gr.Textbox(label="Runtime State", value=runtime_state_text, lines=24)
        loc_status = gr.Textbox(label="定位操作结果", lines=3)
        browser_payload = gr.Textbox(label="浏览器定位 JSON（自动填充）", visible=False)
        with gr.Row():
            gr.Button("刷新 Runtime State").click(runtime_state_text, None, state_box)
            gr.Button("按定位优先级刷新当前位置").click(refresh_location_ui, None, [loc_status, state_box])
            gr.Button("浏览器定位（需要授权）").click(
                set_browser_location_json_ui,
                [browser_payload],
                [loc_status, state_box],
                js="""
                () => new Promise((resolve) => {
                  if (!navigator.geolocation) { resolve(JSON.stringify({ok:false,error:'浏览器不支持 geolocation'})); return; }
                  navigator.geolocation.getCurrentPosition(
                    (pos) => resolve(JSON.stringify({ok:true, latitude:pos.coords.latitude, longitude:pos.coords.longitude, accuracy_m:pos.coords.accuracy, timestamp:Date.now()})),
                    (err) => resolve(JSON.stringify({ok:false,error:err.message,code:err.code})),
                    {enableHighAccuracy:true, timeout:12000, maximumAge:60000}
                  );
                })
                """,
            )
        gr.Markdown("### 手动默认位置兜底")
        with gr.Row():
            manual_city = gr.Textbox(label="城市", placeholder="广州")
            manual_region = gr.Textbox(label="省/地区", placeholder="广东")
            manual_country = gr.Textbox(label="国家", value="中国")
        with gr.Row():
            manual_lat = gr.Number(label="纬度（可空）", value=None)
            manual_lon = gr.Number(label="经度（可空）", value=None)
            gr.Button("保存手动位置").click(set_manual_location_ui, [manual_city, manual_region, manual_country, manual_lat, manual_lon], [loc_status, state_box])
