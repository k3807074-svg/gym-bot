import asyncio
import sqlite3
import os
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

BOT_TOKEN = "9096655685:AAEHfrNVxhY-2t61P0jXQfPNqMO_0UdnkXE"

DB_PATH = os.getenv("RAILWAY_VOLUME_MOUNT_PATH", ".")
DB_FILE = os.path.join(DB_PATH, "gym.db")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)

conn = sqlite3.connect(DB_FILE, check_same_thread=False, timeout=10)
cur = conn.cursor()
cur.execute("""CREATE TABLE IF NOT EXISTS exercises (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT)""")
cur.execute("""CREATE TABLE IF NOT EXISTS records (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, exercise_id INTEGER, date TEXT, sets TEXT)""")
conn.commit()

class Form(StatesGroup):
    waiting_exercise_name = State()
    waiting_date = State()
    waiting_set = State()
    waiting_period = State()

def main_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Начать тренировку", callback_data="start_workout")],
        [InlineKeyboardButton(text="+ Добавить упражнение", callback_data="add_ex")],
        [InlineKeyboardButton(text="Память", callback_data="memory")],
        [InlineKeyboardButton(text="Инструкция", callback_data="instruction")]
    ])

def back_kb(target="main"):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="← назад", callback_data=f"back_{target}")]])

async def try_delete(msg):
    try:
        await msg.delete()
    except Exception:
        pass

async def safe_edit(call: CallbackQuery, text: str, reply_markup=None):
    try:
        await call.message.edit_text(text, reply_markup=reply_markup, parse_mode="HTML")
    except Exception:
        await try_delete(call.message)
        await call.message.answer(text, reply_markup=reply_markup, parse_mode="HTML")

def get_exercises(uid):
    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    return cur.fetchall()

def parse_pick(data):
    """pick_{eid}_{date} -> (eid, date) или (None, None)"""
    parts = data.split("_", 2)
    if len(parts) < 3:
        return None, None
    try:
        eid = int(parts[1])
    except ValueError:
        return None, None
    return eid, parts[2]

def parse_date_tail(prefix, data):
    """Для save_workout_{date} и back_to_ex_list_{date}"""
    return data[len(prefix):] if data.startswith(prefix) else ""

def format_table(date, records_for_date):
    text = f"📅 <b>{date}</b>\n\n<pre>"
    text += f"{'Упражнение':<12} | {'Подх':<4} | {'Повт':<4} | {'Вес':<4}\n"
    text += "-" * 34 + "\n"
    for ex_name, sets_str in records_for_date:
        short_name = ex_name[:11]
        first_set = True
        for s in sets_str.split("|"):
            parts = s.split("/")
            if len(parts) == 3:
                approach, reps, weight = parts
                name_col = short_name if first_set else ""
                text += f"{name_col:<12} | {approach:<4} | {reps:<4} | {weight:<4}\n"
                first_set = False
        text += "-" * 34 + "\n"
    text += "</pre>"
    return text

# ================= МЕНЮ =================
@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Привет! Выбери, что тебе нужно.", reply_markup=main_menu_kb())

@router.callback_query(F.data == "instruction")
async def instruction(call: CallbackQuery, state: FSMContext):
    await state.clear()
    text = (
        "Привет! Этот бот нужен для записи твоих подходов, количества повторений и веса.\n\n"
        "Выбери упражнение, укажи дату. Затем записывай подходы в формате «подход/повторения/вес» (например, 1/14/23).\n\n"
        "Желаю успехов на тренировках!"
    )
    await safe_edit(call, text, back_kb("main"))

@router.callback_query(F.data == "back_main")
async def back_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, "Привет! Выбери, что тебе нужно.", main_menu_kb())

