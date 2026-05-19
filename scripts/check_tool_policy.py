from __future__ import annotations

"""Check effective tool policies and YAML override precedence.

Examples:
  python scripts/check_tool_policy.py
  python scripts/check_tool_policy.py --tool search
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import load_config  # noqa: E402
from app.tools.defaults import build_default_registry  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--tool", default="", help="show one tool only")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    config = load_config(args.config)
    registry = build_default_registry()
    rows = []
    for name in sorted(registry._tools.keys()):
        if args.tool and name != args.tool:
            continue
        tool = registry.get(name)
        policy = registry._tool_policy(tool, {"config": config, "user_text": "policy-check"})
        rows.append({
            "tool": name,
            "group": getattr(tool, "group", "general"),
            "tool_default_timeout": getattr(tool, "timeout_seconds", None),
            "effective_timeout": policy.get("timeout_seconds"),
            "effective_retries": policy.get("max_retries"),
            "result_max_chars": policy.get("result_max_chars"),
            "enabled": policy.get("enabled"),
            "risk_level": policy.get("risk_level"),
            "timeout_source": (policy.get("policy_sources") or {}).get("timeout_seconds"),
        })

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print("tool                           group          default  effective  source")
        print("-" * 82)
        for r in rows:
            print(f"{r['tool']:<30} {r['group']:<14} {str(r['tool_default_timeout']):>7} {str(r['effective_timeout']):>10}  {r['timeout_source']}")

    if args.tool == "search" or not args.tool:
        search = next((r for r in rows if r["tool"] == "search"), None)
        if search and int(search["effective_timeout"] or 0) < 180:
            print("[FAIL] search effective timeout is too low; expected >= 180")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
