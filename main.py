import asyncio
import logging
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove

# --- НАСТРОЙКИ ---
# ВСТАВЬТЕ СЮДА ВАШ ТОКЕН ОТ BOTFATHER
API_TOKEN = "8993199086:AAEpiFGusD7fPQtGDifqRMPXiq7UO5HPlbM"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=API_TOKEN)
dp = Dispatcher()

# --- ДАННЫЕ ---
SLOTS = ["11:00", "12:15", "13:30", "14:45", "16:00", "17:15", "18:30", "19:45", "21:00"]

# Хранилище отчетов в оперативной памяти (ключ - ID пользователя)
# Структура: { user_id: [ {slot, quest, players, price_base, extra_pay}, ... ] }
reports_db = {}

# --- МАШИНА СОСТОЯНИЙ (FSM) ---
class ReportFlow(StatesGroup):
    selecting_slot = State()       # Выбор времени
    selecting_quest = State()      # Выбор квеста
    entering_players = State()     # Ввод количества игроков
    confirm_add_more = State()     # Добавить еще слот?
    
class PayoutFlow(StatesGroup):
    enter_bank = State()           # Ввод банка владельцем
    wait_check = State()           # Ожидание чека от сотрудника

# --- КЛАВИАТУРЫ ---

def kb_slots():
    """Клавиатура со слотами"""
    buttons = []
    row = []
    for slot in SLOTS:
        row.append(KeyboardButton(text=slot))
        if len(row) == 3: # По 3 кнопки в ряд
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([KeyboardButton(text="✅ ЗАКОНЧИТЬ СМЕНУ")])
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

def kb_quests():
    """Клавиатура с квестами"""
    buttons = [
        [KeyboardButton(text="🐻 Фредди (6000р база)")],
        [KeyboardButton(text="🏥 Лечебница ДЕНЬ (Пн-Чт 11-18:30) - 4000р")],
        [KeyboardButton(text="🏥 Лечебница ВЕЧЕР/ВЫХ (4500р)")],
        [KeyboardButton(text="🎂 Комната именинника (1500р/час)")],
        [KeyboardButton(text="⬅️ Назад к слотам")]
    ]
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

def kb_yes_no():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="Да, добавить еще"), KeyboardButton(text="Нет, рассчитать ЗП")]
    ], resize_keyboard=True)

# --- ЛОГИКА РАСЧЕТА ЗП ---
def calculate_employee_salary(slots_list):
    """
    Расчет ЗП сотрудника по ТЗ:
    - Выход + 1 квест = 1000р
    - Доп квест = 500р
    - Комната именинника = 300р
    """
    if not slots_list:
        return 0
    
    salary = 1000  # База за выход и первый слот
    
    # Проходим по всем слотам, начиная со второго (первый оплачен базой)
    # Но нужно учесть тип каждого слота.
    # Логика: Первый слот (любой) входит в 1000. 
    # Каждый следующий: если Квест -> +500, если Комната -> +300.
    
    for i in range(1, len(slots_list)):
        item = slots_list[i]
        if item['type'] == 'room':
            salary += 300
        else:
            salary += 500
            
    return salary

def calculate_revenue(slots_list):
    """Расчет общей выручки (сколько денег принесла смена)"""
    total = 0
    for item in slots_list:
        if item['quest_name'] == 'Фредди':
            # 6000 база + 600 за каждого свыше 6
            base = 6000
            extra = max(0, item['players'] - 6) * 600
            total += base + extra
        elif item['quest_name'] == 'Лечебница':
            # Цена зависит от выбранного тарифа (сохраняем при вводе)
            base = item.get('base_price', 4000)
            # Про доп игроков в лечебнице в ТЗ четко не указан лимит базы, 
            # но обычно это 4. Возьмем логику: цена фикс + допы.
            # Допустим, база до 4х игроков включительно, далее по 500.
            extra = max(0, item['players'] - 4) * 500
            total += base + extra
        elif item['quest_name'] == 'Комната именинника':
            # 1500 в час. Считаем, что 1 слот = 1 час (или можно доработать ввод часов)
            total += 1500 
    return total

# --- ОБРАБОТЧИКИ ---

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    reports_db[message.from_user.id] = [] # Очищаем старый отчет
    await message.answer(
        f"Привет, {message.from_user.first_name}! Начнем отчет.\nВыбери время первого слота:",
        reply_markup=kb_slots()
    )
    await state.set_state(ReportFlow.selecting_slot)

# 1. Выбор слота
@dp.message(ReportFlow.selecting_slot)
async def process_slot(message: types.Message, state: FSMContext):
    if message.text == "✅ ЗАКОНЧИТЬ СМЕНУ":
        current_report = reports_db.get(message.from_user.id, [])
        if not current_report:
            await message.answer("Вы не добавили ни одного квеста.")
            return
        
        # Расчет
        salary = calculate_employee_salary(current_report)
        revenue = calculate_revenue(current_report)
        
        # Формируем текст отчета
        report_text = "📝 <b>Ваш отчет:</b>\n"
        for i, item in enumerate(current_report, 1):
            report_text += f"{i}. {item['slot']} | {item['quest_name']} | Игроков: {item['players']}\n"
        
        report_text += f"\n💰 <b>Ваша ЗП: {salary} руб.</b>"
        report_text += f"\n💵 Выручка смены: {revenue} руб."
        
        await message.answer(report_text, parse_mode="HTML", reply_markup=ReplyKeyboardRemove())
        await message.answer("Перейти к выплате?", reply_markup=kb_yes_no())
        await state.set_state(ReportFlow.confirm_add_more)
        return

    if message.text in SLOTS:
        # Сохраняем слот во временные данные состояния
        await state.update_data(selected_slot=message.text)
        await message.answer("Выберите квест:", reply_markup=kb_quests())
        await state.set_state(ReportFlow.selecting_quest)
    else:
        await message.answer("Пожалуйста, выберите слот из кнопок.")

