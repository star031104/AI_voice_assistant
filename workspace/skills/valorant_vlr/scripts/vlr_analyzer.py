from __future__ import annotations

import datetime as _dt
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# 默认数据源。用户明确给出的 VLR 地址就是这里。
VLR_BASE = "https://www.vlr.gg"

VALORANT_ALIASES = [
    "valorant", "vct", "vlr", "vlr.gg", "riot", "无畏契约", "瓦罗兰特", "瓦洛兰特", "瓦罗", "瓦洛", "瓦",
]
STAT_KEYWORDS = [
    "r2.0", "rating", "评分", "acs", "adr", "kast", "k:d", "kd", "kda", "kpr", "apr", "fkpr", "fdpr",
    "首杀", "首死", "爆头率", "hs%", "数据", "状态", "表现", "最近", "近期", "下降", "上升", "为什么",
]
TEAM_QUERY_WORDS = ["队伍", "战队", "team", "最近状态", "最近比赛", "比赛数据", "战绩", "赛程", "roster", "阵容", "排名"]
EVENT_QUERY_WORDS = ["赛事", "赛区", "积分", "排名", "standings", "bracket", "赛程", "冠军赛", "大师赛", "stage", "kickoff", "playoffs", "event"]

STAT_COLUMNS = [
    "Player", "Agents", "Rnd", "R2.0", "ACS", "K:D", "KAST", "ADR", "KPR", "APR", "FKPR", "FDPR", "HS%", "CL%", "CL", "KMax", "K", "D", "A", "FK", "FD",
]
PROFILE_STAT_COLUMNS = [
    "Use", "RND", "Rating 2.0", "ACS", "K:D", "ADR", "KAST", "KPR", "APR", "FKPR", "FDPR", "K", "D", "A", "FK", "FD",
]

# 这些词如果被英文正则抓到，不应当被当作选手名。
STOP_TOKENS = {
    "vct", "valorant", "stats", "stat", "rating", "acs", "adr", "kast", "kda", "kd", "k", "d", "a", "vs",
    "youtube", "bilibili", "player", "team", "recent", "match", "matches", "data", "status", "vlr", "gg",
    "official", "profile", "highlights", "search", "query", "performance", "current", "season", "watch", "video",
    "clip", "full", "map", "maps", "event", "events", "rank", "ranking", "standings", "stage", "playoffs",
    "pacific", "china", "americas", "emea", "cn", "pac", "apac", "game", "games", "last", "latest", "why",
    "com", "www", "https", "http", "html", "vlrgg",
}

# 常见队伍别名。value 的 tag 用于判断胜负，known_url 只放确定无误的 ID，避免写错。
TEAM_ALIASES: Dict[str, Dict[str, str]] = {
    "paper rex": {"name": "Paper Rex", "tag": "PRX", "known_url": f"{VLR_BASE}/team/624/paper-rex"},
    "prx": {"name": "Paper Rex", "tag": "PRX", "known_url": f"{VLR_BASE}/team/624/paper-rex"},
    "edward gaming": {"name": "EDward Gaming", "tag": "EDG", "known_url": f"{VLR_BASE}/team/1120/edward-gaming"},
    "edg": {"name": "EDward Gaming", "tag": "EDG", "known_url": f"{VLR_BASE}/team/1120/edward-gaming"},
    "edg.y": {"name": "EDward Gaming Youth", "tag": "EDG.Y", "known_url": ""},
    "t1": {"name": "T1", "tag": "T1", "known_url": ""},
    "drx": {"name": "DRX", "tag": "DRX", "known_url": ""},
    "kiwoom drx": {"name": "Kiwoom DRX", "tag": "KRX", "known_url": ""},
    "krx": {"name": "Kiwoom DRX", "tag": "KRX", "known_url": ""},
    "gen.g": {"name": "Gen.G", "tag": "GEN", "known_url": ""},
    "geng": {"name": "Gen.G", "tag": "GEN", "known_url": ""},
    "gen g": {"name": "Gen.G", "tag": "GEN", "known_url": ""},
    "rrq": {"name": "Rex Regum Qeon", "tag": "RRQ", "known_url": ""},
    "rex regum qeon": {"name": "Rex Regum Qeon", "tag": "RRQ", "known_url": ""},
    "sentinels": {"name": "Sentinels", "tag": "SEN", "known_url": ""},
    "sen": {"name": "Sentinels", "tag": "SEN", "known_url": ""},
    "fnatic": {"name": "FNATIC", "tag": "FNC", "known_url": ""},
    "fnc": {"name": "FNATIC", "tag": "FNC", "known_url": ""},
    "g2": {"name": "G2 Esports", "tag": "G2", "known_url": ""},
    "g2 esports": {"name": "G2 Esports", "tag": "G2", "known_url": ""},
    "navi": {"name": "NAVI", "tag": "NAVI", "known_url": ""},
    "team heretics": {"name": "Team Heretics", "tag": "TH", "known_url": ""},
    "heretics": {"name": "Team Heretics", "tag": "TH", "known_url": ""},
    "th": {"name": "Team Heretics", "tag": "TH", "known_url": ""},
    "blg": {"name": "Bilibili Gaming", "tag": "BLG", "known_url": ""},
    "bilibili gaming": {"name": "Bilibili Gaming", "tag": "BLG", "known_url": ""},
    "fpx": {"name": "FunPlus Phoenix", "tag": "FPX", "known_url": ""},
    "funplus phoenix": {"name": "FunPlus Phoenix", "tag": "FPX", "known_url": ""},
    "trace esports": {"name": "Trace Esports", "tag": "TE", "known_url": ""},
    "te": {"name": "Trace Esports", "tag": "TE", "known_url": ""},
    "wolves": {"name": "Wolves Esports", "tag": "WOL", "known_url": ""},
    "wol": {"name": "Wolves Esports", "tag": "WOL", "known_url": ""},
    "xlg": {"name": "Xi Lai Gaming", "tag": "XLG", "known_url": ""},
    "xi lai gaming": {"name": "Xi Lai Gaming", "tag": "XLG", "known_url": ""},
    "nrg": {"name": "NRG", "tag": "NRG", "known_url": ""},
    "loud": {"name": "LOUD", "tag": "LOUD", "known_url": ""},
    "lev": {"name": "LEVIATAN", "tag": "LEV", "known_url": ""},
    "leviatan": {"name": "LEVIATAN", "tag": "LEV", "known_url": ""},
    "100 thieves": {"name": "100 Thieves", "tag": "100T", "known_url": ""},
    "100t": {"name": "100 Thieves", "tag": "100T", "known_url": ""},
}

