"""
🚗 广汽传祺 · 青龙面板
=================================

✨ 功能：每日签到 🎯 · 社区发帖 ✍️ · 帖子评论 💬 · 每日任务进度 📋
        福利任务 🎁 · G豆余额 🪙
🔧 特性：多账号 🔁 · 凭证自动续期 🔑 · AI 文案 🤖 · 滑块自动过码 🧩 ·
        通知推送 📮 · 演练模式 🧪

cron: 30 8 * * *

═══════════════ 环境变量（青龙 → 环境变量 → 新建） ═══════════════
┌──────────────────────────────────────────────────────────────┐
│ GAC_TOKEN     【必填】账号凭证，格式：refreshToken#accessToken │
│               多账号：① 同一变量用 @ 隔开 ② 新建多条同名变量  │
│ GAC_POST      【选填】仅设为 1 才提交发帖，默认关闭           │
│ GAC_REPLY     【选填】仅设为 1 才提交评论，默认关闭           │
│ GAC_AI_BASE_URL 【选填】OpenAI 兼容接口地址，如               │
│               https://api.openai.com/v1 或任意中转地址         │
│ GAC_AI_KEY      【选填】上述接口的 Key，如 sk-xxx             │
│               ★ 已开启的社区动作在未配置 AI 时使用内置文案池                 │
│ GAC_AI_MODEL    【选填】模型名，默认 gpt-4o-mini              │
│ GAC_AI_TEMPERATURE【选填】0-2 随机性，默认 0.9（更像真人）    │
│ GAC_CAPTCHA_SERVICE【选填】滑块平台：2captcha(默认)/          │
│               yescaptcha/capsolver                            │
│ GAC_CAPTCHA_KEY   【选填】上述平台 Key                        │
│               ★ 不填则中风险签到直接跳过（不影响发帖/评论）   │
│ GAC_CAPTCHA_MAX_RETRY【选填】过码重试次数，默认 2             │
│ GAC_POST_MIN_INTERVAL 【选填】发帖/评论最小间隔秒，默认 180   │
│ GAC_BLACKBOX  【选填】风控附加参数，一般留空即可              │
│ GAC_UA        【选填】自定义 User-Agent（与打码平台保持一致） │
│ GAC_NOTIFY    【选填】=0 关闭通知，默认开启                   │
│ GAC_DRY       【选填】=1 演练模式，不发真实请求/不调 AI       │
└──────────────────────────────────────────────────────────────┘

📌 凭证在 App 登录后生成（7 天有效）。脚本会在过期前自动换取新凭证，
   并缓存到同目录 gac_token_cache.json，日常无需维护环境变量；
   发帖/评论的冷却时间记在同目录 gac_state.json。

🧩 关于滑块：本服务端中风险走极验 v4（GeeTest v4）。脚本把风控预检返回
   的 captchaId 发给第三方打码平台，拿到 lot_number / captcha_output /
   pass_token / gen_time 四个票据回填提交，实现「自动过滑块」。

🤖 关于 AI：仅在开启发帖或评论后，才会使用 GAC_AI_* 大模型（OpenAI 兼容 chat 协议）；
   未配置或调用失败时自动退回内置「车主口语文案池」，任务不中断。

⚠️ 提醒：仅用于自有账号的协议研究。发帖内容会进入服务端审核队列，
   请遵守社区规范，不要用于批量灌帖或牟利。

@auth: xiaohai
@date: 2026.11.29
"""
import base64
import hashlib
import json
import os
import random
import re
import sys
import time

try:
    import requests
except ImportError:
    print("❌ 缺少 requests 库，请在青龙 → 依赖管理 → Python 中安装：requests")
    raise

# ── 协议常量 ────────────────────────────────────────────────
API_BASE = "https://next.gacmotor.com/app/"
APP_VERSION = "6.2.1"
APP_ID = "8c4131ff-e326-43ea-b333-decb23936673"
PARTNER_KEY = "a361588rt20dpol"
DEVICE_CONST = "46856407-b211-4a10-9cb2-5a9b94361614"
OS_VERSION = "13"
REFERER = "https://next.gacmotor.com/"
DEFAULT_UA = ("Mozilla/5.0 (Linux; Android 13; M2012K11AC Build/TKQ1.221114.001) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.5993.3 "
              "Mobile Safari/537.36 gacmotor/" + APP_VERSION)

ENV_TOKEN = "GAC_TOKEN"
ENV_BLACKBOX = "GAC_BLACKBOX"
ENV_NOTIFY = "GAC_NOTIFY"
ENV_DRY = "GAC_DRY"
ENV_AI_BASE = "GAC_AI_BASE_URL"
ENV_AI_KEY = "GAC_AI_KEY"
ENV_AI_MODEL = "GAC_AI_MODEL"
ENV_AI_TEMP = "GAC_AI_TEMPERATURE"
ENV_CAPTCHA_SERVICE = "GAC_CAPTCHA_SERVICE"
ENV_CAPTCHA_KEY = "GAC_CAPTCHA_KEY"
ENV_CAPTCHA_RETRY = "GAC_CAPTCHA_MAX_RETRY"
ENV_POST = "GAC_POST"
ENV_REPLY = "GAC_REPLY"
ENV_POST_INTERVAL = "GAC_POST_MIN_INTERVAL"
ENV_UA = "GAC_UA"

_HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(_HERE, "gac_token_cache.json")
STATE_FILE = os.path.join(_HERE, "gac_state.json")

REFRESH_WINDOW_MS = 30 * 60 * 1000     # 凭证剩余不足 30 分钟时提前续期
MIN_INTERVAL = 0.8                     # 两次请求最小间隔（秒），礼貌限频
SUCCESS_CODES = {"0", "0000"}
TOKEN_EXPIRED_CODES = {"E4000022", "30001", "30004"}

MISSION_NAMES = {0: "签到", 1: "发帖", 2: "评论", 3: "转发"}
WELFARE_TASKS = {
    "COMMUNITY_POST_SUBMITTED": ("社区发帖", 30),
    "COMMUNITY_POST_REPLY": ("社区评论", 20),
    "CIRCLE_ANSWER": ("圈子回答", 10),
    "ACCEPT_ANSWER": ("回答被采纳", 20),
}

