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

# База данных
conn = sqlite3.connect(DB_FILE, check_same_thread=False)
cur = conn.cursor()
cur.execute("""CREATE TABLE IF NOT EXISTS exercises (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT)""")
cur.execute("""CREATE TABLE IF NOT EXISTS records (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, exercise_id INTEGER, date TEXT, sets TEXT)""")
conn.commit()

# Хранилище для ID сообщений, чтобы удалять их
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

async def safe_delete(chat_id, msg_id):
    if msg_id:
        try:
            await bot.delete_message(chat_id, msg_id)
        except:
            pass

async def send_and_save(chat_id, user_id, text, reply_markup=None):
    # Удаляем прошлое сообщение бота, если оно было
    await safe_delete(chat_id, msg_storage.get(user_id))
    # Отправляем новое и сохраняем его ID
    msg = await bot.send_message(chat_id, text, reply_markup=reply_markup)
    msg_storage[user_id] = msg.message_id
    return msg

@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await send_and_save(message.chat.id, message.from_user.id, "Привет! Выбери, что тебе нужно.", main_menu_kb())

@router.callback_query(F.data == "instruction")
async def instruction(call: CallbackQuery):
    text = (
        "Привет! Этот бот нужен для записи твоих подходов и количества повторений.\n\n"
        "Сначала добавь упражнения в список. Вернись в меню кнопкой «← назад» и нажми «Начать тренировку».\n\n"
        "Выбери упражнение из списка, укажи дату в формате «хх.хх.хххх». Затем записывай подходы в формате «номер/повторения» (например, 1/14).\n\n"
        "После нажми «Сохранить» — записи попадут в память.\n\n"
        "Чтобы посмотреть записи, нажми «Память» и выбери период.\n\n"
        "Желаю успехов на тренировках!"
    )
    await send_and_save(call.message.chat.id, call.from_user.id, text, back_kb("main"))
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data == "back_main")
async def back_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await send_and_save(call.message.chat.id, call.from_user.id, "Привет! Выбери, что тебе нужно.", main_menu_kb())
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data == "add_ex")
async def add_ex_menu(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
        [InlineKeyboardButton(text="Список", callback_data="show_ex_list")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await send_and_save(call.message.chat.id, call.from_user.id, "Нажмите «Добавить» для добавления упражнений...", kb)
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data == "do_add_ex")
async def do_add_ex(call: CallbackQuery, state: FSMContext):
    await send_and_save(call.message.chat.id, call.from_user.id, "Напишите ниже название вашего упражнения...", back_kb("add_menu"))
    await safe_delete(call.message.chat.id, call.message.message_id)
    await state.set_state(Form.waiting_exercise_name)

@router.message(Form.waiting_exercise_name)
async def save_ex_name(message: Message, state: FSMContext):
    uid = message.from_user.id
    name = message.text.strip()
    cur.execute("INSERT INTO exercises (user_id, name) VALUES (?, ?)", (uid, name))
    conn.commit()
    try: await message.delete()
    except: pass
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
        [InlineKeyboardButton(text="Список", callback_data="show_ex_list")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await send_and_save(message.chat.id, uid, "Нажмите «Добавить» для добавления упражнений...", kb)
    await state.clear()

@router.callback_query(F.data == "show_ex_list")
async def show_ex_list(call: CallbackQuery):
    uid = call.from_user.id
    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    rows = cur.fetchall()
    if not rows:
        await send_and_save(call.message.chat.id, uid, "Здесь пока что ничего нет. Добавьте упражнение и возвращайтесь.", back_kb("add_menu"))
    else:
        buttons = [[InlineKeyboardButton(text=name, callback_data=f"ex_{eid}")] for eid, name in rows]
        buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_add_menu")])
        await send_and_save(call.message.chat.id, uid, "Список ваших упражнений...", InlineKeyboardMarkup(inline_keyboard=buttons))
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data == "back_add_menu")
async def back_add_menu(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
        [InlineKeyboardButton(text="Список", callback_data="show_ex_list")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await send_and_save(call.message.chat.id, call.from_user.id, "Нажмите «Добавить» для добавления упражнений...", kb)
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data.startswith("ex_"))
async def ask_delete_ex(call: CallbackQuery):
    eid = int(call.data.split("_")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Удалить", callback_data=f"del_{eid}")],
        [InlineKeyboardButton(text="← назад", callback_data="show_ex_list")]
    ])
    await send_and_save(call.message.chat.id, call.from_user.id, "Желаете удалить это упражнение?", kb)
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data.startswith("del_"))
async def confirm_delete_ex(call: CallbackQuery):
    eid = int(call.data.split("_")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Да", callback_data=f"yesdel_{eid}")],
        [InlineKeyboardButton(text="Нет", callback_data="show_ex_list")]
    ])
    await send_and_save(call.message.chat.id, call.from_user.id, "Вы уверены, что хотите удалить это упражнение?", kb)
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data.startswith("yesdel_"))
async def yes_delete_ex(call: CallbackQuery):
    eid = int(call.data.split("_")[1])
    cur.execute("DELETE FROM exercises WHERE id=?", (eid,))
    cur.execute("DELETE FROM records WHERE exercise_id=?", (eid,))
    conn.commit()
    await show_ex_list(call)

