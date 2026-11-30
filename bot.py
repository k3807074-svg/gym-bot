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

# ================= КЛАВИАТУРЫ И УТИЛИТЫ =================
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
        "Привет! Этот бот нужен для записи твоих подходов.\n\n"
        "1. Добавь упражнения во вкладке «Добавить упражнение».\n"
        "2. Нажми «Начать тренировку», введи дату (например, 28.11.2026).\n"
        "3. Выбери упражнение и вводи подходы в формате «подход/повторения/вес» (например, 1/14/23).\n\n"
        "Желаю успехов!"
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
    await safe_edit(call, "Управление упражнениями:", kb)

@router.callback_query(F.data == "do_add_ex")
async def do_add_ex(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, "Напишите ниже название вашего упражнения (текстом):", back_kb("add_ex"))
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
        await message.answer(f"Упражнение «{name}» уже есть в списке.")
        await state.clear()
        return

    cur.execute("INSERT INTO exercises (user_id, name) VALUES (?, ?)", (uid, name))
    conn.commit()
    await try_delete(message)

    rows = get_exercises(uid)
    buttons = [[InlineKeyboardButton(text=n, callback_data=f"ex_{e}")] for e, n in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_add_ex")])
    
    await message.answer(f"✅ «{name}» добавлено!\n\n<b>Твой список:</b>",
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
            [InlineKeyboardButton(text="← назад", callback_data="back_add_ex")]
        ])
        await safe_edit(call, "Список пуст.", kb)
    else:
        buttons = [[InlineKeyboardButton(text=name, callback_data=f"ex_{eid}")] for eid, name in rows]
        buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_add_ex")])
        await safe_edit(call, "Список упражнений:", InlineKeyboardMarkup(inline_keyboard=buttons))

@router.callback_query(F.data == "back_add_ex")
async def back_add_ex(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
        [InlineKeyboardButton(text="Список", callback_data="show_ex_list")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await safe_edit(call, "Управление упражнениями:", kb)

# Изолированная обработка выбора упражнения для удаления
@router.callback_query(F.data.startswith("ex_"))
async def select_ex_for_action(call: CallbackQuery, state: FSMContext):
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
        await safe_edit(call, "Этого упражнения уже нет.", back_kb("add_ex"))
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🗑 Удалить упражнение", callback_data=f"del_{eid}")],
        [InlineKeyboardButton(text="← К списку", callback_data="show_ex_list")]
    ])
    await safe_edit(call, f"Выбрано: <b>{row[0]}</b>", kb)

@router.callback_query(F.data.startswith("del_"))
async def confirm_delete_ex(call: CallbackQuery, state: FSMContext):
    await state.clear()
    eid = int(call.data.split("_")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Да, удалить", callback_data=f"yesdel_{eid}")],
        [InlineKeyboardButton(text="Отмена", callback_data="show_ex_list")]
    ])
    await safe_edit(call, "Удалить это упражнение и все его записи?", kb)