# 常见选手别名。known_url 只放确定过的 VLR ID；其余让搜索解析。
PLAYER_ALIASES: Dict[str, Dict[str, str]] = {
    "something": {"name": "something", "team": "PRX", "known_url": f"{VLR_BASE}/player/17086/something"},
    "smth": {"name": "something", "team": "PRX", "known_url": f"{VLR_BASE}/player/17086/something"},
    "jinggg": {"name": "Jinggg", "team": "PRX", "known_url": f"{VLR_BASE}/player/7378/jinggg"},
    "f0rsaken": {"name": "f0rsakeN", "team": "PRX", "known_url": ""},
    "forsaken": {"name": "f0rsakeN", "team": "PRX", "known_url": ""},
    "d4v41": {"name": "d4v41", "team": "PRX", "known_url": ""},
    "invy": {"name": "invy", "team": "PRX", "known_url": ""},
    "mindfreak": {"name": "mindfreak", "team": "PRX", "known_url": ""},
    "zmjjkk": {"name": "ZmjjKK", "team": "EDG", "known_url": f"{VLR_BASE}/player/3520/zmjjkk"},
    "kangkang": {"name": "ZmjjKK", "team": "EDG", "known_url": f"{VLR_BASE}/player/3520/zmjjkk"},
    "kang kang": {"name": "ZmjjKK", "team": "EDG", "known_url": f"{VLR_BASE}/player/3520/zmjjkk"},
    "康康": {"name": "ZmjjKK", "team": "EDG", "known_url": f"{VLR_BASE}/player/3520/zmjjkk"},
    "kk": {"name": "ZmjjKK", "team": "EDG", "known_url": f"{VLR_BASE}/player/3520/zmjjkk"},
    "nobody": {"name": "nobody", "team": "EDG", "known_url": ""},
    "smoggy": {"name": "Smoggy", "team": "EDG", "known_url": ""},
    "chichoo": {"name": "CHICHOO", "team": "EDG", "known_url": ""},
    "jieni7": {"name": "Jieni7", "team": "EDG", "known_url": ""},
    "t3xture": {"name": "t3xture", "team": "GEN", "known_url": ""},
    "meteor": {"name": "Meteor", "team": "GEN", "known_url": ""},
    "mako": {"name": "MaKo", "team": "KRX", "known_url": ""},
    "aspas": {"name": "aspas", "team": "", "known_url": ""},
    "tenz": {"name": "TenZ", "team": "SEN", "known_url": ""},
    "boaster": {"name": "Boaster", "team": "FNC", "known_url": ""},
    "jemkin": {"name": "Jemkin", "team": "RRQ", "known_url": ""},
}

REGION_ALIASES = {
    "太平洋": "Pacific", "pacific": "Pacific", "pac": "Pacific", "apac": "Pacific",
    "中国": "China", "cn": "China", "china": "China",
    "美洲": "Americas", "americas": "Americas", "amer": "Americas",
    "欧洲": "EMEA", "emea": "EMEA", "欧洲中东非": "EMEA",
}


def _clean(text: Any, limit: Optional[int] = None) -> str:
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    raw = raw.replace("Spoiler hidden", "").replace("[Spoiler hidden]", "")
    if limit and len(raw) > limit:
        return raw[: max(0, limit - 1)] + "…"
    return raw


def _dedupe(items: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        key = _clean(item).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(_clean(item))
    return out


def _headers() -> Dict[str, str]:
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": VLR_BASE + "/",
    }


def _fetch(url: str, timeout: int = 12) -> Tuple[bool, str, str]:
    try:
        resp = requests.get(url, headers=_headers(), timeout=timeout)
        if resp.status_code >= 400:
            return False, "", f"HTTP {resp.status_code}"
        return True, resp.text, ""
    except Exception as exc:
        return False, "", str(exc)


def _vlr_url(path_or_url: str) -> str:
    if not path_or_url:
        return ""
    if path_or_url.startswith("http"):
        return path_or_url
    return urljoin(VLR_BASE + "/", path_or_url.lstrip("/"))


def _vlr_path(url: str) -> str:
    try:
        return urlparse(url).path.rstrip("/")
    except Exception:
        return str(url or "")


def _text_blob(question: str, video_context: Optional[Dict[str, Any]] = None) -> str:
    vc = video_context or {}
    return "\n".join([
        str(question or ""),
        str(vc.get("page_title") or ""),
        str(vc.get("title") or ""),
        str(((vc.get("window") or {}) or {}).get("title") or ""),
        str(vc.get("url") or ""),
    ])


def _detect_valorant(question: str, video_context: Optional[Dict[str, Any]] = None) -> bool:
    blob = _text_blob(question, video_context).lower()
    if any(alias.lower() in blob for alias in VALORANT_ALIASES):
        return True
    if any(re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(alias)}(?![A-Za-z0-9_.-])", blob, re.I) for alias in TEAM_ALIASES):
        return True
    # 单独出现选手名也可能不是瓦，因此要求伴随数据/状态类词，降低误触发。
    if any(re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(alias)}(?![A-Za-z0-9_.-])", blob, re.I) for alias in PLAYER_ALIASES):
        if any(k.lower() in blob for k in STAT_KEYWORDS + ["比赛", "战绩", "选手", "数据"]):
            return True
    return False


def _get_video_context(config: Dict[str, Any]) -> Dict[str, Any]:
    try:
        from app.browser_context import get_active_video_context
        vc = get_active_video_context(config)
        return vc if isinstance(vc, dict) else {}
    except Exception:
        return {}


def _find_alias(blob: str, alias_map: Dict[str, Dict[str, str]]) -> Tuple[str, Dict[str, str]]:
    low = blob.lower()
    for alias in sorted(alias_map.keys(), key=len, reverse=True):
        if re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(alias.lower())}(?![A-Za-z0-9_.-])", low):
            return alias, dict(alias_map[alias])
    return "", {}