# 2. Выбор квеста
@dp.message(ReportFlow.selecting_quest)
async def process_quest(message: types.Message, state: FSMContext):
    data = await state.get_data()
    slot = data.get('selected_slot')
    
    quest_info = {}
    
    if "Фредди" in message.text:
        quest_info = {'name': 'Фредди', 'type': 'quest', 'base_price': 6000}
    elif "Лечебница ДЕНЬ" in message.text:
        quest_info = {'name': 'Лечебница', 'type': 'quest', 'base_price': 4000}
    elif "Лечебница ВЕЧЕР" in message.text:
        quest_info = {'name': 'Лечебница', 'type': 'quest', 'base_price': 4500}
    elif "Комната" in message.text:
        quest_info = {'name': 'Комната именинника', 'type': 'room', 'base_price': 1500}
    elif "Назад" in message.text:
        await message.answer("Выбери время слота:", reply_markup=kb_slots())
        await state.set_state(ReportFlow.selecting_slot)
        return
    else:
        await message.answer("Выберите квест кнопкой.")
        return

    await state.update_data(quest_info=quest_info)
    await message.answer(f"Слот {slot}: {quest_info['name']}.\nВведите количество игроков (цифрой):", reply_markup=ReplyKeyboardRemove())
    await state.set_state(ReportFlow.entering_players)

# 3. Ввод игроков
@dp.message(ReportFlow.entering_players)
async def process_players(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Нужно ввести число игроков.")
        return
    
    players = int(message.text)
    data = await state.get_data()
    
    # Формируем запись
    entry = {
        'slot': data['selected_slot'],
        'quest_name': data['quest_info']['name'],
        'type': data['quest_info']['type'],
        'players': players,
        'base_price': data['quest_info']['base_price']
    }
    
    # Добавляем в общий список отчета пользователя
    if message.from_user.id not in reports_db:
        reports_db[message.from_user.id] = []
    reports_db[message.from_user.id].append(entry)
    
    await message.answer("Добавить еще слот?", reply_markup=kb_yes_no())
    await state.set_state(ReportFlow.confirm_add_more)

# 4. Подтверждение добавления / Переход к выплате
@dp.message(ReportFlow.confirm_add_more)
async def process_confirm(message: types.Message, state: FSMContext):
    if message.text == "Да, добавить еще":
        await message.answer("Выбери следующий слот:", reply_markup=kb_slots())
        await state.set_state(ReportFlow.selecting_slot)
    else:
        # Запускаем процесс выплаты
        await message.answer("🔴 <b>Внимание, владелец!</b>\n\nДля перевода остатка прибыли введите название БАНКА, куда нужно перевести деньги сотруднику.", parse_mode="HTML")
        await state.set_state(PayoutFlow.enter_bank)

# 5. Ввод банка (Владелец пишет в этот же чат, либо сотрудник пересылает сообщение владельцу)
# По логике ТЗ: "присылает сообщение, чтобы владелец ввел банк". 
# Так как бот один, предполагаем, что владелец пишет в чат после сообщения бота.
@dp.message(PayoutFlow.enter_bank)
async def process_bank(message: types.Message, state: FSMContext):
    bank_name = message.text
    current_report = reports_db.get(message.from_user.id, [])
    salary = calculate_employee_salary(current_report)
    revenue = calculate_revenue(current_report)
    remainder = revenue - salary
    
    # Формируем итоговое сообщение
    final_msg = (
        f"✅ <b>ЗАЯВКА НА ВЫПЛАТУ</b>\n\n"
        f"👤 Сотрудник: @{message.from_user.username or message.from_user.first_name}\n"
        f"💸 Сумма ЗП (на руки): {salary} руб.\n"
        f"💰 Нужно перевести остаток: {remainder} руб.\n"
        f"🏦 Куда переводить: <b>{bank_name}</b>\n\n"
        f"Жду чек перевода..."
    )
    
    # Отправляем сообщение (оно увидит и сотрудник, и владелец, если они в одном чате, 
    # или сотрудник увидит инструкцию)
    await message.answer(final_msg, parse_mode="HTML")
    
    await message.answer("Пожалуйста, отправьте фото чека перевода ниже 👇")
    await state.set_state(PayoutFlow.wait_check)

# 6. Получение чека
@dp.message(PayoutFlow.wait_check)
async def process_check(message: types.Message, state: FSMContext):
    if message.photo:
        await message.answer("✅ Чек получен. Смена закрыта. Спасибо!")
        reports_db[message.from_user.id] = [] # Очищаем отчет
        await state.clear()
    else:
        await message.answer("Это не фото. Пожалуйста, пришлите фотографию чека.")

# --- ЗАПУСК ---
async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Бот остановлен")