# 内置口语文案池（AI 不可用时兜底）
POST_POOL = [
    "今天试驾了一圈M8，底盘质感真不错，隔音比老款好太多。",
    "周末带全家去露营，后备箱装得满满当当，家用够用。",
    "提车一个月，市区通勤油耗在预期之内，挺省的。",
    "内饰做工对得起这个价，缝线整齐，新车味儿不大。",
    "高速巡航120很稳，风噪控制得比我想的好。",
    "OTA又多了几个小功能，厂家还在持续优化，好评。",
    "车机语音反应比以前快，报个口令就能导航。",
    "首保做完了，4S店态度不错，没乱推销。",
    "雨天自动雨刮加雾灯一起用，视野清晰心里有底。",
    "后排翘二郎腿没问题，家用很合适。",
    "前脸挺精神，朋友见了都问是不是新款。",
    "跑长途座椅连续三小时腰不酸，加分。",
    "起步平顺，涡轮介入线性，没有突兀感。",
    "隔音玻璃真加分，高架聊天不用扯嗓子。",
    "表显油耗七个多，加92就行，用车成本不高。",
    "倒车影像清晰度不错，窄路入库有底了。",
]
REPLY_POOL = [
    "同款车主，握个爪🤝", "确实，这价位很能打。", "学习了，感谢分享！",
    "我准备周末去试驾看看。", "空间这块真没得黑。", "颜值在线，看着心动。",
    "油耗这么友好？关注了。", "OTA挺勤快，好评。", "做工对得起价格。",
    "看着不错，啥时候提的车？", "谢谢楼主，很有参考价值。",
    "这车家用绰绰有余。", "隔音好这点我太同意了。", "支持国产，加油！",
    "收藏了，等预算够也冲一台。", "楼主用车成本算得挺细。",
]

_last_req = 0.0
CACHE = {}
STATE = {}


# ── 小工具 ──────────────────────────────────────────────────
def _throttle(dry):
    global _last_req
    if dry:
        return
    gap = time.time() - _last_req
    if gap < MIN_INTERVAL:
        time.sleep(MIN_INTERVAL - gap)
    _last_req = time.time()


def mask_mobile(mobile):
    m = decode_mobile(mobile)
    if re.fullmatch(r"1\d{10}", m):
        return m[:3] + "****" + m[-4:]
    return (m[:4] + "****") if m else "未知"


def decode_mobile(mobile):
    """服务端部分字段为 Base64 编码，能解出手机号则还原。"""
    m = str(mobile or "")
    if re.fullmatch(r"[A-Za-z0-9+/=]{16,}", m):
        try:
            d = base64.b64decode(m).decode("utf-8", "ignore")
            if re.fullmatch(r"1\d{10}", d):
                return d
        except Exception:
            pass
    return m


def load_cache():
    global CACHE, STATE
    try:
        with open(CACHE_FILE, encoding="utf-8") as fh:
            CACHE = json.load(fh)
    except (OSError, ValueError):
        CACHE = {}
    try:
        with open(STATE_FILE, encoding="utf-8") as fh:
            STATE = json.load(fh)
    except (OSError, ValueError):
        STATE = {}


def _dump_json(path, obj):
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except OSError:
        pass


def save_cache():
    _dump_json(CACHE_FILE, CACHE)


def save_state():
    _dump_json(STATE_FILE, STATE)


def cooled_ok(key, min_gap):
    """距上次成功执行是否已过冷却期（避免发帖/评论超频或当天重复）。"""
    ts = int(STATE.get(key) or 0)
    return (not ts) or (int(time.time()) - ts >= min_gap)


def mark_action(key):
    STATE[key] = int(time.time())
    save_state()


def parse_accounts(raw):
    """解析环境变量为账号列表：@ / 换行分隔账号，# 等符号分隔字段。"""
    accounts = []
    chunks = [c.strip() for c in re.split(r"[@＠\r\n]+", raw or "") if c.strip()]
    for chunk in chunks:
        rt, at, unknown = "", "", []
        for seg in re.split(r"[#|,;，；]+", chunk):
            seg = seg.strip()
            if not seg:
                continue
            if seg.startswith("RT-"):
                rt = seg
            elif seg.startswith("AT-"):
                at = seg
            else:
                unknown.append(seg)
        if not (rt or at):                      # 无前缀时按顺序兜底
            if unknown:
                rt = unknown[0]
            if len(unknown) > 1:
                at = unknown[1]
        else:
            if not rt and unknown:
                rt = unknown[0]
            elif not at and unknown:
                at = unknown[0]
        if rt or at:
            accounts.append({"rt": rt, "at": at})
    return accounts


def next_reward(rules, days):
    """按连签天数取下一档奖励文案。"""
    if not rules:
        return None
    idx = days if isinstance(days, int) and days >= 0 else 0
    return rules[idx] if idx < len(rules) else rules[-1]


def clean_text(text, maxlen=150):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = re.sub(r"^[\"'“”‘’`]+|[\"'“”‘’`]+$", "", t)
    t = re.sub(r"[*_#>`]{2,}", "", t)
    return t.strip()[:maxlen]


def _pick(dct, *keys):
    for k in keys:
        v = dct.get(k)
        if v not in (None, ""):
            return v
    return ""


