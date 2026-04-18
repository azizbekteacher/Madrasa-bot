"""
Muxtasarul Viqoya Telegram Quiz Bot.
Tuzilma: Fan → Kitob → Boʻlim → Diapazon → Viktorina
"""
import asyncio
import json
import logging
import os
import random
from contextlib import suppress
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from dotenv import load_dotenv

import db

# ─── Configuration ────────────────────────────────────────────────────────────
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is required")

DATA_DIR = Path(__file__).parent / "data"
CHUNK_SIZE = 30  # Savollar diapazoni katta-kichikligi
RANDOM_COUNT = 30  # Tasodifiy savollar soni

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("bot")

# ─── Data Loading ─────────────────────────────────────────────────────────────

# Kontent ierarxiyasi - kelajakda osongina kengaytirish mumkin
CATALOG = {
    "fiqh": {
        "title": "⚖️ Fiqh",
        "books": {
            "muxtasar": {
                "title": "📖 Muxtasarul Viqoya",
                "sections": {
                    "tahorat": {"title": "1. 💧 Tahorat bobi", "file": "tahorat.json"},
                    "namoz": {"title": "2. 🕌 Namoz bobi", "coming_soon": True},
                    "zakot": {"title": "3. 💰 Zakot bobi", "file": "zakot.json"},
                    "roza": {"title": "4. 🌙 Roza bobi", "file": "roza.json"},
                    "xajj": {"title": "5. 🕋 Xajj bobi", "file": "xajj.json"},
                    "nikoh": {"title": "6. 💍 Nikoh bobi", "file": "nikoh.json"},
                    "rizoat": {"title": "7. 🤱 Rizoat bobi", "coming_soon": True},
                    "taloq": {"title": "8. 💔 Taloq bobi", "file": "taloq.json"},
                    "qasamlar": {"title": "9. 🤝 Qasamlar bobi", "file": "qasamlar.json"},
                    "bay": {"title": "10. 🛒 Bay va Shuf'a bobi", "file": "bay.json"},
                    "qismat": {"title": "11. 📜 Qismat va Hiba bobi", "file": "qismat.json"},
                    "oriya": {"title": "12. 🏷️ Oriya, Vadi'a, G'osb va Rohn bobi", "coming_soon": True},
                    "kafolat": {"title": "13. 🖋️ Kafolat, Havola, Vakolat bobi", "coming_soon": True},
                    "shirkat": {"title": "14. 🤲 Shirkat, Muzoroba, Muzoro'a va Ihyou Mavat bobi", "coming_soon": True},
                    "vaqf": {"title": "15. 🌿 Vaqf, Karohiyat, Ashriba bobi", "coming_soon": True},
                    "zabaih": {"title": "16. 🐑 Zabaih, Udhiya, Ov (Soyd) bobi", "coming_soon": True},
                    "luqota": {"title": "17. 📂 Luqota, Mafqud, Qazo bobi", "coming_soon": True},
                    "shahodat": {"title": "18. ⚖️ Shahodat, Iqror, Da'vo bobi", "coming_soon": True},
                    "haddlar": {"title": "19. 🔒 Haddlar, O'g'rilik bobi", "coming_soon": True},
                },
            },
        },
    },
    "nahv": {
        "title": "📚 Nahv",
        "books": {},  # hozircha boʻsh
    },
    "aqida": {
        "title": "💎 Aqida",
        "books": {},  # hozircha boʻsh
    },
}

# Savollarni xotiraga yuklash
QUESTIONS_CACHE: dict[str, list[dict]] = {}


def load_questions(section_file: str) -> list[dict]:
    """Savollar faylini yuklab, keshlaydi."""
    if section_file not in QUESTIONS_CACHE:
        path = DATA_DIR / section_file
        with open(path, "r", encoding="utf-8") as f:
            QUESTIONS_CACHE[section_file] = json.load(f)
        logger.info("Loaded %d questions from %s", len(QUESTIONS_CACHE[section_file]), section_file)
    return QUESTIONS_CACHE[section_file]


