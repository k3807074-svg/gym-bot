import asyncio
import sqlite3
import os
from datetime import datetime
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

BOT_TOKEN = "9096655685:AAEHfrNVxhY-2t61P0jXQfPNqMO_0UdnkXE"

DB_PATH = os.getenv("RAILWAY_VOLUME_MOUNT_PATH", ".")
DB_FILE = os.path.join(DB_PATH, "gym_pro.db")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)

# ================= БАЗА ДАННЫХ =================
conn = sqlite3.connect(DB_FILE, check_same_thread=False)
cur = conn.cursor()

cur.executescript("""
CREATE TABLE IF NOT EXISTS programs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    name TEXT
);
CREATE TABLE IF NOT EXISTS program_exercises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    program_id INTEGER,
    name TEXT,
    target_sets INTEGER,
    target_reps TEXT
);
CREATE TABLE IF NOT EXISTS workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    program_id INTEGER,
    program_name TEXT,
    date TEXT,
    status TEXT DEFAULT 'active'
);
CREATE TABLE IF NOT EXISTS workout_sets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workout_id INTEGER,
    exercise_name TEXT,
    set_number INTEGER,
    weight REAL,
    reps INTEGER
);
""")
conn.commit()

# ================= СОСТОЯНИЯ =================
class Form(StatesGroup):
    prog_name = State()
    prog_ex_name = State()
    prog_ex_sets = State()
    prog_ex_reps = State()
    
    edit_ex_name = State()
    edit_ex_sets = State()
    edit_ex_reps = State()
    
    workout_weight = State()
    workout_reps = State()

# ================= ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ =================
async def safe_edit(call: CallbackQuery, text: str, reply_markup=None):
    try:
        await call.message.edit_text(text, reply_markup=reply_markup, parse_mode="HTML")
    except Exception:
        try: await call.message.delete()
        except: pass
        await call.message.answer(text, reply_markup=reply_markup, parse_mode="HTML")

def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏋️ Тренировка", callback_data="menu_workout")],
        [InlineKeyboardButton(text="📋 Программы", callback_data="menu_programs")],
        [InlineKeyboardButton(text="📜 История", callback_data="menu_history")]
    ])

def back_kb(target="main"):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"back_{target}")]])

def parse_float(val):
    try:
        val = val.replace(",", ".")
        f = float(val)
        return f if f >= 0 else None
    except: return None

def parse_int(val):
    try:
        i = int(val)
        return i if i > 0 else None
    except: return None

# ================= ОБРАБОТКА КНОПКИ НАЗАД =================
@router.callback_query(F.data.startswith("back_"))
async def universal_back(call: CallbackQuery, state: FSMContext):
    await state.clear()
    target = call.data.split("_")[1]
    
    if target == "main":
        await safe_edit(call, "👋 Главное меню:", main_menu())
    elif target == "menu_programs":
        await programs_menu(call)
    elif target.startswith("prog_view"):
        pid = int(target.split("_")[2])
        await prog_view(call, pid)
    elif target.startswith("workout"):
        await workout_menu(call)

# ================= ГЛАВНОЕ МЕНЮ =================
@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("👋 Привет! Это фитнес-бот.\nВыбери раздел:", reply_markup=main_menu())

# ================= ПРОГРАММЫ =================
@router.callback_query(F.data == "menu_programs")
async def programs_menu(call: CallbackQuery):
    cur.execute("SELECT id, name FROM programs WHERE user_id=?", (call.from_user.id,))
    progs = cur.fetchall()
    
    kb = []
    for pid, name in progs:
        kb.append([InlineKeyboardButton(text=name, callback_data=f"prog_view_{pid}")])
    kb.append([InlineKeyboardButton(text="➕ Создать программу", callback_data="prog_create")])
    kb.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back_main")])
    
    await safe_edit(call, "📋 <b>Твои программы:</b>\nВыбери или создай новую:", InlineKeyboardMarkup(inline_keyboard=kb))