# ── 账号 ────────────────────────────────────────────────────
class Account:
    def __init__(self, idx, rt, at):
        self.idx = idx
        base = rt or at or str(idx)
        self.key = hashlib.md5(base.encode("utf-8")).hexdigest()[:12]
        rec = CACHE.get(self.key) or {}
        # 续期会轮换凭证，缓存中的比环境变量新，优先使用
        self.rt = rec.get("refreshToken") or rt
        self.at = rec.get("accessToken") or at
        self.expired = int(rec.get("expiredTime") or 0)
        self.device_id = rec.get("deviceId") or self._make_device_id()
        self.nick = f"账号{idx}"
        self.mobile = ""
        self.in_cache = bool(rec)

    def _make_device_id(self):
        h = hashlib.md5(("device" + self.key).encode("utf-8")).hexdigest()
        return str(int(h[:10], 16)).zfill(13) + h[10:16]

    def persist(self):
        CACHE[self.key] = {
            "refreshToken": self.rt,
            "accessToken": self.at,
            "expiredTime": self.expired,
            "deviceId": self.device_id,
            "nick": self.nick,
            "savedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        save_cache()


# ── 接口客户端 ──────────────────────────────────────────────
class ApiError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(f"[{code}] {message}")
        self.code = str(code)
        self.message = message
        self.data = data


class Client:
    def __init__(self, acc, blackbox="", dry=False, captcha=None):
        self.acc = acc
        self.blackbox = blackbox
        self.dry = dry
        self.captcha = captcha
        self.http = requests.Session()
        self.ua = os.environ.get(ENV_UA, "").strip() or DEFAULT_UA

    def _headers(self, token):
        ts = str(int(time.time() * 1000))
        nonce = f"{random.randint(0, 999999):06d}"
        sig = hashlib.md5((ts + token + nonce + APP_ID + DEVICE_CONST).encode()).hexdigest()
        api_sign = hashlib.md5((ts + PARTNER_KEY).encode()).hexdigest().upper()
        headers = {
            "Accept": "application/json",
            "User-Agent": self.ua,
            "Referer": REFERER,
            "deviceId": self.acc.device_id,
            "deviceCode": "",
            "operateSystem": "android",
            "platformNo": "Android",
            "osVersion": OS_VERSION,
            "version": APP_VERSION,
            "timestamp": ts,
            "appId": APP_ID,
            "nonce": nonce,
            "sig": sig,
            "deviceModel": "unknown",
            "registrationID": "",
            "api-sign": api_sign,
            "current-time": ts,
        }
        if token:
            headers["Authorization"] = "Bearer " + token
            headers["token"] = token
            headers["appToken"] = token
        return headers

    def call(self, method, path, body=None, query=None, auth=True, retry=True):
        token = self.acc.at if auth else ""
        data = None
        if method == "POST":
            payload = body if body is not None else {}
            data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if self.dry:
            doc = dry_route(method, path, token, body, query)
        else:
            _throttle(self.dry)
            headers = self._headers(token)
            headers["Content-Type"] = "application/json; charset=utf-8" if method == "POST" else "application/json"
            try:
                resp = self.http.request(method, API_BASE + path, headers=headers,
                                         params=query, data=data, timeout=20)
                doc = resp.json()
            except ValueError:
                raise ApiError("HTTP", f"HTTP {resp.status_code} 响应异常")
            except requests.RequestException as exc:
                raise ApiError("NETWORK", f"网络异常：{exc.__class__.__name__}")
        code = str(doc.get("resultCode", ""))
        if code in SUCCESS_CODES:
            return doc.get("data")
        if code in TOKEN_EXPIRED_CODES and auth and retry:
            if self.refresh():
                return self.call(method, path, body, query, auth, retry=False)
            raise ApiError(code, str(doc.get("resultMsg", "")) or "登录态已失效")
        raise ApiError(code, str(doc.get("resultMsg", "")) or f"业务失败({code})", doc.get("data"))

    def refresh(self):
        """凭证续期：需携带旧 accessToken 请求头 + refreshToken 请求体，成功后轮换。"""
        if not self.acc.rt:
            return False
        try:
            data = self.call("POST", "app-api/login/refreshAt",
                             body={"refreshToken": self.acc.rt},
                             auth=bool(self.acc.at), retry=False)
        except ApiError:
            return False
        if not (isinstance(data, dict) and data.get("accessToken")):
            return False
        self.acc.rt = data.get("refreshToken") or self.acc.rt
        self.acc.at = data["accessToken"]
        self.acc.expired = int(data.get("expiredTime") or 0)
        self.acc.persist()
        return True

    def ensure_fresh(self):
        """凭证临近过期时提前续期，避免任务中途失效。"""
        if not self.acc.expired:
            return
        remain = self.acc.expired - int(time.time() * 1000)
        if 0 < remain < REFRESH_WINDOW_MS and self.refresh():
            print(f"    🔑 凭证已自动续期，新有效期至 "
                  f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(self.acc.expired / 1000))}")

    def risk_check(self, event_id):
        return self.call("POST", "app-api/common/hcRiskControl/getRiskLevelCommonV1",
                         body={"eventId": event_id, "blackBox": self.blackbox},
                         auth=True) or {}

    def solve_risk(self, risk):
        """中风险时自动过极验 v4；低风险或无平台时返回 {}。返回票据（可能为空）。"""
        if str(risk.get("riskLevel", "")) != "mediumRiskLevel":
            return {}
        cid = str(_pick(risk, "captchaId", "captcha_id") or "")
        if self.dry:                                   # 演练模式直接给模拟票据
            return demo_ticket()
        if not (self.captcha and self.captcha.available):
            return None                                # None = 过不了
        return self.captcha.solve(cid, REFERER)