@router.callback_query(F.data == "start_workout")
async def start_workout(call: CallbackQuery, state: FSMContext):
    await send_and_save(call.message.chat.id, call.from_user.id, "Укажите дату в формате: «хх.хх.хххх»", back_kb("main"))
    await safe_delete(call.message.chat.id, call.message.message_id)
    await state.set_state(Form.waiting_date)

@router.message(Form.waiting_date)
async def process_date(message: Message, state: FSMContext):
    uid = message.from_user.id
    date_str = message.text.strip()
    try: await message.delete()
    except: pass
    
    await state.update_data(current_date=date_str)
    
    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    rows = cur.fetchall()
    if not rows:
        await send_and_save(message.chat.id, uid, "У вас нет упражнений. Сначала добавьте их.", back_kb("main"))
        await state.clear()
        return
    
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await send_and_save(message.chat.id, uid, "Выберите упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))
    await state.set_state(Form.waiting_set) # Оставляем состояние, чтобы помнить дату

@router.callback_query(F.data.startswith("pick_"))
async def pick_exercise(call: CallbackQuery, state: FSMContext):
    eid = int(call.data.split("_")[1])
    uid = call.from_user.id
    
    user_data = await state.get_data()
    date_str = user_data.get("current_date")
    
    if not date_str:
        await call.answer("Сессия истекла, начните заново.", show_alert=True)
        return
        
    await state.update_data(exercise_id=eid, sets=[], current_date=date_str)
    
    cur.execute("SELECT sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
    existing_record = cur.fetchone()
    existing_text = ""
    if existing_record:
        old_sets = existing_record[0].split("|")
        lines = [f"{i+1}) {s}" for i, s in enumerate(old_sets)]
        existing_text = "Ваши прошлые записи за эту дату:\n" + "\n".join(lines) + "\n\n"
    
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="← назад", callback_data="back_to_ex_list")]])
    await send_and_save(call.message.chat.id, uid, f"{existing_text}Укажите количество повторений и какой это подход через «/» (пример: 1/14)", kb)
    await safe_delete(call.message.chat.id, call.message.message_id)
    await state.set_state(Form.waiting_set)

@router.message(Form.waiting_set)
async def process_set(message: Message, state: FSMContext):
    uid = message.from_user.id
    text = message.text.strip()
    if "/" not in text:
        await message.answer("Формат должен быть: подход/повторения (например, 1/14)")
        return
    
    user_data = await state.get_data()
    sets = user_data.get("sets", [])
    sets.append(text)
    await state.update_data(sets=sets)
    
    eid = user_data.get("exercise_id")
    date_str = user_data.get("current_date")
    try: await message.delete()
    except: pass
    
    cur.execute("SELECT name FROM exercises WHERE id=?", (eid,))
    row = cur.fetchone()
    ex_name = row[0] if row else "Упражнение"
    
    cur.execute("SELECT sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
    existing_record = cur.fetchone()
    full_sets_list = []
    if existing_record:
        full_sets_list.extend(existing_record[0].split("|"))
    full_sets_list.extend(sets)
    
    lines = [f"{i+1}) {s}" for i, s in enumerate(full_sets_list)]
    sets_text = "\n".join(lines)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сохранить", callback_data="save_workout")],
        [InlineKeyboardButton(text="← назад", callback_data="back_to_ex_list")]
    ])
    await send_and_save(message.chat.id, uid, f"Упражнение: {ex_name}\n\n{sets_text}", kb)