@router.callback_query(F.data == "prog_create")
async def prog_create(call: CallbackQuery, state: FSMContext):
    await safe_edit(call, "Введи название новой программы:", back_kb("menu_programs"))
    await state.set_state(Form.prog_name)

@router.message(Form.prog_name)
async def prog_save_name(message: Message, state: FSMContext):
    cur.execute("INSERT INTO programs (user_id, name) VALUES (?, ?)", (message.from_user.id, message.text))
    conn.commit()
    try: await message.delete()
    except: pass
    
    await message.answer("✅ Программа создана!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 К программам", callback_data="menu_programs")]
    ]))
    await state.clear()

@router.callback_query(F.data.startswith("prog_view_"))
async def prog_view(call: CallbackQuery, pid=None):
    if not pid:
        pid = int(call.data.split("_")[2])
    cur.execute("SELECT name FROM programs WHERE id=?", (pid,))
    p_name = cur.fetchone()[0]
    
    cur.execute("SELECT id, name, target_sets, target_reps FROM program_exercises WHERE program_id=?", (pid,))
    exs = cur.fetchall()
    
    text = f"📋 <b>Программа: {p_name}</b>\n\n"
    kb = []
    if not exs:
        text += "Пока нет упражнений."
    else:
        for eid, e_name, t_sets, t_reps in exs:
            text += f"• {e_name} — {t_sets}х{t_reps}\n"
            kb.append([InlineKeyboardButton(text=f"⚙️ {e_name}", callback_data=f"prog_ex_edit_{eid}")])
    
    kb.append([InlineKeyboardButton(text="➕ Добавить упражнение", callback_data=f"prog_ex_add_{pid}")])
    kb.append([InlineKeyboardButton(text="🗑 Удалить программу", callback_data=f"prog_del_{pid}")])
    kb.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back_menu_programs")])
    
    await safe_edit(call, text, InlineKeyboardMarkup(inline_keyboard=kb))

@router.callback_query(F.data.startswith("prog_del_"))
async def prog_delete(call: CallbackQuery):
    pid = int(call.data.split("_")[2])
    cur.execute("DELETE FROM programs WHERE id=?", (pid,))
    cur.execute("DELETE FROM program_exercises WHERE program_id=?", (pid,))
    conn.commit()
    await programs_menu(call)

# --- Добавление упражнения ---
@router.callback_query(F.data.startswith("prog_ex_add_"))
async def prog_ex_add(call: CallbackQuery, state: FSMContext):
    pid = int(call.data.split("_")[3])
    await state.update_data(prog_id=pid)
    await safe_edit(call, "Введи название упражнения (например, Жим лежа):", back_kb(f"prog_view_{pid}"))
    await state.set_state(Form.prog_ex_name)

@router.message(Form.prog_ex_name)
async def prog_ex_save_name(message: Message, state: FSMContext):
    await state.update_data(ex_name=message.text)
    try: await message.delete()
    except: pass
    await message.answer("Введи количество подходов (целое число, например, 3):")
    await state.set_state(Form.prog_ex_sets)

@router.message(Form.prog_ex_sets)
async def prog_ex_save_sets(message: Message, state: FSMContext):
    sets = parse_int(message.text)
    if sets is None:
        await message.answer("❌ Ошибка! Введи целое положительное число (например, 3):")
        return
    await state.update_data(ex_sets=sets)
    try: await message.delete()
    except: pass
    await message.answer("Введи количество повторений (например, 10 или 8-12):")
    await state.set_state(Form.prog_ex_reps)

@router.message(Form.prog_ex_reps)
async def prog_ex_save_reps(message: Message, state: FSMContext):
    data = await state.get_data()
    cur.execute("INSERT INTO program_exercises (program_id, name, target_sets, target_reps) VALUES (?, ?, ?, ?)",
                (data['prog_id'], data['ex_name'], data['ex_sets'], message.text))
    conn.commit()
    try: await message.delete()
    except: pass
    
    # Возвращаемся в программу
    await message.answer("✅ Упражнение добавлено!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="К программе", callback_data=f"prog_view_{data['prog_id']}")]
    ]))
    await state.clear()

