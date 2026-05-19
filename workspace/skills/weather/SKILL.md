---
name: weather
version: 2.2.0
description: 查询当前天气、温度、体感、湿度、风速、降雨和短期出行建议；支持明确城市或用户当前位置。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - search
      - geolocation
  local_agent:
    supports_workflow: true
    workflow_file: workflow.yaml
    execution_mode: hybrid
    recommended_format: skill_md_plus_workflow_yaml
---

# Weather Skill

Get current weather conditions and short practical forecasts.

## When to Use

Use this skill when the user asks about:

- today's weather
- current temperature
- feels-like temperature
- rain or umbrella advice
- humidity
- wind
- weather in a city
- weather near the user's current location
- simple travel or outing weather checks

## When NOT to Use

Do not use this skill for:

- historical weather archives
- climate trends
- aviation or marine weather
- emergency severe-weather alerts that require official emergency sources
- sensor-level microclimate data

## Location Rules

If the user gives a city, region, or airport code, use it directly.

If the user says “我这里”, “本地”, “当地”, “这里”, or similar, first get the user's location through the available location tool.

Never treat the location result as the weather answer. After location is known, continue to query weather.

If the location cannot be determined, ask the user for the city.

## Tool Guidance

This Skill has an external `workflow.yaml`:

1. locate when no explicit location is provided;
2. search the weather for the resolved location;
3. retry with a more reliable RAG query if evidence is weak;
4. summarize naturally.

Recommended search queries:

- `{city} 今天天气 气温 湿度 风速 降雨`
- `{city} 今日天气 体感温度 降雨概率 湿度 风速 官方`
- `{city} weather temperature humidity wind today`

## Response Requirements

Final response should include:

- location
- weather condition
- temperature or feels-like temperature
- humidity or wind
- rain possibility if available
- short practical suggestion if useful

If evidence is weak, say the result may be inaccurate.

## Safety Boundaries

Never expose internal JSON, tool traces, workflow step names, or raw search payloads.