@router.callback_query(F.data == "back_to_ex_list")
async def back_to_ex_list(call: CallbackQuery, state: FSMContext):
    uid = call.from_user.id
    user_data = await state.get_data()
    date_str = user_data.get("current_date")
    
    if not date_str:
        await call.answer("Сессия истекла, начните заново.", show_alert=True)
        return

    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    rows = cur.fetchall()
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid}")] for eid, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await send_and_save(call.message.chat.id, uid, "Выберите упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data == "save_workout")
async def save_workout(call: CallbackQuery, state: FSMContext):
    uid = call.from_user.id
    user_data = await state.get_data()
    sets = user_data.get("sets", [])
    eid = user_data.get("exercise_id")
    date_str = user_data.get("current_date")
    
    if sets and eid:
        cur.execute("SELECT id, sets FROM records WHERE user_id=? AND exercise_id=? AND date=?", (uid, eid, date_str))
        existing = cur.fetchone()
        if existing:
            record_id, old_sets = existing
            combined_sets = old_sets + "|" + "|".join(sets)
            cur.execute("UPDATE records SET sets=? WHERE id=?", (combined_sets, record_id))
        else:
            cur.execute("INSERT INTO records (user_id, exercise_id, date, sets) VALUES (?, ?, ?, ?)", (uid, eid, date_str, "|".join(sets)))
        conn.commit()
    
    await state.clear()
    
    cur.execute("SELECT id, name FROM exercises WHERE user_id=?", (uid,))
    rows = cur.fetchall()
    buttons = [[InlineKeyboardButton(text=name, callback_data=f"pick_{eid2}")] for eid2, name in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await send_and_save(call.message.chat.id, uid, "Выберите упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data == "memory")
async def memory(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="За всё время", callback_data="mem_all")],
        [InlineKeyboardButton(text="По дате", callback_data="mem_date")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await send_and_save(call.message.chat.id, call.from_user.id, "Выберите период, который вас интересует...", kb)
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data == "mem_all")
async def mem_all(call: CallbackQuery):
    uid = call.from_user.id
    cur.execute("""SELECT r.date, e.name, r.sets FROM records r JOIN exercises e ON r.exercise_id = e.id WHERE r.user_id=? ORDER BY r.date""", (uid,))
    rows = cur.fetchall()
    if not rows:
        await send_and_save(call.message.chat.id, uid, "Записей нет.", back_kb("memory"))
    else:
        text = "".join([f"{date}\n{name} — {' | '.join(sets.split('|'))}\n\n" for date, name, sets in rows])
        await send_and_save(call.message.chat.id, uid, text.strip(), back_kb("memory"))
    await safe_delete(call.message.chat.id, call.message.message_id)

@router.callback_query(F.data == "mem_date")
async def mem_date(call: CallbackQuery, state: FSMContext):
    await send_and_save(call.message.chat.id, call.from_user.id, "Укажите период дат в формате: «хх.хх.хххх - хх.хх.хххх»", back_kb("memory"))
    await safe_delete(call.message.chat.id, call.message.message_id)
    await state.set_state(Form.waiting_period)

@router.message(Form.waiting_period)
async def process_period(message: Message, state: FSMContext):
    uid = message.from_user.id
    text = message.text.strip()
    try: await message.delete()
    except: pass
    parts = text.split(" - ")
    if len(parts) != 2:
        await send_and_save(message.chat.id, uid, "Неверный формат.", back_kb("memory"))
        await state.clear()
        return
    d1, d2 = parts[0].strip(), parts[1].strip()
    cur.execute("""SELECT r.date, e.name, r.sets FROM records r JOIN exercises e ON r.exercise_id = e.id WHERE r.user_id=? AND r.date >= ? AND r.date <= ? ORDER BY r.date""", (uid, d1, d2))
    rows = cur.fetchall()
    if not rows:
        await send_and_save(message.chat.id, uid, "Записей за этот период нет.", back_kb("memory"))
    else:
        out = "".join([f"{date}\n{name} — {' | '.join(sets.split('|'))}\n\n" for date, name, sets in rows])
        await send_and_save(message.chat.id, uid, out.strip(), back_kb("memory"))
    await state.clear()

@router.callback_query(F.data == "back_memory")
async def back_memory(call: CallbackQuery, state: FSMContext):
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="За всё время", callback_data="mem_all")],
        [InlineKeyboardButton(text="По дате", callback_data="mem_date")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await send_and_save(call.message.chat.id, call.from_user.id, "Выберите период, который вас интересует...", kb)
    await safe_delete(call.message.chat.id, call.message.message_id)

async def main():
    print("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
