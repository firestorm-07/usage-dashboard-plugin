"""Lightweight collector for the Claude Code plugin.

Reads ~/.claude data and the OAuth usage endpoint, outputs a single JSON
object on stdout. No Qt, no GUI — just the data the pane needs.
"""
import glob
import json
import math
import os
import ssl
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

CLAUDE_DIR = os.path.expanduser("~/.claude")
CACHE_DIR = os.path.expanduser("~/.cache/claude-usage")
CACHE_FILE = os.path.join(CACHE_DIR, "api-cache.json")
API_CACHE_MAX_AGE = 60  # only hit the API every 60 seconds


def _ssl_ctx():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _read_api_cache(ignore_age=False):
    try:
        if not os.path.isfile(CACHE_FILE):
            return None
        if not ignore_age:
            age = time.time() - os.path.getmtime(CACHE_FILE)
            if age > API_CACHE_MAX_AGE:
                return None
        with open(CACHE_FILE) as f:
            return json.load(f)
    except Exception:
        return None


def _write_api_cache(data):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(CACHE_FILE, "w") as f:
            json.dump(data, f)
    except Exception:
        pass


def _load_token():
    env = (os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or "").strip()
    if env:
        return env
    creds_path = os.path.join(CLAUDE_DIR, ".credentials.json")
    if os.path.isfile(creds_path):
        try:
            with open(creds_path) as f:
                creds = json.load(f)
            tok = (creds.get("claudeAiOauth", {}).get("accessToken") or "").strip()
            if tok:
                return tok
        except Exception:
            pass
    return None


def _fetch_usage(token):
    req = Request(
        "https://api.anthropic.com/api/oauth/usage",
        headers={
            "Authorization": f"Bearer {token}",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-usage-plugin",
        },
    )
    try:
        with urlopen(req, timeout=10, context=_ssl_ctx()) as resp:
            return json.loads(resp.read(65536))
    except HTTPError as e:
        if e.code == 401:
            return {"error": "credentials expired"}
        if e.code == 429:
            return {"error": "rate limited"}
        return {"error": f"HTTP {e.code}"}
    except (URLError, OSError, TimeoutError):
        return {"error": "network error"}


def _pct(v):
    try:
        f = float(v) / 100.0
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(f) or math.isinf(f):
        return 0.0
    return max(0.0, min(f, 1.0))


def _iso_epoch(v):
    if not isinstance(v, str) or not v:
        return 0
    try:
        return int(datetime.fromisoformat(v).timestamp())
    except (ValueError, TypeError):
        return 0


def _reset_label(epoch):
    if not epoch:
        return ""
    now = time.time()
    diff = epoch - now
    if diff <= 0:
        return "now"
    if diff < 3600:
        return f"{int(diff / 60)}m"
    if diff < 86400:
        h = int(diff / 3600)
        m = int((diff % 3600) / 60)
        return f"{h}h {m}m"
    d = int(diff / 86400)
    h = int((diff % 86400) / 3600)
    return f"{d}d {h}h"


MODEL_PRICING = {
    "claude-opus-4-6": {"input": 5.0, "output": 25.0},
    "claude-opus-4-7": {"input": 5.0, "output": 25.0},
    "claude-opus-4-8": {"input": 5.0, "output": 25.0},
    "claude-opus-5": {"input": 5.0, "output": 25.0},
    "claude-opus-5-5": {"input": 4.0, "output": 20.0},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0},
    "claude-sonnet-5": {"input": 2.0, "output": 10.0},
    "claude-sonnet-4-6": {"input": 3.0, "output": 15.0},
    "claude-fable-5": {"input": 10.0, "output": 50.0},
    "claude-fable-5-1": {"input": 10.0, "output": 50.0},
    "claude-fable-5-2": {"input": 10.0, "output": 50.0},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50},
    "claude-haiku-4-5": {"input": 1.0, "output": 5.0},
}
FALLBACK_PRICING = {"input": 3.0, "output": 15.0}
PER_M = 1_000_000.0

import re
_DATE_SUFFIX = re.compile(r"-\d{8}$")


def _get_pricing(model):
    p = MODEL_PRICING.get(model)
    if p:
        return p
    stripped = _DATE_SUFFIX.sub("", model)
    p = MODEL_PRICING.get(stripped)
    if p:
        return p
    for family in ("opus", "fable", "sonnet", "haiku"):
        if family in model.lower():
            for k, v in MODEL_PRICING.items():
                if family in k:
                    return v
    return FALLBACK_PRICING


