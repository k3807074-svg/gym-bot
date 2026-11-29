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

# ================= БАЗА ДАННЫХ =================
conn = sqlite3.connect(DB_FILE, check_same_thread=False)
cur = conn.cursor()
cur.execute("""CREATE TABLE IF NOT EXISTS exercises (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT)""")
cur.execute("""CREATE TABLE IF NOT EXISTS records (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, exercise_id INTEGER, date TEXT, sets TEXT)""")
conn.commit()

msg_storage = {}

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

async def safe_edit(call: CallbackQuery, text: str, reply_markup=None):
    try:
        await call.message.edit_text(text, reply_markup=reply_markup, parse_mode="HTML")
    except Exception:
        try:
            await call.message.delete()
        except Exception:
            pass
        msg = await call.message.answer(text, reply_markup=reply_markup, parse_mode="HTML")
        msg_storage[call.from_user.id] = msg.message_id

def format_table(date, records_for_date):
    text = f"📅 <b>{date}</b>\n\n"
    text += "<pre>"
    text += f"{'Упражнение':<12} | {'Подх':<4} | {'Повт':<4} | {'Вес':<4}\n"
    text += "-" * 34 + "\n"
    
    for ex_name, sets_str in records_for_date:
        sets_list = sets_str.split("|")
        short_name = ex_name[:11] 
        
        first_set = True
        for s in sets_list:
            parts = s.split("/")
            if len(parts) == 3:
                approach, reps, weight = parts
                name_col = short_name if first_set else ""
                text += f"{name_col:<12} | {approach:<4} | {reps:<4} | {weight:<4}\n"
                first_set = False
        text += "-" * 34 + "\n"
        
    text += "</pre>"
    return text

# ================= ГЛАВНОЕ МЕНЮ =================
@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    msg = await message.answer("Привет! Выбери, что тебе нужно.", reply_markup=main_menu_kb())
    msg_storage[message.from_user.id] = msg.message_id

@router.callback_query(F.data == "instruction")
async def instruction(call: CallbackQuery):
    text = (
        "Привет! Этот бот нужен для записи твоих подходов, количества повторений и веса.\n\n"
        "Сначала добавь упражнения в список. Вернись в меню кнопкой «← назад» и нажми «Начать тренировку».\n\n"
        "Выбери упражнение из списка, укажи дату. Затем записывай подходы в формате «подход/повторения/вес» (например, 1/14/23).\n\n"
        "Ты можешь вводить подходы подряд (1/14/23, затем 2/12/25 и т.д.). После нажми «Сохранить».\n\n"
        "Чтобы посмотреть записи, нажми «Память» и выбери период.\n\n"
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
    await safe_edit(call, "Напишите ниже название вашего упражнения...", back_kb("add_menu"))
    await state.set_state(Form.waiting_exercise_name)

@router.message(Form.waiting_exercise_name)
async def save_ex_name(message: Message, state: FSMContext):
    uid = message.from_user.id
    name = message.text.strip()
    cur.execute("INSERT INTO exercises (user_id, name) VALUES (?, ?)", (uid, name))
    conn.commit()
    try: await message.delete()
    except: pass
    
    try: await bot.delete_message(message.chat.id, msg_storage.get(uid))
    except: pass
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
        [InlineKeyboardButton(text="Список", callback_data="show_ex_list")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    msg = await message.answer("Нажмите «Добавить» для добавления упражнений...", reply_markup=kb)
    msg_storage[uid] = msg.message_id
    await state.clear()

@router.callback_query(F.data == "show_ex_list")
async def show_ex_list(call: CallbackQuery):
    uid = call.from_user.id
    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    rows = cur.fetchall()
    if not rows:
        await safe_edit(call, "Здесь пока что ничего нет. Добавьте упражнение и возвращайтесь.", back_kb("add_menu"))
    else:
        buttons = [[InlineKeyboardButton(text=name, callback_data=f"ex_{eid}")] for eid, name in rows]
        buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_add_menu")])
        await safe_edit(call, "Список ваших упражнений...", InlineKeyboardMarkup(inline_keyboard=buttons))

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
async def ask_delete_ex(call: CallbackQuery):
    eid = int(call.data.split("_")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Удалить", callback_data=f"del_{eid}")],
        [InlineKeyboardButton(text="← назад", callback_data="show_ex_list")]
    ])
    await safe_edit(call, "Желаете удалить это упражнение?", kb)

@router.callback_query(F.data.startswith("del_"))
async def confirm_delete_ex(call: CallbackQuery):
    eid = int(call.data.split("_")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Да", callback_data=f"yesdel_{eid}")],
        [InlineKeyboardButton(text="Нет", callback_data="show_ex_list")]
    ])
    await safe_edit(call, "Вы уверены, что хотите удалить это упражнение?", kb)