@router.callback_query(F.data.startswith("yesdel_"))
async def yes_delete_ex(call: CallbackQuery, state: FSMContext):
    await state.clear()
    uid = call.from_user.id
    try:
        eid = int(call.data.split("_")[1])
    except (IndexError, ValueError):
        await show_ex_list(call, state)
        return

    cur.execute("DELETE FROM exercises WHERE id=? AND user_id=?", (eid, uid))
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
        await message.answer("У вас нет упражнений. Сначала добавьте их.", reply_markup=back_kb("main"))
        await state.clear()
        return

    # ВАЖНО: сохраняем дату в состояние!
    await state.update_data(current_date=date_str)
    
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="Завершить тренировку", callback_data="back_main")])
    await message.answer(f"Дата: <b>{date_str}</b>\nВыберите упражнение:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons), parse_mode="HTML")
    await state.set_state(None) # Сбрасываем ожидание даты, но данные (current_date) остались в памяти

@router.callback_query(F.data.startswith("pick_"))
async def pick_exercise(call: CallbackQuery, state: FSMContext):
    uid = call.from_user.id
    try:
        eid = int(call.data.split("_")[1])
    except (IndexError, ValueError):
        await safe_edit(call, "Ошибка. Начните заново.", back_kb("main"))
        return

    user_data = await state.get_data()
    date_str = user_data.get("current_date")
    
    # Если дата в памяти слетела (например, бот перезапустился), просим ввести заново
    if not date_str:
        await safe_edit(call, "Сессия истекла. Введите дату заново:", back_kb("main"))
        await state.set_state(Form.waiting_date)
        return

    cur.execute("SELECT name FROM exercises WHERE id=? AND user_id=?", (eid, uid))
    row = cur.fetchone()
    if not row:
        await safe_edit(call, "Упражнение не найдено (возможно, удалено).", back_kb("main"))
        return
    ex_name = row[0]

    # Сохраняем ID для ввода подходов
    await state.update_data(exercise_id=eid)

    cur.execute("SELECT sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
    existing_record = cur.fetchone()
    existing_text = ""
    if existing_record:
        old_sets = existing_record[0].split("|")
        lines = [f"  {s}" for s in old_sets]
        existing_text = "📋 <b>Прошлые записи:</b>\n" + "\n".join(lines) + "\n\n"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Готово", callback_data="save_workout")],
        [InlineKeyboardButton(text="Завершить тренировку", callback_data="back_main")]
    ])
    await safe_edit(call, f"📅 {date_str}\n🏋️ <b>{ex_name}</b>\n\n{existing_text}Введи подход/повторения/вес (например, 1/14/23):", kb)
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
    date_str = user_data.get("current_date")
    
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

    lines = [f"  {s}" for s in new_sets.split("|")]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Готово", callback_data="save_workout")],
        [InlineKeyboardButton(text="Завершить тренировку", callback_data="back_main")]
    ])
    await message.answer(f"📅 {date_str}\n🏋️ <b>{ex_name}</b>\n" + "\n".join(lines) + "\n\nВведи следующий подход или нажми Готово.", reply_markup=kb, parse_mode="HTML")

@router.callback_query(F.data == "save_workout")
async def save_workout(call: CallbackQuery, state: FSMContext):
    user_data = await state.get_data()
    date_str = user_data.get("current_date")
    
    # Не очищаем state полностью, нам нужна дата для следующих упражнений
    await state.set_state(None) 
    
    uid = call.from_user.id
    rows = get_exercises(uid)
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="Завершить тренировку", callback_data="back_main")])
    
    await safe_edit(call, f"✅ Сохранено!\n\n📅 Дата: <b>{date_str}</b>\nВыберите следующее упражнение:", InlineKeyboardMarkup(inline_keyboard=buttons))

# ================= ПАМЯТЬ =================
@router.callback_query(F.data == "memory")
async def memory(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="За всё время", callback_data="mem_all")],
        [InlineKeyboardButton(text="По дате / периоду", callback_data="mem_date")],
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

    # Универсальная замена тире и дефисов на пробел-дефис-пробел
    normalized = text.replace("—", "-").replace("–", "-").replace("-", " - ")
    parts = [p.strip() for p in normalized.split(" - ") if p.strip()]

    if len(parts) == 2:
        chunks = build_memory_text(uid, parts[0], parts[1])
    elif len(parts) == 1:
        chunks = build_memory_text(uid, parts[0])
    else:
        await message.answer("Неверный формат.", reply_markup=back_kb("memory"))
        await state.clear()
        return

    if not chunks:
        await message.answer("Записей за этот период нет.", reply_markup=back_kb("memory"))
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
        [InlineKeyboardButton(text="По дате / периоду", callback_data="mem_date")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await safe_edit(call, "Выберите период:", kb)

async def main():
    print("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
