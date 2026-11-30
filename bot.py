import os
import io
import html
import json
import random
import sqlite3
import asyncio
import logging
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)
from google import genai
from google.genai import types

try:
    from gtts import gTTS
except Exception:
    gTTS = None

load_dotenv()

TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
MINI_APP_URL = (os.getenv("MINI_APP_URL") or "").strip()
IBAN_ACCOUNT = (os.getenv("IBAN_ACCOUNT") or "").strip()
ADMIN_ID_RAW = (os.getenv("ADMIN_ID") or "").strip()
ADMIN_ID = int(ADMIN_ID_RAW) if ADMIN_ID_RAW.isdigit() else 0
VIP_PRICE = (os.getenv("VIP_PRICE_TEXT") or "1 دينار").strip() or "1 دينار"
VIP_DAYS = 30
FREE_DAILY_PLAYS = 3

TZ = ZoneInfo("Asia/Tehran")
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
MALE_VOICE_NAME = (os.getenv("MALE_VOICE_NAME") or "Charon").strip() or "Charon"

DB_DIR = os.path.join(os.getcwd(), "data")
os.makedirs(DB_DIR, exist_ok=True)
DB_PATH = os.path.join(DB_DIR, "kids_salah_v8.db")

OBLIGATORY_PRAYERS = ["الصبح", "الظهر", "العصر", "المغرب", "العشاء"]


def prayer_niyyah(prayer_name: str) -> str:
    return f"أصلي صلاة {prayer_name} قربة إلى الله تعالى"


LEVELS = {
    "age_4_6": "🩷 براعم (4–6 سنوات)",
    "age_7_10": "🩵 أبطال (7–10 سنوات)",
    "age_11_plus": "💜 فرسان (11+ سنة)",
}

RANKS = [
    (0, "🌱 برعم النور"),
    (15, "⭐ نجم الوضوء"),
    (35, "🏅 بطل الصلاة"),
    (60, "👑 فارس المحراب"),
]

VOICE_PROMPTS_4_6 = [
    ("💧 🩷 🚿", "أهلاً يا بطل! نبدأ الوضوء بالنية في القلب ثم غسل الوجه."),
    ("🕌 💚 📖", "في الصلاة نقرأ سورة الحمد ثم سورة الإخلاص فقط."),
    ("✨ 🧡 🙏", "أصلي صلاة الصبح قربة إلى الله تعالى. أحسنت يا بطل!"),
]

SPOT_ERROR_GAMES = [
    {
        "scene": "🩵 مشهد في الصلاة: قرأت سورة الحمد، ثم أردت قراءة سورة إضافية من خارج الحمد والإخلاص. أين الخطأ؟",
        "options": [
            ("🚫 قراءة سورة خارج الحمد والإخلاص", True, "⚡ سريع وذكي! نلتزم بسورتي الحمد والإخلاص فقط."),
            ("✅ الوقوف بخشوع", False, "🧡 هذا ليس خطأً."),
            ("✨ ذكر التسليم في النهاية", False, "🧡 التسليم في نهاية الصلاة بالصيغة المعتمدة."),
        ],
    },
    {
        "scene": "🩷 مشهد في الوضوء: غسلت قدميك بالماء والصابون ونسيت المسح من أطراف الأصابع. أين الخطأ؟",
        "options": [
            ("🚫 غسل القدمين بدل مسحهما من الأصابع", True, "⚡ رائع! في الوضوء نمسح القدمين من أطراف الأصابع."),
            ("💧 استخدام ماء نقي", False, "🧡 استخدام الماء النقي صحيح."),
            ("🌟 نية القربة إلى الله", False, "🧡 النية في القلب أساس صحيح."),
        ],
    },
]

STORY_SCENES = [
    {
        "title": "💧 قصة قطرة الماء الذكية",
        "story": "🩷 استيقظت لصلاة الصبح والماء في الإبريق قليل! كيف تبدأ وضوءك بترتيب صحيح؟",
        "options": [
            ("💛 نية في القلب ثم غسل الوجه من الأعلى للأسفل", True, "🌟 رائع! النية في القلب والوجه من الأعلى للأسفل."),
            ("🩵 غسل اليد اليسرى قبل الوجه", False, "🧡 تذكّر: بعد النية نبدأ بغسل الوجه أولاً."),
            ("💜 مسح الرأس قبل غسل الوجه", False, "🧡 الترتيب مهم: الوجه أولاً ثم اليدان ثم الرأس والقدمان."),
        ],
    },
    {
        "title": "🕌 مغامرة نية الصلاة والركعة الثانية",
        "story": "🩵 وقفت في صلاة الظهر ونويت في قلبك: «أصلي صلاة الظهر قربة إلى الله تعالى»، وفي الركعة الثانية قرأت سورة الحمد. ما السورة التالية؟",
        "options": [
            ("💚 قراءة سورة الإخلاص ثم الركوع", True, "🎉 أحسنت! الحمد ثم الإخلاص فقط، ثم نكمل الركعة."),
            ("💛 قراءة سورتين طويلتين من خارج خطتنا", False, "💛 في بوتنا نعتمد سورتي الحمد والإخلاص فقط."),
            ("💜 السجود مباشرة دون ركوع", False, "🧡 بعد القراءة ننحني للركوع أولاً."),
        ],
    },
    {
        "title": "✨ تحدي ختام الصلاة",
        "story": "💜 أنهيت التشهد الأخير وأردت التسليم بالصيغة المعتمدة لدينا. أي ترتيب للتسليم صحيح؟",
        "options": [
            (
                "🧡 النبي ← عباد الله الصالحين ← عليكم ورحمة الله وبركاته",
                True,
                "🏆 ممتاز! هذا هو ترتيب التسليم المعتمد لدينا خطوة بخطوة.",
            ),
            (
                "💚 عليكم ورحمة الله وبركاته فقط",
                False,
                "💛 التسليم يضم الجمل الثلاث بالترتيب المحدد.",
            ),
            (
                "🩵 الله أكبر ثم السلام",
                False,
                "🧡 الله أكبر في البداية، أما التسليم ففي النهاية.",
            ),
        ],
    },
]