# --- Редактирование ---
@router.callback_query(F.data.startswith("prog_ex_edit_"))
async def prog_ex_edit(call: CallbackQuery):
    eid = int(call.data.split("_")[3])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Изменить название", callback_data=f"ex_ed_name_{eid}")],
        [InlineKeyboardButton(text="Изменить подходы", callback_data=f"ex_ed_sets_{eid}")],
        [InlineKeyboardButton(text="Изменить повторения", callback_data=f"ex_ed_reps_{eid}")],
        [InlineKeyboardButton(text="❌ Удалить упражнение", callback_data=f"ex_del_{eid}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back_menu_programs")]
    ])
    await safe_edit(call, "⚙️ Что хочешь изменить в упражнении?", kb)

@router.callback_query(F.data.startswith("ex_ed_"))
async def ex_ed_router(call: CallbackQuery, state: FSMContext):
    parts = call.data.split("_")
    action, eid = parts[2], int(parts[3])
    await state.update_data(edit_eid=eid)
    
    if action == "name":
        await safe_edit(call, "Введи новое название:", back_kb("menu_programs"))
        await state.set_state(Form.edit_ex_name)
    elif action == "sets":
        await safe_edit(call, "Введи новое количество подходов:", back_kb("menu_programs"))
        await state.set_state(Form.edit_ex_sets)
    elif action == "reps":
        await safe_edit(call, "Введи новые повторения:", back_kb("menu_programs"))
        await state.set_state(Form.edit_ex_reps)

@router.message(Form.edit_ex_name)
async def edit_name_save(message: Message, state: FSMContext):
    data = await state.get_data()
    cur.execute("UPDATE program_exercises SET name=? WHERE id=?", (message.text, data['edit_eid']))
    conn.commit()
    try: await message.delete()
    except: pass
    await message.answer("✅ Название обновлено!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="К программам", callback_data="menu_programs")]]))
    await state.clear()

@router.message(Form.edit_ex_sets)
async def edit_sets_save(message: Message, state: FSMContext):
    sets = parse_int(message.text)
    if sets is None:
        await message.answer("❌ Введи целое положительное число:")
        return
    data = await state.get_data()
    cur.execute("UPDATE program_exercises SET target_sets=? WHERE id=?", (sets, data['edit_eid']))
    conn.commit()
    try: await message.delete()
    except: pass
    await message.answer("✅ Подходы обновлены!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="К программам", callback_data="menu_programs")]]))
    await state.clear()

@router.message(Form.edit_ex_reps)
async def edit_reps_save(message: Message, state: FSMContext):
    data = await state.get_data()
    cur.execute("UPDATE program_exercises SET target_reps=? WHERE id=?", (message.text, data['edit_eid']))
    conn.commit()
    try: await message.delete()
    except: pass
    await message.answer("✅ Повторения обновлены!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="К программам", callback_data="menu_programs")]]))
    await state.clear()

@router.callback_query(F.data.startswith("ex_del_"))
async def ex_delete(call: CallbackQuery):
    eid = int(call.data.split("_")[2])
    cur.execute("DELETE FROM program_exercises WHERE id=?", (eid,))
    conn.commit()
    await safe_edit(call, "✅ Упражнение удалено!", back_kb("menu_programs"))

# ================= ТРЕНИРОВКА =================
@router.callback_query(F.data == "menu_workout")
async def workout_menu(call: CallbackQuery):
    cur.execute("SELECT id FROM workouts WHERE user_id=? AND status='active'", (call.from_user.id,))
    active = cur.fetchone()
    
    if active:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="▶️ Продолжить незавершенную", callback_data=f"wk_continue_{active[0]}")],
            [InlineKeyboardButton(text="🆕 Начать новую", callback_data="wk_new")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="back_main")]
        ])
        await safe_edit(call, "У тебя есть незавершенная тренировка!", kb)
    else:
        await wk_new(call)

