import os
import html
import random
import sqlite3
import asyncio
import logging
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telegram import (
    Update,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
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

load_dotenv()

TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or "").strip()
TZ = ZoneInfo("Asia/Tehran")
GEMINI_MODEL = "gemini-3.5-flash-lite"

DB_DIR = os.path.join(os.getcwd(), "data")
os.makedirs(DB_DIR, exist_ok=True)
DB_PATH = os.path.join(DB_DIR, "kids_salah_v2.db")

LEVELS = {
    "age_4_6": "🩷 براعم (4–6 سنوات)",
    "age_7_10": "🩵 أبطال (7–10 سنوات)",
    "age_11_plus": "💜 فرسان (11+ سنة)",
}

WUDU_STEPS = [
    (
        "💛 1. النية والترتيب",
        "🩵 ننوي الوضوء في القلب لله وحده، ونحافظ على الترتيب خطوة بعد خطوة بدون تأخير طويل.",
    ),
    (
        "💚 2. غسل الوجه",
        "🩵 نغسل الوجه من منبت شعر الرأس إلى طرف الذقن طولاً، وما تشمله الإبهام والوسطى عرضاً، من الأعلى إلى الأسفل.",
    ),
    (
        "🧡 3. غسل اليد اليمنى ثم اليسرى",
        "🩵 نغسل اليد اليمنى من المرفق إلى أطراف الأصابع من الأعلى إلى الأسفل، ثم اليد اليسرى بالطريقة نفسها.",
    ),
    (
        "💜 4. مسح الرأس",
        "🩵 نمسح مقدّم الرأس ببلل اليد المتبقي من الأعلى إلى الأسفل.",
    ),
    (
        "🩷 5. مسح القدمين",
        "🩵 نمسح ظاهر القدم اليمنى باليد اليمنى، وظاهر القدم اليسرى باليد اليسرى، من أطراف الأصابع إلى الكعبين/المفصل.",
    ),
]

SALAH_STEPS = [
    (
        "💛 1. النية والقيام وتكبيرة الإحرام",
        "💚 نستقبل القبلة ونقف بهدوء، ننوي الصلاة لله، ثم نرفع اليدين ونقول: «الله أكبر».",
    ),
    (
        "🩵 2. القراءة (الحمد والإخلاص)",
        "🧡 نقرأ في الركعة الأولى والثانية سورة «الحمد» ثم سورة «الإخلاص» فقط.",
    ),
    (
        "💜 3. الركوع",
        "💛 ننحني حتى تصل أطراف الأصابع إلى الركبتين ونستقر، ونقول: «سبحان ربي العظيم وبحمده»، ثم نعتدل واقفين.",
    ),
    (
        "🩷 4. السجود والقنوت",
        "💚 نسجد على ما يصح السجود عليه مع استقرار المواضع السبعة، ونقول: «سبحان ربي الأعلى وبحمده»، ثم نجلس بين السجدتين ونسجد ثانية. وفي الركعة الثانية يستحب القنوت قبل الركوع.",
    ),
    (
        "🩵 5. التشهد والتسليم",
        "💜 نجلس للتشهد بعد السجدة الثانية في الركعة الأخيرة:\n"
        "«أشهد أن لا إله إلا الله وحده لا شريك له، وأشهد أن محمداً عبده ورسوله، اللهم صلّ على محمد وآل محمد»\n"
        "ثم التسليم:\n"
        "• السلام عليك أيها النبي ورحمة الله وبركاته\n"
        "• السلام علينا وعلى عباد الله الصالحين\n"
        "• السلام عليكم ورحمة الله وبركاته",
    ),
]