# ── AI 文案（OpenAI 兼容 chat 模式）──────────────────────────
class AIClient:
    def __init__(self, dry=False):
        self.dry = dry
        self.base = (os.environ.get(ENV_AI_BASE, "") or "").strip().rstrip("/")
        self.key = (os.environ.get(ENV_AI_KEY, "") or "").strip()
        self.model = (os.environ.get(ENV_AI_MODEL, "") or "").strip() or "gpt-4o-mini"
        try:
            self.temp = min(2.0, max(0.0, float(os.environ.get(ENV_AI_TEMP, "0.9"))))
        except ValueError:
            self.temp = 0.9
        self.http = requests.Session()
        self.ua = os.environ.get(ENV_UA, "").strip() or DEFAULT_UA

    @property
    def using_ai(self):
        return bool(self.base and self.key)

    def _endpoint(self):
        if self.base.endswith("/chat/completions"):
            return self.base
        if self.base.endswith("/v1"):
            return self.base + "/chat/completions"
        return self.base + "/v1/chat/completions"

    def chat(self, messages, temperature=None, max_tokens=512, timeout=40):
        if not self.using_ai or self.dry:
            return None
        headers = {"Authorization": f"Bearer {self.key}",
                   "Content-Type": "application/json",
                   "Accept": "application/json",
                   "User-Agent": self.ua}
        payload = {"model": self.model,
                   "messages": messages,
                   "temperature": self.temp if temperature is None else temperature,
                   "max_tokens": max_tokens}
        try:
            r = self.http.post(self._endpoint(), headers=headers, json=payload, timeout=timeout)
            r.raise_for_status()
            data = r.json()
            choice = ((data.get("choices") or [{}])[0].get("message") or {})
            content = choice.get("content")
            if isinstance(content, list):                      # 兼容分块返回
                content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
            return clean_text(content, 2000)
        except Exception as exc:
            print(f"    ⚠️ AI 调用失败（{exc.__class__.__name__}），退回内置文案池")
            return None

    @staticmethod
    def _parse_json(text):
        if not text:
            return None
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            return json.loads(m.group(0))
        except ValueError:
            return None

    def gen_post(self):
        """生成一条发帖文案。"""
        ai = self.chat([
            {"role": "system", "content":
                "你是广汽传祺车主社区的真人车主。用简体中文写一条随手发的社区短动态，"
                "10~35 字，口语自然，可带一个 emoji，聊用车体验/油耗/空间/自驾/车机/保养之一。"
                "禁止营销腔、禁止出现引号和换行，只输出文案本身。"},
            {"role": "user", "content": f"随机选一个话题写一篇，例如：{random.choice(POST_POOL)}"},
        ], temperature=max(self.temp, 0.9), max_tokens=80)
        text = clean_text(ai, 80)
        if text and len(text) >= 6:
            return text, "AI"
        return random.choice(POST_POOL), "内置池"

    def gen_reply(self, context=""):
        """针对帖子内容生成一条评论。"""
        ctx = clean_text(context, 120)
        ai = self.chat([
            {"role": "system", "content":
                "你是广汽传祺车主社区的真人车主，正在回帖。用简体中文写一条 6~22 字评论，"
                "口语、有情绪或反问，可带一个 emoji，只输出评论本身，不要引号。"},
            {"role": "user", "content": f"帖子内容：{ctx}" if ctx else "一条车主分享用车体验的热帖。"},
        ], temperature=max(self.temp, 0.9), max_tokens=60)
        text = clean_text(ai, 60)
        if text and len(text) >= 4:
            return text, "AI"
        return random.choice(REPLY_POOL), "内置池"


# ── 极验 v4 自动过码（2Captcha / YesCaptcha / CapSolver）─────
CAPTCHA_HOSTS = {
    "2captcha": "https://api.2captcha.com",
    "yescaptcha": "https://api.yescaptcha.com",
    "capsolver": "https://api.capsolver.com",
}


def demo_ticket():
    """演练模式下的假票据。"""
    return {"lotNumber": "DEMO-LOT", "captchaOutput": "DEMO-OUTPUT",
            "passToken": "DEMO-PASS", "genTime": str(int(time.time()))}


class CaptchaSolver:
    def __init__(self, dry=False):
        self.dry = dry
        svc = (os.environ.get(ENV_CAPTCHA_SERVICE, "") or "2captcha").strip().lower()
        self.service = svc if svc in CAPTCHA_HOSTS else "2captcha"
        self.host = CAPTCHA_HOSTS[self.service]
        self.key = (os.environ.get(ENV_CAPTCHA_KEY, "") or "").strip()
        try:
            self.max_retry = min(5, max(1, int(os.environ.get(ENV_CAPTCHA_RETRY, "2"))))
        except ValueError:
            self.max_retry = 2
        self.ua = os.environ.get(ENV_UA, "").strip() or DEFAULT_UA
        self.http = requests.Session()

    @property
    def available(self):
        return bool(self.key)

    def _build_task(self, captcha_id, referer):
        if self.service == "capsolver":
            return {"type": "GeeTestV4Task", "websiteURL": referer,
                    "websiteKey": captcha_id, "userAgent": self.ua}
        # 2captcha / YesCaptcha 同形：GeeTestTaskProxyless
        return {"type": "GeeTestTaskProxyless", "websiteURL": referer,
                "websiteKey": captcha_id, "userAgent": self.ua}

    @staticmethod
    def _normalize(sol):
        return {
            "lotNumber": str(_pick(sol, "lot_number", "lotNumber", "lot") or ""),
            "captchaOutput": str(_pick(sol, "captcha_output", "captchaOutput") or ""),
            "passToken": str(_pick(sol, "pass_token", "passToken") or ""),
            "genTime": str(_pick(sol, "gen_time", "genTime") or ""),
        }

    def solve(self, captcha_id, referer=REFERER):
        """返回 {lotNumber, captchaOutput, passToken, genTime}；失败返回 None。"""
        if not captcha_id:
            print("    ⚠️ 风控未返回 captchaId，无法过码")
            return None
        for attempt in range(1, self.max_retry + 1):
            ticket = self._solve_once(captcha_id, referer, attempt)
            if ticket:
                return ticket
            if attempt < self.max_retry:
                time.sleep(2 * attempt)
        return None

    def _solve_once(self, captcha_id, referer, attempt):
        try:
            body = {"clientKey": self.key, "task": self._build_task(captcha_id, referer)}
            if self.service == "capsolver":
                body = {"clientKey": self.key, "task": body["task"]}
            create = self.http.post(self.host + "/createTask", json=body, timeout=30).json()
        except Exception as exc:
            print(f"    ⚠️ 过码下单异常（第 {attempt} 次）：{exc.__class__.__name__}")
            return None
        if create.get("errorId"):
            print(f"    ⚠️ 过码下单失败：{create.get('errorDescription') or create}")
            return None
        task_id = create.get("taskId")
        if not task_id:
            print("    ⚠️ 过码平台未返回 taskId")
            return None
        for _ in range(24):                      # 最长等待 ~120 秒
            time.sleep(5)
            try:
                res = self.http.post(self.host + "/getTaskResult",
                                     json={"clientKey": self.key, "taskId": task_id},
                                     timeout=30).json()
            except Exception:
                continue
            if res.get("errorId"):
                print(f"    ⚠️ 过码结果报错：{res.get('errorDescription')}")
                return None
            status = res.get("status")
            if status == "ready" or (status is None and res.get("solution")):
                sol = res.get("solution")
                if not isinstance(sol, dict):
                    return None
                ticket = self._normalize(sol)
                if ticket["lotNumber"] and ticket["passToken"]:
                    print(f"    🧩 极验 v4 过码成功（第 {attempt} 次，{self.service}）")
                    return ticket
                print(f"    ⚠️ 过码返回字段不全：{list(sol)}")
                return None
            if status not in ("processing", "idle"):
                return None
        print("    ⚠️ 过码轮询超时")
        return None


