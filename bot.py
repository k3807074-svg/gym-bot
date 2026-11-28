import asyncio
import os
import asyncpg
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

BOT_TOKEN = os.getenv("BOT_TOKEN") or "9096655685:AAEHfrNVxhY-2t61P0jXQfPNqMO_0UdnkXE"
DATABASE_URL = os.getenv("DATABASE_URL")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)

db_pool = None

async def init_db():
    global db_pool
    if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
        url = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    else:
        url = DATABASE_URL
        
    db_pool = await asyncpg.create_pool(url, min_size=1, max_size=10)
    
    async with db_pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS exercises (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                name TEXT
            )
        """)
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS records (
                id SERIAL PRIMARY KEY,
                user_id BIGINT,
                exercise_id INTEGER,
                date TEXT,
                sets TEXT
            )
        """)
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_user_ex ON exercises (user_id)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_record_lookup ON records (user_id, exercise_id, date)")

class Form(StatesGroup):
    waiting_exercise_name = State()
    waiting_date = State()
    waiting_set = State()
    waiting_period = State()

async def safe_edit(call: CallbackQuery, text: str, reply_markup=None):
    try:
        await call.message.edit_text(text, reply_markup=reply_markup)
    except Exception:
        try:
            await call.message.delete()
        except Exception:
            pass
        await call.message.answer(text, reply_markup=reply_markup)

def main_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Начать тренировку", callback_data="start_workout")],
        [InlineKeyboardButton(text="+ Добавить упражнение", callback_data="add_ex")],
        [InlineKeyboardButton(text="Память", callback_data="memory")],
        [InlineKeyboardButton(text="Инструкция", callback_data="instruction")]
    ])

def back_kb(target="main"):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="← назад", callback_data=f"back_{target}")]
    ])

async def get_ex_list_kb(user_id, back_to="add_menu"):
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("SELECT id, name FROM exercises WHERE user_id=$1", user_id)
    buttons = []
    for row in rows:
        buttons.append([InlineKeyboardButton(text=row['name'], callback_data=f"ex_{row['id']}")])
    buttons.append([InlineKeyboardButton(text="← назад", callback_data=f"back_{back_to}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Привет! Выбери, что тебе нужно.", reply_markup=main_menu_kb())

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
    await safe_edit(call, text, back_kb("main"))

@router.callback_query(F.data == "back_main")
async def back_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_edit(call, "Привет! Выбери, что тебе нужно.", main_menu_kb())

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
    async with db_pool.acquire() as conn:
        await conn.execute("INSERT INTO exercises (user_id, name) VALUES ($1, $2)", uid, name)
    try: await message.delete()
    except: pass
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Добавить", callback_data="do_add_ex")],
        [InlineKeyboardButton(text="Список", callback_data="show_ex_list")],
        [InlineKeyboardButton(text="← назад", callback_data="back_main")]
    ])
    await message.answer("Нажмите «Добавить» для добавления упражнений...", reply_markup=kb)
    await state.clear()

@router.callback_query(F.data == "show_ex_list")
async def show_ex_list(call: CallbackQuery):
    uid = call.from_user.id
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("SELECT id, name FROM exercises WHERE user_id=$1", uid)
    if not rows:
        await safe_edit(call, "Здесь пока что ничего нет. Добавьте упражнение и возвращайтесь.", back_kb("add_menu"))
    else:
        kb = await get_ex_list_kb(uid, "add_menu")
        await safe_edit(call, "Список ваших упражнений...", kb)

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
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM exercises WHERE id=$1", eid)
        await conn.execute("DELETE FROM records WHERE exercise_id=$1", eid)
    await show_ex_list(call)

@router.callback_query(F.data == "start_workout")
async def start_workout(call: CallbackQuery, state: FSMContext):
    await safe_edit(call, "Укажите дату в формате: «хх.хх.хххх»", back_kb("main"))
    await state.set_state(Form.waiting_date)

@router.message(Form.waiting_date)
async def process_date(message: Message, state: FSMContext):
    uid = message.from_user.id
    date_str = message.text.strip()
    await state.update_data(date=date_str)
    try: await message.delete()
    except: pass
    
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("SELECT id, name FROM exercises WHERE user_id=$1", uid)
    if not rows:
        await message.answer("У вас нет упражнений. Сначала добавьте их.", reply_markup=back_kb("main"))
        await state.clear()
        return
    
    buttons = []
    for row in rows:
        buttons.append([InlineKeyboardButton(text=row['name'], callback_data=f"pick_{row['id']}")])
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await message.answer("Выберите упражнение...", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await state.clear()

@router.callback_query(F.data.startswith("pick_"))
async def pick_exercise(call: CallbackQuery, state: FSMContext):
    eid = int(call.data.split("_")[1])
    uid = call.from_user.id
    user_data = await state.get_data()
    date_str = user_data.get("date", "")
    if not date_str:
        await call.answer("Сессия истекла, начните заново.", show_alert=True)
        return
        
    await state.update_data(exercise_id=eid, sets=[])
    async with db_pool.acquire() as conn:
        existing_record = await conn.fetchrow("SELECT sets FROM records WHERE user_id=$1 AND exercise_id=$2 AND date=$3", uid, eid, date_str)
    
    existing_text = ""
    if existing_record:
        old_sets = existing_record['sets'].split("|")
        lines = [f"{i+1}) {s}" for i, s in enumerate(old_sets)]
        existing_text = "Ваши прошлые записи за эту дату:\n" + "\n".join(lines) + "\n\n"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="← назад", callback_data="back_to_ex_list")]
    ])
    await safe_edit(call, f"{existing_text}Укажите количество повторений и какой это подход через «/» (пример: 1/14)", kb)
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
    date_str = user_data.get("date")
    try: await message.delete()
    except: pass
    
    async with db_pool.acquire() as conn:
        ex_row = await conn.fetchrow("SELECT name FROM exercises WHERE id=$1", eid)
        existing_record = await conn.fetchrow("SELECT sets FROM records WHERE user_id=$1 AND exercise_id=$2 AND date=$3", uid, eid, date_str)
    
    ex_name = ex_row['name'] if ex_row else "Упражнение"
    full_sets_list = []
    if existing_record:
        full_sets_list.extend(existing_record['sets'].split("|"))
    full_sets_list.extend(sets)
    
    lines = [f"{i+1}) {s}" for i, s in enumerate(full_sets_list)]
    sets_text = "\n".join(lines)
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сохранить", callback_data="save_workout")],
        [InlineKeyboardButton(text="← назад", callback_data="back_to_ex_list")]
    ])
    await message.answer(f"Упражнение: {ex_name}\n\n{sets_text}", reply_markup=kb)