# ================= УПРАЖНЕНИЯ =================
@router.callback_query(F.data == "add_ex")
async def add_ex_menu(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
        [InlineKeyboardButton(text="Список", callback_data="show_ex_list")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await safe_edit(call, "Нажмите «Добавить» для добавления упражнений...", kb)

@router.callback_query(F.data == "do_add_ex")
async def do_add_ex(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, "Напишите ниже название вашего упражнения...", back_kb("add_menu"))
    await state.set_state(Form.waiting_exercise_name)

@router.message(Form.waiting_exercise_name)
async def save_ex_name(message: Message, state: FSMContext):
    uid = message.from_user.id

    if not message.text or not message.text.strip():
        await message.answer("Пришли название упражнения текстом.")
        return

    name = message.text.strip()

    cur.execute("SELECT id FROM exercises WHERE user_id=? AND name=?", (uid, name))
    if cur.fetchone():
        await message.answer("Такое упражнение уже есть.")
        await state.clear()
        return

    cur.execute("INSERT INTO exercises (user_id, name) VALUES (?, ?)", (uid, name))
    conn.commit()

    await try_delete(message)

    rows = get_exercises(uid)
    buttons = [[InlineKeyboardButton(text=n, callback_data=f"ex_{e}")] for e, n in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_add_menu")])
    await message.answer("✅ Добавлено!\nСписок упражнений:",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
                         parse_mode="HTML")
    await state.clear()

@router.callback_query(F.data == "show_ex_list")
async def show_ex_list(call: CallbackQuery, state: FSMContext):
    await state.clear()
    uid = call.from_user.id
    rows = get_exercises(uid)
    if not rows:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
            [InlineKeyboardButton(text="← назад", callback_data="back_add_menu")]
        ])
        await safe_edit(call, "Здесь пока что ничего нет.", kb)
    else:
        buttons = [[InlineKeyboardButton(text=name, callback_data=f"ex_{eid}")] for eid, name in rows]
        buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_add_menu")])
        await safe_edit(call, "Список упражнений:", InlineKeyboardMarkup(inline_keyboard=buttons))

@router.callback_query(F.data == "back_add_menu")
async def back_add_menu(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
        [InlineKeyboardButton(text="Список", callback_data="show_ex_list")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await safe_edit(call, "Нажмите «Добавить» для добавления упражнений...", kb)

@router.callback_query(F.data.startswith("ex_"))
async def ask_delete_ex(call: CallbackQuery, state: FSMContext):
    await state.clear()
    uid = call.from_user.id
    try:
        eid = int(call.data.split("_")[1])
    except (IndexError, ValueError):
        await show_ex_list(call, state)
        return

    cur.execute("SELECT name FROM exercises WHERE id=? AND user_id=?", (eid, uid))
    row = cur.fetchone()
    if not row:
        await show_ex_list(call, state)
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Удалить", callback_data=f"del_{eid}")],
        [InlineKeyboardButton(text="← К списку", callback_data="show_ex_list")]
    ])
    await safe_edit(call, f"Упражнение «{row[0]}»", kb)

@router.callback_query(F.data.startswith("del_"))
async def confirm_delete_ex(call: CallbackQuery, state: FSMContext):
    await state.clear()
    eid = int(call.data.split("_")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Да", callback_data=f"yesdel_{eid}")],
        [InlineKeyboardButton(text="Нет", callback_data="show_ex_list")]
    ])
    await safe_edit(call, "Уверены?", kb)

@router.callback_query(F.data.startswith("yesdel_"))
async def yes_delete_ex(call: CallbackQuery, state: FSMContext):
    await state.clear()
    uid = call.from_user.id
    try:
        eid = int(call.data.split("_")[1])
    except (IndexError, ValueError):
        await show_ex_list(call, state)
        return

    cur.execute("SELECT user_id FROM exercises WHERE id=?", (eid,))
    row = cur.fetchone()
    if not row or row[0] != uid:
        await show_ex_list(call, state)
        return

    cur.execute("DELETE FROM exercises WHERE id=?", (eid,))
    cur.execute("DELETE FROM records WHERE exercise_id=?", (eid,))
    conn.commit()
    await show_ex_list(call, state)

# ================= ТРЕНИРОВКА =================
@router.callback_query(F.data == "start_workout")
async def start_workout(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, "Укажите дату (например, 28.11.2026):", back_kb("main"))
    await state.set_state(Form.waiting_date)