# ── 社区发帖 / 评论 ─────────────────────────────────────────
class Community:
    """风控预检(eventId=note) → 加圈 → appsavepostHc 发帖/回复。"""

    POST_PUBLISH = "community-api/community/api/post/appsavepostHc"
    POST_LIST = "community-api/community/api/post/querylistorder"
    CH_RECOMMEND = "circle-api/community/api/communityChannelApply/recommendChannel"
    CH_ISJOIN = "circle-api/community/api/communityChannelApply/isJoin"
    CH_APPLY = "circle-api/community/api/communityChannelApply/apply"

    def __init__(self, client):
        self.c = client

    def pick_channel(self):
        """动态取一个可用圈子（不写死），必要时自动加入。返回 channelId 或 ''。"""
        try:
            rows = self.c.call("GET", self.CH_RECOMMEND, auth=True) or []
        except ApiError as exc:
            print(f"    ⚠️ 圈子列表获取失败：{exc.message}")
            return ""
        cands = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            cid = str(_pick(item, "channelId", "id", "channelInfoId") or "")
            if cid:
                cands.append((cid, _pick(item, "channelName", "name") or cid))
        random.shuffle(cands)
        for cid, name in cands[:5]:
            try:
                state = self.c.call("GET", self.CH_ISJOIN, query={"channelId": cid}, auth=True)
                if str(state) == "1":
                    print(f"    🏕️ 使用已加入圈子：{name}({cid})")
                    return cid
                self.c.call("POST", self.CH_APPLY, body={"channelIds": [cid]}, auth=True)
                print(f"    ➕ 已加入圈子：{name}({cid})")
                return cid
            except ApiError:
                continue
        print("    ⚠️ 没有可加入的圈子（可能都已下线）")
        return ""

    def _submit_body(self, text, channel_id="", parent=""):
        """风控预检 + 自动过码，产出提交体；高风险抛 ApiError，需过码却失败抛 ApiError。"""
        risk = self.c.risk_check("note")
        level = str(risk.get("riskLevel", ""))
        if level == "highRiskLevel":
            raise ApiError("RISK_HIGH", risk.get("toastMsg") or risk.get("riskMsg") or "风控拦截")
        ticket = self.c.solve_risk(risk)
        if ticket is None:
            raise ApiError("CAPTCHA", "需极验 v4 但未配置过码 Key 或过码失败")
        body = {
            "postType": "2",
            "postContent": json.dumps([{"text": text}], ensure_ascii=False),
            "contentWords": str(len(text)),
            "postTitle": "", "postId": str(parent or ""), "topicId": "",
            "channelInfoId": str(channel_id or ""), "columnId": "",
            "publishedTime": "", "contentImgNums": 0, "activityId": "",
            "lat": "", "lng": "", "address": "", "cityId": "",
            "captchaId": str(_pick(risk, "captchaId", "captcha_id") or ""),
            "lastReq": str(_pick(risk, "requestId", "request_id") or ""),
            "uuid": str(_pick(risk, "uuid") or ""),
            "captchaOutput": ticket.get("captchaOutput", ""),
            "genTime": ticket.get("genTime", ""),
            "lotNumber": ticket.get("lotNumber", ""),
            "passToken": ticket.get("passToken", ""),
        }
        return body

    def publish(self, text, channel_id):
        return self.c.call("POST", self.POST_PUBLISH,
                           body=self._submit_body(text, channel_id=channel_id), auth=True)

    def reply(self, text, parent_post_id):
        return self.c.call("POST", self.POST_PUBLISH,
                           body=self._submit_body(text, parent=parent_post_id), auth=True)

    @staticmethod
    def _post_text(item):
        raw = str(_pick(item, "postContent", "content", "title", "summary") or "")
        if raw.strip().startswith("["):
            try:
                raw = "".join(seg.get("text", "") for seg in json.loads(raw) if isinstance(seg, dict))
            except ValueError:
                pass
        return clean_text(raw, 200)

    def pick_post(self):
        """取一个可评论的帖子，返回 (postId, 文案) 或 ('', '')。"""
        for page in (1, 2):
            try:
                data = self.c.call("POST", self.POST_LIST,
                                   body={"pageNum": str(page), "pageSize": "20"}, auth=True) or {}
            except ApiError as exc:
                print(f"    ⚠️ 帖子列表获取失败：{exc.message}")
                return "", ""
            rows = data.get("list") if isinstance(data, dict) else data
            rows = [x for x in (rows or []) if isinstance(x, dict)]
            random.shuffle(rows)
            for item in rows:
                pid = str(_pick(item, "postId", "id") or "")
                if pid:
                    return pid, self._post_text(item)
        return "", ""


# ── 演练模式（GAC_DRY=1）：本地模拟服务端响应，不发起真实请求 ──
_DRY_SIGNED = {}
_DRY_POSTS = {}          # acc_key -> {channel, posted, replied, balance}


def _dry_no(token):
    m = re.search(r"(\d)", token or "")
    return m.group(1) if m else "0"


def _dry_token_bean(n):
    return {
        "accessToken": f"AT-fresh{n}",
        "refreshToken": f"RT-fresh{n}",
        "expiredTime": int(time.time() * 1000) + 7 * 86400 * 1000,
        "expiresIn": 604800,
        "userOneId": f"UO-DEMO-{n}",
        "mobile": base64.b64encode(f"1380000123{n}".encode()).decode(),
    }


def _dry_acc(token):
    k = _dry_no(token)
    return _DRY_POSTS.setdefault(k, {"channel": "", "posted": 0, "replied": 0})


