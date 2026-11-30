#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
埃安 App 日常任务

┌─ 环境变量 ─────────────────────────────────────────────
│ AION_TOKEN          必填，登录会话凭证（token）
│                     多账号三种写法任选：
│                       ① 一条变量内用 @ 分隔：token1@token2@token3
│                       ② 添加多条同名变量（青龙会按 & 合并同名值）：
│                            AION_TOKEN = token1
│                            AION_TOKEN = token2
│                       ③ 换行分隔
│                     每个账号可追加手机号便于展示（可选）：
│                            token#13812345678
│ AION_DRY_RUN          1 = 演练模式：完整走一遍流程，不发任何网络请求
│ AION_QUESTIONNAIRE    1 = 自动完成「完善个人信息」任务（+20 积分，一次性）
│ AION_SOCIAL           1 = 启用每日社区任务（默认关）：评论 2 条 +2 积分、
│                          点赞 5 条 +1 积分（仅设为 1 时开启）
│ AION_BOX              1 = 连签盲盒达标自动开启（默认开，0 = 关闭）
│ AION_POST             1 = 发布一条动态尝试解锁「用车体验」任务（默认关）
│ AION_POST_CONTENT     发帖内容，默认一句中性日常动态
│ AION_FULL             1 = 额外输出 个人信息 / 活动列表 / 会员福利
│ AION_DELAY            相邻请求最小间隔秒数，默认 2，请勿低于 1
└────────────────────────────────────────────────────────
token 为登录会话凭证，失效后需重新获取后更新变量。
「认证爱车」「参与调研」为外部流程，脚本只浮出任务链接提醒人工完成。
定时任务示例：每天 8 点 →  0 8 * * *  python3 aion_ql.py