@router.callback_query(F.data == "wk_new")
async def wk_new(call: CallbackQuery):
    cur.execute("SELECT id, name FROM programs WHERE user_id=?", (call.from_user.id,))
    progs = cur.fetchall()
    
    if not progs:
        await safe_edit(call, "У тебя нет программ. Создай программу сначала.", back_kb("main"))
        return
        
    kb = [[InlineKeyboardButton(text=name, callback_data=f"wk_start_{pid}")] for pid, name in progs]
    kb.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back_main")])
    await safe_edit(call, "Выбери программу для тренировки:", InlineKeyboardMarkup(inline_keyboard=kb))

@router.callback_query(F.data.startswith("wk_start_"))
async def wk_start(call: CallbackQuery):
    pid = int(call.data.split("_")[2])
    cur.execute("SELECT name FROM programs WHERE id=?", (pid,))
    p_name = cur.fetchone()[0]
    date_now = datetime.now().strftime("%d.%m.%Y")
    
    cur.execute("INSERT INTO workouts (user_id, program_id, program_name, date) VALUES (?, ?, ?, ?)",
                (call.from_user.id, pid, p_name, date_now))
    wid = cur.lastrowid
    conn.commit()
    await wk_view(call, wid)

@router.callback_query(F.data.startswith("wk_continue_"))
async def wk_continue(call: CallbackQuery):
    wid = int(call.data.split("_")[2])
    await wk_view(call, wid)

async def wk_view(call: CallbackQuery, wid):
    cur.execute("SELECT program_id, program_name, date FROM workouts WHERE id=?", (wid,))
    pid, p_name, date = cur.fetchone()
    
    cur.execute("SELECT id, name FROM program_exercises WHERE program_id=?", (pid,))
    exs = cur.fetchall()
    
    text = f"🏋️ <b>{p_name}</b> от {date}\n\n"
    kb = []
    
    for ex_id, ex_name in exs:
        cur.execute("SELECT COUNT(*) FROM workout_sets WHERE workout_id=? AND exercise_name=?", (wid, ex_name))
        count = cur.fetchone()[0]
        
        if count > 0:
            text += f"✅ {ex_name} ({count} подх.)\n"
            kb.append([InlineKeyboardButton(text=f"⚙️ {ex_name}", callback_data=f"wk_ex_{wid}_{ex_id}")])
        else:
            text += f"⏳ {ex_name}\n"
            kb.append([InlineKeyboardButton(text=f"▶️ {ex_name}", callback_data=f"wk_ex_{wid}_{ex_id}")])
            
    kb.append([InlineKeyboardButton(text="🏁 Завершить тренировку", callback_data=f"wk_finish_{wid}")])
    await safe_edit(call, text, InlineKeyboardMarkup(inline_keyboard=kb))

@router.callback_query(F.data.startswith("wk_ex_"))
async def wk_ex(call: CallbackQuery, state: FSMContext):
    parts = call.data.split("_")
    wid = int(parts[2])
    ex_id = int(parts[3])
    
    cur.execute("SELECT name FROM program_exercises WHERE id=?", (ex_id,))
    ex_name = cur.fetchone()[0]
    
    await state.update_data(wid=wid, ex_name=ex_name, ex_id=ex_id)
    
    cur.execute("""SELECT ws.set_number, ws.weight, ws.reps 
                   FROM workout_sets ws
                   JOIN workouts w ON ws.workout_id = w.id
                   WHERE w.user_id=? AND ws.exercise_name=? AND w.status='done'
                   ORDER BY w.id DESC, ws.set_number ASC""", (call.from_user.id, ex_name))
    history = cur.fetchall()
    
    hist_text = ""
    if history:
        hist_text = "📊 <b>Прошлый раз:</b>\n"
        for s_num, w, r in history[-5:]:
            hist_text += f"Подход {s_num}: {w} кг × {r}\n"
        hist_text += "\n"

    await safe_edit(call, f"<b>{ex_name}</b>\n\n{hist_text}Введи <b>вес</b> (кг, можно 2.5):", back_kb(f"back_to_wk_{wid}"))
    await state.set_state(Form.workout_weight)