def dry_route(method, path, token, body, query):
    t = token or ""
    n = _dry_no(t)
    st = _dry_acc(t)
    if path.endswith("login/refreshAt"):
        rt = (body or {}).get("refreshToken", "")
        if "dead" in rt:
            return {"resultCode": "E4000022", "resultMsg": "REFRESH_TOKEN_KEY已过期"}
        return {"resultCode": "0", "data": _dry_token_bean(_dry_no(rt))}
    if path.endswith("user/getLoginUser"):
        if "expired" in t or t == "AT-demo3":
            return {"resultCode": "E4000022", "resultMsg": "请先登录后再操作"}
        return {"resultCode": "0", "data": {
            "nickname": f"车主小{n}",
            "mobile": base64.b64encode(f"1380000123{n}".encode()).decode(),
            "userOneId": f"UO-DEMO-{n}", "cityId": "110100", "levelName": "LV1"}}
    if path.endswith("sign/signStatus"):
        return {"resultCode": "0", "data": _DRY_SIGNED.get(n, n == "2")}
    if path.endswith("sign/ruleList"):
        rules = [{"code": f"APP_DAILY_SIGN_{i}", "displayContent": f"连续签到{i}天",
                  "value": f"{v} G豆", "isChecked": False}
                 for i, v in enumerate([1, 2, 3, 5, 8, 10, 20], 1)]
        return {"resultCode": "0", "data": rules}
    if path.endswith("sign/countSignDays"):
        return {"resultCode": "0", "data": 8 if _DRY_SIGNED.get(n) else 7}
    if path.endswith("getRiskLevelCommonV1"):
        # 签到演示「中风险 → 自动过码」通路；发帖/评论走低风险
        if (body or {}).get("eventId") == "note":
            return {"resultCode": "0", "data": {"riskLevel": "noRiskLevel",
                                                "captchaId": "", "requestId": "req-n", "uuid": "u-n"}}
        return {"resultCode": "0", "data": {"riskLevel": "mediumRiskLevel",
                                            "captchaId": "cap-demo",
                                            "requestId": "req-demo", "uuid": "uuid-demo"}}
    if path.endswith("sign/submitHc"):
        if not (body or {}).get("lotNumber"):
            return {"resultCode": "50001", "resultMsg": "非法的操作"}
        _DRY_SIGNED[n] = True
        return {"resultCode": "0", "data": {"dayCount": 8, "operationValue": 5,
                                            "ruleCode": "APP_DAILY_SIGN_8"}}
    if path.endswith("recommendChannel"):
        return {"resultCode": "0", "data": [{"channelId": "102", "channelName": "M8车主圈"},
                                            {"channelId": "101", "channelName": "M6车主圈"},
                                            {"channelId": "999", "channelName": "已下线圈"}]}
    if path.endswith("isJoin"):
        cid = str((query or {}).get("channelId", ""))
        return {"resultCode": "0", "data": 1 if cid == st.get("channel") else 2}
    if path.endswith("communityChannelApply/apply"):
        cids = (body or {}).get("channelIds") or []
        if cids and str(cids[0]) != "999":
            st["channel"] = str(cids[0])
            return {"resultCode": "0", "data": None}
        return {"resultCode": "50001", "resultMsg": "圈子不存在或已下线"}
    if path.endswith("querylistorder"):
        posts = [{"postId": f"P{i}", "postContent": json.dumps([{"text": p}], ensure_ascii=False)}
                 for i, p in enumerate(POST_POOL[:6], 1)]
        return {"resultCode": "0", "data": {"list": posts}}
    if path.endswith("appsavepostHc"):
        b = body or {}
        if not b.get("postContent"):
            return {"resultCode": "50001", "resultMsg": "非法的操作"}
        if b.get("postId"):
            st["replied"] += 1
        else:
            st["posted"] += 1
        return {"resultCode": "0", "data": {"postId": f"NP{n}{st['posted']}", "status": 1}}
    if path.endswith("getUserMissionList"):
        rows = [
            {"itemType": 0, "finishedNum": 1 if _DRY_SIGNED.get(n) else 0, "total": 1, "value": 5},
            {"itemType": 1, "finishedNum": min(st["posted"], 1), "total": 1, "value": 50},
            {"itemType": 2, "finishedNum": min(st["replied"], 2), "total": 2, "value": 10},
            {"itemType": 3, "finishedNum": 0, "total": 1, "value": 10},
        ]
        return {"resultCode": "0", "data": rows}
    if path.endswith("getCommunityTask"):
        rows = [{"taskCode": "COMMUNITY_POST_SUBMITTED", "taskStatus": 1 if st["posted"] else 0},
                {"taskCode": "COMMUNITY_POST_REPLY", "taskStatus": 1 if st["replied"] else 0},
                {"taskCode": "CIRCLE_ANSWER", "taskStatus": 0},
                {"taskCode": "ACCEPT_ANSWER", "taskStatus": 0}]
        return {"resultCode": "0", "data": rows}
    if path.endswith("getUserGdou"):
        return {"resultCode": "0", "data": 100 + 10 * int(n) + 50 * st["posted"] + 20 * st["replied"]}
    if path.endswith("account/gdou/today"):
        return {"resultCode": "0", "data": {"nickName": f"车主小{n}",
                                            "points": str(5 * _DRY_SIGNED.get(n, 0) + 50 * st["posted"])}}
    return {"resultCode": "0", "data": None}