ORDER_CHALLENGES = [
    {
        "title": "🧩 رتب خطوات الوضوء",
        "items": [
            ("1", "💛 النية في القلب + غسل الوجه"),
            ("2", "💚 غسل اليد اليمنى ثم اليسرى"),
            ("3", "💜 مسح الرأس ثم القدمين"),
        ],
    },
    {
        "title": "🧩 رتب خطوات الصلاة",
        "items": [
            ("1", "🩵 نية الصلاة + تكبيرة الإحرام + الحمد والإخلاص"),
            ("2", "🧡 الركوع ثم السجود"),
            ("3", "💜 التشهد ثم التسليم"),
        ],
    },
]

EXAMS_BY_LEVEL = {
    "age_4_6": [
        {
            "q": "🩷 💧 بعد الوجه نغسل أولاً؟",
            "a": "💚 ✋ اليد اليمنى",
            "b": "💛 🦶 القدمين",
            "c": "💜 🧠 الرأس",
            "d": "🧡 ❌ لا شيء",
            "correct": "a",
        },
        {
            "q": "🩵 📖 أي سورتين نقرأهما في الصلاة؟",
            "a": "💛 الحمد والإخلاص",
            "b": "💚 الفيل فقط",
            "c": "💜 قريش فقط",
            "d": "🧡 العصر فقط",
            "correct": "a",
        },
        {
            "q": "💜 🌅 ما نية صلاة الصبح؟",
            "a": f"🧡 {prayer_niyyah('الصبح')}",
            "b": "💚 شكراً لله",
            "c": "💛 صباح الخير",
            "d": "🩵 مع السلامة",
            "correct": "a",
        },
    ],
    "age_7_10": [
        {
            "q": "🩵 ما الترتيب الصحيح بعد غسل اليد اليسرى في الوضوء؟",
            "a": "💚 مسح الرأس ثم مسح القدمين",
            "b": "💛 مسح القدمين ثم مسح الرأس",
            "c": "💜 غسل الوجه مرة أخرى",
            "d": "🧡 الانتهاء دون مسح",
            "correct": "a",
        },
        {
            "q": "🧡 كيف ننوي صلاة المغرب بتغيير اسم الصلاة؟",
            "a": f"🩵 {prayer_niyyah('المغرب')}",
            "b": "💚 أصلي صلاة المغرب فقط",
            "c": "💛 السلام عليكم ورحمة الله وبركاته",
            "d": "💜 أشهد أن لا إله إلا الله",
            "correct": "a",
        },
        {
            "q": "💚 ما السورة الثانية المقررة معنا بعد سورة الحمد؟",
            "a": "💜 سورة الإخلاص",
            "b": "💛 سورة الناس",
            "c": "🩵 سورة الفلق",
            "d": "🧡 سورة الكوثر",
            "correct": "a",
        },
        {
            "q": "💜 ما الجملة الأولى في التسليم؟",
            "a": "💛 السلام عليك أيها النبي ورحمة الله وبركاته",
            "b": "💚 السلام علينا وعلى عباد الله الصالحين",
            "c": "🩵 السلام عليكم ورحمة الله وبركاته",
            "d": "🧡 الله أكبر",
            "correct": "a",
        },
    ],
    "age_11_plus": [
        {
            "q": "💜 كيف تكون نية صلاة العشاء؟",
            "a": f"🩵 {prayer_niyyah('العشاء')}",
            "b": "💛 في رفع الصوت فقط",
            "c": "💚 بعد التسليم فقط",
            "d": "🧡 في السجدة الأولى فقط",
            "correct": "a",
        },
        {
            "q": "🩷 كيف يكون مسح القدمين في الوضوء؟",
            "a": "💚 من أطراف الأصابع إلى الكعبين/المفصل باليد المناسبة",
            "b": "💛 من الكعب إلى الأصابع بالماء الجديد",
            "c": "🩵 غسل بالماء والصابون",
            "d": "🧡 مسح قدم واحدة فقط",
            "correct": "a",
        },
        {
            "q": "🩵 ما ترتيب جمل التسليم الثلاث؟",
            "a": "🧡 النبي ← عباد الله الصالحين ← عليكم ورحمة الله وبركاته",
            "b": "💚 عليكم ← النبي ← عباد الله الصالحين",
            "c": "💛 عباد الله ← عليكم ← النبي",
            "d": "💜 السلام عليكم فقط",
            "correct": "a",
        },
        {
            "q": "💚 ما السورتان المعتمدتان للقراءة في البوت؟",
            "a": "💜 الحمد ثم الإخلاص",
            "b": "💛 الحمد ثم الفيل",
            "c": "🩵 الإخلاص فقط",
            "d": "🧡 الحمد فقط",
            "correct": "a",
        },
    ],
}