@auth: xiaohai
@date: 2026.11.30
"""
import base64
import hashlib
import json
import os
import re
import sys
import time

try:
    import requests
except ImportError:
    print("❌ 缺少 requests 库，请在青龙依赖管理中安装：requests")
    sys.exit(1)

# ---------------- 可调配置 ----------------
ENV_NAME = "AION_TOKEN"
BASE_URL = "https://www.gacne.com.cn/"
APP_VERSION = "3.9.25"
BUILD_VERSION = "235"
UA = "okhttp/3.14.9"
DELAY = max(1.0, float(os.environ.get("AION_DELAY") or 2))
DRY = os.environ.get("AION_DRY_RUN", "").strip() == "1"
DO_QUESTIONNAIRE = os.environ.get("AION_QUESTIONNAIRE", "").strip() == "1"
DO_SOCIAL = os.environ.get("AION_SOCIAL", "").strip() == "1"
DO_BOX = os.environ.get("AION_BOX", "1").strip() != "0"
DO_POST = os.environ.get("AION_POST", "").strip() == "1"
POST_CONTENT = os.environ.get("AION_POST_CONTENT", "").strip() or "日常打卡，一切顺利，大家出行注意安全~"
FULL = os.environ.get("AION_FULL", "").strip() == "1"

OK_CODES = {"0", "0000"}
SESSION_INVALID = {"4401", "4402", "406", "4002", "4005"}
TASK_TYPE = "TASK-INTEGRAL-SIGN-IN"

EP = {
    "signin":       "newv1/lifemain/task-mapi/sign-in",
    "task_detail":  "newv1/lifemain/task-mapi/sign-in/detail-new",
    "questionnaire": "newv1/lifemain/que-mapi/app/personal-questionnaires",
    "box_draw":     "newv1/lifemain/frontend/box/draw",
    "integral_balance": "newv1/lifemain/integral-mapi/integral/user-integral-balance",
    "integral_map":     "newv1/lifemain/integral-mapi/integral/user-integral-balance-map",
    "integral_list":    "newv1/lifemain/integral-mapi/integral/user-integral-list",
    "unread":       "newv1/lifemain/notice-mapi/notice/unReadCount",
    "mine":         "newv1/lifemain/user/frontend/index",
    "activity":     "newv1/cms/frontend/activity/req-list",
    "member_center": "newv1/lifemain/club/member/center",
    "dynamic_list": "newv1/cms/frontend/dynamic/list",
    "dynamic_liked": "newv1/cms/frontend/dynamic/liked",
    "comment_add":  "newv1/cms/frontend/comment/add",
    "dynamic_add":  "newv1/cms/frontend/dynamic/add-v3",
}

# 社区评论内容池（中性日常回应，按日期轮换避免重复刷屏）
COMMENT_POOL = [
    "内容很实用，感谢分享", "支持支持，写得不错", "学习了，感谢楼主分享",
    "不错不错，继续加油", "真实的使用感受，参考了", "收藏了，有空细细看",
    "同款车主路过，深有同感", "写得挺细的，赞一个", "干货满满，mark",
    "路过支持，祝用车愉快", "这个分享很有帮助", "好文，回头试试看",
]

# 「完善个人信息」问卷授权代填答案（一次性任务，+20 积分）
QUESTIONNAIRE_ANSWERS = {
    "gender": ["male"], "age": ["2"], "city": ["昆明市"],
    "occupation": ["employee"], "education": ["bachelor"], "income": ["10to20"],
    "hobbies": ["outdoor", "tech", "movie"],
    "socialPlatforms": ["douyin", "wechat", "bilibili"],
    "carInfoChannels": ["aionApp", "douyin", "autohome"],
    "hasCar": ["no"], "carBrand": ["domestic"], "carUsage": ["commute"],
    "replacePlan": ["noPlan"], "purchasePlan": ["1to3years"], "budget": ["10to20"],
    "preferCarType": ["newEnergy"], "preferBrands": ["domestic"],
    "purchaseFactors": ["price", "range", "smart"], "rangeExpectation": ["600to800"],
    "familyStructure": ["marriedNoChild"], "travelNeeds": ["daily", "weekend"],
    "childFeatures": ["childSeat", "storage"],
    "appPurpose": ["viewCar", "activity", "service"],
    "expectedFeatures": ["recommend", "realtime", "community"],
    "improvements": ["features", "usability"],
    "wantSocial": ["neutral"], "willShare": ["willing"],
    "willOffline": ["depends"], "willExperience": ["consider"],
}


class QLError(Exception):
    """业务失败：code + msg"""
    def __init__(self, code, msg):
        super().__init__("[%s] %s" % (code, msg))
        self.code = str(code)
        self.msg = msg or ""


# ---------------- AES-128-CBC 解密（纯标准库，无需 pycryptodome） ----------------
AES_KEY = b"E808A419369BE718"
AES_IV = b"2064F5F1F0E99F99"


def _gmul(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        a = ((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF
        b >>= 1
    return r


def _build_tables():
    sbox = [0] * 256
    for x in range(256):
        inv = 0 if x == 0 else next(y for y in range(1, 256) if _gmul(x, y) == 1)
        s = r = inv
        for _ in range(4):
            s = ((s << 1) | (s >> 7)) & 0xFF
            r ^= s
        sbox[x] = r ^ 0x63
    rsbox = [0] * 256
    for i, v in enumerate(sbox):
        rsbox[v] = i
    return sbox, rsbox


_SBOX, _RSBOX = _build_tables()
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _expand_key(key):
    w = [list(key[i * 4:i * 4 + 4]) for i in range(4)]
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // 4 - 1]
        w.append([a ^ b for a, b in zip(w[i - 4], t)])
    return [sum(w[r * 4:(r + 1) * 4], []) for r in range(11)]


def _shift_rows_inv(s):
    out = list(s)
    for r in range(1, 4):
        row = [s[r + 4 * c] for c in range(4)]
        row = row[-r:] + row[:-r]
        for c in range(4):
            out[r + 4 * c] = row[c]
    return out


def _mix_columns_inv(s):
    out = list(s)
    for c in range(4):
        a = s[4 * c:4 * c + 4]
        out[4 * c + 0] = _gmul(a[0], 14) ^ _gmul(a[1], 11) ^ _gmul(a[2], 13) ^ _gmul(a[3], 9)
        out[4 * c + 1] = _gmul(a[0], 9) ^ _gmul(a[1], 14) ^ _gmul(a[2], 11) ^ _gmul(a[3], 13)
        out[4 * c + 2] = _gmul(a[0], 13) ^ _gmul(a[1], 9) ^ _gmul(a[2], 14) ^ _gmul(a[3], 11)
        out[4 * c + 3] = _gmul(a[0], 11) ^ _gmul(a[1], 13) ^ _gmul(a[2], 9) ^ _gmul(a[3], 14)
    return out


def aes_cbc_decrypt(data_b64, key=AES_KEY, iv=AES_IV):
    """Base64(AES-128-CBC/PKCS7) → bytes；失败返回 None"""
    try:
        raw = base64.b64decode(data_b64)
        if len(raw) % 16:
            return None
        rks = _expand_key(key)
        out, prev = bytearray(), iv
        for bi in range(0, len(raw), 16):
            s = list(raw[bi:bi + 16])
            s = [a ^ b for a, b in zip(s, rks[10])]
            for rnd in range(9, 0, -1):
                s = [_RSBOX[b] for b in s]
                s = _shift_rows_inv(s)
                s = [a ^ b for a, b in zip(s, rks[rnd])]
                s = _mix_columns_inv(s)
            s = [_RSBOX[b] for b in s]
            s = _shift_rows_inv(s)
            s = [a ^ b for a, b in zip(s, rks[0])]
            out += bytes(x ^ y for x, y in zip(s, prev))
            prev = raw[bi:bi + 16]
        n = out[-1] if out else 0
        if 1 <= n <= 16 and out[-n:] == bytes([n]) * n:
            out = out[:-n]
        return bytes(out)
    except Exception:
        return None


# ---------------- 环境变量读取（多账号） ----------------
def read_env_values(name):
    """同名变量在青龙里会被 & 合并；/proc/self/environ 兜底收集原始重复条目"""
    vals = []
    try:
        with open("/proc/self/environ", "rb") as f:
            for ent in f.read().split(b"\x00"):
                if ent.startswith(name.encode() + b"="):
                    vals.append(ent.split(b"=", 1)[1].decode("utf-8", "replace"))
    except (OSError, ValueError):
        pass
    v = os.environ.get(name, "")
    if v and v not in vals:
        vals.append(v)
    return vals


class Account:
    def __init__(self, token, tel=""):
        self.token = token.strip()
        self.tel = tel.strip()
        # 每个账号生成稳定且互不相同的设备标识（不落盘，重跑不变）
        self.device_id = hashlib.md5((self.token + "|device").encode()).hexdigest()
        self.regid = "1a" + hashlib.md5((self.token + "|regid").encode()).hexdigest()[:28]

    @property
    def label(self):
        if re.fullmatch(r"[0-9]{11}", self.tel):
            return self.tel[:3] + "****" + self.tel[7:]
        return "未提供有效手机号"


def parse_accounts():
    accounts, seen = [], set()
    for big in read_env_values(ENV_NAME):
        for chunk in re.split(r"[@&\r\n]", big):
            chunk = chunk.strip()
            if not chunk:
                continue
            parts = chunk.split("#")
            token = parts[0].strip()
            tel = parts[1].strip() if len(parts) > 1 else ""
            if token and token not in seen:
                seen.add(token)
                accounts.append(Account(token, tel))
    return accounts


# ---------------- 演练模式（不发任何网络请求） ----------------
DRY_SIGN_AES_SAMPLE = ("VQqpsrxnsr/BKYAgAmEbs3YlyLZtgSxt0GuJKUvPDm9uiIUoqPxZGSeI6JY15nMU"
                       "my5R+MhuFP2S5bUvI+m2pw==")


class DryTransport:
    """按账号序号给出固定的模拟响应，覆盖：未签→签成→复核、密文响应、盲盒、社区任务、失效 token"""
    def __init__(self, idx):
        self.idx = idx
        self.signed = idx == 1  # 账号2 模拟"今日已签"
        self.q49_done = idx != 0  # 账号1 模拟任务49待完成
        self.box11_drawn = idx != 0  # 账号1 盲盒可开，其余已开过（模拟业务拒绝）

    def route(self, acc, method, path, params=None, body=None):
        idx = self.idx
        if acc.token == "EXPIRED000000000000000000000001":
            return {"code": "4401", "data": None, "msg": "登录已失效", "success": False}
        if path.endswith("personal-questionnaires"):
            self.q49_done = True
            return {"code": "0000", "data": "提交成功，获得20积分", "msg": "成功", "success": True}
        if path.endswith("task-mapi/sign-in"):
            if method == "GET":
                return {"code": "0000", "data": {"days": 7 if self.signed else 6, "isSignIn": self.signed,
                                                 "isSignInText": "今日已签到" if self.signed else "今日未签到",
                                                 "boxList": [{"boxId": 11, "signDay": 3},
                                                             {"boxId": 12, "signDay": 10}]},
                        "msg": "成功", "success": True}
            self.signed = True
            if idx == 2:  # 密文响应样本，走解密分支
                return {"code": "0000", "data": DRY_SIGN_AES_SAMPLE, "msg": "成功", "success": True}
            return {"code": "0000", "data": {"days": 7, "integral": 5}, "msg": "成功", "success": True}
        if path.endswith("box/draw"):
            if body and body.get("boxId") == 11 and not self.box11_drawn:
                self.box11_drawn = True
                return {"code": "0000", "data": {"prizeName": "10积分", "prizeType": 1}, "msg": "成功", "success": True}
            return {"code": "4001", "data": None, "msg": "盲盒已开启", "success": False}
        if path.endswith("dynamic/list"):
            posts = [{"dynamicId": 9001 + i, "content": "真实动态第%d条，用车日常分享" % i,
                      "isLiked": 1 if i % 3 == 0 else 0, "commentNumber": 3} for i in range(8)]
            return {"code": "0000", "data": {"dynamicBaseList": posts}, "msg": "成功", "success": True}
        if path.endswith("dynamic/liked"):
            return {"code": "0000", "data": {}, "msg": "成功", "success": True}
        if path.endswith("comment/add"):
            return {"code": "0000", "data": {"commentId": 777}, "msg": "成功", "success": True}
        if path.endswith("dynamic/add-v3"):
            return {"code": "0000", "data": {"dynamicId": 9527}, "msg": "成功", "success": True}
        if path.endswith("detail-new"):
            if idx == 0:  # 全任务待做：覆盖问卷/社区/外部链接/发帖分支
                tasks = [
                    {"taskId": "49", "title": "完善个人信息", "subTitle": "+20积分", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "去完善", "linkUrl": "", "integral": 20},
                    {"taskId": "50", "title": "认证爱车", "subTitle": "绑定爱车", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "去认证", "linkUrl": "https://a4anba.example/AA3k", "integral": 0},
                    {"taskId": "61", "title": "社区评论", "subTitle": "+2积分", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "去评论", "linkUrl": "", "integral": 2},
                    {"taskId": "62", "title": "点赞", "subTitle": "+1积分", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "去点赞", "linkUrl": "", "integral": 1},
                    {"taskId": "110", "title": "参与调研", "subTitle": "+30积分", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "去参与", "linkUrl": "https://survey.example/f/x1", "integral": 30},
                    {"taskId": "65", "title": "用车体验", "subTitle": "分享真实感受", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "未解锁", "linkUrl": "", "integral": 0},
                ]
            elif idx == 1:  # 社区任务已完成
                tasks = [
                    {"taskId": "61", "title": "社区评论", "subTitle": "+2积分", "taskStatus": "3",
                     "buttonStatus": 1, "buttonTip": "已完成", "linkUrl": "", "integral": 2},
                    {"taskId": "62", "title": "点赞", "subTitle": "+1积分", "taskStatus": "3",
                     "buttonStatus": 1, "buttonTip": "已完成", "linkUrl": "", "integral": 1},
                    {"taskId": "110", "title": "参与调研", "subTitle": "+30积分", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "去参与", "linkUrl": "https://survey.example/f/x1", "integral": 30},
                ]
            else:  # 账号3：仅评论待做 + 用车体验
                tasks = [
                    {"taskId": "61", "title": "社区评论", "subTitle": "+2积分", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "去评论", "linkUrl": "", "integral": 2},
                    {"taskId": "62", "title": "点赞", "subTitle": "+1积分", "taskStatus": "3",
                     "buttonStatus": 1, "buttonTip": "已完成", "linkUrl": "", "integral": 1},
                    {"taskId": "65", "title": "用车体验", "subTitle": "分享真实感受", "taskStatus": "1",
                     "buttonStatus": 0, "buttonTip": "未解锁", "linkUrl": "", "integral": 0},
                ]
            banners = [{"type": 3, "contents": [{"type": 4, "lock": 2, "tasks": tasks}]}]
            return {"code": "0000", "data": {"banners": banners}, "msg": "成功", "success": True}
        if path.endswith("user-integral-balance"):
            return {"code": "0000", "data": {"integral": 125, "freezeIntegral": 0}, "msg": "成功", "success": True}
        if path.endswith("user-integral-balance-map"):
            return {"code": "0000", "data": {"签到积分": 30, "社区积分": 95}, "msg": "成功", "success": True}
        if path.endswith("user-integral-list"):
            return {"code": "0000", "data": {"list": [
                {"transactionId": "72342313", "integralProject": "完善个人信息", "integralNumber": 20},
                {"transactionId": "72342314", "integralProject": "每日签到", "integralNumber": 5},
            ], "pagination": {"currentPage": 1, "total": 2}}, "msg": "成功", "success": True}
        if path.endswith("unReadCount"):
            return {"code": "0000", "data": {"unReadCount": 2}, "msg": "成功", "success": True}
        if path.endswith("user/frontend/index"):
            return {"code": "0000", "data": {"integral": 125, "balance": "8.00",
                    "user": {"nickname": "演练用户%d" % (idx + 1)},
                    "center": {"levelName": "V3", "memberStatus": 1}}, "msg": "成功", "success": True}
        if path.endswith("req-list"):
            return {"code": "0000", "data": {"list": [{"id": i, "title": "演练活动%d" % i} for i in range(3)],
                    "pagination": {"total": 3}}, "msg": "成功", "success": True}
        if path.endswith("member/center"):
            return {"code": "0000", "data": {"levelName": "V3"}, "msg": "成功", "success": True}
        return {"code": "0000", "data": {}, "msg": "成功", "success": True}


# ---------------- 协议客户端 ----------------
_LAST_REQ = 0.0


def _pace():
    global _LAST_REQ
    if DRY:
        return
    wait = DELAY - (time.monotonic() - _LAST_REQ)
    if wait > 0:
        time.sleep(wait)
    _LAST_REQ = time.monotonic()


class Client:
    def __init__(self, acc):
        self.acc = acc
        self.http = requests.Session()
        self.dry = DRY
        self.dryt = None

    def _headers(self):
        h = {
            "User-Agent": UA,
            "appVersion": APP_VERSION,
            "buildVersion": BUILD_VERSION,
            "systemVersion": "13",
            "deviceModel": "Android",
            "channel": "Android",
            "deviceId": self.acc.device_id,
            "jgRegisterId": self.acc.regid,
            "deviceToken": "",
            "Authorization": "Bearer " + self.acc.token,
            "PHPSESSID": "",
        }
        return h

    def _request(self, method, path, params=None, body=None):
        if self.dry:
            return self.dryt.route(self.acc, method, path, params, body)
        url = BASE_URL.rstrip("/") + "/" + path.lstrip("/")
        _pace()
        try:
            r = self.http.request(method, url, json=body, params=params, headers=self._headers(), timeout=30)
        except requests.RequestException as e:
            raise QLError("-1", "网络异常：%s" % e.__class__.__name__)
        if r.status_code >= 400:
            raise QLError(str(r.status_code), "HTTP %s" % r.status_code)
        try:
            return r.json()
        except ValueError:
            raise QLError("-1", "响应非 JSON")

    # ---- 端点封装 ----
    def signin_status(self):
        env = self._request("GET", EP["signin"], params={"taskTypeCode": TASK_TYPE})
        return self._unwrap(env)

    def signin_do(self):
        env = self._request("POST", EP["signin"], body={"taskTypeCode": TASK_TYPE, "version": APP_VERSION})
        return self._unwrap(env, allow_cipher=True)

    def task_list(self):
        env = self._request("POST", EP["task_detail"], body={"taskTypeCode": TASK_TYPE})
        d = self._unwrap(env) or {}
        tasks = []
        for b in d.get("banners", []):
            if b.get("type") == 3:
                for ct in b.get("contents", []):
                    tasks.extend(ct.get("tasks", []))
        return tasks

    def submit_questionnaire(self):
        qs = [{"questionId": qid, "answers": [{"value": v} for v in vals]}
              for qid, vals in QUESTIONNAIRE_ANSWERS.items()]
        body = {"done": True, "stayTime": "08:25", "currentStep": 5, "questions": qs}
        env = self._request("POST", EP["questionnaire"], body=body)
        return self._unwrap(env)

    def integral_balance(self):
        return self._unwrap(self._request("POST", EP["integral_balance"], body={}))

    def integral_map(self):
        return self._unwrap(self._request("POST", EP["integral_map"], body={}))

    def integral_records(self, page=1, size=5):
        env = self._request("POST", EP["integral_list"], body={"currentPage": page, "pageSize": size})
        return self._unwrap(env) or {}

    def unread(self):
        return self._unwrap(self._request("POST", EP["unread"], body={}))

    def mine(self):
        return self._unwrap(self._request("POST", EP["mine"], body={}))

    def activity(self):
        return self._unwrap(self._request("POST", EP["activity"],
                                          body={"currentPage": 1, "pageSize": 10, "type": 2}))

    def member_center(self):
        return self._unwrap(self._request("POST", EP["member_center"], body={}))

    # ---- 社区 / 盲盒 ----
    def dynamic_list(self, page=1, size=20):
        env = self._request("POST", EP["dynamic_list"], body={"currentPage": page, "pageSize": size})
        return (self._unwrap(env) or {}).get("dynamicBaseList") or []

    def like(self, dynamic_id):
        return self._unwrap(self._request("POST", EP["dynamic_liked"],
                                          body={"dynamicId": dynamic_id, "status": 1}))

    def comment(self, dynamic_id, content):
        return self._unwrap(self._request("POST", EP["comment_add"],
                                          body={"type": "1", "sourceId": dynamic_id, "content": content}))

    def post_dynamic(self, content):
        # 纯文字动态（附图为空列表）
        return self._unwrap(self._request("POST", EP["dynamic_add"],
                                          body={"content": content, "dynamicFileList": []}))

    def box_draw(self, box_id):
        return self._unwrap(self._request("POST", EP["box_draw"], body={"boxId": box_id, "type": 1}))

    @staticmethod
    def _unwrap(env, allow_cipher=False):
        code = str(env.get("code", ""))
        if code not in OK_CODES:
            raise QLError(code, env.get("msg") or "未知错误")
        data = env.get("data")
        if isinstance(data, str) and allow_cipher:
            raw = aes_cbc_decrypt(data)
            if raw is None:
                raise QLError("-1", "响应解密失败")
            try:
                data = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise QLError("-1", "响应解密后内容异常")
        return data


# ---------------- 输出辅助 ----------------
def pick(data, keys, default=None):
    """从 dict（或嵌套 dict）按候选键名取值"""
    if not isinstance(data, dict):
        return default
    for k in keys:
        if k in data and data[k] not in (None, ""):
            return data[k]
    for v in data.values():
        if isinstance(v, dict):
            got = pick(v, keys, None)
            if got is not None:
                return got
    return default


def task_done(t):
    return str(t.get("taskStatus")) == "3" or t.get("buttonStatus") == 1


def is_on(v):
    """宽松真值：兼容 1 / "1" / true / "true" 等返回形态"""
    return str(v).strip().lower() in ("1", "true", "yes")


def push_notify(title, content):
    try:
        from notify import send
        send(title, content)
        print("📨 已推送青龙通知")
    except Exception:
        print("📭 未启用青龙通知推送（如需推送请在面板配置通知服务）")


# ---------------- 单账号流程 ----------------
def run_account(c, idx, total):
    acc = c.acc
    print("\n" + "═" * 46)
    print("🏷️  账号 %d/%d · %s" % (idx, total, acc.label))
    lines = ["🏷️ 账号%d(%s)" % (idx, acc.label)]
    state = "✅"

    # 1) 签到
    st, st2 = {}, {}
    try:
        st = c.signin_status() or {}
        if st.get("isSignIn"):
            print("😴 今日已签到，连续 %s 天，跳过" % (st.get("days") or st.get("totalDays") or "?"))
            lines.append("😴 已签(连续%s天)" % (st.get("days") or "?"))
        else:
            r = c.signin_do()
            gain = pick(r, ["integral", "integralNumber", "score", "point"], "")
            gain_s = ("+%s 积分" % gain) if str(gain) != "" else ""
            print("🎯 签到成功 %s" % gain_s)
            st2 = c.signin_status() or {}
            print("🔥 复核：连续 %s 天 ✅" % (st2.get("days", "?")))
            lines.append("🎯 签到%s 连续%s天" % (gain_s, st2.get("days", "?")))
    except QLError as e:
        if e.code in SESSION_INVALID:
            print("🔑 token 已失效（%s），请重新获取后更新变量 %s" % (e.msg or e.code, ENV_NAME))
            lines.append("🔑 token 失效")
            return {"state": "🔑", "lines": lines}
        # 业务性拒绝（如账号状态限制）：跳过签到动作，继续后面的查询
        print("❌ 签到未成功：%s" % e)
        lines.append("❌ 签到失败(%s)" % (e.msg or e.code))
        state = "❌"

    # 1.5) 连签盲盒：达标即开；重复开启会返回业务错，忽略即可
    if DO_BOX:
        box_src = st2 if st2 else st
        days = box_src.get("days") or 0
        for bx in box_src.get("boxList") or []:
            bid, sd = bx.get("boxId"), bx.get("signDay") or 0
            if bid is None or (sd and days < sd):
                continue
            try:
                prize = c.box_draw(bid)
                desc = pick(prize, ["prizeName", "name", "integral", "title"], "")
                print("🎁 连签 %s 天盲盒开启：%s" % (sd or days, desc or json.dumps(prize, ensure_ascii=False)[:60]))
                lines.append("🎁 盲盒")
            except QLError as e:
                print("ℹ️ 盲盒 %s 未开启：%s" % (bid, e.msg or e.code))

    # 2) 任务中心
    try:
        tasks = c.task_list()
        done = [t for t in tasks if task_done(t)]
        todo = [t for t in tasks if not task_done(t)]
        print("📋 任务中心：%d/%d 完成" % (len(done), len(tasks)))
        for t in todo:
            reward = (" +%s积分" % t["integral"]) if t.get("integral") else ""
            print("   ⬜ %s%s（%s）" % (t.get("title"), reward, t.get("buttonTip") or "待完成"))
        lines.append("📋 任务%d/%d" % (len(done), len(tasks)))
        q49 = next((t for t in todo if str(t.get("taskId")) == "49"), None)
        if q49 and DO_QUESTIONNAIRE:
            r = c.submit_questionnaire()
            print("📝 完善个人信息：%s" % (r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)[:80]))
            lines.append("📝 问卷+20")
            if not DRY:
                time.sleep(2)
            tasks2 = c.task_list()
            t49 = next((t for t in tasks2 if str(t.get("taskId")) == "49"), None)
            if t49 and task_done(t49):
                print("✅ 任务49 复核完成")
        elif q49:
            print("ℹ️ 检测到「完善个人信息」待完成（+20积分），设置 AION_QUESTIONNAIRE=1 可自动完成")

        # 每日社区任务：点赞 62（5 条）/ 评论 61（2 条），只对列表里挂出的任务执行
        todo_ids = {str(t.get("taskId")) for t in todo}
        if DO_SOCIAL and (todo_ids & {"61", "62"}):
            posts = []
            try:
                posts = [p for p in c.dynamic_list()
                         if (p.get("dynamicId") or p.get("id")) and p.get("content") and not is_on(p.get("isLiked"))]
            except QLError as e:
                print("❌ 动态列表获取失败：%s" % e)
            day_seed = int(time.strftime("%y%m%d"))
            if posts and "62" in todo_ids:
                liked_n = 0
                for p in posts:
                    if liked_n >= 5:
                        break
                    pid = p.get("dynamicId") or p.get("id")
                    try:
                        c.like(pid)
                        liked_n += 1
                        print("👍 点赞动态「%s…」" % str(p.get("content"))[:14])
                    except QLError as e:
                        print("ℹ️ 点赞跳过：%s" % (e.msg or e.code))
                if liked_n:
                    lines.append("👍 点赞x%d" % liked_n)
            if posts and "61" in todo_ids:
                cm_n, used = 0, set()
                for i in range(len(posts)):
                    if cm_n >= 2:
                        break
                    text = COMMENT_POOL[(day_seed + i) % len(COMMENT_POOL)]
                    if text in used:
                        continue
                    used.add(text)
                    p = posts[i % len(posts)]
                    pid = p.get("dynamicId") or p.get("id")
                    try:
                        c.comment(pid, text)
                        cm_n += 1
                        print("💬 评论动态「%s…」：%s" % (str(p.get("content"))[:14], text))
                    except QLError as e:
                        print("ℹ️ 评论跳过：%s" % (e.msg or e.code))
                if cm_n:
                    lines.append("💬 评论x%d" % cm_n)

        # 外部流程任务：只浮出链接提醒人工完成
        for t in todo:
            tid = str(t.get("taskId"))
            link = t.get("linkUrl") or ""
            if tid == "50":
                print("🔗 认证爱车需真车完成第三方认证，请手动处理 %s" % link[:90])
                lines.append("🔗 爱车认证待人工")
            elif tid == "110":
                print("🔗 参与调研(+30积分)为外部问卷，请手动完成 %s" % link[:90])
                lines.append("🔗 调研+30待人工 %s" % link)
            elif tid == "65":
                if DO_POST:
                    try:
                        c.post_dynamic(POST_CONTENT)
                        print("📝 已发布动态，尝试解锁「用车体验」：%s" % POST_CONTENT[:20])
                        lines.append("📝 发帖")
                    except QLError as e:
                        print("❌ 发帖失败：%s" % e)
                else:
                    print("ℹ️ 「用车体验」未解锁（发帖类），AION_POST=1 可自动发一条动态尝试")
    except QLError as e:
        print("❌ 任务中心获取失败：%s" % e)

    # 3) 积分
    try:
        bal = c.integral_balance()
        val = pick(bal, ["integral", "integralNumber", "total", "balance", "value"], None)
        print("💰 积分余额：%s" % (val if val is not None else json.dumps(bal, ensure_ascii=False)[:80]))
        lines.append("💰 积分%s" % (val if val is not None else "?"))
        m = c.integral_map()
        if isinstance(m, dict) and m:
            print("📚 分类：%s" % json.dumps(m, ensure_ascii=False)[:120])
    except QLError as e:
        print("❌ 积分查询失败：%s" % e)

    # 4) 未读消息
    try:
        u = c.unread()
        n = pick(u, ["unReadCount", "unreadCount", "count", "num", "total"], 0)
        print("📭 未读消息：%s" % n)
    except QLError as e:
        print("❌ 未读消息查询失败：%s" % e)

    # 5) 附加信息（可选）
    if FULL:
        try:
            mine = c.mine() or {}
            nick = pick(mine, ["nickname", "nickName", "userName", "nick"], "")
            level = pick(mine, ["levelName"], "")
            print("👤 %s %s" % (nick, ("· " + str(level)) if level else ""))
        except QLError as e:
            print("❌ 个人信息查询失败：%s" % e)
        try:
            acts = c.activity() or {}
            lst = acts.get("list") or []
            print("🎉 进行中活动：%d 个" % (len(lst) if isinstance(lst, list) else 0))
        except QLError as e:
            print("❌ 活动列表查询失败：%s" % e)
        try:
            mc = c.member_center() or {}
            print("🎁 会员信息：%s" % json.dumps(mc, ensure_ascii=False)[:100])
        except QLError as e:
            print("❌ 会员信息查询失败：%s" % e)
        try:
            rec = c.integral_records()
            lst = rec.get("list") or []
            if lst:
                print("🧾 最近积分明细：")
                for it in lst[:3]:
                    num = str(it.get("integralNumber", "?"))
                    name = it.get("integralProject", "?")
                    sign = "+" if num.isdigit() else ""
                    print("   · %s %s%s" % (name, sign, num))
        except QLError as e:
            print("❌ 积分明细查询失败：%s" % e)

    return {"state": state, "lines": lines}


# ---------------- 主流程 ----------------
def main():
    print("🚗 埃安日常任务 · 青龙面板版" + ("（🧪 演练模式）" if DRY else ""))
    accounts = parse_accounts()
    if not accounts:
        print("\n⚠️ 未读取到账号，请配置环境变量 %s" % ENV_NAME)
        print("   示例：AION_TOKEN = token1@token2  或添加多条同名变量")
        sys.exit(1)
    print("🔎 共读取到 %d 个账号" % len(accounts))

    results = []
    for i, acc in enumerate(accounts, 1):
        c = Client(acc)
        if DRY:
            c.dryt = DryTransport(i - 1)
        try:
            results.append(run_account(c, i, len(accounts)))
        except Exception as e:  # noqa: BLE001
            print("💥 账号异常：%r" % (e,))
            results.append({"state": "💥", "lines": ["💥 账号%d 异常" % i]})

    # 汇总
    ok_n = sum(1 for r in results if r["state"] == "✅")
    bad_n = sum(1 for r in results if r["state"] in ("❌", "💥"))
    key_n = sum(1 for r in results if r["state"] == "🔑")
    print("\n" + "═" * 46)
    print("🏁 执行完毕：✅ %d · 🔑失效 %d · ❌失败 %d · 共 %d" % (ok_n, key_n, bad_n, len(accounts)))
    title = "🚗 埃安日常任务战报"
    content = ["🚗 埃安日常任务战报（%s）" % time.strftime("%m-%d %H:%M"), ""]
    for r in results:
        content.append(" · ".join(r["lines"]))
    if DRY:
        content.append("")
        content.append("🧪 本次为演练模式，未发送任何请求")
        print("📨 通知内容预览：\n%s" % "\n".join(content))
    else:
        push_notify(title, "\n".join(content))


if __name__ == "__main__":
    main()