# ── 业务流程 ────────────────────────────────────────────────
def do_sign(client, rules, summary):
    """每日签到（含风控自动过码），返回状态文本标记。"""
    try:
        signed = bool(client.call("GET", "app-api/sign/signStatus", auth=True))
    except ApiError as exc:
        print(f"    ⚠️ 签到状态查询失败（{exc.message}），本轮跳过签到，避免误重复提交")
        return "skip"
    try:
        days = int(client.call("GET", "app-api/sign/countSignDays", auth=True) or 0)
    except (ApiError, TypeError, ValueError):
        days = 0

    if signed:
        print(f"    😴 今日已签到，累计 {days} 天，明天再来哦～")
        return "already"

    risk = client.risk_check("signIn")
    level = str(risk.get("riskLevel", ""))
    if level == "highRiskLevel":
        msg = risk.get("toastMsg") or risk.get("riskMsg") or "风控拦截"
        print(f"    🚫 签到被拦截：{msg}")
        return "blocked"

    ticket = client.solve_risk(risk)
    if ticket is None:
        print("    ⚠️ 触发极验 v4，未配置 GAC_CAPTCHA_KEY 或过码失败，本轮跳过签到")
        return "captcha"
    if ticket:
        print("    🧩 极验 v4 已自动通过，继续签到")

    nxt = next_reward(rules, days)
    hint = f"，下一档奖励：{nxt.get('displayContent')} {nxt.get('value')}" if nxt else ""
    print(f"    🎯 今日未签到（累计 {days} 天{hint}），提交中 ...")
    body = {"captchaId": str(_pick(risk, "captchaId") or ""),
            "lastReq": str(_pick(risk, "requestId") or ""),
            "uuid": str(_pick(risk, "uuid") or "")}
    body.update(ticket)
    try:
        res = client.call("POST", "app-api/sign/submitHc", body=body, auth=True) or {}
        gain = res.get("operationValue", "?")
        day_count = res.get("dayCount", days + 1)
        print(f"    🎉 签到成功！+{gain} G豆，已累计签到 {day_count} 天 ✨")
        summary.append(f"🎯 签到+{gain}")
        try:
            if client.call("GET", "app-api/sign/signStatus", auth=True):
                print("    ✅ 复核通过，签到状态已生效")
        except ApiError:
            pass
        return "signed"
    except ApiError as exc:
        print(f"    ❌ 签到提交失败：{exc}")
        return "fail"


def do_community(client, ai, min_gap, summary, *, post_enabled, reply_enabled):
    """按独立开关执行社区动作。"""
    com = Community(client)
    acc_key = client.acc.key

    if post_enabled:
        # ── 发帖 ──
        if cooled_ok(f"post_{acc_key}", min_gap):
            text, src = ai.gen_post()
            print(f"    ✍️ 发帖文案（{src}）：{text}")
            try:
                cid = com.pick_channel()
                if not cid:
                    print("    ⚠️ 无可用圈子，跳过发帖")
                    summary.append("✍️ 发帖跳过")
                else:
                    com.publish(text, cid)
                    mark_action(f"post_{acc_key}")
                    print("    ✅ 发帖已提交（进入审核队列，过审后计任务）")
                    summary.append("✍️ 发帖已提交")
            except ApiError as exc:
                print(f"    ❌ 发帖失败（{exc.code}）：{exc.message}")
                summary.append("✍️ 发帖失败")
        else:
            print(f"    ⏳ 发帖冷却中（间隔需 ≥{min_gap}s），跳过")
            summary.append("✍️ 发帖冷却")

    if post_enabled and reply_enabled:
        time.sleep(random.uniform(2.0, 4.0))

    if reply_enabled:
        # ── 评论 ──
        if cooled_ok(f"reply_{acc_key}", min_gap):
            pid, ctx = com.pick_post()
            if not pid:
                print("    ⚠️ 未取到可评论帖子，跳过评论")
                summary.append("💬 评论跳过")
            else:
                text, src = ai.gen_reply(ctx)
                print(f"    💬 评论文案（{src}）：{text}  ← 帖子 {pid[:12]}")
                try:
                    com.reply(text, pid)
                    mark_action(f"reply_{acc_key}")
                    print("    ✅ 评论已提交（进入审核队列）")
                    summary.append("💬 评论已提交")
                except ApiError as exc:
                    print(f"    ❌ 评论失败（{exc.code}）：{exc.message}")
                    summary.append("💬 评论失败")
        else:
            print(f"    ⏳ 评论冷却中（间隔需 ≥{min_gap}s），跳过")
            summary.append("💬 评论冷却")


def do_missions(client):
    try:
        rows = client.call("GET", "community-api/user/mission/getUserMissionList",
                           query={"place": 0}, auth=True) or []
        parts = []
        for item in rows:
            if isinstance(item, dict):
                name = MISSION_NAMES.get(item.get("itemType"), "任务")
                mark = "✅" if item.get("finishedNum", 0) >= item.get("total", 1) else "⏳"
                parts.append(f"{name}{item.get('finishedNum')}/{item.get('total')} "
                             f"(+{item.get('value')}G豆){mark}")
        if parts:
            print("    📋 每日任务：" + " · ".join(parts))
    except ApiError as exc:
        print(f"    ⚠️ 每日任务查询失败：{exc}")

    try:
        rows = client.call("GET", "activity/api/blindSignActivity/getCommunityTask", auth=True) or []
        parts = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            name, gdou = WELFARE_TASKS.get(item.get("taskCode"), (item.get("taskCode"), "?"))
            done = item.get("taskStatus") not in (0, None, "")
            parts.append(f"{name} {'✅' if done else f'待完成(+{gdou})'}")
        if parts:
            print("    🎁 福利任务：" + " · ".join(parts))
    except ApiError as exc:
        print(f"    ⚠️ 福利任务查询失败：{exc}")


def do_balance(client, summary):
    balance, today_pts = None, ""
    try:
        balance = int(client.call("GET", "app-api/user/getUserGdou", auth=True) or 0)
    except (ApiError, TypeError, ValueError):
        pass
    try:
        today = client.call("GET", "app-api/account/gdou/today", auth=True) or {}
        today_pts = str(today.get("points", "")).strip()
    except ApiError:
        pass
    if balance is not None:
        extra = f"（今日 +{today_pts}）" if today_pts else ""
        print(f"    🪙 G豆余额：{balance}{extra}")
        summary.append(f"🪙 余额 {balance}" + (f"(今+{today_pts})" if today_pts else ""))


