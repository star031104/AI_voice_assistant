---
name: valorant_vlr
version: 1.1.0
description: 无畏契约/瓦/瓦罗兰特/VALORANT/VCT/VLR.gg 深度数据分析 Skill；支持选手近期数据、队伍最近状态、队伍比赛数据、赛事赛程/积分/排名、R2.0、ACS、K:D、KAST、ADR、KPR、首杀/首死等查询。
triggers:
  - "(vlr\\.gg|\\bvlr\\b|无畏契约|瓦罗兰特|瓦洛兰特|valorant|vct|瓦).{0,80}(数据|战绩|表现|状态|选手|队伍|赛事|赛区|积分|排名|赛程|比赛|stats|rating|acs|adr|kast|kd|查询|查看|查一下|为什么|下降|上升)"
  - "\\b(PRX|Paper\\s*Rex|EDG|EDward\\s*Gaming|DRX|KRX|T1|Gen\\.?G|RRQ|SEN|Sentinels|FNC|FNATIC|G2|NAVI|TH|Team\\s*Heretics|BLG|FPX|TE|Trace\\s*Esports|WOL|Wolves|XLG|NRG|LOUD|100T|LEV|MIBR|FURIA)\\b.{0,80}(最近|近期|状态|表现|战绩|比赛|数据|积分|排名|赛程|阵容|roster|stats|match|matches|standings|rank)"
  - "\\b(something|smth|Jinggg|f0rsakeN|forsaken|d4v41|invy|mindfreak|ZmjjKK|KangKang|nobody|Smoggy|CHICHOO|Jieni7|t3xture|Meteor|MaKo|aspas|TenZ|Boaster|Jemkin)\\b.{0,80}(最近|近期|状态|表现|数据|ADR|ACS|KAST|Rating|R2\\.0|KD|K:D|为什么|下降|上升)"
  - "(康康).{0,80}(最近|近期|状态|表现|数据|ADR|ACS|KAST|Rating|R2\\.0|KD|K:D|为什么|下降|上升)"
metadata:
  local_agent:
    execution_mode: workflow
    allow_skill_python: true
requires:
  python:
    - requests
    - beautifulsoup4
---

# Valorant VLR 深度数据分析 Skill

## When to Use

当用户询问无畏契约相关数据时使用，包括但不限于：

- “无畏契约 / 瓦 / 瓦罗兰特 / VALORANT / VCT / VLR”相关选手、队伍、赛事数据；
- 队伍最近状态、最近比赛、战绩、阵容、赛程、排名、积分；
- 选手近期状态、最近战绩、最近几场表现、是否变强/变弱；
- R2.0、ACS、K:D、KAST、ADR、KPR、APR、FKPR、FDPR、HS%、K/D/A、首杀/首死等指标；
- 赛事/赛区的 standings、bracket、groups、playoffs、积分、名次、赛程；
- 用户正在看 VCT/Valorant 视频时追问“这个队/这个选手最近怎么样”。

## Supported Query Types

脚本会自动拆成三类：

1. **player_query**：例如“something 的 ADR 为什么下降了”“康康最近数据怎么样”。
2. **team_query**：例如“PRX 最近状态怎么样”“EDG 最近比赛数据”。
3. **event_query**：例如“VCT 太平洋赛区积分”“Pacific Stage 1 standings”。

## Data Source Policy

默认数据源：`https://www.vlr.gg/`。

执行策略：

1. 先识别是否是无畏契约/VALORANT/VLR 上下文。
2. 再识别查询类型：选手、队伍或赛事。
3. 选手查询优先查 VLR player profile、player matches、stats 30d/60d/90d/all。
4. 队伍查询优先查 VLR team profile、team matches、team stats。
5. 赛事查询优先查 VLR event overview、bracket、standings/prize distribution、event stats。
6. 回答中必须区分“抓到的 VLR 数据”和“根据数据做出的判断”。
7. 没有抓到完整数据时必须明确说明，不得编造数值。
8. 不把 VLR 论坛讨论当作正式数据来源。

## Response Requirements

- 中文回答，结论先行。
- 队伍问题不再强制要求选手名。
- 选手问题尽量包含：识别对象、资料页、关键指标、近期比赛、趋势判断、数据不足项。
- 队伍问题尽量包含：队伍页、比赛页、当前阵容、近期比赛、胜负趋势、数据不足项。
- 赛事问题尽量包含：赛事页、日期/地点、积分/名次、赛程节点、数据不足项。
- 如果抓到 R2.0 / ACS / K:D / KAST / ADR / KPR 等关键指标，必须列出。
- 如果只抓到比赛而没有指标，要明确说不能编造指标。
- 如果实体名不明确，提示用户补充“队伍 + 选手 ID + 时间范围”或“赛事 + 赛区 + 阶段”。