ACTIVE_EXAMS = {}
ACTIVE_ORDERS = {}
WAITING_CODE = set()

COACH_SYSTEM = """
أنت معلّم لطيف ومحفّز للأطفال لتعليم الوضوء والصلاة على المذهب الجعفري بأسلوب قصصي مشوّق.
- لا تذكر أي أسماء مصادر أو كتب أو مواقع.
- استخدم سورتي الحمد والإخلاص فقط عند الحديث عن القراءة في الصلاة.
- لا تضع أذكار الوضوء.
- نية الصلاة الواجبة تكون بصيغة: «أصلي صلاة [اسم الصلاة] قربة إلى الله تعالى» مع تغيير اسم الصلاة (الصبح، الظهر، العصر، المغرب، العشاء).
- استخدم التسليم بهذه الصيغة:
  السلام عليك أيها النبي ورحمة الله وبركاته
  السلام علينا وعلى عباد الله الصالحين
  السلام عليكم ورحمة الله وبركاته
- استخدم ألواناً وإيموجي محببة للأطفال (🩷 🩵 💛 💚 💜 🧡 ⭐ 🏆) واجعل الشرح قصيراً وممتعاً.
"""

client = (
    genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=60000))
    if GEMINI_API_KEY
    else None
)
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def is_admin(uid: int) -> bool:
    return bool(ADMIN_ID and uid == ADMIN_ID)


def now_local():
    return datetime.now(TZ)


def today_str():
    return now_local().strftime("%Y-%m-%d")


