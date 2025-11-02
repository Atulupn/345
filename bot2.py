import sys
import os
# Устанавливаем кодировку UTF-8 для корректной работы с эмодзи
os.environ["PYTHONIOENCODING"] = "utf-8"

# Добавляем путь к библиотеке
sys.path.append(r"C:\Users\антоха\AppData\Roaming\Python\Python313\site-packages")

import logging
from uuid import uuid4
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
import sqlite3

# Настройка логирования с уровнем DEBUG
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.DEBUG
)
logger = logging.getLogger(__name__)

# Инициализация базы данных
def init_db():
    try:
        conn = sqlite3.connect("users.db")
        c = conn.cursor()
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                total_spent REAL DEFAULT 0.0,
                purchase_count INTEGER DEFAULT 0
            )
            """
        )
        conn.commit()
        conn.close()
        logger.debug("База данных успешно инициализирована")
    except sqlite3.Error as e:
        logger.error(f"Ошибка инициализации базы данных: {e}")

# Класс для работы с базой данных
class UserDatabase:
    def __init__(self):
        self.conn = sqlite3.connect("users.db")
        self.cursor = self.conn.cursor()

    def get_user(self, user_id: int) -> tuple:
        try:
            self.cursor.execute(
                "SELECT total_spent, purchase_count FROM users WHERE user_id = ?", (user_id,)
            )
            result = self.cursor.fetchone()
            return result if result else (0.0, 0)
        except sqlite3.Error as e:
            logger.error(f"Ошибка получения данных пользователя {user_id}: {e}")
            return (0.0, 0)

    def update_user(self, user_id: int, amount: float):
        try:
            total_spent, purchase_count = self.get_user(user_id)
            total_spent += amount
            purchase_count += 1
            self.cursor.execute(
                """
                INSERT OR REPLACE INTO users (user_id, total_spent, purchase_count)
                VALUES (?, ?, ?)
                """,
                (user_id, total_spent, purchase_count),
            )
            self.conn.commit()
        except sqlite3.Error as e:
            logger.error(f"Ошибка обновления данных пользователя {user_id}: {e}")

    def __del__(self):
        self.conn.close()

# Временные данные
user_data = {}

# Пакеты звезд
STAR_PACKS = {
    "100": 155.0,
    "250": 386.0,
    "500": 770.0,
    "1000": 1535.0,
    "2500": 3800.0,
}

# Экранирование специальных символов для MarkdownV2
def escape_markdown_v2(text) -> str:
    if isinstance(text, (int, float)):
        text = f"{float(text):.2f}"
    else:
        text = str(text)
    special_chars = ['.', '!', '(', ')', '-', '[', ']', '{', '}', '#', '+', '*', '_', '`', '|', '>', '<', '=', '~']
    for char in special_chars:
        text = text.replace(char, f'\\{char}')
    logger.debug(f"Экранированный текст: {text}")
    return text

# Меню
def start_menu() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton("⭐️ Купить себе", callback_data="buy_self"),
            InlineKeyboardButton("⭐️ Подарить", callback_data="gift"),
        ],
        [
            InlineKeyboardButton("⭐️ Продать", callback_data="sell"),
            InlineKeyboardButton("Мой профиль", callback_data="profile"),
        ],
        [
            InlineKeyboardButton("Поддержка", callback_data="support"),
            InlineKeyboardButton("👉 Наш канал", url="https://t.me/+be5RsTB_QGo1ZWEy"),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)

def star_selection_menu(recipient: str = "вы") -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton(f"⭐ {stars} — {escape_markdown_v2(price)}₽", callback_data=f"buy_{stars}")]
        for stars, price in STAR_PACKS.items()
    ]
    keyboard.append([InlineKeyboardButton("⭐ Или отправьте количество в чат", callback_data="custom_amount")])
    return InlineKeyboardMarkup(keyboard)

def payment_menu(order_id: str, amount: float, stars: int, recipient: str) -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton("💸 Оплатить", callback_data=f"pay_{order_id}"),
            InlineKeyboardButton("🚫 Отменить", callback_data=f"cancel_{order_id}"),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)

# Функция для отправки или редактирования сообщения
async def send_or_edit_message(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, reply_markup: InlineKeyboardMarkup = None, parse_mode: str = None):
    user_id = update.message.from_user.id if update.message else update.callback_query.from_user.id
    chat_id = update.message.chat.id if update.message else update.callback_query.message.chat.id
    logger.debug(f"Отправка/редактирование сообщения для user_id={user_id}, chat_id={chat_id}: {text}")
    if user_id in user_data and "last_message_id" in user_data[user_id]:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=user_data[user_id]["last_message_id"],
                text=text,
                reply_markup=reply_markup,
                parse_mode=parse_mode
            )
            logger.debug(f"Сообщение отредактировано: message_id={user_data[user_id]['last_message_id']}")
            return
        except Exception as e:
            logger.warning(f"Ошибка редактирования сообщения: {e}")
    try:
        message = await context.bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
            parse_mode=parse_mode
        )
        user_data[user_id] = user_data.get(user_id, {})
        user_data[user_id]["last_message_id"] = message.message_id
        logger.debug(f"Новое сообщение отправлено: message_id={message.message_id}")
    except Exception as e:
        logger.error(f"Ошибка отправки сообщения: {e}")

# Обработчики
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.debug(f"Обработка команды /start для user_id={update.message.from_user.id}")
    message = (
        "Здесь вы можете купить Telegram Stars дешевле, чем в самом приложении.\n"
        f"Цена за 100 звезд в Telegram: 180 руб. Наша цена: 155 руб.\n"
        "Рекомендуем подписаться на наш канал!"
    )
    await send_or_edit_message(update, context, message, start_menu())

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data
    logger.debug(f"Обработка кнопки: data={data}, user_id={user_id}")

    try:
        if data == "buy_self":
            message = (
                "*Для покупки звезд себе выбери пакет или отправь своё количество мне в чат*\n\n"
                f"Можно купить от 50 до {escape_markdown_v2(20000)} ⭐️ за раз"
            )
            user_data[user_id] = {"action": "buy_self"}
            await send_or_edit_message(query, context, message, star_selection_menu(), "MarkdownV2")

        elif data == "gift":
            message = (
                f"*Введите имя пользователя человека, которому хотите подарить звезды*\n\n"
                f"Например, @{escape_markdown_v2(query.from_user.username or 'ваш_ник')}"
            )
            user_data[user_id] = {"action": "gift"}
            await send_or_edit_message(query, context, message, None, "MarkdownV2")

        elif data.startswith("buy_"):
            stars = data.split("_")[1]
            if stars in STAR_PACKS:
                amount = STAR_PACKS[stars]
                recipient = user_data.get(user_id, {}).get("recipient", "вы")
                order_id = str(uuid4())
                user_data[user_id]["order"] = {
                    "stars": int(stars),
                    "amount": amount,
                    "recipient": recipient,
                    "order_id": order_id,
                }
                message = (
                    f"✅ Заказ создан\n\n"
                    f"*Номер заказа:* _{escape_markdown_v2(order_id)}_\n"
                    f"*Сумма к оплате:* _{escape_markdown_v2(amount)}₽_\n\n"
                    f"*Вы покупаете:* _{stars} звезд_\n"
                    f"*Получатель:* _{escape_markdown_v2(recipient)}_"
                )
                await send_or_edit_message(query, context, message, payment_menu(order_id, amount, int(stars), recipient), "MarkdownV2")

        elif data.startswith("pay_"):
            order_id = data.split("_")[1]
            order = user_data.get(user_id, {}).get("order", {})
            if order and order["order_id"] == order_id:
                db = UserDatabase()
                db.update_user(user_id, order["amount"])
                message = "Оплата успешно выполнена! Звезды отправлены."
                await send_or_edit_message(query, context, message, start_menu())
                del user_data[user_id]
            else:
                message = "Ошибка: заказ не найден."
                await send_or_edit_message(query, context, message, start_menu())

        elif data.startswith("cancel_"):
            order_id = data.split("_")[1]
            if user_data.get(user_id, {}).get("order", {}).get("order_id") == order_id:
                message = "Заказ отменен."
                await send_or_edit_message(query, context, message, start_menu())
                del user_data[user_id]
            else:
                message = "Ошибка: заказ не найден."
                await send_or_edit_message(query, context, message, start_menu())

        elif data == "profile":
            db = UserDatabase()
            total_spent, purchase_count = db.get_user(user_id)
            message = (
                f"Профиль\n\n"
                f"*ID:* _{user_id}_\n\n"
                f"💸 *Сумма покупок:* _{escape_markdown_v2(total_spent)} RUB_\n"
                f"🔢 *Кол-во покупок:* _{purchase_count}_\n\n"
                f"Данные могут обновляться с задержкой"
            )
            await send_or_edit_message(query, context, message, start_menu(), "MarkdownV2")

        elif data in ["sell", "support"]:
            message = "Этот раздел еще в разработке."
            reply_markup = InlineKeyboardMarkup([[InlineKeyboardButton("Главное меню", callback_data="start")]])
            await send_or_edit_message(query, context, message, reply_markup)

        elif data == "start":
            await start(update, context)

    except Exception as e:
        logger.error(f"Ошибка в обработчике кнопок: {e}")
        message = "Произошла ошибка. Попробуйте снова."
        await send_or_edit_message(query, context, message, start_menu())

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.message.from_user.id
    text = update.message.text
    logger.debug(f"Обработка текста: text={text}, user_id={user_id}")

    try:
        if user_id in user_data and user_data[user_id].get("action") == "gift" and not user_data[user_id].get("recipient"):
            user_data[user_id]["recipient"] = text
            message = (
                f"*Для покупки звезд {escape_markdown_v2(text)} выбери пакет или отправь своё количество мне в чат*\n\n"
                f"Можно купить от 50 до {escape_markdown_v2(20000)} ⭐️ за раз"
            )
            await send_or_edit_message(update, context, message, star_selection_menu(text), "MarkdownV2")

        elif user_id in user_data and user_data[user_id].get("action") in ["buy_self", "gift"]:
            try:
                stars = int(text)
                if 50 <= stars <= 20000:
                    amount = stars * 1.55
                    recipient = user_data[user_id].get("recipient", "вы")
                    order_id = str(uuid4())
                    user_data[user_id]["order"] = {
                        "stars": stars,
                        "amount": amount,
                        "recipient": recipient,
                        "order_id": order_id,
                    }
                    message = (
                        f"✅ Заказ создан\n\n"
                        f"*Номер заказа:* _{escape_markdown_v2(order_id)}_\n"
                        f"*Сумма к оплате:* _{escape_markdown_v2(amount)}₽_\n\n"
                        f"*Вы покупаете:* _{stars} звезд_\n"
                        f"*Получатель:* _{escape_markdown_v2(recipient)}_"
                    )
                    await send_or_edit_message(update, context, message, payment_menu(order_id, amount, stars, recipient), "MarkdownV2")
                else:
                    message = f"Пожалуйста, выберите количество звезд от 50 до {escape_markdown_v2(20000)}."
                    await send_or_edit_message(update, context, message, parse_mode="MarkdownV2")
            except ValueError:
                message = "Пожалуйста, введите число звезд (например, 100)."
                await send_or_edit_message(update, context, message)
    except Exception as e:
        logger.error(f"Ошибка в обработчике текста: {e}")
        message = "Произошла ошибка. Попробуйте снова."
        await send_or_edit_message(update, context, message)

def main():
    init_db()
    try:
        application = Application.builder().token("8469225241:AAHyQ3dwrkBZrJqsgjNJJAOtAil8qpPQCf4").build()
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CallbackQueryHandler(button_handler))
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
        logger.debug("Запуск polling")
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except Exception as e:
        logger.error(f"Ошибка при запуске бота: {e}")

if __name__ == "__main__":
    main()