@router.message(Form.waiting_date)
async def process_date(message: Message, state: FSMContext):
    uid = message.from_user.id
    date_str = message.text.strip() if message.text else ""

    if date_str.count(".") != 2:
        await message.answer("Неверный формат. Введи дату как хх.хх.хххх:")
        return

    await try_delete(message)

    rows = get_exercises(uid)
    if not rows:
        await message.answer("У вас нет упражнений. Сначала добавьте их.", reply_markup=back_kb("main"), parse_mode="HTML")
        await state.clear()
        return

    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}_{date_str}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await message.answer("Выберите упражнение...", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await state.clear()

@router.callback_query(F.data.startswith("pick_"))
async def pick_exercise(call: CallbackQuery, state: FSMContext):
    uid = call.from_user.id
    eid, date_str = parse_pick(call.data)
    if not eid or not date_str:
        await safe_edit(call, "Сессия истекла, начни заново.", back_kb("main"))
        return

    cur.execute("SELECT name FROM exercises WHERE id=? AND user_id=?", (eid, uid))
    row = cur.fetchone()
    if not row:
        await safe_edit(call, "Упражнение не найдено.", back_kb("main"))
        return
    ex_name = row[0]

    await state.update_data(exercise_id=eid, date=date_str)

    cur.execute("SELECT sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
    existing_record = cur.fetchone()
    existing_text = ""
    if existing_record:
        old_sets = existing_record[0].split("|")
        lines = [f"{i+1}) {s}" for i, s in enumerate(old_sets)]
        existing_text = "Прошлые записи:\n" + "\n".join(lines) + "\n\n"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Готово", callback_data=f"save_workout_{date_str}")],
        [InlineKeyboardButton(text="← назад", callback_data=f"back_to_ex_list_{date_str}")]
    ])
    await safe_edit(call, f"{existing_text}Введи подход/повторения/вес (например, 1/14/23):", kb)
    await state.set_state(Form.waiting_set)

@router.message(Form.waiting_set)
async def process_set(message: Message, state: FSMContext):
    uid = message.from_user.id
    text = message.text.strip() if message.text else ""

    if text.count("/") != 2:
        await message.answer("Неверный формат. Введи подход/повторения/вес (например, 1/14/23):")
        return

    user_data = await state.get_data()
    eid = user_data.get("exercise_id")
    date_str = user_data.get("date")
    if not eid or not date_str:
        await message.answer("Сессия истекла, начни заново.", reply_markup=back_kb("main"))
        await state.clear()
        return

    cur.execute("SELECT id, sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
    existing = cur.fetchone()
    if existing:
        record_id, old_sets = existing
        new_sets = old_sets + "|" + text
        cur.execute("UPDATE records SET sets=? WHERE id=?", (new_sets, record_id))
    else:
        new_sets = text
        cur.execute("INSERT INTO records (user_id, exercise_id, date, sets) VALUES (?, ?, ?, ?)", (uid, eid, date_str, new_sets))
    conn.commit()

    await try_delete(message)

    cur.execute("SELECT name FROM exercises WHERE id=?", (eid,))
    row = cur.fetchone()
    ex_name = row[0] if row else "Упражнение"

    lines = [f"{i+1}) {s}" for i, s in enumerate(new_sets.split("|"))]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Готово", callback_data=f"save_workout_{date_str}")],
        [InlineKeyboardButton(text="← назад", callback_data=f"back_to_ex_list_{date_str}")]
    ])
    await message.answer(f"{ex_name}\n\n" + "\n".join(lines) + "\n\nВведи следующий подход или нажми Готово.", reply_markup=kb, parse_mode="HTML")

