from __future__ import annotations

import asyncio
import platform
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

from app.runtime.state import get_location, set_location
from app.utils.logging import log_event


def _now_ts() -> float:
    return time.time()


def _iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _env(config: Dict[str, Any]) -> Dict[str, Any]:
    return config.get("environment", {}) or {}


def _location_cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    env = _env(config)
    providers = env.get("location_providers") or ["browser", "windows", "ip", "cache"]
    if isinstance(providers, str):
        providers = [x.strip() for x in providers.split(",") if x.strip()]
    return {
        "providers": providers,
        "geo_url": env.get("geo_url", "https://ipapi.co/json/"),
        "ip_geo_urls": env.get("ip_geo_urls") or [
            "https://ipapi.co/json/",
            "http://ip-api.com/json/?fields=status,message,continent,country,countryCode,region,regionName,city,lat,lon,timezone,query",
            "https://ipwho.is/",
            "https://ipinfo.io/json",
        ],
        "request_timeout": int(env.get("request_timeout", 10)),
        "ttl_minutes": int(env.get("location_ttl_minutes", 30)),
        "verify_ip_change": bool(env.get("location_verify_ip_change", True)),
        "refresh_on_local_query": bool(env.get("location_refresh_on_local_query", True)),
        "enable_windows_location": bool(env.get("enable_windows_location", True)),
        "enable_browser_location": bool(env.get("enable_browser_location", True)),
        "reverse_geocode": bool(env.get("reverse_geocode", True)),
        "manual_location": env.get("default_location") or env.get("manual_location") or {},
    }


def _normalize_location(raw: Dict[str, Any], *, source: str, provider: str = "") -> Dict[str, Any]:
    raw = raw or {}
    city = raw.get("city") or raw.get("city_name") or raw.get("locality") or ""
    region = raw.get("region") or raw.get("regionName") or raw.get("region_name") or raw.get("admin1") or raw.get("principalSubdivision") or ""
    country = raw.get("country_name") or raw.get("country") or raw.get("countryName") or ""
    country_code = raw.get("country_code") or raw.get("countryCode") or raw.get("country_code2") or ""
    lat = raw.get("latitude", raw.get("lat"))
    lon = raw.get("longitude", raw.get("lon", raw.get("lng")))
    ip = raw.get("ip") or raw.get("query") or ""
    timezone_name = raw.get("timezone") or raw.get("time_zone") or ""
    accuracy = raw.get("accuracy_m") or raw.get("accuracy") or raw.get("accuracyMeters")
    try:
        lat = float(lat) if lat not in [None, ""] else None
    except Exception:
        lat = None
    try:
        lon = float(lon) if lon not in [None, ""] else None
    except Exception:
        lon = None
    cfg_ttl = int(raw.get("ttl_minutes") or 0) if str(raw.get("ttl_minutes") or "").isdigit() else None
    content = {
        "ip": ip,
        "city": city,
        "region": region,
        "country_name": country,
        "country_code": country_code,
        "latitude": lat,
        "longitude": lon,
        "timezone": timezone_name,
        "accuracy_m": accuracy,
        "source": source,
        "provider": provider or source,
        "updated_at": _iso_now(),
        "updated_ts": _now_ts(),
    }
    if cfg_ttl:
        content["ttl_minutes"] = cfg_ttl
    # 保留原始结果摘要，便于调试，但避免写入过大对象。
    preview = {k: raw.get(k) for k in list(raw.keys())[:16]}
    content["raw_preview"] = preview
    return content