@router.callback_query(F.data.startswith("yesdel_"))
async def yes_delete_ex(call: CallbackQuery):
    eid = int(call.data.split("_")[1])
    cur.execute("DELETE FROM exercises WHERE id=?", (eid,))
    cur.execute("DELETE FROM records WHERE exercise_id=?", (eid,))
    conn.commit()
    await show_ex_list(call)

# ================= ТРЕНИРОВКА =================
@router.callback_query(F.data == "start_workout")
async def start_workout(call: CallbackQuery, state: FSMContext):
    await safe_edit(call, "Укажите дату в формате: «хх.хх.хххх»", back_kb("main"))
    await state.set_state(Form.waiting_date)

@router.message(Form.waiting_date)
async def process_date(message: Message, state: FSMContext):
    uid = message.from_user.id
    date_str = message.text.strip()
    try: await message.delete()
    except: pass
    
    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    rows = cur.fetchall()
    if not rows:
        msg = await message.answer("У вас нет упражнений. Сначала добавьте их.", reply_markup=back_kb("main"))
        msg_storage[uid] = msg.message_id
        await state.clear()
        return
    
    # Передаем дату прямо в кнопку
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}_{date_str}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    
    try: await bot.delete_message(message.chat.id, msg_storage.get(uid))
    except: pass
    msg = await message.answer("Выберите упражнение...", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    msg_storage[uid] = msg.message_id
    await state.clear()

@router.callback_query(F.data.startswith("pick_"))
async def pick_exercise(call: CallbackQuery, state: FSMContext):
    parts = call.data.split("_")
    eid = int(parts[1])
    date_str = parts[2]
    uid = call.from_user.id
    
    # Сбрасываем набор для нового упражнения
    await state.update_data(exercise_id=eid, date=date_str, current_sets=[])
    
    cur.execute("SELECT sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
    existing_record = cur.fetchone()
    existing_text = ""
    if existing_record:
        old_sets = existing_record[0].split("|")
        lines = [f"{i+1}) {s}" for i, s in enumerate(old_sets)]
        existing_text = "Ваши прошлые записи за эту дату:\n" + "\n".join(lines) + "\n\n"
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сохранить", callback_data=f"save_workout_{eid}_{date_str}")],
        [InlineKeyboardButton(text="← назад", callback_data=f"back_to_ex_list_{date_str}")]
    ])
    await safe_edit(call, f"{existing_text}Введи подход/повторения/вес (например, 1/14/23):", kb)
    await state.set_state(Form.waiting_set)

@router.message(Form.waiting_set)
async def process_set(message: Message, state: FSMContext):
    uid = message.from_user.id
    text = message.text.strip()
    
    if text.count("/") != 2:
        await message.answer("Неверный формат. Введи три числа через слэш (подход/повторения/вес). Например: 1/14/23")
        return
        
    user_data = await state.get_data()
    current_sets = user_data.get("current_sets", [])
    current_sets.append(text)
    await state.update_data(current_sets=current_sets)
    
    eid = user_data.get("exercise_id")
    date_str = user_data.get("date")
    try: await message.delete()
    except: pass
    
    cur.execute("SELECT name FROM exercises WHERE id=?", (eid,))
    row = cur.fetchone()
    ex_name = row[0] if row else "Упражнение"
    
    # Показываем только то, что ввели в этой сессии + то, что было в базе
    cur.execute("SELECT sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
    existing_record = cur.fetchone()
    full_sets_list = []
    if existing_record:
        full_sets_list.extend(existing_record[0].split("|"))
    full_sets_list.extend(current_sets)
    
    lines = [f"{i+1}) {s}" for i, s in enumerate(full_sets_list)]
    sets_text = "\n".join(lines)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сохранить", callback_data=f"save_workout_{eid}_{date_str}")],
        [InlineKeyboardButton(text="← назад", callback_data=f"back_to_ex_list_{date_str}")]
    ])
    
    try: await bot.delete_message(message.chat.id, msg_storage.get(uid))
    except: pass
    msg = await message.answer(f"Упражнение: {ex_name}\n\n{sets_text}\n\nВведи следующий подход или нажми Сохранить.", reply_markup=kb)
    msg_storage[uid] = msg.message_id