@router.message(Form.workout_weight)
async def wk_set_weight(message: Message, state: FSMContext):
    weight = parse_float(message.text)
    if weight is None:
        await message.answer("❌ Ошибка! Введи положительное число (например, 50 или 2.5):")
        return
    await state.update_data(weight=weight)
    try: await message.delete()
    except: pass
    await message.answer("Введи <b>количество повторений</b>:", parse_mode="HTML")
    await state.set_state(Form.workout_reps)

@router.message(Form.workout_reps)
async def wk_set_reps(message: Message, state: FSMContext):
    reps = parse_int(message.text)
    if reps is None:
        await message.answer("❌ Ошибка! Введи целое положительное число (например, 10):")
        return
        
    data = await state.get_data()
    
    cur.execute("SELECT COUNT(*) FROM workout_sets WHERE workout_id=? AND exercise_name=?", (data['wid'], data['ex_name']))
    set_num = cur.fetchone()[0] + 1
    
    cur.execute("INSERT INTO workout_sets (workout_id, exercise_name, set_number, weight, reps) VALUES (?, ?, ?, ?, ?)",
                (data['wid'], data['ex_name'], set_num, data['weight'], reps))
    conn.commit()
    try: await message.delete()
    except: pass
    
    # Снова запрашиваем вес для следующего подхода (или завершаем)
    await message.answer(f"✅ Подход {set_num} записан: {data['weight']} кг × {reps}")
    
    # Возвращаемся в карточку упражнения через отдельный вызов
    class DummyCall:
        def __init__(self, msg, data):
            self.message = msg
            self.from_user = msg.from_user
            self.data = data
    await wk_ex(DummyCall(message, f"wk_ex_{data['wid']}_{data['ex_id']}"), state)

@router.callback_query(F.data.startswith("back_to_wk_"))
async def back_to_wk(call: CallbackQuery, state: FSMContext):
    await state.clear()
    wid = int(call.data.split("_")[3])
    await wk_view(call, wid)

@router.callback_query(F.data.startswith("wk_finish_"))
async def wk_finish(call: CallbackQuery):
    wid = int(call.data.split("_")[2])
    cur.execute("UPDATE workouts SET status='done' WHERE id=?", (wid,))
    conn.commit()
    await safe_edit(call, "🏁 Тренировка завершена и сохранена в историю!", 
                    InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="В меню", callback_data="back_main")]]))

# ================= ИСТОРИЯ =================
@router.callback_query(F.data == "menu_history")
async def history_menu(call: CallbackQuery):
    cur.execute("SELECT id, program_name, date FROM workouts WHERE user_id=? AND status='done' ORDER BY id DESC", (call.from_user.id,))
    rows = cur.fetchall()
    
    if not rows:
        await safe_edit(call, "История пуста.", back_kb("main"))
        return

    text = "📜 <b>История тренировок:</b>\n\n"
    for wid, p_name, date in rows:
        text += f"📅 {date} — {p_name}\n"
        cur.execute("SELECT exercise_name, set_number, weight, reps FROM workout_sets WHERE workout_id=?", (wid,))
        sets = cur.fetchall()
        
        current_ex = ""
        for ex, num, w, r in sets:
            if ex != current_ex:
                text += f"   <i>{ex}:</i>\n"
                current_ex = ex
            text += f"     {num}) {w}кг × {r}\n"
        text += "\n"

    if len(text) > 4000:
        for i in range(0, len(text), 4000):
            await call.message.answer(text[i:i+4000], parse_mode="HTML")
        await call.message.answer("Конец истории.", reply_markup=back_kb("main"))
    else:
        await safe_edit(call, text, back_kb("main"))

async def main():
    print("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