# ─── FSM States ───────────────────────────────────────────────────────────────

class Quiz(StatesGroup):
    in_progress = State()


# ─── Keyboards ────────────────────────────────────────────────────────────────

def kb_subjects() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=s["title"], callback_data=f"sub:{key}")]
        for key, s in CATALOG.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_books(subject_key: str) -> InlineKeyboardMarkup:
    books = CATALOG[subject_key]["books"]
    rows = [
        [InlineKeyboardButton(text=b["title"], callback_data=f"book:{subject_key}:{bk}")]
        for bk, b in books.items()
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="nav:subjects")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_sections(subject_key: str, book_key: str) -> InlineKeyboardMarkup:
    sections = CATALOG[subject_key]["books"][book_key]["sections"]
    rows = [
        [InlineKeyboardButton(text=s["title"], callback_data=f"sec:{subject_key}:{book_key}:{sk}")]
        for sk, s in sections.items()
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"sub:{subject_key}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_ranges(subject_key: str, book_key: str, section_key: str, total: int) -> InlineKeyboardMarkup:
    rows = []
    for start in range(1, total + 1, CHUNK_SIZE):
        end = min(start + CHUNK_SIZE - 1, total)
        rows.append([
            InlineKeyboardButton(
                text=f"📍 {start}-{end} savollar",
                callback_data=f"rng:{subject_key}:{book_key}:{section_key}:{start}:{end}",
            )
        ])
    rows.append([
        InlineKeyboardButton(
            text=f"🎲 Tasodifiy {RANDOM_COUNT} ta",
            callback_data=f"rnd:{subject_key}:{book_key}:{section_key}",
        )
    ])
    rows.append([
        InlineKeyboardButton(
            text="⬅️ Orqaga",
            callback_data=f"book:{subject_key}:{book_key}",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_question(options: list[dict], qid: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{o['letter']}", callback_data=f"ans:{qid}:{o['letter']}")]
        for o in options
    ]
    # Variantlarni 1 qatorda
    rows = [[
        InlineKeyboardButton(text=o["letter"], callback_data=f"ans:{qid}:{o['letter']}")
        for o in options
    ]]
    rows.append([InlineKeyboardButton(text="❌ Toʻxtatish", callback_data="quit")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def kb_after_quiz() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Qaytadan", callback_data="nav:subjects")],
    ])


# ─── Helpers ──────────────────────────────────────────────────────────────────

def format_question(idx: int, total: int, q: dict) -> str:
    header = f"<b>Savol {idx}/{total}</b>"
    body = q["question"]
    opts = "\n".join(f"<b>{o['letter']})</b> {o['text']}" for o in q["options"])
    return f"{header}\n\n{body}\n\n{opts}"


async def show_current_question(msg_or_cb, state: FSMContext, edit: bool = False):
    data = await state.get_data()
    queue = data["queue"]
    idx = data["current"]
    total = len(queue)

    if idx >= total:
        await finish_quiz(msg_or_cb, state)
        return

    q = queue[idx]
    text = format_question(idx + 1, total, q)
    kb = kb_question(q["options"], q["number"])

    if edit and isinstance(msg_or_cb, CallbackQuery):
        with suppress(Exception):
            await msg_or_cb.message.edit_text(text, reply_markup=kb)
    else:
        target = msg_or_cb if isinstance(msg_or_cb, Message) else msg_or_cb.message
        await target.answer(text, reply_markup=kb)


async def finish_quiz(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    correct = data.get("correct", 0)
    total = len(data.get("queue", []))
    percent = (correct / total * 100) if total else 0

    # Natijani saqlash
    user_id = cb.from_user.id
    await db.save_result(
        user_id=user_id,
        section=data.get("section_title", "?"),
        correct=correct,
        total=total,
    )

    emoji = "🏆" if percent >= 80 else ("👍" if percent >= 50 else "📚")
    text = (
        f"{emoji} <b>Viktorina tugadi!</b>\n\n"
        f"Toʻgʻri javoblar: <b>{correct}/{total}</b>\n"
        f"Foiz: <b>{percent:.1f}%</b>\n\n"
    )
    if percent >= 80:
        text += "Ajoyib natija! Barakallohu fik! ✨"
    elif percent >= 50:
        text += "Yaxshi natija, yana mashq qiling! 💪"
    else:
        text += "Takrorlash foydali boʻladi. Omad! 🌱"

    with suppress(Exception):
        await cb.message.edit_text(text, reply_markup=kb_after_quiz())

    await state.clear()


# ─── Dispatcher & Handlers ────────────────────────────────────────────────────

dp = Dispatcher(storage=MemoryStorage())


@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await db.upsert_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
    )
    await message.answer(
        "Assalomu alaykum! 👋\n\n<b>Fanlardan birini tanlang:</b>",
        reply_markup=kb_subjects(),
    )


@dp.message(Command("stats"))
async def cmd_stats(message: Message):
    stats = await db.get_user_stats(message.from_user.id)
    if not stats or stats["quizzes"] == 0:
        await message.answer("Hali hech qanday viktorina yakunlanmagan. /start bosing 👋")
        return
    await message.answer(
        f"📊 <b>Sizning natijalaringiz</b>\n\n"
        f"Yakunlangan viktorinalar: <b>{stats['quizzes']}</b>\n"
        f"Umumiy toʻgʻri javoblar: <b>{stats['total_correct']}/{stats['total_questions']}</b>\n"
        f"Oʻrtacha foiz: <b>{stats['avg_percent']:.1f}%</b>"
    )


@dp.callback_query(F.data == "nav:subjects")
async def cb_subjects(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    with suppress(Exception):
        await cb.message.edit_text(
            "<b>Fanlardan birini tanlang:</b>",
            reply_markup=kb_subjects(),
        )
    await cb.answer()


@dp.callback_query(F.data.startswith("sub:"))
async def cb_subject(cb: CallbackQuery):
    subject_key = cb.data.split(":", 1)[1]
    subject = CATALOG.get(subject_key)
    if not subject:
        await cb.answer("Fan topilmadi", show_alert=True)
        return

    if not subject["books"]:
        await cb.answer("Bu fan boʻyicha hali kitoblar qoʻshilmagan 📚", show_alert=True)
        return

    with suppress(Exception):
        await cb.message.edit_text(
            f"Tanlangan fan: <b>{subject['title']}</b>\n\n<b>Kitobni tanlang:</b>",
            reply_markup=kb_books(subject_key),
        )
    await cb.answer()


@dp.callback_query(F.data.startswith("book:"))
async def cb_book(cb: CallbackQuery):
    _, subject_key, book_key = cb.data.split(":")
    book = CATALOG[subject_key]["books"].get(book_key)
    if not book:
        await cb.answer("Kitob topilmadi", show_alert=True)
        return

    with suppress(Exception):
        await cb.message.edit_text(
            f"Kitob: <b>{book['title']}</b>\n\n<b>Boʻlimni tanlang:</b>",
            reply_markup=kb_sections(subject_key, book_key),
        )
    await cb.answer()


@dp.callback_query(F.data.startswith("sec:"))
async def cb_section(cb: CallbackQuery):
    _, subject_key, book_key, section_key = cb.data.split(":")
    section = CATALOG[subject_key]["books"][book_key]["sections"].get(section_key)
    if not section:
        await cb.answer("Boʻlim topilmadi", show_alert=True)
        return

    if section.get("coming_soon"):
        await cb.answer("Bu boʻlim hozircha tayyor emas. Tez orada qoʻshiladi! ⏳", show_alert=True)
        return

    questions = load_questions(section["file"])
    total = len(questions)

    with suppress(Exception):
        await cb.message.edit_text(
            f"Boʻlim: <b>{section['title']}</b>\n"
            f"Jami: <b>{total}</b> ta savol\n\n<b>Qismni tanlang:</b>",
            reply_markup=kb_ranges(subject_key, book_key, section_key, total),
        )
    await cb.answer()


async def start_quiz(cb: CallbackQuery, state: FSMContext, section_title: str, queue: list[dict]):
    if not queue:
        await cb.answer("Savollar topilmadi", show_alert=True)
        return
    await state.set_state(Quiz.in_progress)
    await state.update_data(
        queue=queue,
        current=0,
        correct=0,
        section_title=section_title,
    )
    q = queue[0]
    text = format_question(1, len(queue), q)
    with suppress(Exception):
        await cb.message.edit_text(text, reply_markup=kb_question(q["options"], q["number"]))
    await cb.answer()


@dp.callback_query(F.data.startswith("rng:"))
async def cb_range(cb: CallbackQuery, state: FSMContext):
    _, subject_key, book_key, section_key, start, end = cb.data.split(":")
    start, end = int(start), int(end)
    section = CATALOG[subject_key]["books"][book_key]["sections"][section_key]
    questions = load_questions(section["file"])
    # Position-based slicing (1-indexed)
    queue = questions[start - 1:end]
    await start_quiz(cb, state, section["title"], queue)


@dp.callback_query(F.data.startswith("rnd:"))
async def cb_random(cb: CallbackQuery, state: FSMContext):
    _, subject_key, book_key, section_key = cb.data.split(":")
    section = CATALOG[subject_key]["books"][book_key]["sections"][section_key]
    questions = load_questions(section["file"])
    queue = random.sample(questions, min(RANDOM_COUNT, len(questions)))
    await start_quiz(cb, state, f"{section['title']} (tasodifiy)", queue)


@dp.callback_query(Quiz.in_progress, F.data.startswith("ans:"))
async def cb_answer(cb: CallbackQuery, state: FSMContext):
    _, qid_str, letter = cb.data.split(":")
    qid = int(qid_str)
    data = await state.get_data()
    queue = data["queue"]
    idx = data["current"]

    if idx >= len(queue):
        await finish_quiz(cb, state)
        return

    q = queue[idx]
    # Guard against stale button presses from previous question
    if q["number"] != qid:
        await cb.answer("Bu savol oʻtib ketgan 😊")
        return

    correct_letter = q["correct"]
    is_correct = letter == correct_letter
    if is_correct:
        await state.update_data(correct=data["correct"] + 1)
        await cb.answer("✅ Toʻgʻri!")
    else:
        correct_opt = next((o for o in q["options"] if o["letter"] == correct_letter), None)
        correct_text = f"{correct_letter}) {correct_opt['text']}" if correct_opt else correct_letter
        await cb.answer(f"❌ Notoʻgʻri. Toʻgʻri javob: {correct_text}", show_alert=True)

    # Keyingi savolga oʻtish
    await state.update_data(current=idx + 1)
    new_data = await state.get_data()
    if new_data["current"] >= len(queue):
        await finish_quiz(cb, state)
    else:
        await show_current_question(cb, state, edit=True)


@dp.callback_query(F.data == "quit")
async def cb_quit(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    with suppress(Exception):
        await cb.message.edit_text(
            "Viktorina toʻxtatildi.\n\n<b>Fanlardan birini tanlang:</b>",
            reply_markup=kb_subjects(),
        )
    await cb.answer()


# ─── Entry point ──────────────────────────────────────────────────────────────

async def main():
    await db.init()
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    # Eski webhookni oʻchirish (agar polling ishlatayotgan boʻlsak)
    await bot.delete_webhook(drop_pending_updates=True)
    logger.info("Bot started")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