def run_account(acc, blackbox, ai, captcha, rules, dry, min_gap, total, *,
                post_enabled=False, reply_enabled=False):
    """执行单个账号的全部任务，返回 (状态, 摘要)。"""
    client = Client(acc, blackbox, dry, captcha)
    print(f"\n════════ 🙋 {acc.nick}（{acc.idx}/{total}） ════════")
    try:
        client.ensure_fresh()
        profile = client.call("POST", "app-api/user/getLoginUser", auth=True) or {}
    except ApiError as exc:
        print(f"    ❌ 凭证失效（{exc.code}）：{exc.message}")
        print("    💡 请重新获取 accessToken / refreshToken 并更新 GAC_TOKEN")
        return "fail", f"❌ {acc.nick}：凭证失效（{exc.code}），请更新 GAC_TOKEN"

    acc.nick = profile.get("nickname") or acc.nick
    acc.mobile = profile.get("mobile") or ""
    print(f"    🙏 你好，{acc.nick}（{mask_mobile(acc.mobile)}）")
    if not acc.in_cache:
        acc.persist()
        acc.in_cache = True
    summary = []

    sign_state = do_sign(client, rules, summary)
    if post_enabled or reply_enabled:
        do_community(client, ai, min_gap, summary,
                     post_enabled=post_enabled, reply_enabled=reply_enabled)
    do_missions(client)
    do_balance(client, summary)

    sign_text = {"signed": "🎉 签到成功", "already": "😴 今日已签",
                 "captcha": "⚠️ 需过码已跳", "blocked": "🚫 被拦截",
                 "fail": "❌ 签到失败", "skip": "⚠️ 未签到"}[sign_state]
    brief = f"{sign_text} · " + " · ".join(summary) if summary else sign_text
    print(f"    🏁 {acc.nick} 完成：{brief}")
    return sign_state, f"{acc.nick}（{mask_mobile(acc.mobile)}）：{brief}"


def load_notify():
    """加载青龙自带通知模块 notify.py。"""
    try:
        from notify import send            # noqa
        return send
    except ImportError:
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    for p in ("/ql/data/scripts", "/ql/scripts", os.path.dirname(here), here):
        if os.path.isdir(p):
            sys.path.append(p)
            try:
                from notify import send    # noqa
                return send
            except ImportError:
                continue
    return None


def push_notify(dry, title, content):
    if os.environ.get(ENV_NOTIFY, "1").strip().lower() in ("0", "false", "no"):
        return
    send = load_notify()
    if not send:
        return
    try:
        send(title, content)
        print("📬 通知已推送")
    except Exception as exc:
        print(f"⚠️ 通知推送失败：{exc.__class__.__name__}")


# ── 入口 ────────────────────────────────────────────────────
def main():
    dry = os.environ.get(ENV_DRY, "").strip().lower() in ("1", "true", "yes") or "--dry" in sys.argv
    mode = "🧪 演练模式" if dry else "🚀 正式模式"
    print(f"🚗💨 广汽传祺启动 · {mode} · v{APP_VERSION}")

    accounts_raw = parse_accounts(os.environ.get(ENV_TOKEN, ""))
    if not accounts_raw:
        print("❌ 未配置账号。请添加环境变量 GAC_TOKEN，格式：refreshToken#accessToken")
        print("   多账号用 @ 隔开，或在青龙中新建多条同名 GAC_TOKEN 变量。")
        return 1
    print(f"📦 解析到 {len(accounts_raw)} 个账号")

    post_enabled = os.environ.get(ENV_POST, "").strip() == "1"
    reply_enabled = os.environ.get(ENV_REPLY, "").strip() == "1"
    print(f"✍️ 社区发帖：{'开启' if post_enabled else '关闭'} · "
          f"💬 评论：{'开启' if reply_enabled else '关闭'}")

    ai = AIClient(dry) if post_enabled or reply_enabled else None
    if ai is None:
        print("🤖 AI 文案：社区动作已关闭，不调用模型")
    elif ai.using_ai:
        print(f"🤖 AI 文案：已启用 chat 模式（model={ai.model}, temp={ai.temp}）")
    else:
        print("🤖 AI 文案：未配置 GAC_AI_BASE_URL/GAC_AI_KEY，使用内置文案池")

    captcha = CaptchaSolver(dry)
    if captcha.available:
        print(f"🧩 滑块过码：已启用（platform={captcha.service}, 重试 {captcha.max_retry} 次）")
    else:
        print("🧩 滑块过码：未配置 GAC_CAPTCHA_KEY，中风险签到将跳过")

    try:
        min_gap = max(1, int(os.environ.get(ENV_POST_INTERVAL, "180")))
    except ValueError:
        min_gap = 180

    load_cache()
    blackbox = os.environ.get(ENV_BLACKBOX, "").strip()
    rules = []
    try:
        rules = Client(Account(0, "", ""), blackbox, dry).call(
            "GET", "app-api/sign/ruleList", auth=False) or []
    except Exception:
        rules = []

    results, ok_count, dead_count = [], 0, 0
    for i, acc_pair in enumerate(accounts_raw, 1):
        acc = Account(i, acc_pair["rt"], acc_pair["at"])
        acc.nick = f"账号{i}"
        try:
            state, brief = run_account(acc, blackbox, ai, captcha, rules, dry, min_gap,
                                       len(accounts_raw), post_enabled=post_enabled,
                                       reply_enabled=reply_enabled)
        except Exception as exc:
            state, brief = "fail", f"❌ {acc.nick}：执行异常（{exc.__class__.__name__}）"
            print(f"    💥 执行异常：{exc}")
        results.append(brief)
        if state == "fail":
            dead_count += 1
        else:
            ok_count += 1
        if not dry and i < len(accounts_raw):
            time.sleep(random.uniform(1.5, 3.0))

    title = "🚗 广汽传祺签到任务"
    report = (f"🚗 广汽传祺任务报告 · {time.strftime('%Y-%m-%d %H:%M')}\n"
              + "\n".join(results)
              + f"\n\n🏁 完成：成功 {ok_count} · 失败 {dead_count}")
    print("\n📢 ────────── 战报汇总 ──────────")
    for r in results:
        print(f"    {r}")
    print(f"    🏁 完成：成功 {ok_count} · 失败 {dead_count}")
    if not dry:
        push_notify(dry, title, report)
    else:
        print("🧪 演练模式结束，未推送通知、真实请求未发出")
    return 0


if __name__ == "__main__":
    sys.exit(main())