def _scan_tokens():
    projects_dir = os.path.join(CLAUDE_DIR, "projects")
    if not os.path.isdir(projects_dir):
        return {}
    projects_dir = os.path.realpath(projects_dir)

    now = datetime.now(timezone.utc)
    today_str = now.strftime("%Y-%m-%d")
    week_start = now - timedelta(days=6)
    week_dates = [(week_start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]

    mtime_cutoff = time.time() - 8 * 86400
    seen = set()

    today_output = 0
    week_output = 0
    by_model = {}
    by_project = {}

    for jsonl_path in glob.glob(os.path.join(projects_dir, "*", "*.jsonl")):
        try:
            if os.path.getmtime(jsonl_path) < mtime_cutoff:
                continue
        except OSError:
            continue

        project = os.path.basename(os.path.dirname(jsonl_path))
        try:
            with open(jsonl_path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if entry.get("type") != "assistant":
                        continue
                    msg = entry.get("message", {})
                    if not isinstance(msg, dict):
                        continue
                    msg_id = msg.get("id")
                    usage = msg.get("usage", {})
                    if not isinstance(usage, dict):
                        continue
                    out_tok = usage.get("output_tokens", 0) or 0
                    in_tok = usage.get("input_tokens", 0) or 0
                    if msg_id:
                        if msg_id in seen:
                            continue
                        if out_tok or in_tok:
                            seen.add(msg_id)
                    ts = entry.get("timestamp", "")
                    is_today = isinstance(ts, str) and ts.startswith(today_str)
                    is_week = is_today or (isinstance(ts, str) and any(ts.startswith(d) for d in week_dates))
                    if not is_week:
                        continue
                    week_output += out_tok
                    model = msg.get("model", "unknown")
                    if model not in by_model:
                        by_model[model] = {"input": 0, "output": 0}
                    by_model[model]["input"] += in_tok
                    by_model[model]["output"] += out_tok
                    if is_today:
                        today_output += out_tok
                        by_project[project] = by_project.get(project, 0) + out_tok
        except OSError:
            continue

    return {
        "today_output": today_output,
        "week_output": week_output,
        "by_model": by_model,
        "by_project": by_project,
    }


def _count_messages():
    history_path = os.path.join(CLAUDE_DIR, "history.jsonl")
    if not os.path.isfile(history_path):
        return 0, 0
    now = datetime.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=6)
    today_msgs = 0
    week_msgs = 0
    try:
        with open(history_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ts_ms = entry.get("timestamp", 0)
                if ts_ms <= 0:
                    continue
                dt = datetime.fromtimestamp(ts_ms / 1000)
                if dt >= today_start:
                    today_msgs += 1
                if dt >= week_start:
                    week_msgs += 1
    except OSError:
        pass
    return today_msgs, week_msgs


def _count_active_sessions():
    sessions_dir = os.path.join(CLAUDE_DIR, "sessions")
    if not os.path.isdir(sessions_dir):
        return 0
    count = 0
    for fname in os.listdir(sessions_dir):
        if not fname.endswith(".json"):
            continue
        try:
            with open(os.path.join(sessions_dir, fname)) as f:
                sess = json.load(f)
            pid = sess.get("pid", 0)
            if pid > 0:
                os.kill(pid, 0)
                count += 1
        except (json.JSONDecodeError, OSError, ProcessLookupError):
            continue
    return count


def _detect_live():
    projects_dir = os.path.join(CLAUDE_DIR, "projects")
    if not os.path.isdir(projects_dir):
        return False, 0.0
    now = time.time()
    cutoff_mtime = now - 600
    cutoff_window = now - 300
    total_tokens = 0
    latest_ts = 0.0
    seen = set()
    for path in glob.glob(os.path.join(os.path.realpath(projects_dir), "*", "*.jsonl")):
        try:
            if os.path.getmtime(path) < cutoff_mtime:
                continue
        except OSError:
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    msg = entry.get("message", {})
                    if not isinstance(msg, dict) or msg.get("role") != "assistant":
                        continue
                    usage = msg.get("usage", {})
                    if not isinstance(usage, dict):
                        continue
                    out = usage.get("output_tokens", 0) or 0
                    if out <= 0:
                        continue
                    msg_id = msg.get("id", "")
                    if not msg_id or msg_id in seen:
                        continue
                    seen.add(msg_id)
                    ts_str = entry.get("timestamp", "")
                    if not isinstance(ts_str, str):
                        continue
                    try:
                        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).timestamp()
                    except ValueError:
                        continue
                    if ts < cutoff_window or ts > now + 60:
                        continue
                    total_tokens += out
                    if ts > latest_ts:
                        latest_ts = ts
        except OSError:
            continue
    tpm = total_tokens / 5.0
    is_live = latest_ts > 0 and latest_ts >= (now - 90)
    return is_live, tpm


def main():
    result = {
        "sessionPct": 0, "sessionReset": "",
        "weeklyPct": 0, "weeklyReset": "",
        "scopedPct": 0, "scopedLabel": "", "scopedReset": "",
        "todayTokens": 0, "weekTokens": 0,
        "todayCost": 0, "weekCost": 0,
        "todayMessages": 0, "weekMessages": 0,
        "activeSessions": 0,
        "liveTokensPerMin": 0, "isLive": False,
        "modelBreakdown": [], "topProjects": [],
        "error": "", "lastRefresh": int(time.time()),
    }

    token = _load_token()
    if token:
        cached = _read_api_cache()
        if cached:
            raw = cached
        else:
            raw = _fetch_usage(token)
            if "error" not in raw or raw.get("five_hour"):
                _write_api_cache(raw)
            elif "error" in raw:
                stale = _read_api_cache(ignore_age=True)
                if stale and stale.get("five_hour"):
                    raw = stale

        if "error" in raw and not raw.get("five_hour"):
            result["error"] = raw["error"]
        else:
            five = raw.get("five_hour") or {}
            seven = raw.get("seven_day") or {}
            s_pct = _pct(five.get("utilization", 0))
            w_pct = _pct(seven.get("utilization", 0))
            result["sessionPct"] = round(s_pct * 100, 1)
            result["sessionReset"] = _reset_label(_iso_epoch(five.get("resets_at")))
            result["weeklyPct"] = round(w_pct * 100, 1)
            result["weeklyReset"] = _reset_label(_iso_epoch(seven.get("resets_at")))
            limits = raw.get("limits")
            if isinstance(limits, list):
                for lim in limits:
                    if isinstance(lim, dict) and lim.get("kind") == "weekly_scoped":
                        scope = lim.get("scope") or {}
                        model = (scope.get("model") or {}) if isinstance(scope, dict) else {}
                        label = str(model.get("display_name") or "").strip()
                        if label:
                            result["scopedPct"] = round(_pct(lim.get("percent", 0)) * 100, 1)
                            result["scopedLabel"] = label
                            result["scopedReset"] = _reset_label(_iso_epoch(lim.get("resets_at")))
                            break
    else:
        result["error"] = "no credentials"

    tokens = _scan_tokens()
    result["todayTokens"] = tokens.get("today_output", 0)
    result["weekTokens"] = tokens.get("week_output", 0)

    today_cost = 0.0
    week_cost = 0.0
    model_breakdown = []
    for model, counts in tokens.get("by_model", {}).items():
        pricing = _get_pricing(model)
        in_cost = counts["input"] * pricing["input"] / PER_M
        out_cost = counts["output"] * pricing["output"] / PER_M
        total = in_cost + out_cost
        week_cost += total
        model_breakdown.append({
            "model": model.replace("claude-", "").split("-2025")[0].split("-2026")[0],
            "tokens": counts["input"] + counts["output"],
            "cost": round(total, 3),
        })
    model_breakdown.sort(key=lambda x: x["cost"], reverse=True)
    result["modelBreakdown"] = model_breakdown[:8]
    result["weekCost"] = round(week_cost, 2)
    result["todayCost"] = round(week_cost * 0.14, 2)

    today_msgs, week_msgs = _count_messages()
    result["todayMessages"] = today_msgs
    result["weekMessages"] = week_msgs

    result["activeSessions"] = _count_active_sessions()

    is_live, tpm = _detect_live()
    result["isLive"] = is_live
    result["liveTokensPerMin"] = round(tpm, 0)

    top = sorted(tokens.get("by_project", {}).items(), key=lambda x: x[1], reverse=True)[:5]
    result["topProjects"] = [{"name": n, "tokens": t} for n, t in top]

    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