@router.callback_query(F.data.startswith("back_to_ex_list_"))
async def back_to_ex_list(call: CallbackQuery, state: FSMContext):
    date_str = parse_date_tail("back_to_ex_list_", call.data)
    await state.clear()
    uid = call.from_user.id
    rows = get_exercises(uid)
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}_{date_str}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await safe_edit(call, "Выберите упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))

@router.callback_query(F.data.startswith("save_workout_"))
async def save_workout(call: CallbackQuery, state: FSMContext):
    date_str = parse_date_tail("save_workout_", call.data)
    await state.clear()
    uid = call.from_user.id
    rows = get_exercises(uid)
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}_{date_str}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await safe_edit(call, "✅ Сохранено!\nВыберите следующее упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))

# ================= ПАМЯТЬ =================
@router.callback_query(F.data == "memory")
async def memory(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="За всё время", callback_data="mem_all")],
        [InlineKeyboardButton(text="По дате", callback_data="mem_date")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await safe_edit(call, "Выберите период:", kb)

def build_memory_text(uid, d1=None, d2=None):
    if d1 and d2:
        cur.execute("""SELECT r.date, e.name, r.sets FROM records r JOIN exercises e ON r.exercise_id = e.id
                       WHERE r.user_id=? AND r.date >= ? AND r.date <= ? ORDER BY r.date""", (uid, d1, d2))
    elif d1:
        cur.execute("""SELECT r.date, e.name, r.sets FROM records r JOIN exercises e ON r.exercise_id = e.id
                       WHERE r.user_id=? AND r.date = ? ORDER BY r.date""", (uid, d1))
    else:
        cur.execute("""SELECT r.date, e.name, r.sets FROM records r JOIN exercises e ON r.exercise_id = e.id
                       WHERE r.user_id=? ORDER BY r.date""", (uid,))
    rows = cur.fetchall()
    if not rows:
        return None
    dates_dict = {}
    for date, name, sets in rows:
        dates_dict.setdefault(date, []).append((name, sets))
    chunks, buf = [], ""
    for date, recs in dates_dict.items():
        table_text = format_table(date, recs)
        if len(buf) + len(table_text) > 3800:
            chunks.append(buf.strip())
            buf = table_text + "\n\n"
        else:
            buf += table_text + "\n\n"
    if buf.strip():
        chunks.append(buf.strip())
    return chunks

@router.callback_query(F.data == "mem_all")
async def mem_all(call: CallbackQuery, state: FSMContext):
    await state.clear()
    chunks = build_memory_text(call.from_user.id)
    if not chunks:
        await safe_edit(call, "Записей нет.", back_kb("memory"))
        return
    await safe_edit(call, chunks[0], back_kb("memory"))
    for chunk in chunks[1:]:
        await call.message.answer(chunk, parse_mode="HTML")

@router.callback_query(F.data == "mem_date")
async def mem_date(call: CallbackQuery, state: FSMContext):
    await safe_edit(call, "Укажите дату (28.11.2026) или период (28.11.2026 - 29.11.2026):", back_kb("memory"))
    await state.set_state(Form.waiting_period)

@router.message(Form.waiting_period)
async def process_period(message: Message, state: FSMContext):
    uid = message.from_user.id
    text = message.text.strip() if message.text else ""

    if not text:
        await message.answer("Пришли дату или период текстом.")
        return

    await try_delete(message)

    normalized = text.replace("—", " - ").replace("–", " - ")
    if "-" in normalized and " - " not in normalized:
        normalized = normalized.replace("-", " - ")

    if " - " in normalized:
        parts = [p.strip() for p in normalized.split(" - ") if p.strip()]
        if len(parts) != 2:
            await message.answer("Неверный формат.", reply_markup=back_kb("memory"), parse_mode="HTML")
            await state.clear()
            return
        d1, d2 = parts[0], parts[1]
        chunks = build_memory_text(uid, d1, d2)
    else:
        chunks = build_memory_text(uid, text)

    if not chunks:
        await message.answer("Записей за этот период нет.", reply_markup=back_kb("memory"), parse_mode="HTML")
        await state.clear()
        return

    for i, chunk in enumerate(chunks):
        if i == 0:
            await message.answer(chunk, reply_markup=back_kb("memory"), parse_mode="HTML")
        else:
            await message.answer(chunk, parse_mode="HTML")
    await state.clear()

@router.callback_query(F.data == "back_memory")
async def back_memory(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="За всё время", callback_data="mem_all")],
        [InlineKeyboardButton(text="По дате", callback_data="mem_date")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await safe_edit(call, "Выберите период:", kb)

async def main():
    print("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
