# -*- coding: utf-8 -*-
"""new Env('七猫免费小说');

🐱 七猫免费小说 8.14

单文件直接运行：青龙面板「脚本管理」粘贴本文件即可，本机 `python 七猫免费小说.py` 直接执行。
只需要 Python 3.8+ 标准库，无第三方依赖。

=========================== 覆盖任务 ===========================
· 签到：app 签到 / 签到视频金币(166) / H5 福利签到
· 转盘：幸运大转盘
· 阅读时长档位（App 听读福利）：
· 阅读任务
· H5 福利中心任务
· 开宝箱
· 逛街赚金币
· 幸运7：
    - 所有 status=2 的任务券 → 抽奖
    - ★ video 任务
    - short_play 短剧
    - task_clock_in 打卡 / 碎片兑换金币
· 接力（QIMAO_RELAY_SECONDS 默认 1200s，有界自动退出）：
    - 幸运7「听书赚抽奖券」：每 300s 满 100% 领 1 张券（每日 5 张）
    - 阅读时长：每轮 +120s，到点自动领 279~286 / 42~47

=========================== 环境变量（青龙「环境变量」/ 本机 env） ===========================
必填（三选一）：
  QIMAO_ACCOUNTS   推荐。二选一格式：
      ① JSON（单账号对象或数组）：
         [{"uid":"887438865","reg":"2002036692","token":"eyJ...","device":{...},"phone":"..."}]
      ② 单行格式（账号间换行或 & 分隔）：
         uid#reg#token#URL编码的device JSON[#手机号]
  QIMAO_PROFILE    本地 profile_phone.json 路径（{"token","reg","uid","device":{...}}）
  QIMAO_PROFILE_DIR 本地目录：读取其中全部 profile*.json

可选：
  QIMAO_PROXY=http://ip:port 或 http://user:pass@ip:port   账号可带自己的 proxy 字段覆盖
  QIMAO_DRY_RUN=1          只读预演（不发写请求）
  QIMAO_VERBOSE=1          打印全部失败/跳过明细
  QIMAO_NOTIFY=0           关闭青龙 notify.py 推送
  QIMAO_RELAY_SECONDS=1200 主任务后的接力预算秒（0 关闭）：听书抽奖券 + 阅读时长接力
  QIMAO_READ_ROUNDS=4      主阶段 279 档 timing 轮数上限（每轮 121s）
  QIMAO_LUCKY7_LISTEN=1    接力时是否推进幸运7听书券（默认 1）
  QIMAO_LUCKY7_COIN_TICKET=0 是否花 57 金币换券（默认 0：净亏，不建议开）
  QIMAO_SCAN_HIDDEN=1      是否全量 finish-task 1..1000 扫描隐藏 state=2（默认 1）
  QIMAO_SCAN_MAX=1000      扫描上限
  QIMAO_STATE_DIR=...      状态目录（默认脚本旁 qimao_all_tasks_data/）
  QIMAO_PARALLEL=0         多账号并行（默认 0 串行）

命令行参数（本机）：--profile path  --dry-run  --verbose  --relay-seconds N  --no-relay

青龙依赖：无（纯标准库 urllib）。Python 3.8+。
=========================== 定时建议 ===========================
  10 1 * * *    全量主任务 + 接力（听书券/阅读时长；可把 QIMAO_RELAY_SECONDS 调大到 10800 跑更久）
  30 12 * * *   午间补跑（H5 任务 / 开宝箱 / 隐藏 / 广告回调）
  55 18 * * *   晚补跑 + time_limit 19:00 窗口任务
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.0.0"
BUILT_AT = "2026-12-28"

# ======================== 协议常量 ========================
KEY_DATA = "d3dGiJc651gSQ8w1"
HOST_MAIN = "https://xiaoshuo.wtzw.com"
HOST_GW = "https://api-gw.wtzw.com"
HOST_SC = "https://api-sc.wtzw.com"
HOST_KS = "https://api-ks.wtzw.com"
HOST_CFG = "https://api-cfg.wtzw.com"
APP_ID = "com.kmxs.reader"
APP_VERSION = "81400"
PLATFORM = "android"
DEFAULT_CHANNEL = "qm-default_lf"

# EncryptionUtil.replaceChar 字符表（jadx 源码 com/qimao/qmsdk/tools/encryption/EncryptionUtil.java）
_ENC_MAP = {
    '+': 'P', '/': 'X', '0': 'M', '1': 'U', '2': 'l', '3': 'E', '4': 'r', '5': 'Y',
    '6': 'W', '7': 'b', '8': 'd', '9': 'J', 'A': '9', 'B': 's', 'C': 'a', 'D': 'I',
    'E': '0', 'F': 'o', 'G': 'y', 'H': '_', 'I': 'H', 'J': 'G', 'K': 'i', 'L': 't',
    'M': 'g', 'N': 'N', 'O': 'A', 'P': '8', 'Q': 'F', 'R': 'k', 'S': '3', 'T': 'h',
    'U': 'f', 'V': 'R', 'W': 'q', 'X': 'C', 'Y': '4', 'Z': 'p', 'a': 'm', 'b': 'B',
    'c': 'O', 'd': 'u', 'e': 'c', 'f': '6', 'g': 'K', 'h': 'x', 'i': '5', 'j': 'T',
    'k': '-', 'l': '2', 'm': 'z', 'n': 'S', 'o': 'Z', 'p': '1', 'q': 'V', 'r': 'v',
    's': 'j', 't': 'Q', 'u': '7', 'v': 'D', 'w': 'w', 'x': 'n', 'y': 'L', 'z': 'e',
}


def encrypt_param(text: str) -> str:
    """EncryptionUtil.encrypt：Base64 后按字符表替换（encrypt_phone / qm-params / 广告 token）。"""
    b = base64.b64encode(text.encode("utf-8")).decode("ascii")
    return "".join(_ENC_MAP.get(c, c) for c in b)


def sign(text: str) -> str:
    """Encryption.sign → MD5(text + KEY_DATA) 小写 hex。"""
    return hashlib.md5((text + KEY_DATA).encode("utf-8")).hexdigest()


def build_qm_params(device: dict) -> str:
    tm = {
        "uuid": device.get("uuid", ""),
        "imei": device.get("imei", ""),
        "wlb-imei": device.get("wlb-imei", ""),
        "wlb-uid": device.get("wlb-uid", ""),
        "oaid-no-cache": device.get("oaid-no-cache", ""),
        "oaid": device.get("oaid", ""),
        "device-id": device.get("device-id", ""),
        "mac": device.get("mac", ""),
        "brand": device.get("brand", ""),
        "model": device.get("model", ""),
        "sys-ver": device.get("sys-ver", ""),
        "client-id": device.get("client-id", ""),
        "sourceuid": device.get("sourceuid", ""),
        "static_score": device.get("static_score", ""),
        "phone-level": device.get("phone-level", ""),
        "session-id": device.get("session-id", ""),
        "cf": device.get("cf", "0"),
    }
    return encrypt_param(json.dumps(tm, ensure_ascii=False, separators=(",", ":")))


def build_headers(token: str = "", reg: str = "", device: dict = None,
                  is_white: str = "0", net_env: str = "1",
                  channel: str = DEFAULT_CHANNEL, extra: dict = None) -> dict:
    h = {
        "channel": channel,
        "app-version": APP_VERSION,
        "application-id": APP_ID,
        "platform": PLATFORM,
        "reg": reg or "",
        "is-white": is_white or "0",
        "net-env": net_env or "1",
        "AUTHORIZATION": token or "",
    }
    if device is not None:
        h["qm-params"] = build_qm_params(device)
    s = "".join(f"{k}={h[k]}" for k in sorted(h))
    h["sign"] = sign(s)
    if extra:
        h.update(extra)
    return h


def build_body(params: dict) -> str:
    keys = sorted(params)
    raw = "".join(f"{k}={params[k]}" for k in keys)
    body = "&".join(f"{k}={urllib.parse.quote_plus(str(params[k]))}" for k in keys)
    return (body + "&" if body else "") + "sign=" + sign(raw)


def h5_sign(params: dict) -> str:
    parts = ["qm-welf"] + [f"{k}={params[k]}" for k in params]
    s = "".join(sorted(parts))
    return hashlib.md5(urllib.parse.quote(s, safe="").encode("utf-8")).hexdigest()


def h5_query(params: dict = None, api_version: str = "20190309143259-1.9") -> dict:
    p = dict(params or {})
    p["apiVersion"] = api_version
    p["t"] = str(int(time.time() * 1000))
    p["sign"] = h5_sign(p)
    return p


class Client:
    """七猫纯协议客户端（任务版：只包含请求与任务接口）。"""

    def __init__(self, token: str = "", reg: str = "", uid: str = "",
                 device: dict = None, timeout: float = 15.0, proxy: str = None):
        self.token = token or ""
        self.reg = reg or ""
        self.uid = str(uid or "")
        self.device = device if device is not None else {}
        self.timeout = timeout
        self.proxy = proxy
        self._opener = None
        if proxy:
            ph = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            self._opener = urllib.request.build_opener(ph)

    # ---- 底层 HTTP ----
    def request(self, method: str, url: str, params: dict = None, body_params: dict = None,
                extra_headers: dict = None, signed_body: bool = True) -> dict:
        headers = build_headers(self.token, self.reg, self.device if self.device else None,
                                extra=extra_headers)
        if params:
            url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        data = None
        if method.upper() == "POST":
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            data = (build_body(body_params) if signed_body else urllib.parse.urlencode(body_params or {})).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            if self._opener is not None:
                resp_cm = self._opener.open(req, timeout=self.timeout)
            else:
                resp_cm = urllib.request.urlopen(req, timeout=self.timeout)
            with resp_cm as resp:
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return {"_http_error": e.code}
        except Exception as e:  # noqa: BLE001
            return {"_error": str(e)[:200]}
        try:
            return json.loads(raw)
        except Exception:
            return {"_raw": raw[:500], "_non_json": True}

    def get(self, url: str, params: dict = None, **kw) -> dict:
        return self.request("GET", url, params=params, **kw)

    def post(self, url: str, body_params: dict = None, **kw) -> dict:
        return self.request("POST", url, body_params=body_params or {}, **kw)

    def h5_get(self, host: str, path: str, params: dict = None) -> dict:
        q = h5_query(params)
        return self.request("GET", host + path + "?" + urllib.parse.urlencode(q))

    def h5_post(self, host: str, path: str, params: dict = None) -> dict:
        q = h5_query(params)
        url = host + path + "?t=" + q["t"]
        return self.post(url, q)

    # ---- 金币 / 任务 ----
    def get_coins(self) -> dict:
        return self.get(HOST_GW + "/member/api/v1/user/coins")

    def wallet(self) -> dict:
        return self.h5_get(HOST_MAIN, "/api/v1/wallet/index")

    def task_list_app(self) -> dict:
        return self.get(HOST_GW + "/welf/app/v1/task-list", {"req_type": "0"})

    def task_list_h5(self) -> dict:
        return self.h5_get(HOST_MAIN, "/api/v2/task/get-task-list")

    def task_reward(self, task_id: str, task_id_str: str = "", type_prefix: str = "task") -> dict:
        p = {"task_id": str(task_id), "type_prefix": type_prefix}
        if task_id_str:
            p["task_id_str"] = task_id_str
        return self.post(HOST_GW + "/welf/app/v1/task/reward", p)

    def task_finish(self, task_id: str) -> dict:
        return self.post(HOST_GW + "/welf/app/v1/task/finish-task", {"task_id": str(task_id)})

    def timing_report(self, rrn: str = "1", st: str = "0") -> dict:
        return self.post(HOST_SC + "/api/v4/timing-reward/report",
                         {"bi": "1", "bt": "1", "rrn": str(rrn), "st": str(st)})

    def timing_report_listen(self, rrn: str = "1", st: str = "0") -> dict:
        return self.post(HOST_SC + "/api/v4/timing-reward/report-with-listen",
                         {"bi": "1", "bt": "1", "rrn": str(rrn), "st": str(st)})

    def short_video_report(self, rrn: str = "1", st: str = "0", pid: str = "") -> dict:
        return self.post(HOST_SC + "/timing/api/v1/short-video/report",
                         {"rrn": str(rrn), "st": str(st), "id": pid})

    def h5_task_reward(self, task_id: str) -> dict:
        return self.h5_get(HOST_MAIN, "/api/v1/task/get-reward", {"task_id": str(task_id)})

    def read_task_reward(self, task_id: str) -> dict:
        return self.h5_get(HOST_MAIN, "/api/v1/read-task/get-reward", {"task_id": str(task_id)})

    def task_video(self, task_id: str, type_prefix: str = "task_video") -> dict:
        return self.h5_get(HOST_MAIN, "/api/v1/task/video",
                           {"task_id": str(task_id), "type_prefix": type_prefix})

    # ---- 签到 / 转盘 ----
    def sign_index(self) -> dict:
        return self.get(HOST_MAIN + "/api/v1/sign-in/sign-index")

    def sign_do(self) -> dict:
        return self.post(HOST_MAIN + "/api/v1/sign-in/do-sign-in", {})

    def sign_video_coin(self) -> dict:
        return self.post(HOST_MAIN + "/api/v1/sign-in/sign-in-video-coin", {})

    def lucky_draw_index(self) -> dict:
        return self.get(HOST_MAIN + "/api/v2/lucky-draw/index")

    def lucky_draw_extract(self, activity_id: str = "", version: str = "2021010401",
                           reward_type: str = "0") -> dict:
        return self.h5_get(HOST_MAIN, "/api/v2/lucky-draw/do-extracting",
                           {"activity_id": activity_id, "version": version, "reward_type": reward_type})

    # ---- 幸运7 ----
    def lucky_seven_show(self) -> dict:
        return self.get(HOST_GW + "/lucky-seven/h5/v1/activity/show")

    def lucky_seven_award(self) -> dict:
        return self.get(HOST_GW + "/lucky-seven/h5/v1/award-record/overview")

    def lucky_seven_add_ticket(self, task_type: str) -> dict:
        return self.post(HOST_GW + "/lucky-seven/h5/v1/lottery/add-ticket", {"task_type": task_type})

    def lucky_seven_task_complete(self, body: dict) -> dict:
        return self.post(HOST_GW + "/lucky-seven/h5/v1/lottery/task/complete", body)

    def lucky_seven_lottery(self) -> dict:
        return self.post(HOST_GW + "/lucky-seven/h5/v1/lottery", {})

    def lucky_seven_exchange(self, body: dict) -> dict:
        return self.post(HOST_GW + "/lucky-seven/h5/v1/exchange-dummy-award", body)

    # ---- 广告回调（伪造 tma.j token） ----
    def coin_add(self, ad_unit: str, typ: str, scene: str, tok: str) -> dict:
        return self.post(HOST_CFG + "/v1/coin/add", {
            "ad_unit_id": str(ad_unit), "id": str(ad_unit), "type": str(typ), "scene": str(scene),
            "sk": tok, "unique_request_id": str(self.uid) + str(int(time.time() * 1000000)),
        })


# ======================== 工具函数 ========================
def _env_bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return bool(default)
    return str(raw).strip().lower() in ("1", "true", "yes", "y", "on")


def _env_float(name, default):
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return float(default)
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float(default)


def _env_int(name, default):
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return int(default)
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return int(default)


def _script_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _ok(r) -> bool:
    return isinstance(r, dict) and "data" in r and "errors" not in r


def _err(r) -> str:
    if not isinstance(r, dict):
        return str(r)[:80]
    e = r.get("errors")
    if isinstance(e, dict):
        return f"{e.get('code')} {e.get('title')}"
    if "_http_error" in r:
        return f"HTTP {r['_http_error']}"
    if "_error" in r:
        return r["_error"][:80]
    if "_non_json" in r:
        return "_non_json"
    return ""


def _amount(r):
    """从接口响应中解析本项金币奖励额（取不到返回 None）。"""
    if not isinstance(r, dict):
        return None
    d = r.get("data")
    if isinstance(d, dict):
        for k in ("reward", "reward_cash", "coin", "amount", "coin_amount", "reward_coin"):
            if k in d and d[k] not in (None, ""):
                try:
                    return int(float(d[k]))
                except (TypeError, ValueError):
                    pass
        if isinstance(d.get("reward_cash"), str):
            pass
    if isinstance(r.get("data"), (int, float)):
        try:
            return int(r["data"])
        except (TypeError, ValueError):
            pass
    return None


def ad_token(uid: str, ts: int = None) -> str:
    """伪造原生 tma.j() 广告 token：encrypt_param(rand.uid.nowSec)。"""
    raw = f"{random.randint(0, 999999)}.{uid}.{int(ts or time.time())}"
    return encrypt_param(raw)


class Ctx:
    """单账号运行上下文：记录成功项与失败项。"""

    def __init__(self, verbose=False, dry=False):
        self.verbose = verbose
        self.dry = dry
        self.success = []     # (label, amount)
        self.notes = []

    def claim(self, label, r, quiet_fail=True):
        if _ok(r):
            amt = _amount(r)
            self.success.append((label, amt))
            if amt is not None:
                print(f"    ✅ {label} +{amt}", flush=True)
            else:
                print(f"    ✅ {label}", flush=True)
            return True
        if self.verbose or not quiet_fail:
            print(f"    · {label}: {_err(r)}", flush=True)
        return False

    def note(self, s):
        self.notes.append(s)
        print(f"    {s}", flush=True)


# ======================== 环境变量账号解析 ========================
def _parse_account_json(obj, source="QIMAO_ACCOUNTS"):
    """把单个 dict 规整为 row；非法返回 None。"""
    if not isinstance(obj, dict):
        return None
    token = obj.get("token") or obj.get("authorization") or ""
    uid = obj.get("uid") or obj.get("id") or ""
    if not token:
        return None
    device = obj.get("device") or obj.get("qm_params")
    if isinstance(device, str):
        try:
            device = json.loads(device)
        except Exception:
            device = {}
    if not isinstance(device, dict):
        device = {}
    return {
        "uid": str(uid), "reg": str(obj.get("reg") or ""), "token": str(token),
        "device": device, "phone": str(obj.get("phone") or ""),
        "proxy": obj.get("proxy") or "", "name": obj.get("name") or str(obj.get("nickname") or ""),
        "source": source,
    }


def parse_qimao_accounts(raw: str):
    """解析 QIMAO_ACCOUNTS：JSON(对象/数组) 或 行格式 uid#reg#token#urlencoded_device[#phone]。"""
    s = (raw or "").strip()
    if not s:
        return []
    s = re.sub(r"^(?:QIMAO_ACCOUNTS|QIMAO_ACCOUNT)\s*=\s*", "", s).strip()
    # 1) JSON
    if s.startswith("[") or s.startswith("{"):
        try:
            obj = json.loads(s)
        except Exception:
            obj = None
        if obj is not None:
            items = obj if isinstance(obj, list) else [obj]
            out = []
            for it in items:
                row = _parse_account_json(it)
                if row and row["token"]:
                    out.append(row)
            if out:
                return out
    # 2) 行格式：按换行或 & 分隔
    entries = []
    for line in s.replace("\r", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        if "&" in line and "#" not in line.split("&")[0]:
            entries.extend(x.strip() for x in line.split("&") if x.strip())
        else:
            entries.append(line)
    out = []
    for ent in entries:
        ent = ent.strip()
        if not ent:
            continue
        if ent.startswith("{") or ent.startswith("["):
            try:
                obj = json.loads(ent)
                for it in (obj if isinstance(obj, list) else [obj]):
                    row = _parse_account_json(it)
                    if row and row["token"]:
                        out.append(row)
                continue
            except Exception:
                pass
        parts = ent.split("#")
        if len(parts) < 4:
            continue
        # uid#reg#token#device_json[#phone]
        uid, reg, token, dev_raw = parts[0], parts[1], parts[2], parts[3]
        phone = parts[4] if len(parts) > 4 else ""
        dev_txt = urllib.parse.unquote(dev_raw)
        try:
            device = json.loads(dev_txt)
        except Exception:
            device = {}
        if token:
            out.append({"uid": uid, "reg": reg, "token": token, "device": device if isinstance(device, dict) else {},
                        "phone": phone, "proxy": "", "name": "", "source": "QIMAO_ACCOUNTS"})
    return out


def load_accounts_from_env():
    raw = os.environ.get("QIMAO_ACCOUNTS", "")
    accounts = parse_qimao_accounts(raw) if raw.strip() else []
    if accounts:
        # 全局代理兜底
        gp = os.environ.get("QIMAO_PROXY", "").strip()
        if gp:
            for r in accounts:
                if not r.get("proxy"):
                    r["proxy"] = gp
        return accounts
    prof = os.environ.get("QIMAO_PROFILE", "").strip()
    if prof:
        return load_profile_files([prof])
    pdir = os.environ.get("QIMAO_PROFILE_DIR", "").strip()
    if pdir and os.path.isdir(pdir):
        files = [os.path.join(pdir, f) for f in sorted(os.listdir(pdir))
                 if f.endswith(".json") and ("profile" in f.lower() or "account" in f.lower())]
        return load_profile_files(files)
    return []


def load_profile_files(paths):
    out = []
    gp = os.environ.get("QIMAO_PROXY", "").strip()
    for p in paths:
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                obj = json.load(fh)
        except Exception:
            continue
        items = obj if isinstance(obj, list) else [obj]
        for it in items:
            row = _parse_account_json(it, source=os.path.basename(p))
            if row and row["token"]:
                if gp and not row.get("proxy"):
                    row["proxy"] = gp
                out.append(row)
    return out


# ======================== 任务阶段 ========================
def stage_sign(c, ctx):
    """签到 / 签到视频金币 / H5 福利签到（已签返回错误忽略）。"""
    print("  ▸ 签到", flush=True)
    ctx.claim("签到 do-sign-in", c.sign_do())
    ctx.claim("签到视频金币", c.sign_video_coin())
    ctx.claim("H5 福利签到 do-sign", c.h5_post(HOST_GW, "/welf/h5/v1/sign-in/do-sign"))


def stage_wheel(c, ctx):
    """幸运大转盘：chances>0 时循环抽完。"""
    try:
        idx = c.lucky_draw_index()
    except Exception:
        idx = {}
    d = (idx or {}).get("data") or {}
    chances = 0
    try:
        chances = int(d.get("chances") or 0)
    except Exception:
        chances = 0
    if chances <= 0:
        if ctx.verbose:
            print(f"  ▸ 幸运大转盘 chances={chances}，跳过", flush=True)
        return
    print(f"  ▸ 幸运大转盘 chances={chances}", flush=True)
    for i in range(min(chances, 20)):
        r = c.lucky_draw_extract(activity_id="", version="2021010401", reward_type="0")
        if not _ok(r):
            if ctx.verbose:
                print(f"    · 转盘第{i+1}次: {_err(r)}", flush=True)
            break
        dd = r.get("data") or {}
        ctx.note(f"转盘抽奖: {dd.get('prize_title') or dd.get('prize_id')}")
        try:
            if int(dd.get("chances") or 0) <= 0:
                break
        except Exception:
            break


READ_TASK_IDS = ("42", "43", "44", "45", "46", "47")
READ_RECOMMEND_ID = "115"


def _app_reading_module(c):
    """返回 (module, tasks) —— App 听读福利 module（type=3）。"""
    try:
        tl = c.task_list_app()
    except Exception:
        return None, []
    for m in ((tl or {}).get("data") or {}).get("module") or []:
        ext = m.get("extend") or {}
        if str(m.get("type")) == "3" or ext.get("task_list"):
            return m, (ext.get("task_list") or [])
    return None, []


def _claim_tier(c, ctx, t):
    """领听读档位 task（task_id_str）并尝试 video 双领。"""
    tid = str(t.get("task_id"))
    ts = t.get("task_id_str") or ""
    r = c.task_reward(tid, ts, "task")
    got_task = ctx.claim(f"听读档位 {tid} task", r)
    if got_task or str(t.get("state")) == "1":
        r2 = c.task_reward(tid, ts, "video")
        ctx.claim(f"听读档位 {tid} video", r2)


def stage_reading_tiers(c, ctx, read_rounds=0, wait_sec=121):
    """App 听读福利 279~286：279 可 timing 推进；280~286 finish-task 直通；task+video 双领。"""
    print("  ▸ 听读福利 279~286", flush=True)
    mod, tasks = _app_reading_module(c)
    # 1) 已可领 state=2 的先领
    for t in tasks:
        if str(t.get("state")) == "2":
            _claim_tier(c, ctx, t)
    # 2) 279 未完成 → timing 推进
    st279 = next((str(t.get("state")) for t in tasks if str(t.get("task_id")) == "279"), None)
    if st279 == "0" and read_rounds > 0:
        st = None
        for i in range(read_rounds):
            if st is None:
                r0 = c.timing_report(rrn="1", st="0")
                st = ((r0 or {}).get("data") or {}).get("st", "0")
            time.sleep(wait_sec)
            r = c.timing_report(rrn="4", st=st)
            d = (r or {}).get("data") or {}
            if d.get("st"):
                st = d["st"]
            print(f"    timing round{i+1}: rd={d.get('rd')} status={d.get('status')} cn={d.get('cn')}", flush=True)
            mod, tasks = _app_reading_module(c)
            cur = next((t for t in tasks if str(t.get("task_id")) == "279"), None)
            if cur and str(cur.get("state")) == "2":
                break
        for t in tasks:
            if str(t.get("state")) == "2":
                _claim_tier(c, ctx, t)
    # 3) 280~286 finish-task 直通（需 279 已领）
    mod, tasks = _app_reading_module(c)
    miss = [t for t in tasks if str(t.get("task_id")) in ("280", "281", "282", "284", "285", "286")
            and str(t.get("state")) == "0"]
    for t in miss:
        r = c.task_finish(str(t.get("task_id")))
        if _ok(r) and ctx.verbose:
            print(f"    finish-task {t.get('task_id')} ok", flush=True)
    if miss:
        mod, tasks = _app_reading_module(c)
        for t in tasks:
            if str(t.get("state")) == "2":
                _claim_tier(c, ctx, t)
    # 4) 已领 state=1 的补 video（前次可能漏领）
    for t in tasks:
        if str(t.get("state")) == "1":
            r2 = c.task_reward(str(t.get("task_id")), t.get("task_id_str") or "", "video")
            if _ok(r2):
                ctx.claim(f"听读档位 {t.get('task_id')} video", r2)


def _h5_read_states(c):
    """h5 任务列表里 42~47 的 isOver 列表 + today_readDuration。"""
    try:
        v2 = (c.task_list_h5() or {}).get("data") or {}
    except Exception:
        return {}, None
    states = {}
    for mod in v2.get("taskList") or []:
        for t in mod.get("list") or []:
            if t.get("taskId") in READ_TASK_IDS:
                states[t["taskId"]] = t.get("isOver")
    return states, v2.get("today_readDuration")


def stage_h5_tasks(c, ctx):
    """H5 福利中心任务：isOver=2 的逐项领取（阅读任务走专用端点），另补常见 id 尝试。"""
    print("  ▸ H5 福利中心任务", flush=True)
    try:
        v2 = (c.task_list_h5() or {}).get("data") or {}
    except Exception:
        v2 = {}
    done = set()
    for mod in v2.get("taskList") or []:
        for t in mod.get("list") or []:
            tid = str(t.get("taskId"))
            if str(t.get("isOver")) == "2":
                if tid in READ_TASK_IDS:
                    ctx.claim(f"阅读任务 {tid}", c.read_task_reward(tid))
                else:
                    ctx.claim(f"H5 任务 {tid} {t.get('firstTitle', '')}", c.h5_task_reward(tid))
                done.add(tid)
    # 常见日常 id：状态未同步时也直接试一次（已领取/异常自动忽略）
    for tid in ("22", "31", "100", "111", "115", "120"):
        if tid in done:
            continue
        ctx.claim(f"H5 任务 {tid}", c.h5_task_reward(tid))
    # 115 额外视频奖励（H5 对 101/115 有 task/video 二次奖励）
    ctx.claim("阅读推荐 115 video", c.task_video("115", "task_video"))


def stage_treasure(c, ctx):
    """开宝箱 114 三路：get-reward + task_video + task_video_two。"""
    print("  ▸ 开宝箱 114 三路", flush=True)
    ctx.claim("开宝箱 114 get-reward", c.h5_task_reward("114"))
    ctx.claim("开宝箱 114 task_video", c.task_video("114", "task_video"))
    ctx.claim("开宝箱 114 task_video_two", c.task_video("114", "task_video_two"))


def stage_113(c, ctx, max_rounds=30):
    """逛街赚金币 113：finish-task → get-reward 循环直到 13120107。"""
    print("  ▸ 逛街赚金币 113", flush=True)
    n = 0
    for i in range(max_rounds):
        r = c.task_finish("113")
        if not _ok(r):
            if ctx.verbose:
                print(f"    113 finish 停止于第{i}轮: {_err(r)}", flush=True)
            break
        r2 = c.h5_task_reward("113")
        if not _ok(r2):
            if ctx.verbose:
                print(f"    113 get-reward 停止于第{i+1}轮: {_err(r2)}", flush=True)
            break
        amt = _amount(r2) or 0
        n += 1
        ctx.success.append((f"逛街赚金币 113 #{n}", amt))
        print(f"    ✅ 逛街赚金币 113 #{n}" + (f" +{amt}" if amt else ""), flush=True)
        time.sleep(0.2)
    if n == 0 and ctx.verbose:
        print("    113 今日已达上限/无次数", flush=True)


HIDDEN_DIRECT_IDS = ("101", "103", "118")
HIDDEN_FINISH_IDS = ("195", "212", "213", "238", "257", "259", "267", "268", "270", "272",
                     "274", "275", "277", "288", "289", "291", "294")


def _scan_stamp_path(uid, state_dir):
    if not state_dir:
        return ""
    try:
        os.makedirs(state_dir, exist_ok=True)
        return os.path.join(state_dir, "hidden_scan_%s.txt" % (uid or "x"))
    except Exception:
        return ""


def _hidden_scanned_today(uid, state_dir):
    p = _scan_stamp_path(uid, state_dir)
    if not p or not os.path.exists(p):
        return False
    try:
        with open(p, encoding="utf-8") as fh:
            return fh.read().strip() == time.strftime("%Y-%m-%d")
    except Exception:
        return False


def _mark_hidden_scanned(uid, state_dir):
    p = _scan_stamp_path(uid, state_dir)
    if not p:
        return
    try:
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d"))
    except Exception:
        pass


def stage_hidden(c, ctx, scan=True, scan_max=1000, state_dir=None):
    """隐藏任务：get-reward 直领 + task/video 额外 + type16 finish→reward + 全量扫描（每账号每日一次）。"""
    print("  ▸ 隐藏任务", flush=True)
    for tid in HIDDEN_DIRECT_IDS:
        ctx.claim(f"隐藏任务 get-reward {tid}", c.h5_task_reward(tid))
    # 101 / 115 的 task/video 额外奖励（101 已知在 task_video_two 命中）
    ctx.claim("隐藏任务 101 task_video_two", c.task_video("101", "task_video_two"))
    ctx.claim("隐藏任务 101 task_video", c.task_video("101", "task_video"))
    # type16 推荐类隐藏任务：finish-task → task/reward
    for tid in HIDDEN_FINISH_IDS:
        r = c.task_finish(tid)
        if _ok(r):
            ctx.claim(f"隐藏任务 finish+reward {tid}", c.task_reward(tid, "", "task"))
        else:
            r2 = c.task_reward(tid, "", "task")
            ctx.claim(f"隐藏任务 reward {tid}", r2)
    if not scan:
        return
    if state_dir and _hidden_scanned_today(str(c.uid), state_dir):
        if ctx.verbose:
            print("    今日已完成过全量 finish-task 扫描，跳过（QIMAO_SCAN_HIDDEN=0 可关）", flush=True)
        return
    # 全量 finish-task 扫描（state=2 即隐藏可领）
    claimed_known = set(HIDDEN_DIRECT_IDS) | set(HIDDEN_FINISH_IDS)
    hits = []
    for tid in range(1, scan_max + 1):
        st = str(tid)
        if st in claimed_known:
            continue
        try:
            r = c.task_finish(st)
        except Exception:
            continue
        if isinstance(r, dict) and "data" in r:
            ti = (r.get("data") or {}).get("task_info") or {}
            if str(ti.get("state")) == "2":
                title = (ti.get("title") or {}).get("content")
                hits.append((st, title))
                r2 = c.task_reward(st, "", "task")
                ctx.claim(f"隐藏扫描 {st} {title or ''}", r2)
        time.sleep(0.005)
    if hits:
        ctx.note(f"扫描发现隐藏 state=2: {hits}")
    elif ctx.verbose:
        print("    全量 finish-task 扫描无新 state=2", flush=True)
    if state_dir:
        _mark_hidden_scanned(str(c.uid), state_dir)


# ---------------- 程序化广告回调绕过 ----------------
def _ad_drain(c, ctx, uid, typ, scene, max_n):
    got = 0
    cnt = 0
    for _ in range(max_n):
        r = c.coin_add("10016", typ, scene, ad_token(uid))
        d = (r or {}).get("data") or {}
        code = ((r or {}).get("errors") or {}).get("code")
        coin = d.get("coin")
        if code == "25080001" or coin in (None, "0", ""):
            break
        try:
            amt = int(float(coin))
        except Exception:
            amt = 0
        if amt > 0:
            got += amt
            cnt += 1
        time.sleep(0.05)
    if got:
        ctx.success.append((f"广告回调 coin/add scene={scene}({cnt}次)", got))
        print(f"    ✅ 广告回调 coin/add type={typ} scene={scene} {cnt}次 共 +{got}", flush=True)
    elif ctx.verbose:
        print(f"    · coin/add type={typ} scene={scene} 今日已领完/无额度", flush=True)
    return got


def stage_ad_callback(c, ctx):
    """伪造 tma.j token 走 /v1/coin/add 全套额度。"""
    print("  ▸ 广告回调绕过 coin/add", flush=True)
    uid = str(c.uid)
    if not uid:
        return
    _ad_drain(c, ctx, uid, "2", "1", 20)            # +30 ×15/日
    for s in ("5", "6", "7", "8", "9", "10", "11", "12"):
        _ad_drain(c, ctx, uid, "0", s, 45)          # +20 ×40×2 桶
    # 一次性 scene 16（+500）
    r = c.coin_add("10016", "0", "16", ad_token(uid))
    ctx.claim("广告回调 scene16 首次授权", r)
    _ad_drain(c, ctx, uid, "0", "35", 55)           # +20 ×50/日


# ---------------- 幸运7 ----------------
def _l7_state(c):
    try:
        return (c.lucky_seven_show() or {}).get("data") or {}
    except Exception:
        return {}


def _l7_tasks(d):
    return {str(t.get("task_type")): t for t in (d.get("task_list") or []) if t.get("task_type")}


def _l7_btn(t):
    if not t:
        return ""
    return str((t.get("button") or {}).get("status"))


def _l7_draw_all(c, ctx, max_n=30):
    n = 0
    for _ in range(max_n):
        r = c.lucky_seven_lottery()
        if not _ok(r):
            break
        dd = r.get("data") or {}
        n += 1
        title = dd.get("title") or ""
        ctx.note(f"幸运7 抽奖: {title} (type={dd.get('award_type')})")
    return n


def _l7_claim(c, ctx, tt):
    r = c.lucky_seven_add_ticket(tt)
    if _ok(r):
        n = r.get("data")
        try:
            n = int(n)
        except Exception:
            n = 1
        ctx.success.append((f"幸运7 任务券 {tt} ×{n}", None))
        print(f"    ✅ 幸运7 任务券 {tt} ×{n}", flush=True)
        return n
    if ctx.verbose:
        print(f"    · 幸运7 add-ticket {tt}: {_err(r)}", flush=True)
    return 0


def stage_lucky7(c, ctx, coin_ticket=False):
    """幸运7：所有可领任务券 + video 伪造 token 推 5/5 + short_play 推进 + 碎片换币。"""
    print("  ▸ 幸运7 任务", flush=True)
    d = _l7_state(c)
    tasks = _l7_tasks(d)
    if not tasks:
        if ctx.verbose:
            print("    · 幸运7 无任务区", flush=True)
        return
    claimed_any = [0]

    def claim_ready():
        for tt, t in tasks.items():
            if _l7_btn(t) == "2" and tt != "coin":
                n = _l7_claim(c, ctx, tt)
                if n:
                    claimed_any[0] += n
        if claimed_any[0]:
            _l7_draw_all(c, ctx)

    claim_ready()
    # --- video 任务：伪造 token 推到 5/5 ---
    for _ in range(10):
        d = _l7_state(c)
        tasks = _l7_tasks(d)
        tv = tasks.get("video")
        if not tv:
            break
        btn = _l7_btn(tv)
        if btn == "3":
            break
        if btn == "2":
            n = _l7_claim(c, ctx, "video")
            if n:
                _l7_draw_all(c, ctx)
            continue
        r = c.lucky_seven_task_complete({"task_type": "video", "token": ad_token(str(c.uid))})
        if not _ok(r):
            if ctx.verbose:
                print(f"    · lucky7 complete video: {_err(r)}", flush=True)
            break
        time.sleep(0.25)
    _l7_draw_all(c, ctx)

    # --- short_play 短剧任务：short-video/report rrn=1 推进到 100% ---
    d = _l7_state(c)
    tasks = _l7_tasks(d)
    sp = tasks.get("short_play")
    if sp and _l7_btn(sp) not in ("2", "3"):
        try:
            prog = float(sp.get("progress") or 0)
        except Exception:
            prog = 0.0
        if prog < 100:
            stall = 0
            last_p = prog
            for _ in range(60):
                r = c.short_video_report(rrn="1", st="0", pid="")
                d = _l7_state(c)
                tasks = _l7_tasks(d)
                sp = tasks.get("short_play")
                if not sp:
                    break
                if _l7_btn(sp) == "2":
                    break
                try:
                    p_now = float(sp.get("progress") or 0)
                except Exception:
                    p_now = last_p
                if p_now >= 100:
                    break
                if p_now == last_p:
                    stall += 1
                    if stall >= 3:
                        break
                else:
                    stall = 0
                    last_p = p_now
                if not _ok(r):
                    break
    d = _l7_state(c)
    tasks = _l7_tasks(d)
    sp = tasks.get("short_play")
    if sp and _l7_btn(sp) == "2":
        n = _l7_claim(c, ctx, "short_play")
        if n:
            _l7_draw_all(c, ctx)

    # --- task_clock_in：点击即完成 ---
    d = _l7_state(c)
    tasks = _l7_tasks(d)
    ci = tasks.get("task_clock_in")
    if ci and _l7_btn(ci) == "1":
        r = c.lucky_seven_task_complete({"task_type": "task_clock_in"})
        if _ok(r):
            time.sleep(0.2)
            d = _l7_state(c)
            tasks = _l7_tasks(d)
            if _l7_btn(tasks.get("task_clock_in")) == "2":
                if _l7_claim(c, ctx, "task_clock_in"):
                    _l7_draw_all(c, ctx)

    # --- time_limit：19:00~20:00 窗口可做（金时段看 video 后 complete） ---
    d = _l7_state(c)
    tasks = _l7_tasks(d)
    tl = tasks.get("time_limit")
    if tl:
        if _l7_btn(tl) == "2":
            if _l7_claim(c, ctx, "time_limit"):
                _l7_draw_all(c, ctx)
        elif _l7_btn(tl) == "1":
            try:
                golden = int(d.get("golden_time") or 0)
            except Exception:
                golden = 0
            if golden == 19:
                r = c.lucky_seven_task_complete({"task_type": "time_limit", "token": ad_token(str(c.uid))})
                if _ok(r):
                    time.sleep(0.2)
                    d = _l7_state(c)
                    tasks = _l7_tasks(d)
                    if _l7_btn(tasks.get("time_limit")) == "2":
                        if _l7_claim(c, ctx, "time_limit"):
                            _l7_draw_all(c, ctx)

    # --- coin 任务：花 57 金币换券（默认关闭，抽回 7~17 净亏） ---
    if coin_ticket:
        for _ in range(10):
            d = _l7_state(c)
            tasks = _l7_tasks(d)
            ct = tasks.get("coin")
            if not ct:
                break
            btn = _l7_btn(ct)
            if btn == "3":
                break
            if btn == "2":
                if _l7_claim(c, ctx, "coin"):
                    _l7_draw_all(c, ctx)
                continue
            r = c.lucky_seven_task_complete({"task_type": "coin"})
            if not _ok(r):
                if ctx.verbose:
                    print(f"    · lucky7 complete coin: {_err(r)}", flush=True)
                break
            time.sleep(0.2)

    # --- 碎片兑换金币（award-record/overview: is_exchange_coin=1 且 award_num>0） ---
    try:
        ov = c.lucky_seven_award()
    except Exception:
        ov = {}
    for a in ((ov or {}).get("data") or []):
        if not isinstance(a, dict):
            continue
        try:
            is_ex = str(a.get("is_exchange_coin")) == "1"
            anum = int(a.get("award_num") or 0)
        except Exception:
            continue
        if not is_ex or anum <= 0:
            continue
        for _ in range(anum):
            body = {"award_id": str(a.get("award_id")), "award_num": "1",
                    "award_type": str(a.get("award_type") or "1"),
                    "award_expire_at": str(a.get("award_expire_at") or "")}
            r = c.lucky_seven_exchange(body)
            if _ok(r):
                amt = _amount(r)
                ctx.success.append((f"幸运7 碎片兑换 {a.get('title') or a.get('award_id')}", amt))
                print(f"    ✅ 幸运7 碎片兑换 {a.get('title') or a.get('award_id')}" + (f" +{amt}" if amt else ""), flush=True)
            else:
                if ctx.verbose:
                    print(f"    · lucky7 碎片兑换: {_err(r)}", flush=True)
                break

    _l7_draw_all(c, ctx)


def _claim_new_read_tasks(c, ctx):
    """到点领取阅读任务 42~47（避免重复领）。"""
    done = ctx.__dict__.setdefault("_claimed_read", set())
    states, rd = _h5_read_states(c)
    for tid in READ_TASK_IDS:
        if str(states.get(tid)) == "2" and tid not in done:
            if ctx.claim(f"阅读任务 {tid}", c.read_task_reward(tid)):
                done.add(tid)
    return states, rd


def relay_all(c, ctx, deadline, listen_relay=True, read_wait=121):
    """统一接力（有界，到 deadline 退出）：

    - 听书券：每 32s 一次 report-with-listen(rrn=1) 累积 ~30s rd；进度满 100% 领券抽奖；5/5 或 rd 停滞即停。
    - 阅读时长：每 ~122s 一次 timing-report(rrn=4)（+120s），到点自动领 279~286 与 42~47；status=3 停。
    两者交错调度：到点先报阅读，再轮到听书 32s tick。
    """
    print("  ▸ 接力（幸运7 听书券 + 阅读时长）", flush=True)
    st_listen = "0"
    st_read = "0"
    for fn, attr in ((c.timing_report_listen, "st_listen"), (c.timing_report, "st_read")):
        try:
            r0 = fn(rrn="1", st="0")
            if _ok(r0):
                v = ((r0.get("data") or {}).get("st")) or "0"
                if attr == "st_listen":
                    st_listen = v
                else:
                    st_read = v
        except Exception:
            pass

    listen_done = not listen_relay
    read_done = False
    last_listen_rd = None
    last_read_t = 0.0
    read_rounds = 0
    next_listen_t = time.time() + 32
    first_read = True

    while time.time() + 3 < deadline:
        now = time.time()
        # --- 阅读 reading 到点 ---
        if not read_done and (first_read or now - last_read_t >= read_wait):
            if now + 2 < deadline:
                first_read = False
                last_read_t = time.time()
                r = c.timing_report(rrn="4", st=st_read)
                if _ok(r):
                    dd = r.get("data") or {}
                    st_read = dd.get("st") or st_read
                    read_rounds += 1
                    print(f"    timing 接力 第{read_rounds}轮: rd={dd.get('rd')} status={dd.get('status')} cn={dd.get('cn')}", flush=True)
                    mod, tasks = _app_reading_module(c)
                    for t in tasks:
                        if str(t.get("state")) == "2":
                            _claim_tier(c, ctx, t)
                    states, rd = _claim_new_read_tasks(c, ctx)
                    try:
                        if int(rd or 0) >= 180 and all(str(states.get(x)) == "1" for x in READ_TASK_IDS):
                            print("    阅读任务全部完成", flush=True)
                            read_done = True
                    except Exception:
                        pass
                    if str(dd.get("status")) == "3":
                        print("    阅读时长今日已达上限", flush=True)
                        read_done = True
                else:
                    if ctx.verbose:
                        print(f"    · timing: {_err(r)}", flush=True)
                    read_done = True
                continue
        if read_done and listen_done:
            break
        # --- 听书 listen 到点（32s tick）---
        if not listen_done and time.time() >= next_listen_t:
            if time.time() + 33 >= deadline:
                break
            d = _l7_state(c)
            tasks = _l7_tasks(d)
            t = tasks.get("listen")
            btn = _l7_btn(t) if t else ""
            if not t or btn == "3":
                print("    幸运7 听书已 5/5 或任务不存在，停听书", flush=True)
                listen_done = True
                continue
            if btn == "2":
                n = _l7_claim(c, ctx, "listen")
                if n:
                    _l7_draw_all(c, ctx)
                next_listen_t = time.time() + 1
                continue
            r = c.timing_report_listen(rrn="1", st=st_listen)
            next_listen_t = time.time() + 32
            if _ok(r):
                dd = r.get("data") or {}
                st_listen = dd.get("st") or st_listen
                d = _l7_state(c)
                tasks = _l7_tasks(d)
                t = tasks.get("listen")
                try:
                    rd_now = int(dd.get("rd") or 0)
                except Exception:
                    rd_now = None
                print(f"    listen 推进: rd={rd_now} 进度={t.get('progress') if t else '?'} "
                      f"{t.get('title') if t else ''}", flush=True)
                if last_listen_rd is not None and rd_now == last_listen_rd:
                    print("    听书 rd 停滞（今日 cap），停听书接力", flush=True)
                    listen_done = True
                last_listen_rd = rd_now
            else:
                if ctx.verbose:
                    print(f"    · report-with-listen: {_err(r)}", flush=True)
                listen_done = True
            continue
        time.sleep(1)
    return read_rounds


def stage_extra_claims(c, ctx):
    """兜底：再试一遍已知 H5 任务 id（已领/异常自动忽略）。"""
    for tid in ("22", "31", "100", "111", "115", "120"):
        ctx.claim(f"兜底 H5 {tid}", c.h5_task_reward(tid))


# ======================== 单账号主流程 ========================
def _coin_value(c):
    try:
        r = c.get_coins()
        d = (r or {}).get("data") or {}
        v = d.get("available_coins")
        if v is not None:
            return int(float(v))
    except Exception:
        pass
    try:
        w = (c.wallet() or {}).get("data") or {}
        return int(float(w.get("availableCoin") or 0))
    except Exception:
        return None


def _today_coin(c):
    try:
        w = (c.wallet() or {}).get("data") or {}
        return w.get("coin_today")
    except Exception:
        return None


def run_account(row, idx, total, opts):
    uid = str(row.get("uid") or "")
    proxy = row.get("proxy") or None
    c = Client(token=row.get("token", ""), reg=row.get("reg", ""), uid=uid,
               device=row.get("device") or {}, proxy=proxy)
    ctx = Ctx(verbose=opts["verbose"], dry=opts["dry_run"])
    who = f"账号{idx} {uid or '?'}"
    print(f"\n[{who}] 开始（{time.strftime('%Y-%m-%d %H:%M:%S')}）", flush=True)
    before = _coin_value(c)
    today_before = _today_coin(c)
    print(f"  起始余额 available={before} today={today_before}", flush=True)

    if opts["dry_run"]:
        # 只读预演
        try:
            tl = c.task_list_app()
            u = ((tl or {}).get("data") or {}).get("user") or {}
            print(f"  [dry] App 任务 coin={u.get('coin_data')} today={u.get('today_coin_data')}", flush=True)
            for m in ((tl or {}).get("data") or {}).get("module") or []:
                for t in (m.get("extend") or {}).get("task_list") or []:
                    print(f"  [dry]   档位 {t.get('task_id')} state={t.get('state')} total_coin={t.get('total_coin')}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  [dry] task_list_app 失败: {e}", flush=True)
        try:
            v2 = (c.task_list_h5() or {}).get("data") or {}
            for mod in v2.get("taskList") or []:
                for t in mod.get("list") or []:
                    print(f"  [dry] H5 {t.get('taskId')} {t.get('firstTitle')} isOver={t.get('isOver')}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  [dry] task_list_h5 失败: {e}", flush=True)
        try:
            d = _l7_state(c)
            print(f"  [dry] lucky7 lottery_num={d.get('lottery_num')} golden={d.get('golden_time')}", flush=True)
            for t in d.get("task_list") or []:
                print(f"  [dry]   幸运7 {t.get('task_type')} {t.get('title')} progress={t.get('progress')} btn={_l7_btn(t)}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  [dry] lucky7 失败: {e}", flush=True)
        return {"index": idx, "uid": uid, "ok": True, "dry": True, "before": before,
                "after": before, "delta": 0, "success": [], "lines": []}

    t0 = time.time()
    try:
        stage_sign(c, ctx)
        stage_wheel(c, ctx)
        stage_reading_tiers(c, ctx, read_rounds=opts["read_rounds"])
        stage_h5_tasks(c, ctx)
        stage_treasure(c, ctx)
        stage_113(c, ctx)
        stage_hidden(c, ctx, scan=opts["scan_hidden"], scan_max=opts["scan_max"], state_dir=opts.get("state_dir"))
        stage_ad_callback(c, ctx)
        stage_lucky7(c, ctx, coin_ticket=opts["coin_ticket"])
        if opts["relay_seconds"] > 0:
            deadline = time.time() + opts["relay_seconds"]
            relay_all(c, ctx, deadline, listen_relay=opts["listen_relay"])
        stage_extra_claims(c, ctx)
    except Exception as e:  # noqa: BLE001
        print(f"  ❌ 账号执行异常: {e}", flush=True)
        import traceback
        traceback.print_exc()

    after = _coin_value(c)
    today_after = _today_coin(c)
    delta = (after - before) if (after is not None and before is not None) else None
    elapsed = int(time.time() - t0)
    print(f"  结束余额 available={after} today={today_after} 净增={delta} 用时={elapsed}s", flush=True)
    return {"index": idx, "uid": uid, "ok": True, "before": before, "after": after,
            "today_before": today_before, "today_after": today_after,
            "delta": delta, "success": list(ctx.success), "elapsed": elapsed}

# ======================== 战报 / 通知 ========================
def _notify(title, text):
    if not _env_bool("QIMAO_NOTIFY", True):
        return
    try:
        from notify import sendNotify  # type: ignore
        sendNotify(title, text)
    except Exception:  # noqa: BLE001
        pass


def _report_lines(results, dry_run=False):
    lines = []
    if dry_run:
        lines.append("🐱 七猫免费小说 预演（只读）")
        return lines
    n_ok = sum(1 for r in results if r.get("ok"))
    total_delta = sum((r.get("delta") or 0) for r in results)
    total_succ = sum(len(r.get("success") or []) for r in results)
    num = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    for r in results:
        i = int(r.get("index") or 1)
        mark = num[i - 1] if 0 < i <= len(num) else f"{i}."
        uid = r.get("uid") or "?"
        delta = r.get("delta")
        d_txt = f"{delta:+d}" if isinstance(delta, int) else "?"
        succ = r.get("success") or []
        if succ:
            names = "、".join(x[0] for x in succ[:8])
            more = f" 等{len(succ)}项" if len(succ) > 8 else ""
            lines.append(f"{mark} 账号{uid} ✅ 余额 {r.get('before')}→{r.get('after')}（{d_txt}）｜{names}{more}")
        else:
            lines.append(f"{mark} 账号{uid} ✅ 余额 {r.get('before')}→{r.get('after')}（{d_txt}）｜无新增可领项")
    lines.append(f"🐱 合计：{n_ok}/{len(results)} 个账号完成，累计金币 {total_delta:+d}（成功项 {total_succ}）")
    return lines


# ======================== 入口 ========================
def _pick_state_dir():
    cands = []
    env_dir = os.environ.get("QIMAO_STATE_DIR")
    if env_dir:
        cands.append(env_dir)
    cands.append(os.path.join(_script_dir(), "qimao_all_tasks_data"))
    cands.append(os.path.join(os.path.expanduser("~"), ".qimao_all_tasks_data"))
    cands.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "qimao_all_tasks_data"))
    for d in cands:
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".write_test")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("ok")
            os.remove(probe)
            return os.path.abspath(d)
        except Exception:
            continue
    return None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    dry_run = _env_bool("QIMAO_DRY_RUN", False) or ("--dry-run" in argv) or ("--dry" in argv)
    verbose = _env_bool("QIMAO_VERBOSE", False) or ("--verbose" in argv) or ("-v" in argv)
    relay_seconds = _env_float("QIMAO_RELAY_SECONDS", 1200)
    for i, a in enumerate(argv):
        if a == "--relay-seconds" and i + 1 < len(argv):
            try:
                relay_seconds = float(argv[i + 1])
            except ValueError:
                pass
        elif a.startswith("--relay-seconds="):
            try:
                relay_seconds = float(a.split("=", 1)[1])
            except ValueError:
                pass
        elif a == "--no-relay":
            relay_seconds = 0
    profile_arg = None
    for i, a in enumerate(argv):
        if a == "--profile" and i + 1 < len(argv):
            profile_arg = argv[i + 1]
        elif a.startswith("--profile="):
            profile_arg = a.split("=", 1)[1]

    print("🐱══════════════════════════════════════════════🐱", flush=True)
    print("  七猫免费小说 v%s ｜ %s" % (VERSION, time.strftime("%Y-%m-%d %H:%M:%S")), flush=True)
    print("  协议版本 8.14 (81400)", flush=True)
    print("🐱══════════════════════════════════════════════🐱", flush=True)

    if sys.version_info < (3, 8):
        print("❌ 需要 Python 3.8+（当前 %s）" % sys.version.split()[0], flush=True)
        return 1

    accounts = []
    if profile_arg:
        if os.path.isdir(profile_arg):
            files = [os.path.join(profile_arg, f) for f in sorted(os.listdir(profile_arg))
                     if f.endswith(".json")]
            accounts = load_profile_files(files)
        else:
            accounts = load_profile_files([profile_arg])
    if not accounts:
        accounts = load_accounts_from_env()
    if not accounts:
        print("⚠️ 未配置账号：请在青龙「环境变量」添加 QIMAO_ACCOUNTS，或本地 --profile profile_phone.json", flush=True)
        return 0

    state_dir = _pick_state_dir()
    opts = {
        "dry_run": dry_run,
        "verbose": verbose,
        "relay_seconds": relay_seconds,
        "listen_relay": _env_bool("QIMAO_LUCKY7_LISTEN", True),
        "coin_ticket": _env_bool("QIMAO_LUCKY7_COIN_TICKET", False),
        "scan_hidden": _env_bool("QIMAO_SCAN_HIDDEN", True),
        "scan_max": _env_int("QIMAO_SCAN_MAX", 1000),
        "read_rounds": _env_int("QIMAO_READ_ROUNDS", 4),
        "state_dir": state_dir,
    }
    if state_dir:
        print("  状态目录：%s" % state_dir, flush=True)
    print("  读取到 %d 个账号%s" % (len(accounts), "（预演）" if dry_run else ""), flush=True)

    results = []
    for i, row in enumerate(accounts, 1):
        try:
            res = run_account(row, i, len(accounts), opts)
        except Exception as e:  # noqa: BLE001
            print(f"  ❌ 账号{i} 未捕获异常: {e}", flush=True)
            res = {"index": i, "uid": row.get("uid", ""), "ok": False, "before": None, "after": None,
                   "delta": None, "success": []}
        results.append(res)

    print("", flush=True)
    print("🐱════════════ 七猫免费小说 · 战报 ════════════🐱", flush=True)
    lines = _report_lines(results, dry_run=dry_run)
    for ln in lines:
        print(ln, flush=True)
    print("🐱══════════════════════════════════════════════🐱", flush=True)
    if state_dir and not dry_run:
        try:
            os.makedirs(os.path.join(state_dir, "reports"), exist_ok=True)
            fn = os.path.join(state_dir, "reports", "qimao_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
            with open(fn, "w", encoding="utf-8") as fh:
                json.dump({"version": VERSION, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                           "results": results}, fh, ensure_ascii=False, default=str)
        except Exception:
            pass
    title = "🐱 七猫免费小说战报" + ("（预演）" if dry_run else "")
    _notify(title, "\n".join(lines))
    n_ok = sum(1 for r in results if r.get("ok"))
    return 0 if (not results or n_ok > 0 or verbose) else 1


if __name__ == "__main__":
    raise SystemExit(main())