@router.callback_query(F.data.startswith("back_to_ex_list_"))
async def back_to_ex_list(call: CallbackQuery, state: FSMContext):
    await state.clear()
    date_str = call.data.replace("back_to_ex_list_", "")
    uid = call.from_user.id

    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    rows = cur.fetchall()
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}_{date_str}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await safe_edit(call, "Выберите упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))

@router.callback_query(F.data.startswith("save_workout_"))
async def save_workout(call: CallbackQuery, state: FSMContext):
    parts = call.data.split("_")
    eid = int(parts[2])
    date_str = parts[3]
    uid = call.from_user.id
    
    user_data = await state.get_data()
    current_sets = user_data.get("current_sets", [])
    
    if current_sets and eid:
        cur.execute("SELECT id, sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
        existing = cur.fetchone()
        if existing:
            record_id, old_sets = existing
            combined_sets = old_sets + "|" + "|".join(current_sets)
            cur.execute("UPDATE records SET sets=? WHERE id=?", (combined_sets, record_id))
        else:
            cur.execute("INSERT INTO records (user_id, exercise_id, date, sets) VALUES (?, ?, ?, ?)", (uid, eid, date_str, "|".join(current_sets)))
        conn.commit()
    
    await state.clear()
    
    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    rows = cur.fetchall()
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid2}_{date_str}")] for eid2, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await safe_edit(call, "✅ Данные сохранены!\nВыберите следующее упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))

# ================= ПАМЯТЬ =================
@router.callback_query(F.data == "memory")
async def memory(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="За всё время", callback_data="mem_all")],
        [InlineKeyboardButton(text="По дате", callback_data="mem_date")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await safe_edit(call, "Выберите период, который вас интересует...", kb)

@router.callback_query(F.data == "mem_all")
async def mem_all(call: CallbackQuery):
    uid = call.from_user.id
    cur.execute("""SELECT r.date, e.name, r.sets FROM records r JOIN exercises e ON r.exercise_id = e.id WHERE r.user_id=? ORDER BY r.date""", (uid,))
    rows = cur.fetchall()
    if not rows:
        await safe_edit(call, "Записей нет.", back_kb("memory"))
        return

    dates_dict = {}
    for date, name, sets in rows:
        if date not in dates_dict:
            dates_dict[date] = []
        dates_dict[date].append((name, sets))

    full_text = ""
    for date, records_list in dates_dict.items():
        table_text = format_table(date, records_list)
        if len(full_text) + len(table_text) > 4000:
            await safe_edit(call, full_text.strip(), back_kb("memory"))
            full_text = table_text + "\n\n"
        else:
            full_text += table_text + "\n\n"
    
    if full_text:
        await safe_edit(call, full_text.strip(), back_kb("memory"))

@router.callback_query(F.data == "mem_date")
async def mem_date(call: CallbackQuery, state: FSMContext):
    await safe_edit(call, "Укажите дату (например, 28.11.2026) или период (28.11.2026 - 29.11.2026)", back_kb("memory"))
    await state.set_state(Form.waiting_period)

@router.message(Form.waiting_period)
async def process_period(message: Message, state: FSMContext):
    uid = message.from_user.id
    text = message.text.strip()
    try: await message.delete()
    except: pass
    
    if " - " in text:
        parts = text.split(" - ")
        if len(parts) != 2:
            msg = await message.answer("Неверный формат.", reply_markup=back_kb("memory"))
            msg_storage[uid] = msg.message_id
            await state.clear()
            return
        d1, d2 = parts[0].strip(), parts[1].strip()
        cur.execute("""SELECT r.date, e.name, r.sets FROM records r JOIN exercises e ON r.exercise_id = e.id WHERE r.user_id=? AND r.date >= ? AND r.date <= ? ORDER BY r.date""", (uid, d1, d2))
    else:
        d1 = text
        cur.execute("""SELECT r.date, e.name, r.sets FROM records r JOIN exercises e ON r.exercise_id = e.id WHERE r.user_id=? AND r.date = ? ORDER BY r.date""", (uid, d1))
        
    rows = cur.fetchall()
    
    try: await bot.delete_message(message.chat.id, msg_storage.get(uid))
    except: pass
    
    if not rows:
        msg = await message.answer("Записей за этот период нет.", reply_markup=back_kb("memory"))
        msg_storage[uid] = msg.message_id
        await state.clear()
        return

    dates_dict = {}
    for date, name, sets in rows:
        if date not in dates_dict:
            dates_dict[date] = []
        dates_dict[date].append((name, sets))

    full_text = ""
    for date, records_list in dates_dict.items():
        table_text = format_table(date, records_list)
        if len(full_text) + len(table_text) > 4000:
            msg = await message.answer(full_text.strip(), reply_markup=back_kb("memory"))
            msg_storage[uid] = msg.message_id
            full_text = table_text + "\n\n"
        else:
            full_text += table_text + "\n\n"
    
    if full_text:
        msg = await message.answer(full_text.strip(), reply_markup=back_kb("memory"))
        msg_storage[uid] = msg.message_id
    
    await state.clear()

@router.callback_query(F.data == "back_memory")
async def back_memory(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="За всё время", callback_data="mem_all")],
        [InlineKeyboardButton(text="По дате", callback_data="mem_date")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await safe_edit(call, "Выберите период, который вас интересует...", kb)

async def main():
    print("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
