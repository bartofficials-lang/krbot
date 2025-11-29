import asyncio
import json
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, types
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

# ================== НАСТРОЙКИ ==================
TOKEN = "7984864734:AAHgxP7gx3T2sAW-I8N1526o_szEeHgzTiI"
ADMIN_ID = 7626592272
USERS_FILE = "users.json"
MESSAGES_FILE = "messages.json"
SPAM_TIMEOUT = 0.5 # секунд между сообщениями от одного пользователя
# ==============================================

bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())

# ================== СОСТОЯНИЯ ==================
class Form(StatesGroup):
    city = State()
    age = State()
    job_message = State()

# ================== ХРАНИЛИЩЕ ==================
active_users = set()
completed_users = {}
message_map = {}
last_message_time = {}

# ================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==================
def load_json(file_path):
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_json(file_path, data):
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

completed_users = load_json(USERS_FILE)
messages_log = load_json(MESSAGES_FILE)

# ================== КЛАВИАТУРА ==================
def main_keyboard():
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📄 FAQ")],
            [KeyboardButton(text="✉️ Связаться с оператором")],
            [KeyboardButton(text="🔄 Пройти анкету ещё раз"), KeyboardButton(text="📦 Мои данные")]
        ],
        resize_keyboard=True
    )
    return kb

# ================== ОБРАБОТКА СООБЩЕНИЙ ПОЛЬЗОВАТЕЛЯ ==================
@dp.message(lambda msg: msg.chat.id != ADMIN_ID)
async def handle_user(message: types.Message, state: FSMContext):
    user_id = message.chat.id
    now = datetime.now()

    # защита от спама
    if user_id in last_message_time:
        if (now - last_message_time[user_id]).seconds < SPAM_TIMEOUT:
            await message.answer("⚠️ Подожди немного перед следующим сообщением.")
            return
    last_message_time[user_id] = now

    text = message.text or "🕹 Без текста"
    full_name = message.from_user.full_name
    username = f"@{message.from_user.username}" if message.from_user.username else "—"

    # ------------------- КНОПКИ -------------------
    if text == "📄 FAQ":
        faq_text = (
         "# Здесь можно дописать FAQ\n"
            "# Например:\n"
            "# Вопрос: Что за работа?\n"
            "# Ответ: …\n"
        )
        await message.answer(faq_text, reply_markup=main_keyboard())
        return

    if text == "✉️ Связаться с оператором":
        await message.answer("✍️ Опишите ваш вопрос, оператор скоро свяжется с вами.", reply_markup=main_keyboard())
        return

    if text == "🔄 Пройти анкету ещё раз":
        completed_users.pop(user_id, None)
        save_json(USERS_FILE, completed_users)
        if user_id in active_users:
            active_users.remove(user_id)
        await state.clear()
        await message.answer("Начнём анкету заново.\n\n🏙 Укажи свой город:", reply_markup=main_keyboard())
        await state.set_state(Form.city)
        return

    if text == "📦 Мои данные":
        if user_id in completed_users:
            data = completed_users[user_id]
            info = (
                f"📋 <b>Ваши данные</b>\n\n"
                f"🏙 Город: {data.get('city', '—')}\n"
                f"🎂 Возраст: {data.get('age', '—')}\n"
                f"💬 Вакансия: {data.get('job', '—')}"
            )
        else:
            info = "❌ Данные не найдены. Пройди анкету."
        await message.answer(info, reply_markup=main_keyboard())
        return

    # ------------------- ПЕРЕСЫЛКА СООБЩЕНИЯ АДМИНУ -------------------
    if user_id in completed_users:
        f_text = (
            f"💬 Сообщение от {full_name}\n"
            f"🆔 ID: <code>{user_id}</code>\n"
            f"🔗 {username}\n\n{text}"
        )
        sent = await bot.send_message(ADMIN_ID, f_text)
        message_map[sent.message_id] = user_id
        # логируем сообщение
        messages_log[str(now)] = {"user": user_id, "text": text}
        save_json(MESSAGES_FILE, messages_log)
        return

    # ------------------- ПЕРВЫЙ ВХОД -------------------
    current_state = await state.get_state()
    if current_state is None and user_id not in active_users:
        active_users.add(user_id)
        await state.update_data(first_message=text)
        await message.answer("👋 Привет! Давай составим небольшую анкету\n\n🏙 Укажи свой город:", reply_markup=main_keyboard())
        await state.set_state(Form.city)
        return

    # ------------------- ЭТАПЫ АНКЕТЫ -------------------
    if current_state == Form.city:
        await state.update_data(city=text)
        await message.answer("📅 Укажи свой возраст:")
        await state.set_state(Form.age)
        return

    if current_state == Form.age:
        if not text.isdigit():
            await message.answer("⚠️ Введи возраст числом (например: 23)")
            return
        await state.update_data(age=text)
        await message.answer("✍️ Уточни по какой вакансии пишешь или оставь комментарий:")
        await state.set_state(Form.job_message)
        return

    if current_state == Form.job_message:
        data = await state.get_data()
        city = data.get("city")
        age = data.get("age")
        first_msg = data.get("first_message", "")
        job_msg = text

        completed_users[user_id] = {"city": city, "age": age, "job": job_msg}
        active_users.discard(user_id)
        save_json(USERS_FILE, completed_users)

        full_text = (
            f"📋 <b>Анкета пользователя</b>\n\n"
            f"👤 Имя: {full_name}\n"
            f"🆔 ID: <code>{user_id}</code>\n"
            f"🔗 {username}\n\n"
            f"🏙 Город: {city}\n"
            f"🎂 Возраст: {age}\n"
            f"💬 Вакансия: {job_msg}\n\n"
            f"💭 Первое сообщение:\n{first_msg or '—'}"
        )
        sent = await bot.send_message(ADMIN_ID, full_text)
        message_map[sent.message_id] = user_id

        await message.answer("✅ Спасибо! Анкета передана операторам. Ожидай ответа.", reply_markup=main_keyboard())
        await state.clear()
        return

# ================== ОТВЕТ АДМИНА ==================
@dp.message(lambda msg: msg.chat.id == ADMIN_ID)
async def admin_reply(message: types.Message):
    if message.text.startswith("/sendall "):
        text = message.text[len("/sendall "):]
        for uid in completed_users.keys():
            try:
                await bot.send_message(uid, text)
            except:
                pass
        await message.answer(f"✅ Масовая рассылка {len(completed_users)}")
        return

    if message.reply_to_message and message.reply_to_message.message_id in message_map:
        user_id = message_map[message.reply_to_message.message_id]
        try:
            await bot.send_message(user_id, f"📨 <b>Оператор:</b>\n\n{message.text}")
            await message.answer("✅ Ответ отправлен")
        except Exception as e:
            await message.answer(f"❌ Ошибка при отправке: {e}")
        return

    await message.answer("💬 Чтобы ответить пользователю, отметь его сб или /sendall для рассылки")

# ================== ЗАПУСК ==================
async def main():
    print("✅ Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

from aiogram.types import InlineQuery, InlineQueryResultArticle, InputTextMessageContent
from aiogram import Router


# если нет Router, можно прямо через Dispatcher
@dp.inline_handler()
async def inlinequery_handler(inline_query: InlineQuery):
    query = inline_query.query or "ничего не введено"

    results = [
        InlineQueryResultArticle(
            id="1",
            title="Пример ответа",
            input_message_content=InputTextMessageContent(f"Вы написали: {query}")
        )
    ]
    await inline_query.answer(results, cache_time=1)  # cache_time=1 чтобы изменения сразу видны