def _extract_entities(question: str, vc: Dict[str, Any]) -> Dict[str, Any]:
    raw = str(question or "").strip()
    title = str(vc.get("page_title") or vc.get("title") or ((vc.get("window") or {}) or {}).get("title") or "")
    blob = f"{raw} {title}"

    team_alias, team_info = _find_alias(blob, TEAM_ALIASES)
    player_alias, player_info = _find_alias(blob, PLAYER_ALIASES)

    team = team_info.get("tag", "")
    team_name = team_info.get("name", "")
    player = player_info.get("name", "")
    known_player_url = player_info.get("known_url", "")
    known_team_url = team_info.get("known_url", "")

    if player_info.get("team") and not team:
        team = player_info.get("team", "")
        # 尝试补齐该队伍名称。
        for info in TEAM_ALIASES.values():
            if info.get("tag", "").upper() == team.upper():
                team_name = info.get("name", "")
                known_team_url = info.get("known_url", known_team_url)
                break

    if not team:
        # 常见全大写队伍缩写，如 PRX/EDG/T1/G2/NRG。排除统计字段。
        for cand in re.findall(r"\b[A-Z0-9][A-Z0-9.]{1,5}\b", raw):
            low = cand.lower().strip(".")
            if low in STOP_TOKENS or low in {"ADR", "ACS", "KAST", "KD", "KDA", "R2", "R20"}:
                continue
            # T1/G2/NRG 这类可作为队伍 tag。
            team = cand.rstrip(".")
            team_name = team_name or team
            break

    if not player:
        explicit_patterns = [
            r"[“\"']([A-Za-z][A-Za-z0-9_\-.]{1,24})[”\"']",
            r"(?:选手|玩家|player|查|看看|查询|分析)\s*([A-Za-z][A-Za-z0-9_\-.]{1,24})",
            r"\b([A-Za-z][A-Za-z0-9_\-.]{1,24})\s*(?:这个选手|选手|最近|近期|数据|表现|状态|stats|rating|acs|adr|kd|kast|为什么|下降|上升)",
            r"(?:PRX|T1|DRX|KRX|EDG|GEN|SEN|FNC|RRQ|NAVI|G2|M8|TH|BLG|FPX|TE|WOL|XLG|NRG)\s+([A-Za-z][A-Za-z0-9_\-.]{1,24})",
        ]
        for pat in explicit_patterns:
            m = re.search(pat, raw, re.I)
            if m:
                cand = m.group(1).strip(" .-_")
                if cand and cand.lower() not in STOP_TOKENS and cand.upper() != team.upper():
                    # 如果这个 cand 实际是队伍别名，不当作选手。
                    if cand.lower() not in TEAM_ALIASES:
                        player = cand
                        break

    # 判断查询类型。选手 > 赛事 > 队伍。
    low = blob.lower()
    query_type = "unknown"
    if player:
        query_type = "player"
    if any(w.lower() in low for w in EVENT_QUERY_WORDS) or re.search(r"\b(stage\s*[12]|kickoff|masters|champions|playoffs?)\b", low, re.I):
        if not player or any(w in raw for w in ["积分", "赛区", "排名", "赛事", "赛程", "bracket", "standings"]):
            query_type = "event"
    if team and query_type in {"unknown", "event"}:
        # “PRX 最近状态/比赛/战绩”优先是队伍问题，不是赛事问题。
        if any(w.lower() in low for w in TEAM_QUERY_WORDS) or re.search(r"\b(match|matches|result|roster|team)\b", low, re.I):
            query_type = "team"
    if query_type == "unknown" and team:
        query_type = "team"
    if query_type == "unknown" and _detect_valorant(question, vc):
        query_type = "event" if any(w.lower() in low for w in EVENT_QUERY_WORDS) else "team"

    return {
        "query_type": query_type,
        "player": player,
        "player_alias": player_alias,
        "known_player_url": known_player_url,
        "team": team,
        "team_name": team_name,
        "team_alias": team_alias,
        "known_team_url": known_team_url,
        "title": title,
    }


def _search_candidates(query: str, context: Dict[str, Any], max_results: int = 10) -> List[Dict[str, str]]:
    """Search through the host app if available. The Skill does not add a new tool."""
    items: List[Dict[str, Any]] = []
    try:
        from app.search import run_search
        sr = run_search(query=query, context=context, mode="quick", category="VLR Valorant 数据", max_results=max_results).to_dict()
        items = sr.get("results") or sr.get("search_results") or []
    except Exception:
        items = []

    out: List[Dict[str, str]] = []
    seen = set()
    for item in items:
        url = str(item.get("url") or item.get("href") or "")
        title = str(item.get("title") or "")
        snippet = str(item.get("snippet") or item.get("body") or item.get("summary") or "")
        if "vlr.gg" not in url:
            continue
        key = url.split("?")[0].rstrip("/")
        if key in seen:
            continue
        seen.add(key)
        out.append({"url": url, "title": title, "snippet": snippet})
    return out


def _score_candidate(c: Dict[str, str], wanted: str, kind: str, team: str = "") -> int:
    url = c.get("url", "")
    title = c.get("title", "")
    snippet = c.get("snippet", "")
    text = f"{title} {snippet} {url}"
    score = 0
    patterns = {
        "player": r"vlr\.gg/player/(?:matches/)?\d+/",
        "team": r"vlr\.gg/team/(?:matches/|stats/|news/)?\d+/",
        "event": r"vlr\.gg/event/(?:stats/)?\d+/",
    }
    if re.search(patterns.get(kind, "vlr\\.gg/"), url):
        score += 90
    if kind == "player" and "/player/matches/" in url:
        score += 20
    if kind == "team" and "/team/matches/" in url:
        score += 25
    if kind == "team" and "/team/stats/" in url:
        score += 10
    if kind == "event" and "/event/stats/" in url:
        score += 20
    if wanted and re.search(rf"(?<![A-Za-z0-9_]){re.escape(wanted)}(?![A-Za-z0-9_])", text, re.I):
        score += 35
    if team and re.search(rf"(?<![A-Za-z0-9_]){re.escape(team)}(?![A-Za-z0-9_])", text, re.I):
        score += 15
    if "/forum" in url:
        score -= 50
    return score