def rank_for_stars(stars: int) -> str:
    cur = RANKS[0][1]
    for min_s, title in RANKS:
        if stars >= min_s:
            cur = title
    return cur


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with db() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS kids_profiles(
                user_id INTEGER PRIMARY KEY,
                level TEXT DEFAULT 'age_7_10',
                stars INTEGER DEFAULT 0,
                gems INTEGER DEFAULT 0,
                daily_date TEXT DEFAULT '',
                daily_plays INTEGER DEFAULT 0,
                vip_until TEXT DEFAULT '',
                last_exam_score TEXT DEFAULT 'لم يُمتحن بعد',
                updated_at TEXT
            )"""
        )
        c.execute(
            """CREATE TABLE IF NOT EXISTS parent_codes(
                code TEXT PRIMARY KEY,
                days INTEGER DEFAULT 30,
                used_by INTEGER DEFAULT 0,
                used_at TEXT DEFAULT ''
            )"""
        )


def get_profile(uid: int):
    t = today_str()
    with db() as c:
        row = c.execute("SELECT * FROM kids_profiles WHERE user_id=?", (uid,)).fetchone()
        if not row:
            c.execute(
                "INSERT INTO kids_profiles(user_id, daily_date, updated_at) VALUES(?, ?, ?)",
                (uid, t, now_local().isoformat()),
            )
            row = c.execute("SELECT * FROM kids_profiles WHERE user_id=?", (uid,)).fetchone()
        p = dict(row)
        if p["daily_date"] != t:
            c.execute(
                "UPDATE kids_profiles SET daily_date=?, daily_plays=0, updated_at=? WHERE user_id=?",
                (t, now_local().isoformat(), uid),
            )
            p["daily_date"] = t
            p["daily_plays"] = 0
    return p


def is_vip(uid: int, p: dict) -> bool:
    if is_admin(uid):
        return True
    raw = (p.get("vip_until") or "").strip()
    if not raw:
        return False
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt > now_local()
    except Exception:
        return False


def can_play_game(uid: int) -> tuple[bool, dict]:
    p = get_profile(uid)
    if is_vip(uid, p):
        return True, p
    if p["daily_plays"] < FREE_DAILY_PLAYS:
        return True, p
    return False, p


def consume_play_and_reward(uid: int, stars_pts: int = 2, gems_pts: int = 1):
    p = get_profile(uid)
    new_plays = p["daily_plays"] + (0 if is_vip(uid, p) else 1)
    with db() as c:
        c.execute(
            """UPDATE kids_profiles
               SET stars = stars + ?, gems = gems + ?, daily_plays = ?, updated_at = ?
               WHERE user_id = ?""",
            (stars_pts, gems_pts, new_plays, now_local().isoformat(), uid),
        )


def set_level(uid: int, lvl: str):
    with db() as c:
        c.execute(
            "UPDATE kids_profiles SET level=?, updated_at=? WHERE user_id=?",
            (lvl, now_local().isoformat(), uid),
        )


def grant_vip(uid: int, days: int = VIP_DAYS) -> str:
    p = get_profile(uid)
    base = now_local()
    raw = (p.get("vip_until") or "").strip()
    if raw:
        try:
            cur_dt = datetime.fromisoformat(raw)
            if cur_dt.tzinfo is None:
                cur_dt = cur_dt.replace(tzinfo=TZ)
            if cur_dt > base:
                base = cur_dt
        except Exception:
            pass
    new_dt = base + timedelta(days=days)
    iso = new_dt.isoformat()
    with db() as c:
        c.execute(
            "UPDATE kids_profiles SET vip_until=?, updated_at=? WHERE user_id=?",
            (iso, now_local().isoformat(), uid),
        )
    return new_dt.strftime("%Y-%m-%d")


def create_parent_code(days: int = VIP_DAYS) -> str:
    code = "NOOR-" + secrets.token_hex(3).upper()
    with db() as c:
        c.execute("INSERT INTO parent_codes(code, days) VALUES(?, ?)", (code, days))
    return code


def redeem_parent_code(uid: int, code: str) -> tuple[bool, str]:
    clean = code.strip().upper()
    with db() as c:
        row = c.execute("SELECT * FROM parent_codes WHERE code=?", (clean,)).fetchone()
        if not row:
            return False, "❌ كود التفعيل غير صحيح."
        if int(row["used_by"] or 0) != 0:
            return False, "⚠️ هذا الكود مستخدم مسبقاً."
        c.execute(
            "UPDATE parent_codes SET used_by=?, used_at=? WHERE code=?",
            (uid, now_local().isoformat(), clean),
        )
    exp = grant_vip(uid, int(row["days"] or VIP_DAYS))
    return True, f"👑 تم تفعيل باقة بطل الأسرة حتى <b>{exp}</b>!"


def _build_male_gemini_audio(spoken_text: str) -> tuple[io.BytesIO, str] | None:
    if not client:
        return None
    prompt = f"اقرأ العبارة التالية بوضوح وهدوء بصوت رجل موجه للأطفال: {spoken_text}"
    cfg = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                    voice_name=MALE_VOICE_NAME
                )
            )
        ),
    )
    resp = client.models.generate_content(
        model=GEMINI_TTS_MODEL,
        contents=prompt,
        config=cfg,
    )
    candidates = getattr(resp, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        for part in getattr(content, "parts", None) or []:
            inline = getattr(part, "inline_data", None)
            if inline and getattr(inline, "data", None):
                mime = (getattr(inline, "mime_type", None) or "audio/ogg").lower()
                raw_bytes = inline.data
                if isinstance(raw_bytes, str):
                    import base64
                    raw_bytes = base64.b64decode(raw_bytes)
                buf = io.BytesIO(raw_bytes)
                buf.seek(0)
                filename = "male_voice.wav" if "wav" in mime else "male_voice.ogg"
                return buf, filename
    return None


def _build_fallback_gtts_audio(spoken_text: str) -> tuple[io.BytesIO, str] | None:
    if not gTTS:
        return None
    tts = gTTS(text=spoken_text, lang="ar")
    buf = io.BytesIO()
    tts.write_to_fp(buf)
    buf.seek(0)
    return buf, "voice.mp3"


async def send_kid_voice(message, spoken_text: str):
    clean_text = (spoken_text or "").strip()
    if not clean_text:
        return

    try:
        res = await asyncio.to_thread(_build_male_gemini_audio, clean_text)
        if res:
            buf, fname = res
            buf.name = fname
            await message.reply_audio(audio=buf, title="معلم طه نور", performer="صوت رجل")
            return
    except Exception:
        pass

    try:
        fb = await asyncio.to_thread(_build_fallback_gtts_audio, clean_text)
        if fb:
            buf, fname = fb
            buf.name = fname
            await message.reply_voice(voice=buf)
    except Exception:
        pass


def main_menu():
    rows = [
        [KeyboardButton("🎮 قصة ومغامرة"), KeyboardButton("⚡ صائد الخطأ")],
        [KeyboardButton("🧩 تحدي الترتيب"), KeyboardButton("🏆 الامتحان المشوق")],
        [KeyboardButton("🕌 نية الصلوات الواجبة"), KeyboardButton("🔊 صوت البراعم")],
        [KeyboardButton("🎨 تغيير المستوى"), KeyboardButton("⭐ نجومي ورتبتي")],
        [KeyboardButton("👑 باقة بطل الأسرة"), KeyboardButton("💬 اسأل المعلم")],
    ]
    if MINI_APP_URL:
        rows.insert(
            0,
            [
                KeyboardButton(
                    "🚀 عالم الألعاب التفاعلي",
                    web_app=WebAppInfo(url=MINI_APP_URL),
                )
            ],
        )
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


async def show_prayers_niyyah(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lines = "\n".join(
        f"• <b>{p_name}</b>: «{html.escape(prayer_niyyah(p_name))}»"
        for p_name in OBLIGATORY_PRAYERS
    )
    msg = (
        "🕌✨ <b>نية الصلوات الواجبة</b> ✨🕌\n\n"
        "القاعدة: «أصلي صلاة [اسم الصلاة] قربة إلى الله تعالى»\n\n"
        f"{lines}"
    )
    await update.effective_message.reply_text(msg, parse_mode="HTML")


async def send_toddler_voice_card(update: Update, context: ContextTypes.DEFAULT_TYPE):
    icons, phrase = random.choice(VOICE_PROMPTS_4_6)
    await update.effective_message.reply_text(
        f"<b>{html.escape(icons)}</b>\n\n<b>{html.escape(phrase)}</b>",
        parse_mode="HTML",
    )
    await send_kid_voice(update.effective_message, phrase)


async def vip_paywall_msg(message, p: dict):
    rem = max(0, FREE_DAILY_PLAYS - p["daily_plays"])
    iban_line = (
        f"🏦 الحساب الدولي (بنفت مباشر): <code>{html.escape(IBAN_ACCOUNT)}</code>\n"
        if IBAN_ACCOUNT
        else ""
    )
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🔑 إدخال كود تفعيل الأهل", callback_data="enter_code")]]
    )
    txt = (
        "🌟 <b>أنهيت محاولات اللعب المجانية لليوم!</b>\n\n"
        f"🎮 المحاولات المجانية المتبقية اليوم: <b>{rem} من {FREE_DAILY_PLAYS}</b>\n"
        f"💳 سعر الباقة: <b>{html.escape(VIP_PRICE)} / {VIP_DAYS} يوم</b>\n"
        f"{iban_line}\n"
        "1️⃣ حوّل إلى الحساب الدولي المباشر.\n"
        "2️⃣ أرسل إشعار التحويل لتسلّم كود التفعيل.\n"
        "3️⃣ اضغط <b>إدخال كود تفعيل الأهل</b> لتفعيل الباقة."
    )
    await message.reply_text(txt, parse_mode="HTML", reply_markup=kb)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    p = get_profile(uid)
    lvl_name = LEVELS.get(p["level"], LEVELS["age_7_10"])
    rank = rank_for_stars(p["stars"])
    vip_badge = "👑 بطل الأسرة (مفتوحة بالكامل)" if is_vip(uid, p) else "🌱 مجاني"

    if p["level"] == "age_4_6":
        msg = (
            "🌈🩷 <b>مرحباً يا بطل!</b> 🩷🌈\n\n"
            f"<b>{html.escape(rank)}</b>  |  <b>⭐ {p['stars']}</b>  |  <b>💎 {p['gems']}</b>\n\n"
            "اضغط <b>🔊 صوت البراعم</b> أو <b>🏆 الامتحان المشوق</b>! 💚"
        )
        await update.effective_message.reply_text(msg, parse_mode="HTML", reply_markup=main_menu())
        await send_kid_voice(update.effective_message, "مرحباً يا بطل! اختر لعبتك الآن.")
        return

    msg = (
        "🌈✨ <b>أهلاً بك في عالم طه نور التفاعلي!</b> ✨🌈\n\n"
        f"🏅 رتبتك: <b>{html.escape(rank)}</b>\n"
        f"🎨 مستواك: <b>{html.escape(lvl_name)}</b>\n"
        f"⭐ نجومك: <b>{p['stars']}</b>  |  💎 جواهرك: <b>{p['gems']}</b>\n"
        f"🎟️ الباقة: <b>{html.escape(vip_badge)}</b>\n\n"
        "اختر مغامرتك أو تحديك الآن! 💚🩵💛"
    )
    await update.effective_message.reply_text(msg, parse_mode="HTML", reply_markup=main_menu())


async def gen_code_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if ADMIN_ID and update.effective_user.id != ADMIN_ID:
        return
    days = VIP_DAYS
    if context.args and context.args[0].isdigit():
        days = max(1, min(365, int(context.args[0])))
    code = create_parent_code(days)
    await update.effective_message.reply_text(
        f"🔑 كود تفعيل جديد ({days} يوم — {html.escape(VIP_PRICE)}): <code>{html.escape(code)}</code>",
        parse_mode="HTML",
    )


async def level_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🩷 براعم (4–6 سنوات)", callback_data="lvl_age_4_6")],
            [InlineKeyboardButton("🩵 أبطال (7–10 سنوات)", callback_data="lvl_age_7_10")],
            [InlineKeyboardButton("💜 فرسان (11+ سنة)", callback_data="lvl_age_11_plus")],
        ]
    )
    await update.effective_message.reply_text("🎨 اختر المستوى العمري:", reply_markup=kb)


async def level_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    lvl = q.data.removeprefix("lvl_")
    if lvl in LEVELS:
        set_level(q.from_user.id, lvl)
        await q.edit_message_text(f"✅ تم ضبط المستوى على: <b>{LEVELS[lvl]}</b>", parse_mode="HTML")


async def start_spot_error(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    allowed, p = can_play_game(uid)
    if not allowed:
        await vip_paywall_msg(update.effective_message, p)
        return
    g_idx = random.randrange(len(SPOT_ERROR_GAMES))
    gm = SPOT_ERROR_GAMES[g_idx]
    rows = [
        [InlineKeyboardButton(lbl, callback_data=f"sp_{g_idx}_{i}")]
        for i, (lbl, _, _) in enumerate(gm["options"])
    ]
    await update.effective_message.reply_text(
        f"⚡ <b>تحدي صائد الخطأ</b>\n\n{html.escape(gm['scene'])}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(rows),
    )


async def spot_error_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, g_s, o_s = q.data.split("_")
    gm = SPOT_ERROR_GAMES[int(g_s)]
    _, ok, note = gm["options"][int(o_s)]
    if ok:
        consume_play_and_reward(q.from_user.id, stars_pts=4, gems_pts=2)
        await q.edit_message_text(f"✅ <b>{html.escape(note)}</b> (+4 ⭐ +2 💎)", parse_mode="HTML")
    else:
        consume_play_and_reward(q.from_user.id, stars_pts=1, gems_pts=0)
        await q.edit_message_text(f"💛 <b>{html.escape(note)}</b> (+1 ⭐)", parse_mode="HTML")


async def start_story(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    allowed, p = can_play_game(uid)
    if not allowed:
        await vip_paywall_msg(update.effective_message, p)
        return
    s_idx = random.randrange(len(STORY_SCENES))
    sc = STORY_SCENES[s_idx]
    rows = [
        [InlineKeyboardButton(label, callback_data=f"st_{s_idx}_{idx_opt}")]
        for idx_opt, (label, _, _) in enumerate(sc["options"])
    ]
    txt = f"<b>{html.escape(sc['title'])}</b>\n\n{html.escape(sc['story'])}"
    await update.effective_message.reply_text(txt, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))


async def story_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, s_str, o_str = q.data.split("_")
    sc = STORY_SCENES[int(s_str)]
    _, is_ok, note = sc["options"][int(o_str)]
    if is_ok:
        consume_play_and_reward(q.from_user.id, stars_pts=3, gems_pts=1)
        await q.edit_message_text(f"✅ <b>{html.escape(note)}</b> (+3 ⭐ +1 💎)", parse_mode="HTML")
    else:
        consume_play_and_reward(q.from_user.id, stars_pts=1, gems_pts=0)
        await q.edit_message_text(f"💛 <b>{html.escape(note)}</b> (+1 ⭐)", parse_mode="HTML")


async def start_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    allowed, p = can_play_game(uid)
    if not allowed:
        await vip_paywall_msg(update.effective_message, p)
        return
    c_idx = random.randrange(len(ORDER_CHALLENGES))
    ch = ORDER_CHALLENGES[c_idx]
    shuffled = list(ch["items"])
    random.shuffle(shuffled)
    ACTIVE_ORDERS[uid] = {"c_idx": c_idx, "picked": []}
    rows = [
        [InlineKeyboardButton(txt, callback_data=f"od_{uid}_{code_num}")]
        for code_num, txt in shuffled
    ]
    body = f"<b>{html.escape(ch['title'])}</b>\n\nاضغط على البطاقات بالترتيب الصحيح من 1 إلى 3:"
    await update.effective_message.reply_text(body, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))


async def order_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, owner_s, code_num = q.data.split("_")
    uid = q.from_user.id
    if int(owner_s) != uid:
        return
    sess = ACTIVE_ORDERS.get(uid)
    if not sess:
        await q.edit_message_text("انتهى التحدي. اضغط «🧩 تحدي الترتيب» لبدء تحدٍ جديد.")
        return
    sess["picked"].append(code_num)
    step_now = len(sess["picked"])
    if step_now < 3:
        await q.edit_message_text(f"🩵 اخترت الخطوة رقم {step_now}... أكمل باقي البطاقات في رسالتك التالية.")
        return

    ACTIVE_ORDERS.pop(uid, None)
    ch = ORDER_CHALLENGES[sess["c_idx"]]
    expected = [x[0] for x in ch["items"]]
    if sess["picked"] == expected:
        consume_play_and_reward(uid, stars_pts=4, gems_pts=2)
        await q.edit_message_text("🏆 <b>ترتيب مثالي!</b> أتممت التحدي بنجاح (+4 ⭐ +2 💎)", parse_mode="HTML")
    else:
        consume_play_and_reward(uid, stars_pts=1, gems_pts=0)
        correct_lines = "\n".join(f"• {t}" for _, t in ch["items"])
        await q.edit_message_text(
            f"💛 محاولة جميلة! الترتيب الصحيح هو:\n\n{html.escape(correct_lines)}\n\n(+1 ⭐)",
            parse_mode="HTML",
        )


async def start_exam(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    allowed, p = can_play_game(uid)
    if not allowed:
        await vip_paywall_msg(update.effective_message, p)
        return
    lvl = p["level"]
    questions = random.sample(EXAMS_BY_LEVEL[lvl], k=len(EXAMS_BY_LEVEL[lvl]))
    ACTIVE_EXAMS[uid] = {"lvl": lvl, "q_idx": 0, "score": 0, "questions": questions}
    await send_exam_q(update.effective_message, uid)


async def send_exam_q(message, uid: int):
    sess = ACTIVE_EXAMS.get(uid)
    if not sess:
        return
    q_item = sess["questions"][sess["q_idx"]]
    total = len(sess["questions"])
    num = sess["q_idx"] + 1
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(q_item["a"], callback_data=f"ex_{num}_a")],
            [InlineKeyboardButton(q_item["b"], callback_data=f"ex_{num}_b")],
            [InlineKeyboardButton(q_item["c"], callback_data=f"ex_{num}_c")],
            [InlineKeyboardButton(q_item["d"], callback_data=f"ex_{num}_d")],
        ]
    )
    header = f"🏆 <b>امتحان {html.escape(LEVELS[sess['lvl']])} — سؤال {num} من {total}</b>"
    await message.reply_text(f"{header}\n\n{html.escape(q_item['q'])}", parse_mode="HTML", reply_markup=kb)
    if sess["lvl"] == "age_4_6":
        await send_kid_voice(message, q_item["q"])


async def exam_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    sess = ACTIVE_EXAMS.get(uid)
    if not sess:
        await q.edit_message_text("انتهى الامتحان. اضغط «🏆 الامتحان المشوق» لبدء امتحان جديد.")
        return

    _, num_s, choice = q.data.split("_")
    if int(num_s) != sess["q_idx"] + 1:
        return

    q_item = sess["questions"][sess["q_idx"]]
    if choice == q_item["correct"]:
        sess["score"] += 1
        feedback = "✅ إجابة صحيحة!"
    else:
        right_label = q_item[q_item["correct"]]
        feedback = f"💛 الإجابة الصحيحة: <b>{html.escape(right_label)}</b>"

    sess["q_idx"] += 1
    if sess["q_idx"] < len(sess["questions"]):
        await q.edit_message_text(feedback, parse_mode="HTML")
        await send_exam_q(q.message, uid)
    else:
        score = sess["score"]
        total = len(sess["questions"])
        ACTIVE_EXAMS.pop(uid, None)
        consume_play_and_reward(uid, stars_pts=score * 2, gems_pts=1 if score == total else 0)
        summary = f"{score}/{total}"
        with db() as c:
            c.execute(
                "UPDATE kids_profiles SET last_exam_score=?, updated_at=? WHERE user_id=?",
                (summary, now_local().isoformat(), uid),
            )
        medal = "🥇 بطل متفوق!" if score == total else ("🥈 أداء رائع!" if score >= total // 2 else "🥉 واصل التقدم!")
        await q.edit_message_text(
            f"🎊 <b>نتيجة الامتحان: {score} من {total}</b>\n🏅 <b>{medal}</b> (+{score * 2} ⭐)",
            parse_mode="HTML",
        )


async def show_vip_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    p = get_profile(uid)
    if is_admin(uid):
        status = "👑 وضع المدير: كل الباقات والميزات مفتوحة للفحص"
    elif is_vip(uid, p):
        status = "👑 باقة بطل الأسرة مفعّلة"
    else:
        status = "🌱 أنت على الباقة المجانية"

    iban_line = (
        f"🏦 الحساب الدولي (بنفت مباشر): <code>{html.escape(IBAN_ACCOUNT)}</code>\n"
        if IBAN_ACCOUNT
        else ""
    )
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("🔑 إدخال كود تفعيل الأهل", callback_data="enter_code")]]
    )
    txt = (
        "👑 <b>باقة بطل الأسرة</b>\n\n"
        f"الحالة الحالية: <b>{html.escape(status)}</b>\n"
        f"💳 سعر الاشتراك: <b>{html.escape(VIP_PRICE)} / {VIP_DAYS} يوم</b>\n"
        f"{iban_line}\n"
        "• مغامرات وقصص وصائد أخطاء غير محدودة\n"
        "• تحديات ترتيب وامتحانات بلا حدود\n"
        "• التفعيل عبر كود الأهل بعد التحويل المباشر"
    )
    await update.effective_message.reply_text(txt, parse_mode="HTML", reply_markup=kb)


async def vip_extra_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    if q.data == "enter_code":
        WAITING_CODE.add(uid)
        await q.message.reply_text("🔑 أرسل الآن كود التفعيل الخاص بالأهل (مثلاً: NOOR-1A2B3C):")


async def web_app_data_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = (update.effective_message.web_app_data.data or "").strip()
    try:
        data = json.loads(raw)
        earned_stars = max(0, min(50, int(data.get("stars", 0))))
        earned_gems = max(0, min(20, int(data.get("gems", 0))))
    except Exception:
        earned_stars, earned_gems = 2, 1
    uid = update.effective_user.id
    consume_play_and_reward(uid, stars_pts=earned_stars, gems_pts=earned_gems)
    await update.effective_message.reply_text(
        f"🎉 تم حفظ إنجازك من عالم الألعاب: <b>+{earned_stars} ⭐</b> و <b>+{earned_gems} 💎</b>!",
        parse_mode="HTML",
    )


async def show_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    p = get_profile(uid)
    rank = rank_for_stars(p["stars"])
    rem = "غير محدود 👑" if is_vip(uid, p) else f"{max(0, FREE_DAILY_PLAYS - p['daily_plays'])}/{FREE_DAILY_PLAYS}"
    txt = (
        "⭐ <b>لوحة الإنجازات</b> ⭐\n\n"
        f"🏅 الرتبة: <b>{html.escape(rank)}</b>\n"
        f"🎨 المستوى: <b>{html.escape(LEVELS.get(p['level'], ''))}</b>\n"
        f"⭐ النجوم: <b>{p['stars']}</b>  |  💎 الجواهر: <b>{p['gems']}</b>\n"
        f"🏆 آخر امتحان: <b>{html.escape(p['last_exam_score'])}</b>\n"
        f"🎮 لعب اليوم المتبقي: <b>{html.escape(str(rem))}</b>"
    )
    await update.effective_message.reply_text(txt, parse_mode="HTML")


async def ask_teacher(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    p = get_profile(uid)
    user_txt = (update.effective_message.text or "").strip()
    if not client:
        await update.effective_message.reply_text("🩵 اختر «🎮 قصة ومغامرة» أو «⚡ صائد الخطأ» أو «🏆 الامتحان المشوق».")
        return

    prompt = f"المستوى: {LEVELS.get(p['level'])}.\nسؤال الطفل: {user_txt}"

    def run():
        cfg = types.GenerateContentConfig(
            system_instruction=COACH_SYSTEM,
            temperature=0.4,
            max_output_tokens=800,
        )
        return client.models.generate_content(model=GEMINI_MODEL, contents=prompt, config=cfg).text

    ans = await asyncio.to_thread(run)
    clean_ans = ans or "أحسنت السؤال! 💚"
    await update.effective_message.reply_text(html.escape(clean_ans), parse_mode="HTML")
    if p["level"] == "age_4_6":
        await send_kid_voice(update.effective_message, clean_ans[:220])


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    txt = (update.effective_message.text or "").strip()

    if uid in WAITING_CODE:
        WAITING_CODE.discard(uid)
        _, res_msg = redeem_parent_code(uid, txt)
        await update.effective_message.reply_text(res_msg, parse_mode="HTML")
        return

    if txt == "🎮 قصة ومغامرة":
        await start_story(update, context)
    elif txt == "⚡ صائد الخطأ":
        await start_spot_error(update, context)
    elif txt == "🧩 تحدي الترتيب":
        await start_order(update, context)
    elif txt == "🏆 الامتحان المشوق":
        await start_exam(update, context)
    elif txt == "🕌 نية الصلوات الواجبة":
        await show_prayers_niyyah(update, context)
    elif txt == "🔊 صوت البراعم":
        await send_toddler_voice_card(update, context)
    elif txt == "🎨 تغيير المستوى":
        await level_menu(update, context)
    elif txt == "⭐ نجومي ورتبتي":
        await show_stats(update, context)
    elif txt == "👑 باقة بطل الأسرة":
        await show_vip_menu(update, context)
    elif txt == "💬 اسأل المعلم":
        await update.effective_message.reply_text("💛 اكتب سؤالك عن الوضوء أو الصلاة بأسلوب ممتع! 🩵")
    else:
        await ask_teacher(update, context)


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN غير موجود")
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("gencode", gen_code_cmd))
    app.add_handler(CallbackQueryHandler(level_cb, pattern=r"^lvl_"))
    app.add_handler(CallbackQueryHandler(story_cb, pattern=r"^st_"))
    app.add_handler(CallbackQueryHandler(spot_error_cb, pattern=r"^sp_"))
    app.add_handler(CallbackQueryHandler(order_cb, pattern=r"^od_"))
    app.add_handler(CallbackQueryHandler(exam_cb, pattern=r"^ex_"))
    app.add_handler(CallbackQueryHandler(vip_extra_cb, pattern=r"^enter_code$"))
    app.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, web_app_data_cb))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.run_polling()


if __name__ == "__main__":
    main()