@router.callback_query(F.data == "back_to_ex_list")
async def back_to_ex_list(call: CallbackQuery, state: FSMContext):
    uid = call.from_user.id
    user_data = await state.get_data()
    date_str = user_data.get("date", "")
    if not date_str:
        await call.answer("Сессия истекла, начните заново.", show_alert=True)
        return

    async with db_pool.acquire() as conn:
        rows = await conn.fetch("SELECT id, name FROM exercises WHERE user_id=$1", uid)
    buttons = [[InlineKeyboardButton(text=row['name'], callback_data=f"pick_{row['id']}")] for row in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await safe_edit(call, "Выберите упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))

@router.callback_query(F.data == "save_workout")
async def save_workout(call: CallbackQuery, state: FSMContext):
    uid = call.from_user.id
    user_data = await state.get_data()
    sets = user_data.get("sets", [])
    eid = user_data.get("exercise_id")
    date_str = user_data.get("date", "")
    
    if sets and eid:
        async with db_pool.acquire() as conn:
            existing = await conn.fetchrow("SELECT id, sets FROM records WHERE user_id=$1 AND exercise_id=$2 AND date=$3", uid, eid, date_str)
            if existing:
                combined_sets = existing['sets'] + "|" + "|".join(sets)
                await conn.execute("UPDATE records SET sets=$1 WHERE id=$2", combined_sets, existing['id'])
            else:
                await conn.execute("INSERT INTO records (user_id, exercise_id, date, sets) VALUES ($1, $2, $3, $4)", uid, eid, date_str, "|".join(sets))

    await state.clear()
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("SELECT id, name FROM exercises WHERE user_id=$1", uid)
    buttons = [[InlineKeyboardButton(text=row['name'], callback_data=f"pick_{row['id']}")] for row in rows]
    buttons.append([InlineKeyboardButton(text="← назад", callback_data="back_main")])
    await state.update_data(date=date_str)
    await safe_edit(call, "Выберите упражнение...", InlineKeyboardMarkup(inline_keyboard=buttons))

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
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT r.date, e.name, r.sets FROM records r
            JOIN exercises e ON r.exercise_id = e.id
            WHERE r.user_id=$1 ORDER BY r.date
        """, uid)
    if not rows:
        await safe_edit(call, "Записей нет.", back_kb("memory"))
    else:
        text = ""
        for row in rows:
            sets_fmt = " | ".join(row['sets'].split("|"))
            text += f"{row['date']}\n{row['name']} — {sets_fmt}\n\n"
        await safe_edit(call, text.strip(), back_kb("memory"))

@router.callback_query(F.data == "mem_date")
async def mem_date(call: CallbackQuery, state: FSMContext):
    await safe_edit(call, "Укажите период дат в формате: «хх.хх.хххх - хх.хх.хххх»", back_kb("memory"))
    await state.set_state(Form.waiting_period)

@router.message(Form.waiting_period)
async def process_period(message: Message, state: FSMContext):
    uid = message.from_user.id
    text = message.text.strip()
    try: await message.delete()
    except: pass
    
    parts = text.split(" - ")
    if len(parts) != 2:
        await message.answer("Неверный формат.", reply_markup=back_kb("memory"))
        await state.clear()
        return
        
    d1, d2 = parts[0].strip(), parts[1].strip()
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT r.date, e.name, r.sets FROM records r
            JOIN exercises e ON r.exercise_id = e.id
            WHERE r.user_id=$1 AND r.date >= $2 AND r.date <= $3
            ORDER BY r.date
        """, uid, d1, d2)
    if not rows:
        await message.answer("Записей за этот период нет.", reply_markup=back_kb("memory"))
    else:
        out = ""
        for row in rows:
            sets_fmt = " | ".join(row['sets'].split("|"))
            out += f"{row['date']}\n{row['name']} — {sets_fmt}\n\n"
        await message.answer(out.strip(), reply_markup=back_kb("memory"))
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
    await init_db()
    print("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