EXAMS_BY_LEVEL = {
    "age_4_6": [
        {
            "q": "🩷 بعد غسل الوجه في الوضوء، نغسل أولاً؟",
            "a": "💚 اليد اليمنى",
            "b": "💛 القدمين",
            "c": "💜 الرأس",
            "d": "🧡 لا شيء",
            "correct": "a",
        },
        {
            "q": "🩵 أي سورتين نقرأهما في الصلاة؟",
            "a": "💛 الحمد والإخلاص",
            "b": "💚 الفيل فقط",
            "c": "💜 قريش فقط",
            "d": "🧡 العصر فقط",
            "correct": "a",
        },
        {
            "q": "💜 بماذا نبدأ الصلاة عند رفع اليدين؟",
            "a": "🧡 الله أكبر",
            "b": "💚 شكراً",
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
            "q": "🧡 ما الذكر الصحيح في الركوع؟",
            "a": "🩵 سبحان ربي العظيم وبحمده",
            "b": "💚 سبحان ربي الأعلى وبحمده",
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
            "q": "💜 أين تقع النية في الوضوء والصلاة؟",
            "a": "🩵 في القلب بقصد القربة إلى الله",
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

COACH_SYSTEM = """
أنت معلّم لطيف ومحفّز للأطفال لتعليم الوضوء والصلاة على المذهب الجعفري.
- لا تذكر أي أسماء مصادر أو كتب أو مواقع.
- استخدم سورتي الحمد والإخلاص فقط عند الحديث عن القراءة في الصلاة.
- لا تضع أذكار الوضوء.
- استخدم التسليم بهذه الصيغة:
  السلام عليك أيها النبي ورحمة الله وبركاته
  السلام علينا وعلى عباد الله الصالحين
  السلام عليكم ورحمة الله وبركاته
- استخدم ألواناً وإيموجي محببة للأطفال (🩷 🩵 💛 💚 💜 🧡 ⭐) واجعل الشرح قصيراً وممتعاً.
"""

client = (
    genai.Client(api_key=GEMINI_API_KEY, http_options=types.HttpOptions(timeout=60000))
    if GEMINI_API_KEY
    else None
)
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def now_local():
    return datetime.now(TZ)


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
                wudu_step INTEGER DEFAULT 0,
                salah_step INTEGER DEFAULT 0,
                last_exam_score TEXT DEFAULT 'لم يُمتحن بعد',
                updated_at TEXT
            )"""
        )


def get_profile(uid: int):
    with db() as c:
        row = c.execute("SELECT * FROM kids_profiles WHERE user_id=?", (uid,)).fetchone()
        if not row:
            c.execute(
                "INSERT INTO kids_profiles(user_id, updated_at) VALUES(?, ?)",
                (uid, now_local().isoformat()),
            )
            row = c.execute("SELECT * FROM kids_profiles WHERE user_id=?", (uid,)).fetchone()
        return dict(row)


def add_stars(uid: int, pts: int):
    with db() as c:
        c.execute(
            "UPDATE kids_profiles SET stars = stars + ?, updated_at = ? WHERE user_id = ?",
            (pts, now_local().isoformat(), uid),
        )


def set_level(uid: int, lvl: str):
    with db() as c:
        c.execute(
            "UPDATE kids_profiles SET level=?, updated_at=? WHERE user_id=?",
            (lvl, now_local().isoformat(), uid),
        )


def kids_menu():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("💧 الوضوء"), KeyboardButton("🕌 الصلاة")],
            [KeyboardButton("🏆 الامتحان المشوق"), KeyboardButton("🎨 تغيير المستوى")],
            [KeyboardButton("⭐ نجومي ونتيجتي"), KeyboardButton("💬 اسأل المعلم")],
        ],
        resize_keyboard=True,
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    p = get_profile(uid)
    lvl_name = LEVELS.get(p["level"], LEVELS["age_7_10"])
    msg = (
        "🌈✨ <b>أهلاً بك يا نجم!</b> ✨🌈\n\n"
        f"🎨 مستواك الحالي: <b>{html.escape(lvl_name)}</b>\n"
        f"⭐ نجومك: <b>{p['stars']}</b>\n"
        f"🏆 آخر نتيجة امتحان: <b>{html.escape(p['last_exam_score'])}</b>\n\n"
        "اختر من الأزرار بالألوان الجميلة لتبدأ مغامرتك فوراً! 💚🩵💛"
    )
    await update.effective_message.reply_text(msg, parse_mode="HTML", reply_markup=kids_menu())


async def level_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🩷 براعم (4–6 سنوات)", callback_data="lvl_age_4_6")],
            [InlineKeyboardButton("🩵 أبطال (7–10 سنوات)", callback_data="lvl_age_7_10")],
            [InlineKeyboardButton("💜 فرسان (11+ سنة)", callback_data="lvl_age_11_plus")],
        ]
    )
    await update.effective_message.reply_text("🎨 اختر مستوى طفلك:", reply_markup=kb)


async def level_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    lvl = q.data.removeprefix("lvl_")
    if lvl in LEVELS:
        set_level(q.from_user.id, lvl)
        await q.edit_message_text(f"✅ تم اختيار المستوى: <b>{LEVELS[lvl]}</b>", parse_mode="HTML")


async def show_step(message, uid: int, kind: str, idx: int):
    steps = WUDU_STEPS if kind == "wudu" else SALAH_STEPS
    cur = idx % len(steps)
    title, body = steps[cur]
    badge = "💧 <b>رحلة الوضوء</b>" if kind == "wudu" else "🕌 <b>رحلة الصلاة</b>"
    text = f"{badge} ({cur + 1}/{len(steps)})\n\n<b>{html.escape(title)}</b>\n\n{html.escape(body)}"
    kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("⭐ أتممت الخطوة ← التالية", callback_data=f"nxt_{kind}_{cur}")]]
    )
    await message.reply_text(text, parse_mode="HTML", reply_markup=kb)


async def step_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _, kind, idx_s = q.data.split("_")
    idx = int(idx_s)
    steps = WUDU_STEPS if kind == "wudu" else SALAH_STEPS
    nxt = (idx + 1) % len(steps)
    add_stars(q.from_user.id, 1)
    col = "wudu_step" if kind == "wudu" else "salah_step"
    with db() as c:
        c.execute(
            f"UPDATE kids_profiles SET {col}=?, updated_at=? WHERE user_id=?",
            (nxt, now_local().isoformat(), q.from_user.id),
        )
    await q.edit_message_text("🎉 أحسنت! أضفنا لك (+1 ⭐) وهذه الخطوة التالية:")
    await show_step(q.message, q.from_user.id, kind, nxt)


async def start_exam(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    p = get_profile(uid)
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


async def exam_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    sess = ACTIVE_EXAMS.get(uid)
    if not sess:
        await q.edit_message_text("انتهى الامتحان. اضغط «🏆 الامتحان المشوق» لبدء امتحان جديد.")
        return

    _, num_s, choice = q.data.split("_")
    expected_num = sess["q_idx"] + 1
    if int(num_s) != expected_num:
        return

    q_item = sess["questions"][sess["q_idx"]]
    is_ok = choice == q_item["correct"]
    if is_ok:
        sess["score"] += 1
        add_stars(uid, 2)
        feedback = "✅ إجابة صحيحة! (+2 ⭐)"
    else:
        right_label = q_item[q_item["correct"]]
        feedback = f"💛 محاولة طيبة! الإجابة الصحيحة هي: <b>{html.escape(right_label)}</b>"

    sess["q_idx"] += 1
    if sess["q_idx"] < len(sess["questions"]):
        await q.edit_message_text(feedback, parse_mode="HTML")
        await send_exam_q(q.message, uid)
    else:
        score = sess["score"]
        total = len(sess["questions"])
        ACTIVE_EXAMS.pop(uid, None)
        summary = f"{score}/{total}"
        with db() as c:
            c.execute(
                "UPDATE kids_profiles SET last_exam_score=?, updated_at=? WHERE user_id=?",
                (summary, now_local().isoformat(), uid),
            )
        medal = (
            "🥇 ممتاز جداً!"
            if score == total
            else ("🥈 رائع ومميز!" if score >= total // 2 else "🥉 بداية جميلة، أعد المحاولة!")
        )
        await q.edit_message_text(
            f"🎊 <b>اكتمل الامتحان!</b>\n\n"
            f"📊 نتيجتك: <b>{score} من {total}</b>\n"
            f"🏅 التقييم: <b>{medal}</b>",
            parse_mode="HTML",
        )


async def show_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = get_profile(update.effective_user.id)
    text = (
        "⭐ <b>لوحة النجوم والنتائج</b> ⭐\n\n"
        f"🎨 المستوى: <b>{html.escape(LEVELS.get(p['level'], ''))}</b>\n"
        f"🌟 مجموع النجوم: <b>{p['stars']}</b>\n"
        f"🏆 آخر نتيجة امتحان: <b>{html.escape(p['last_exam_score'])}</b>"
    )
    await update.effective_message.reply_text(text, parse_mode="HTML")


async def ask_teacher(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    p = get_profile(uid)
    user_txt = (update.effective_message.text or "").strip()
    if not client:
        await update.effective_message.reply_text("🩵 اختر «💧 الوضوء» أو «🕌 الصلاة» أو «🏆 الامتحان المشوق» للبدء.")
        return

    prompt = f"المستوى: {LEVELS.get(p['level'])}.\nسؤال الطفل: {user_txt}"

    def run():
        cfg = types.GenerateContentConfig(
            system_instruction=COACH_SYSTEM,
            temperature=0.3,
            max_output_tokens=800,
        )
        return client.models.generate_content(model=GEMINI_MODEL, contents=prompt, config=cfg).text

    ans = await asyncio.to_thread(run)
    await update.effective_message.reply_text(html.escape(ans or "أحسنت السؤال! 💚"), parse_mode="HTML")


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    p = get_profile(uid)
    txt = (update.effective_message.text or "").strip()

    if txt == "💧 الوضوء":
        await show_step(update.effective_message, uid, "wudu", p["wudu_step"])
    elif txt == "🕌 الصلاة":
        await show_step(update.effective_message, uid, "salah", p["salah_step"])
    elif txt == "🏆 الامتحان المشوق":
        await start_exam(update, context)
    elif txt == "🎨 تغيير المستوى":
        await level_menu(update, context)
    elif txt == "⭐ نجومي ونتيجتي":
        await show_status(update, context)
    elif txt == "💬 اسأل المعلم":
        await update.effective_message.reply_text("💛 اكتب سؤالك عن الوضوء أو الصلاة وسأجيبك بوضوح! 🩵")
    else:
        await ask_teacher(update, context)


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN غير موجود في ملف .env")
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(level_cb, pattern=r"^lvl_"))
    app.add_handler(CallbackQueryHandler(step_cb, pattern=r"^nxt_"))
    app.add_handler(CallbackQueryHandler(exam_cb, pattern=r"^ex_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.run_polling()


if __name__ == "__main__":
    main()