def _resolve_player(player: str, team: str, known_url: str, vc: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    candidates: List[Dict[str, str]] = []
    if known_url:
        candidates.append({"url": known_url, "title": f"{player}: Valorant Player Profile", "snippet": "known VLR player URL"})
    q_parts = ["site:vlr.gg/player", player, "Valorant Player Profile"]
    if team:
        q_parts.append(team)
    if vc.get("page_title"):
        q_parts.append(str(vc.get("page_title"))[:80])
    candidates.extend(_search_candidates(" ".join([x for x in q_parts if x]), context, max_results=10))

    scored = sorted(((_score_candidate(c, player, "player", team), c) for c in candidates), key=lambda x: x[0], reverse=True)
    best = scored[0][1] if scored else {}
    m = re.search(r"vlr\.gg/player/(?:matches/)?(\d+)/([^/?#]+)", best.get("url", ""))
    player_id, slug = (m.group(1), m.group(2)) if m else ("", "")
    profile_url = f"{VLR_BASE}/player/{player_id}/{slug}" if player_id and slug else best.get("url", "")
    matches_url = f"{VLR_BASE}/player/matches/{player_id}/{slug}" if player_id and slug else ""
    return {
        "profile_url": profile_url,
        "matches_url": matches_url,
        "player_id": player_id,
        "slug": slug,
        "candidates": candidates[:8],
        "best": best,
    }


def _resolve_team(team: str, team_name: str, known_url: str, context: Dict[str, Any]) -> Dict[str, Any]:
    candidates: List[Dict[str, str]] = []
    if known_url:
        candidates.append({"url": known_url, "title": f"{team_name or team}: Valorant Team Profile", "snippet": "known VLR team URL"})
    query_name = team_name or team
    candidates.extend(_search_candidates(f"site:vlr.gg/team {query_name} {team} Valorant Team Profile", context, max_results=12))
    scored = sorted(((_score_candidate(c, query_name or team, "team", team), c) for c in candidates), key=lambda x: x[0], reverse=True)
    best = scored[0][1] if scored else {}
    m = re.search(r"vlr\.gg/team/(?:matches/|stats/|news/)?(\d+)/([^/?#]+)", best.get("url", ""))
    team_id, slug = (m.group(1), m.group(2)) if m else ("", "")
    profile_url = f"{VLR_BASE}/team/{team_id}/{slug}" if team_id and slug else best.get("url", "")
    return {
        "profile_url": profile_url,
        "matches_url": f"{VLR_BASE}/team/matches/{team_id}/{slug}/" if team_id and slug else "",
        "stats_url": f"{VLR_BASE}/team/stats/{team_id}/{slug}/" if team_id and slug else "",
        "team_id": team_id,
        "slug": slug,
        "candidates": candidates[:8],
        "best": best,
    }


def _infer_event_terms(question: str) -> Dict[str, str]:
    low = question.lower()
    region = ""
    for k, v in REGION_ALIASES.items():
        if k.lower() in low:
            region = v
            break
    year = ""
    m_year = re.search(r"\b(20\d{2})\b", question)
    if m_year:
        year = m_year.group(1)
    else:
        year = str(_dt.datetime.now().year)
    stage = ""
    if re.search(r"stage\s*1|一阶段|第一阶段|s1", low):
        stage = "Stage 1"
    elif re.search(r"stage\s*2|二阶段|第二阶段|s2", low):
        stage = "Stage 2"
    elif "kickoff" in low or "启点" in low or "启航" in low:
        stage = "Kickoff"
    elif "champions" in low or "冠军赛" in low:
        stage = "Champions"
    elif "masters" in low or "大师赛" in low:
        stage = "Masters"
    elif "playoffs" in low or "季后赛" in low:
        stage = "Playoffs"
    return {"region": region, "year": year, "stage": stage}


def _resolve_event(question: str, context: Dict[str, Any]) -> Dict[str, Any]:
    terms = _infer_event_terms(question)
    q_parts = ["site:vlr.gg/event", "VCT", terms.get("year") or "", terms.get("region") or "", terms.get("stage") or "", "standings brackets groups"]
    # 如果用户问题包含 London/Toronto/Shanghai 等，也带进搜索。
    for token in re.findall(r"[A-Za-z][A-Za-z0-9 _-]{2,30}", question):
        if token.lower() not in STOP_TOKENS and len(token.split()) <= 4:
            q_parts.append(token)
    candidates = _search_candidates(" ".join([x for x in q_parts if x]), context, max_results=12)
    scored = sorted(((_score_candidate(c, " ".join([terms.get("region", ""), terms.get("stage", "")]).strip(), "event"), c) for c in candidates), key=lambda x: x[0], reverse=True)
    best = scored[0][1] if scored else {}
    m = re.search(r"vlr\.gg/event/(?:stats/)?(\d+)/([^/?#]+)", best.get("url", ""))
    event_id, slug = (m.group(1), m.group(2)) if m else ("", "")
    profile_url = f"{VLR_BASE}/event/{event_id}/{slug}" if event_id and slug else best.get("url", "")
    return {
        "event_url": profile_url,
        "stats_url": f"{VLR_BASE}/event/stats/{event_id}/{slug}" if event_id and slug else "",
        "event_id": event_id,
        "slug": slug,
        "terms": terms,
        "candidates": candidates[:8],
        "best": best,
    }


def _soup_lines(html: str) -> List[str]:
    soup = BeautifulSoup(html, "html.parser")
    return [_clean(x) for x in soup.get_text("\n").splitlines() if _clean(x)]


def _parse_profile(html: str) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    lines = _soup_lines(html)
    name = ""
    real_name = ""
    aliases = ""
    country = ""
    h1 = soup.find("h1")
    if h1:
        name = _clean(h1.get_text(" ")).lstrip("# ")
    for i, line in enumerate(lines[:120]):
        low = line.lower()
        if low in {"forums", "matches", "events", "rankings", "stats", "overview", "match history", "agents"}:
            continue
        if not name and re.match(r"^[A-Za-z0-9_\- .\u4e00-\u9fff]{1,40}$", line) and not line.startswith("#"):
            name = line.lstrip("# ").strip()
        if name and not real_name:
            for nxt in lines[i + 1:i + 8]:
                if nxt and not re.search(r"overview|match history|agents|past|twitter|twitch|forums|matches|events|rankings|stats", nxt, re.I):
                    if nxt != name:
                        real_name = nxt
                        break
            if real_name:
                break
    txt = soup.get_text("\n")
    m_alias = re.search(r"aliases?:\s*([^\n]+)", txt, re.I)
    if m_alias:
        aliases = _clean(m_alias.group(1), 160)
    m_country = re.search(r"\b(Country|Region)\s*:?\s*([^\n]+)", txt, re.I)
    if m_country:
        country = _clean(m_country.group(2), 80)
    return {"player_name": name, "real_name": real_name, "aliases": aliases, "country": country, "lines": lines[:220]}


def _parse_generic_tables(html: str, wanted_player: str = "") -> List[Dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    rows: List[Dict[str, Any]] = []
    for tr in soup.find_all("tr"):
        cells = [_clean(td.get_text(" ")) for td in tr.find_all(["td", "th"])]
        cells = [c for c in cells if c]
        if len(cells) < 5:
            continue
        joined = " ".join(cells)
        if wanted_player and wanted_player.lower() not in joined.lower():
            continue
        if not re.search(r"\d", joined):
            continue
        a = tr.find("a", href=re.compile(r"^/player/\d+/"))
        columns = STAT_COLUMNS if a else PROFILE_STAT_COLUMNS
        row = {columns[i] if i < len(columns) else f"col{i}": cells[i] for i in range(len(cells))}
        if a:
            row["profile_url"] = urljoin(VLR_BASE, a.get("href"))
        rows.append(row)
    return rows[:12]


def _parse_profile_stats_lines(html: str) -> List[Dict[str, Any]]:
    rows = _parse_generic_tables(html)
    if rows:
        return rows
    lines = _soup_lines(html)
    out: List[Dict[str, Any]] = []
    agent_re = re.compile(r"\b(omen|jett|raze|sova|viper|cypher|killjoy|neon|yoru|sage|breach|fade|gekko|clove|iso|tejo|waylay|deadlock|chamber|astra|brimstone|harbor|phoenix|reyna|skye|vyse|kayo|k/o)\b", re.I)
    for i, line in enumerate(lines):
        if re.match(r"^(\d+d|all)$", line.lower()) or line.lower() in {"past:", "past"}:
            continue
        window = lines[i:i + 18]
        joined = " ".join(window)
        nums = re.findall(r"\d+(?:\.\d+)?%?|\d+/\d+", joined)
        if len(nums) >= 8 and agent_re.search(joined):
            out.append({"raw": _clean(joined, 260), "numbers": nums[:16]})
        if len(out) >= 5:
            break
    return out


def _fetch_profile_timespans(profile_url: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {"profile_stats_by_timespan": {}, "errors": []}
    if not profile_url:
        return result
    for span in ["30d", "60d", "90d", "all"]:
        sep = "&" if "?" in profile_url else "?"
        url = f"{profile_url}{sep}timespan={span}"
        ok, html, err = _fetch(url, timeout=12)
        if not ok:
            result["errors"].append(f"{span}: {err}")
            continue
        rows = _parse_profile_stats_lines(html)
        if rows:
            result["profile_stats_by_timespan"][span] = rows[:5]
    return result


def _parse_stats_table(html: str, wanted_player: str) -> List[Dict[str, Any]]:
    rows = _parse_generic_tables(html, wanted_player=wanted_player)
    normalized: List[Dict[str, Any]] = []
    for row in rows:
        if row.get("Player") or row.get("profile_url"):
            normalized.append(row)
    return normalized[:5]


def _fetch_stats_rows(player: str) -> Dict[str, Any]:
    urls = [
        f"{VLR_BASE}/stats/?timespan=30d",
        f"{VLR_BASE}/stats/?timespan=60d",
        f"{VLR_BASE}/stats/?timespan=90d",
        f"{VLR_BASE}/stats/?event_group_id=all&event_id=all&region=all&country=all&min_rounds=0&min_rating=0&agent=all&map_id=all&timespan=60d",
    ]
    all_rows: Dict[str, List[Dict[str, Any]]] = {}
    errors: List[str] = []
    for url in urls:
        ok, html, err = _fetch(url, timeout=12)
        label = "all_filters_60d" if "event_group_id" in url else "60d" if "60d" in url else "90d" if "90d" in url else "30d"
        if not ok:
            errors.append(f"{label}: {err}")
            continue
        rows = _parse_stats_table(html, player)
        if rows:
            all_rows[label] = rows
    return {"rows_by_timespan": all_rows, "errors": errors}


def _match_anchor_texts(html: str, team_hint: str = "", limit: int = 20) -> List[str]:
    soup = BeautifulSoup(html, "html.parser")
    out: List[str] = []
    for a in soup.find_all("a", href=re.compile(r"^/\d+/")):
        text = _clean(a.get_text(" "), 360)
        if len(text) < 20:
            continue
        if not re.search(r"\d{4}/\d{2}/\d{2}|\b\d+\s*:\s*\d+\b|\b[A-Z0-9.]{2,5}\s*-\s*[A-Z0-9.]{2,5}\b", text):
            continue
        if team_hint and team_hint.upper() not in text.upper():
            # 允许全称命中。
            if team_hint.lower() not in text.lower():
                continue
        text = re.sub(r"\b(VODs|Youtube|Twitch|YT|TTV|Unavailable|Stats|Overview|Match History)\b", "", text, flags=re.I)
        out.append(_clean(text, 340))
        if len(out) >= limit:
            break
    return _dedupe(out)


def _parse_matches(html: str, limit: int = 14, team_hint: str = "") -> List[str]:
    anchor_matches = _match_anchor_texts(html, team_hint=team_hint, limit=limit)
    if anchor_matches:
        return anchor_matches[:limit]
    lines = _soup_lines(html)
    matches: List[str] = []
    for idx, line in enumerate(lines):
        if re.search(r"\d{4}/\d{2}/\d{2}", line):
            start = max(0, idx - 10)
            end = min(len(lines), idx + 6)
            block = " ".join(lines[start:end])
            block = re.sub(r"\b(VODs|Youtube|Twitch|YT|TTV|Unavailable|Stats|Overview|Match History)\b", "", block, flags=re.I)
            block = _clean(block, 340)
            if block and (not team_hint or team_hint.upper() in block.upper() or team_hint.lower() in block.lower()):
                matches.append(block)
        if len(matches) >= limit:
            break
    return _dedupe(matches)[:limit]


def _parse_team_profile(html: str, team_tag: str = "") -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    lines = _soup_lines(html)
    name = ""
    tag = team_tag
    country = ""
    h1 = soup.find("h1")
    if h1:
        name = _clean(h1.get_text(" ")).lstrip("# ")
    for idx, line in enumerate(lines[:80]):
        if line.startswith("# ") and not name:
            name = line.lstrip("# ").strip()
        if name and not tag and idx + 1 < len(lines):
            nxt = lines[idx + 1]
            if re.fullmatch(r"[A-Z0-9.]{2,6}", nxt):
                tag = nxt
        if not country and line in {"Singapore", "China", "South Korea", "Japan", "Indonesia", "United States", "Canada", "Brazil", "Turkey", "France", "Thailand", "India", "Philippines", "Russia"}:
            country = line
    roster: List[str] = []
    if "Current Roster" in lines:
        start = lines.index("Current Roster")
        end = len(lines)
        for marker in ["staff", "Rating history", "Related News", "Latest News"]:
            if marker in lines[start + 1:]:
                end = min(end, start + 1 + lines[start + 1:].index(marker))
        section = lines[start:end]
        player_mode = False
        for line in section:
            low = line.lower()
            if low == "players":
                player_mode = True
                continue
            if low == "staff":
                break
            if player_mode and not re.search(r"current roster|players|staff", low):
                if len(line) <= 80 and not re.fullmatch(r"[A-Z0-9#]+", line):
                    roster.append(line)
    recent = _parse_matches(html, limit=8, team_hint=team_tag or tag or name)
    upcoming: List[str] = []
    for a in soup.find_all("a", href=re.compile(r"^/\d+/")):
        text = _clean(a.get_text(" "), 320)
        if " - " in text and not re.search(r"\d+\s*:\s*\d+", text) and re.search(r"\d{4}/\d{2}/\d{2}|\d+h|\dd", text):
            if (team_tag and team_tag.upper() in text.upper()) or (name and name.lower() in text.lower()):
                upcoming.append(text)
    rating = ""
    record = ""
    for i, line in enumerate(lines):
        if line == "Rating" and i + 1 < len(lines) and re.fullmatch(r"\d{3,5}", lines[i + 1]):
            rating = lines[i + 1]
        if line == "Record" and i + 1 < len(lines):
            record = lines[i + 1]
    return {
        "team_name": name,
        "team_tag": tag,
        "country": country,
        "roster": _dedupe(roster)[:8],
        "upcoming": _dedupe(upcoming)[:5],
        "recent_matches": recent,
        "rating": rating,
        "record": record,
    }


def _parse_team_stats(html: str) -> Dict[str, Any]:
    rows = _parse_generic_tables(html)
    return {"rows": rows[:10]}


def _parse_match_result_for_team(match_text: str, team_tag: str, team_name: str = "") -> str:
    if not match_text:
        return "unknown"
    m = re.search(r"\b(\d+)\s*:\s*(\d+)\b", match_text)
    if not m:
        return "upcoming" if " - " in match_text else "unknown"
    left_score, right_score = int(m.group(1)), int(m.group(2))
    before = match_text[:m.start()]
    after = match_text[m.end():]
    aliases = [x for x in [team_tag, team_name] if x]
    is_left = any(re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(a)}(?![A-Za-z0-9_.-])", before[-120:], re.I) for a in aliases)
    is_right = any(re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(a)}(?![A-Za-z0-9_.-])", after[:120], re.I) for a in aliases)
    if is_left and left_score > right_score:
        return "win"
    if is_left and left_score < right_score:
        return "loss"
    if is_right and right_score > left_score:
        return "win"
    if is_right and right_score < left_score:
        return "loss"
    return "unknown"


def _team_form(matches: List[str], team_tag: str, team_name: str = "") -> Dict[str, Any]:
    results = [_parse_match_result_for_team(m, team_tag, team_name) for m in matches]
    counted = [r for r in results if r in {"win", "loss"}]
    wins = counted.count("win")
    losses = counted.count("loss")
    return {
        "wins": wins,
        "losses": losses,
        "known_results": len(counted),
        "recent_results": results[:8],
        "win_rate": round(wins / len(counted) * 100, 1) if counted else None,
    }


def _parse_event_page(html: str) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    lines = _soup_lines(html)
    title = ""
    h1 = soup.find("h1")
    if h1:
        title = _clean(h1.get_text(" ")).lstrip("# ")
    if not title:
        for line in lines[:80]:
            if line.startswith("VCT") or "Valorant" in line or "Masters" in line or "Champions" in line:
                title = line
                break
    dates = ""
    location = ""
    prize = ""
    for i, line in enumerate(lines):
        if line == "Dates" and i + 1 < len(lines):
            dates = lines[i + 1]
        if line == "Location" and i + 1 < len(lines):
            location = lines[i + 1]
        if line == "Prize" and i + 1 < len(lines):
            prize = lines[i + 1]
    bracket: List[str] = []
    for line in lines:
        if re.search(r"\b[A-Z0-9][A-Za-z0-9 .'-]{1,30}\s+\d+\s+[A-Z0-9][A-Za-z0-9 .'-]{1,30}\s+\d+\b", line) or re.search(r"\b[A-Z0-9][A-Za-z0-9 .'-]{1,30}\s+-\s+[A-Z0-9][A-Za-z0-9 .'-]{1,30}\s+-\b", line):
            if len(line) < 220:
                bracket.append(line)
    # Prize Distribution / standings 区域通常是按行显示，直接保留有名次/分数/队伍的行。
    standings: List[str] = []
    if "Prize Distribution" in lines:
        start = lines.index("Prize Distribution")
        section = lines[start:start + 90]
        buf: List[str] = []
        for line in section:
            if line in {"Place", "Prize", "Team", "Points", "Note"}:
                continue
            if re.search(r"\d\^\{(?:st|nd|rd|th)\}|\+\d+|Masters|Champions|Esports World Cup|[A-Z][A-Za-z .'-]{2,}", line):
                buf.append(line)
        # 合并成较短片段，避免碎行太多。
        for i in range(0, len(buf), 4):
            chunk = _clean(" ".join(buf[i:i + 4]), 260)
            if chunk:
                standings.append(chunk)
    related_news: List[str] = []
    if "Related News" in lines:
        start = lines.index("Related News")
        related_news = [x for x in lines[start + 1:start + 12] if re.search(r"20\d{2}/\d{2}/\d{2}|\d{4}", x)]
    return {
        "title": title,
        "dates": dates,
        "location": location,
        "prize": prize,
        "bracket": _dedupe(bracket)[:12],
        "standings": _dedupe(standings)[:12],
        "related_news": _dedupe(related_news)[:8],
    }


def _stats_lines(evidence: Dict[str, Any]) -> List[str]:
    lines: List[str] = []
    rows_by = (evidence.get("stats_rows") or {}).get("rows_by_timespan") or {}
    for span, rows in rows_by.items():
        for row in rows[:2]:
            keys = ["Player", "Rnd", "R2.0", "ACS", "K:D", "KAST", "ADR", "KPR", "APR", "FKPR", "FDPR", "HS%", "K", "D", "A", "FK", "FD"]
            values = [f"{k}={row.get(k)}" for k in keys if row.get(k)]
            if values:
                lines.append(f"VLR Stats {span}: " + ", ".join(values))
    profile_by = (evidence.get("profile_timespans") or {}).get("profile_stats_by_timespan") or {}
    for span, rows in profile_by.items():
        for row in rows[:2]:
            if row.get("raw"):
                lines.append(f"Profile {span}: {row.get('raw')}")
            else:
                keys = ["Use", "RND", "Rating 2.0", "ACS", "K:D", "ADR", "KAST", "KPR", "APR", "FKPR", "FDPR", "K", "D", "A", "FK", "FD"]
                values = [f"{k}={row.get(k)}" for k in keys if row.get(k)]
                if values:
                    lines.append(f"Profile {span}: " + ", ".join(values))
    return lines


def _answer_player(question: str, player: str, team: str, evidence: Dict[str, Any]) -> str:
    profile = evidence.get("profile") or {}
    resolve = evidence.get("resolve") or {}
    matches = evidence.get("matches") or []
    stats = _stats_lines(evidence)
    errors = []
    errors.extend((evidence.get("stats_rows") or {}).get("errors") or [])
    errors.extend((evidence.get("profile_timespans") or {}).get("errors") or [])

    who = player or profile.get("player_name") or "未确认选手"
    title = f"结论：我按 VLR.gg 查询 {team + ' ' if team else ''}{who} 的选手数据。"
    if not stats and not matches:
        title += "这次没有稳定抓到完整指标或比赛记录，不能给出强判断。"
    elif stats and matches:
        title += "抓到了部分关键指标和近期比赛，可以做基础状态判断。"
    elif stats:
        title += "抓到了关键指标，但近期比赛记录不完整。"
    else:
        title += "抓到了近期比赛记录，但 VLR Stats 关键指标不完整。"

    parts = [title]
    if resolve.get("profile_url"):
        parts.append(f"资料页：{resolve.get('profile_url')}")
    if profile.get("player_name") or profile.get("real_name") or profile.get("aliases"):
        parts.append("身份信息：" + "；".join([
            x for x in [
                f"VLR 名称 {profile.get('player_name')}" if profile.get("player_name") else "",
                f"真实名/备注 {profile.get('real_name')}" if profile.get("real_name") else "",
                f"别名 {profile.get('aliases')}" if profile.get("aliases") else "",
            ] if x
        ]))
    if stats:
        parts.append("关键数据：\n" + "\n".join([f"- {x}" for x in stats[:10]]))
    else:
        parts.append("关键数据：没有稳定匹配到该选手在 VLR Stats / profile timespan 里的指标行，所以不能编造 R2.0、ACS、K:D、KAST、ADR 等数值。")
    if matches:
        parts.append("近期比赛：\n" + "\n".join([f"- {x}" for x in matches[:8]]))
    else:
        parts.append("近期比赛：没有稳定解析到最近比赛列表。")
    if errors:
        parts.append("抓取限制：" + "；".join(errors[:4]))
    parts.append("判断方式：优先看 R2.0/ACS/ADR/K:D/KAST/KPR，再结合近期比赛对手强度和胜负；如果要更准，可以指定最近 30 天、具体赛事或某几场比赛。")
    return "\n\n".join(parts)


def _answer_team(question: str, team: str, team_name: str, evidence: Dict[str, Any]) -> str:
    resolve = evidence.get("resolve") or {}
    profile = evidence.get("team_profile") or {}
    matches = profile.get("recent_matches") or evidence.get("matches") or []
    form = evidence.get("form") or {}
    tag = profile.get("team_tag") or team
    name = profile.get("team_name") or team_name or team or "未确认队伍"

    if form.get("known_results"):
        wr = form.get("win_rate")
        if form.get("wins", 0) >= max(1, form.get("losses", 0) + 2):
            verdict = "近期状态偏好"
        elif form.get("losses", 0) >= max(1, form.get("wins", 0) + 2):
            verdict = "近期状态偏差"
        else:
            verdict = "近期有起伏"
        title = f"结论：{name}（{tag}）{verdict}。已解析最近 {form.get('known_results')} 场可判断胜负的比赛，约 {form.get('wins')} 胜 {form.get('losses')} 负，胜率约 {wr}% 。"
    else:
        title = f"结论：我识别为队伍问题，按 VLR.gg 查询 {name}（{tag}）最近比赛和队伍页；但胜负字段没有全部稳定解析，判断需要保守。"

    parts = [title]
    if resolve.get("profile_url"):
        parts.append(f"队伍页：{resolve.get('profile_url')}")
    if resolve.get("matches_url"):
        parts.append(f"比赛页：{resolve.get('matches_url')}")
    facts = []
    if profile.get("country"):
        facts.append(f"地区/国家：{profile.get('country')}")
    if profile.get("rating"):
        facts.append(f"VLR Rating：{profile.get('rating')}")
    if profile.get("record"):
        facts.append(f"历史 Record：{profile.get('record')}")
    if facts:
        parts.append("基础信息：" + "；".join(facts))
    if profile.get("roster"):
        parts.append("当前阵容：\n" + "\n".join([f"- {x}" for x in profile.get("roster", [])[:8]]))
    if profile.get("upcoming"):
        parts.append("接下来比赛：\n" + "\n".join([f"- {x}" for x in profile.get("upcoming", [])[:5]]))
    if matches:
        parts.append("近期比赛：\n" + "\n".join([f"- {x}" for x in matches[:8]]))
    else:
        parts.append("近期比赛：没有稳定解析到最近比赛列表。")
    if evidence.get("team_stats", {}).get("rows"):
        rows = evidence["team_stats"]["rows"][:5]
        parts.append("队伍统计页摘要：\n" + "\n".join(["- " + ", ".join([f"{k}={v}" for k, v in row.items() if k != "profile_url" and v][:8]) for row in rows]))
    parts.append("判断方式：队伍状态优先看最近 5-8 场胜负、对手强度、是否在季后赛/淘汰赛、地图比分差距；VLR 队伍页不一定直接给出所有高级团队指标，所以没有解析到的数值不会编造。")
    return "\n\n".join(parts)


def _answer_event(question: str, evidence: Dict[str, Any]) -> str:
    resolve = evidence.get("resolve") or {}
    event = evidence.get("event") or {}
    title = event.get("title") or "未确认赛事"
    parts = [f"结论：我按 VLR.gg 赛事页查询“{title}”。如果你问的是积分/排名，我会优先看 Prize Distribution / Standings / Bracket 区域；如果页面未完整展示最终名次，则只给出已抓到的赛程与阶段信息。"]
    if resolve.get("event_url"):
        parts.append(f"赛事页：{resolve.get('event_url')}")
    base = []
    if event.get("dates"):
        base.append(f"日期：{event.get('dates')}")
    if event.get("location"):
        base.append(f"地点：{event.get('location')}")
    if event.get("prize"):
        base.append(f"奖金/奖池：{event.get('prize')}")
    if base:
        parts.append("赛事信息：" + "；".join(base))
    if event.get("standings"):
        parts.append("积分/名次相关：\n" + "\n".join([f"- {x}" for x in event.get("standings", [])[:10]]))
    else:
        parts.append("积分/名次相关：没有稳定解析到完整积分表/名次表。")
    if event.get("bracket"):
        parts.append("赛程/淘汰赛节点：\n" + "\n".join([f"- {x}" for x in event.get("bracket", [])[:10]]))
    if event.get("related_news"):
        parts.append("相关新闻：\n" + "\n".join([f"- {x}" for x in event.get("related_news", [])[:6]]))
    parts.append("数据局限：VLR 页面结构会变化，且部分正在进行中的赛事会显示 TBD；没有抓到的积分或名次我不会补猜。")
    return "\n\n".join(parts)


def _llm_summarize(question: str, entities: Dict[str, Any], evidence: Dict[str, Any], answer_seed: str, context: Dict[str, Any]) -> str:
    llm_config = context.get("llm_config") or ((context.get("config") or {}).get("llm") or {})
    if not isinstance(llm_config, dict) or not llm_config:
        return answer_seed
    try:
        from app.clients.llm import chat_with_llm
        qtype = entities.get("query_type") or "unknown"
        stats_text = "\n".join(_stats_lines(evidence)[:14]) or "未抓到稳定关键指标"
        match_text = "\n".join([f"- {x}" for x in ((evidence.get("matches") or []) or (evidence.get("team_profile") or {}).get("recent_matches") or [])[:10]]) or "未抓到稳定近期比赛"
        prompt = f"""你是无畏契约电竞数据分析助手。只能基于下面 VLR.gg 抓取证据回答，不要编造没有的数据。

用户问题：{question}
查询类型：{qtype}
识别实体：{entities}

关键指标证据：
{stats_text}

近期比赛证据：
{match_text}

确定性草稿：
{answer_seed}

请用中文润色输出，要求：
1. 结论先行；
2. 保留所有已抓到的关键数值和链接；
3. 没抓到的数据必须明确说没有稳定解析到，不要补猜；
4. 不要超过 900 字。"""
        return chat_with_llm(
            [{"role": "user", "content": prompt}],
            llm_config,
            temperature=0.2,
            max_tokens=900,
            timeout=min(int(llm_config.get("request_timeout", 45) or 45), 45),
        ).strip() or answer_seed
    except Exception:
        return answer_seed


def _log_event_safe(config: Dict[str, Any], name: str, payload: Dict[str, Any]) -> None:
    try:
        from app.utils.logging import log_event
        log_event("skills", name, payload, config)
    except Exception:
        pass


def _log_exception_safe(config: Dict[str, Any], name: str, exc: Exception, extra: Dict[str, Any]) -> None:
    try:
        from app.utils.logging import log_exception
        log_exception("skills", name, exc, config=config, extra=extra)
    except Exception:
        pass


def _run_player(question: str, entities: Dict[str, Any], vc: Dict[str, Any], context: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    player = entities.get("player") or ""
    team = entities.get("team") or ""
    if not player:
        answer = "我识别到这是无畏契约/VLR 选手数据问题，但没有识别到具体选手名。请补充选手 ID，例如“PRX something 最近 60 天 ADR 为什么下降”。"
        return answer, {"extracted": entities, "video_context": vc}
    resolve = _resolve_player(player, team, entities.get("known_player_url") or "", vc, context)
    profile: Dict[str, Any] = {}
    matches: List[str] = []
    if resolve.get("profile_url"):
        ok, html, err = _fetch(resolve["profile_url"], timeout=12)
        if ok:
            profile = _parse_profile(html)
        else:
            profile = {"error": err}
    if resolve.get("matches_url"):
        ok, html, _err = _fetch(resolve["matches_url"], timeout=12)
        if ok:
            matches = _parse_matches(html, limit=14, team_hint=team)
    evidence = {
        "resolve": resolve,
        "profile": profile,
        "matches": matches,
        "profile_timespans": _fetch_profile_timespans(resolve.get("profile_url") or ""),
        "stats_rows": _fetch_stats_rows(player),
        "extracted": entities,
        "video_context": {k: vc.get(k) for k in ["page_title", "title", "url", "source", "summary_hint"] if vc.get(k)},
    }
    return _answer_player(question, player, team, evidence), evidence


def _run_team(question: str, entities: Dict[str, Any], context: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    team = entities.get("team") or ""
    team_name = entities.get("team_name") or team
    if not team and not team_name:
        answer = "我识别到这是无畏契约/VLR 队伍问题，但没有识别到队伍名。请补充队伍缩写或全称，例如“PRX 最近状态怎么样”或“EDG 最近比赛数据”。"
        return answer, {"extracted": entities}
    resolve = _resolve_team(team, team_name, entities.get("known_team_url") or "", context)
    profile: Dict[str, Any] = {}
    matches: List[str] = []
    team_stats: Dict[str, Any] = {}
    errors: List[str] = []
    if resolve.get("profile_url"):
        ok, html, err = _fetch(resolve["profile_url"], timeout=12)
        if ok:
            profile = _parse_team_profile(html, team_tag=team)
            matches = profile.get("recent_matches") or []
        else:
            errors.append(f"team profile: {err}")
    if resolve.get("matches_url") and len(matches) < 5:
        ok, html, err = _fetch(resolve["matches_url"], timeout=12)
        if ok:
            more = _parse_matches(html, limit=14, team_hint=team or team_name)
            matches = _dedupe(list(matches) + more)[:14]
        else:
            errors.append(f"team matches: {err}")
    if resolve.get("stats_url"):
        ok, html, err = _fetch(resolve["stats_url"], timeout=12)
        if ok:
            team_stats = _parse_team_stats(html)
        else:
            errors.append(f"team stats: {err}")
    if matches:
        profile["recent_matches"] = matches
    form = _team_form(matches, profile.get("team_tag") or team, profile.get("team_name") or team_name)
    evidence = {"resolve": resolve, "team_profile": profile, "matches": matches, "form": form, "team_stats": team_stats, "errors": errors, "extracted": entities}
    return _answer_team(question, team, team_name, evidence), evidence


def _run_event(question: str, entities: Dict[str, Any], context: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    resolve = _resolve_event(question, context)
    event: Dict[str, Any] = {}
    errors: List[str] = []
    if resolve.get("event_url"):
        ok, html, err = _fetch(resolve["event_url"], timeout=12)
        if ok:
            event = _parse_event_page(html)
        else:
            errors.append(f"event page: {err}")
    evidence = {"resolve": resolve, "event": event, "errors": errors, "extracted": entities}
    return _answer_event(question, evidence), evidence


def run(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = context.get("config") or {}
    question = str((args or {}).get("question") or context.get("user_text") or "").strip()
    vc = _get_video_context(config)

    if not _detect_valorant(question, vc):
        return {
            "ok": False,
            "tool": "skill_python",
            "source": "valorant_vlr",
            "error": "not_valorant_context",
            "answer": "这条问题没有明确识别为无畏契约/VALORANT。非无畏契约数据请先确认游戏名，我会再去找对应游戏的数据站点。",
            "summary": "未识别为无畏契约上下文。",
        }

    entities = _extract_entities(question, vc)
    tool_context = {"config": config, "llm_config": context.get("llm_config") or {}}
    try:
        qtype = entities.get("query_type") or "unknown"
        if qtype == "player":
            seed, evidence = _run_player(question, entities, vc, tool_context)
        elif qtype == "event":
            seed, evidence = _run_event(question, entities, tool_context)
        else:
            seed, evidence = _run_team(question, entities, tool_context)
        answer = _llm_summarize(question, entities, evidence, seed, context)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        _log_event_safe(config, "valorant_vlr_analysis_finished", {
            "query_type": qtype,
            "player": entities.get("player"),
            "team": entities.get("team"),
            "elapsed_ms": elapsed_ms,
        })
        return {
            "ok": True,
            "tool": "skill_python",
            "source": "valorant_vlr",
            "query_type": qtype,
            "answer": answer,
            "summary": answer[:500],
            "evidence": evidence,
            "entities": entities,
            "elapsed_ms": elapsed_ms,
        }
    except Exception as exc:
        _log_exception_safe(config, "valorant_vlr_analysis_failed", exc, {"entities": entities})
        return {
            "ok": False,
            "tool": "skill_python",
            "source": "valorant_vlr",
            "error": str(exc),
            "answer": f"我尝试用 VLR.gg 查询无畏契约数据，但抓取或解析失败：{exc}",
            "summary": "VLR 深度数据分析失败。",
            "entities": entities,
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