def _merge_reverse(loc: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
    cfg = _location_cfg(config)
    if not cfg.get("reverse_geocode"):
        return loc
    lat, lon = loc.get("latitude"), loc.get("longitude")
    if lat in [None, ""] or lon in [None, ""]:
        return loc
    # 如果已有城市，就不强制反查，避免把浏览器/Windows 的坐标反查成不熟悉的行政区。
    if loc.get("city") and loc.get("country_name"):
        return loc
    timeout = cfg["request_timeout"]
    providers = [
        ("bigdatacloud", "https://api.bigdatacloud.net/data/reverse-geocode-client"),
        ("nominatim", "https://nominatim.openstreetmap.org/reverse"),
    ]
    for name, url in providers:
        try:
            if name == "bigdatacloud":
                resp = requests.get(
                    url,
                    params={"latitude": lat, "longitude": lon, "localityLanguage": "zh"},
                    timeout=timeout,
                    headers={"User-Agent": "gpt-sovits-agent/1.0"},
                )
                resp.raise_for_status()
                data = resp.json() or {}
                loc["city"] = loc.get("city") or data.get("city") or data.get("locality") or data.get("localityInfo", {}).get("administrative", [{}])[0].get("name", "")
                loc["region"] = loc.get("region") or data.get("principalSubdivision") or ""
                loc["country_name"] = loc.get("country_name") or data.get("countryName") or ""
                loc["country_code"] = loc.get("country_code") or data.get("countryCode") or ""
            else:
                resp = requests.get(
                    url,
                    params={"format": "jsonv2", "lat": lat, "lon": lon, "zoom": 10, "accept-language": "zh-CN"},
                    timeout=timeout,
                    headers={"User-Agent": "gpt-sovits-agent/1.0"},
                )
                resp.raise_for_status()
                data = resp.json() or {}
                addr = data.get("address") or {}
                loc["city"] = loc.get("city") or addr.get("city") or addr.get("town") or addr.get("county") or addr.get("state_district") or ""
                loc["region"] = loc.get("region") or addr.get("state") or addr.get("province") or ""
                loc["country_name"] = loc.get("country_name") or addr.get("country") or ""
                loc["country_code"] = loc.get("country_code") or str(addr.get("country_code") or "").upper()
            loc["reverse_provider"] = name
            return loc
        except Exception as exc:
            log_event("agent", "reverse_geocode_failed", {"provider": name, "error": str(exc)}, config)
    return loc


def is_location_expired(config: Dict[str, Any], location: Dict[str, Any] | None = None) -> bool:
    loc = location or get_location(config)
    if not loc:
        return True
    cfg = _location_cfg(config)
    ttl_seconds = max(1, int(loc.get("ttl_minutes") or cfg["ttl_minutes"])) * 60
    updated_ts = loc.get("updated_ts")
    if updated_ts is None:
        return True
    try:
        return (_now_ts() - float(updated_ts)) > ttl_seconds
    except Exception:
        return True


def get_cached_location(config: Dict[str, Any], *, allow_expired: bool = False) -> Tuple[Dict[str, Any], str]:
    loc = get_location(config)
    if not loc:
        return {}, "missing"
    if allow_expired or not is_location_expired(config, loc):
        return loc, "cached" if not is_location_expired(config, loc) else "cached_expired"
    return {}, "expired"


def set_browser_location(
    config: Dict[str, Any],
    latitude: float,
    longitude: float,
    accuracy_m: float | None = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cfg = _location_cfg(config)
    raw = dict(extra or {})
    raw.update({"latitude": latitude, "longitude": longitude, "accuracy_m": accuracy_m, "ttl_minutes": cfg["ttl_minutes"]})
    loc = _normalize_location(raw, source="browser", provider="browser_geolocation")
    loc = _merge_reverse(loc, config)
    set_location(config, loc)
    log_event("agent", "location_browser_set", {"location": loc}, config)
    return loc


def set_manual_location(config: Dict[str, Any], location: Dict[str, Any]) -> Dict[str, Any]:
    cfg = _location_cfg(config)
    raw = dict(location or {})
    raw.setdefault("ttl_minutes", cfg["ttl_minutes"])
    loc = _normalize_location(raw, source="manual", provider="manual")
    set_location(config, loc)
    log_event("agent", "location_manual_set", {"location": loc}, config)
    return loc


def _fetch_browser_cached(config: Dict[str, Any]) -> Dict[str, Any]:
    if not _location_cfg(config)["enable_browser_location"]:
        raise RuntimeError("browser geolocation disabled")
    loc = get_location(config)
    if loc and loc.get("source") == "browser" and not is_location_expired(config, loc):
        return loc
    raise RuntimeError("没有可用的浏览器定位缓存。请在 WebUI 的 Runtime State 页面点击“浏览器定位”。")


async def _windows_coordinates_async() -> Tuple[float, float, Any]:
    import winsdk.windows.devices.geolocation as wdg  # type: ignore
    locator = wdg.Geolocator()
    pos = await locator.get_geoposition_async()
    coord = pos.coordinate
    point = getattr(coord, "point", None)
    position = getattr(point, "position", None)
    lat = getattr(position, "latitude", None) or getattr(coord, "latitude", None)
    lon = getattr(position, "longitude", None) or getattr(coord, "longitude", None)
    accuracy = getattr(coord, "accuracy", None)
    return float(lat), float(lon), accuracy


def _fetch_windows_location(config: Dict[str, Any]) -> Dict[str, Any]:
    cfg = _location_cfg(config)
    if not cfg["enable_windows_location"]:
        raise RuntimeError("Windows 位置服务未启用。")
    if platform.system().lower() != "windows":
        raise RuntimeError("当前不是 Windows 系统。")
    try:
        lat, lon, accuracy = asyncio.run(_windows_coordinates_async())
    except RuntimeError:
        # 若已有事件循环，换一个临时 loop。
        loop = asyncio.new_event_loop()
        try:
            lat, lon, accuracy = loop.run_until_complete(_windows_coordinates_async())
        finally:
            loop.close()
    raw = {"latitude": lat, "longitude": lon, "accuracy_m": accuracy, "ttl_minutes": cfg["ttl_minutes"]}
    loc = _normalize_location(raw, source="windows", provider="windows_location_service")
    loc = _merge_reverse(loc, config)
    return loc


def _normalize_ip_provider_data(data: Dict[str, Any], url: str) -> Dict[str, Any]:
    data = data or {}
    # ip-api.com
    if "status" in data and data.get("status") == "fail":
        raise RuntimeError(data.get("message") or "ip-api failed")
    # ipwho.is returns success=False on failure
    if "success" in data and data.get("success") is False:
        raise RuntimeError(data.get("message") or "ipwho.is failed")
    raw = dict(data)
    if "loc" in raw and isinstance(raw.get("loc"), str) and "," in raw["loc"]:
        try:
            lat, lon = raw["loc"].split(",", 1)
            raw.setdefault("latitude", lat)
            raw.setdefault("longitude", lon)
        except Exception:
            pass
    if "lat" in raw:
        raw.setdefault("latitude", raw.get("lat"))
    if "lon" in raw:
        raw.setdefault("longitude", raw.get("lon"))
    if "query" in raw:
        raw.setdefault("ip", raw.get("query"))
    if "regionName" in raw:
        raw.setdefault("region", raw.get("regionName"))
    if "country" in raw and "country_name" not in raw:
        raw.setdefault("country_name", raw.get("country"))
    return _normalize_location(raw, source="ip", provider=url)


def _fetch_ip_location(config: Dict[str, Any]) -> Dict[str, Any]:
    cfg = _location_cfg(config)
    errors: List[str] = []
    urls = cfg["ip_geo_urls"] or [cfg["geo_url"]]
    for url in urls:
        try:
            resp = requests.get(url, timeout=cfg["request_timeout"], headers={"User-Agent": "gpt-sovits-agent/1.0"})
            resp.raise_for_status()
            data = resp.json()
            loc = _normalize_ip_provider_data(data, str(url))
            loc.setdefault("ttl_minutes", cfg["ttl_minutes"])
            return loc
        except Exception as exc:
            errors.append(f"{url}: {exc}")
            log_event("agent", "ip_location_provider_failed", {"provider": str(url), "error": str(exc)}, config)
    raise RuntimeError("IP 定位全部失败：" + " | ".join(errors[-3:]))


def _fetch_manual_location(config: Dict[str, Any]) -> Dict[str, Any]:
    manual = _location_cfg(config).get("manual_location") or {}
    if not isinstance(manual, dict) or not any(manual.get(k) for k in ["city", "region", "country_name", "latitude", "longitude"]):
        raise RuntimeError("没有配置 environment.default_location / manual_location。")
    return _normalize_location(manual, source="manual", provider="config_default_location")


def _try_provider(config: Dict[str, Any], provider: str) -> Dict[str, Any]:
    provider = str(provider or "").lower()
    if provider == "browser":
        return _fetch_browser_cached(config)
    if provider == "windows":
        return _fetch_windows_location(config)
    if provider == "ip":
        return _fetch_ip_location(config)
    if provider == "manual":
        return _fetch_manual_location(config)
    if provider == "cache":
        cached, state = get_cached_location(config, allow_expired=True)
        if cached:
            cached = dict(cached)
            cached["cache_state"] = state
            return cached
        raise RuntimeError("没有缓存位置。")
    raise RuntimeError(f"未知定位 provider：{provider}")


def refresh_location(config: Dict[str, Any], reason: str = "manual", *, providers: Optional[List[str]] = None) -> Dict[str, Any]:
    cfg = _location_cfg(config)
    order = providers or cfg["providers"]
    errors: List[str] = []
    for provider in order:
        try:
            loc = _try_provider(config, provider)
            loc["refresh_reason"] = reason
            loc.setdefault("ttl_minutes", cfg["ttl_minutes"])
            # cache provider 返回过期缓存时不覆盖时间戳；其他 provider 更新。
            if str(provider).lower() != "cache":
                loc["updated_at"] = _iso_now()
                loc["updated_ts"] = _now_ts()
                set_location(config, loc)
            log_event("agent", "location_refreshed", {"reason": reason, "provider": provider, "location": loc}, config)
            return loc
        except Exception as exc:
            errors.append(f"{provider}: {exc}")
            log_event("agent", "location_provider_failed", {"reason": reason, "provider": provider, "error": str(exc)}, config)
    raise RuntimeError("定位失败：" + " | ".join(errors[-5:]))


def get_current_location(
    config: Dict[str, Any],
    *,
    allow_refresh: bool = True,
    verify_ip_change: bool | None = None,
    reason: str = "auto",
) -> Tuple[Dict[str, Any], str]:
    """返回统一位置上下文。

    优先使用未过期缓存；若缓存过期或缺失，则按 provider 顺序尝试：
    browser → Windows 位置服务 → IP 多源定位 → 过期缓存。
    """
    cfg = _location_cfg(config)
    if verify_ip_change is None:
        verify_ip_change = cfg["verify_ip_change"]

    cached = get_location(config)
    if cached and not is_location_expired(config, cached):
        # 对高可信来源不做 IP 校验。browser/windows/manual 不应因公网 IP 数据库漂移而被覆盖。
        source = str(cached.get("source") or "")
        if source in {"browser", "windows", "manual"}:
            return cached, f"cached_{source}"
        if verify_ip_change and allow_refresh:
            try:
                latest_ip = _fetch_ip_location(config)
                cached_ip = str(cached.get("ip") or "")
                new_ip = str(latest_ip.get("ip") or "")
                if cached_ip and new_ip and cached_ip != new_ip:
                    latest_ip["refresh_reason"] = "ip_changed"
                    set_location(config, latest_ip)
                    return latest_ip, "refreshed_ip_changed"
            except Exception as exc:
                log_event("agent", "location_ip_verify_failed", {"error": str(exc)}, config)
                return cached, "cached_verify_failed"
        return cached, "cached"

    if not allow_refresh:
        return cached or {}, "cached_expired" if cached else "missing"

    loc = refresh_location(config, reason=reason)
    return loc, f"refreshed_{loc.get('source') or 'unknown'}"


def location_to_query(location: Dict[str, Any]) -> str:
    return str(location.get("city") or location.get("region") or location.get("country_name") or "").strip()


def location_display(location: Dict[str, Any]) -> str:
    parts = [location.get("city"), location.get("region"), location.get("country_name")]
    text = "，".join(str(x) for x in parts if x)
    if text:
        return text
    lat, lon = location.get("latitude"), location.get("longitude")
    if lat not in [None, ""] and lon not in [None, ""]:
        return f"纬度 {lat}，经度 {lon}"
    return "未知位置"
