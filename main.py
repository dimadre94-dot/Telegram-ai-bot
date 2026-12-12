
import os
import json
import sqlite3
import logging

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton
)

from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)

from openai import AsyncOpenAI

# НАСТРОЙКИ
TOKEN = os.environ["TELEGRAM_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

ai = AsyncOpenAI(
    api_key=os.environ["OPENAI_API_KEY"]
)

DB = "bot_database.db"

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)


# БАЗА ДАННЫХ
def connect():
    return sqlite3.connect(DB)


def init_db():
    with connect() as con:

        con.execute("""
        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            description TEXT,
            photo TEXT,
            prices TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS cities(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            region TEXT,
            city TEXT,
            districts TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS answers(
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS customers(
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            name TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            city TEXT,
            district TEXT,
            product TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """)

        defaults = {
            "chat": "Информация о чате пока не добавлена.",
            "forum": "Информация о форуме пока не добавлена.",
            "taxi": "Информация о доставке пока не добавлена.",
            "post": "Информация о почте пока не добавлена."
        }

        for key, value in defaults.items():
            con.execute(
                "INSERT OR IGNORE INTO answers VALUES (?,?)",
                (key, value)
            )


# ПРОВЕРКА АДМИНИСТРАТОРА
def is_admin(user_id):
    return user_id == ADMIN_ID


# ПОЛУЧЕНИЕ ОТВЕТА
def get_answer(key):
    with connect() as con:
        row = con.execute(
            "SELECT value FROM answers WHERE key=?",
            (key,)
        ).fetchone()

    return row[0] if row else "Ответ пока не настроен."


# СОХРАНЕНИЕ ОТВЕТА
def set_answer(key, value):
    with connect() as con:
        con.execute(
            "INSERT OR REPLACE INTO answers VALUES (?,?)",
            (key, value)
        )


# МЕНЮ КЛИЕНТА
def client_menu():
    return ReplyKeyboardMarkup(
        [
            [
                KeyboardButton("🏙 Город"),
                KeyboardButton("👨‍💻 Связь с оператором")
            ],
            [
                KeyboardButton("💬 Чат"),
                KeyboardButton("👥 Форум")
            ],
            [
                KeyboardButton("🚕 Доставка такси"),
                KeyboardButton("📦 Доставка почтой")
            ]
        ],
        resize_keyboard=True
    )


# МЕНЮ АДМИНИСТРАТОРА
def admin_menu():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("📦 Товары")],
            [KeyboardButton("🏙 Города")],
            [KeyboardButton("✏️ Ответы")],
            [KeyboardButton("📩 Заявки")],
            [KeyboardButton("👥 Клиенты")],
            [KeyboardButton("❌ Отмена")]
        ],
        resize_keyboard=True
    )


# КОМАНДА START
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    context.user_data.clear()
    user = update.effective_user

    if is_admin(user.id):
        await update.message.reply_text(
            "Панель администратора открыта.",
            reply_markup=admin_menu()
        )
        return

    with connect() as con:
        con.execute(
            "INSERT OR REPLACE INTO customers VALUES (?,?,?)",
            (
                user.id,
                user.username or "",
                user.full_name
            )
        )

    await update.message.reply_text(
        "Добро пожаловать!\nВыберите нужный раздел:",
        reply_markup=client_menu()
    )


# КОМАНДА АДМИНИСТРАТОРА
async def admin_start(update, context):

    if not is_admin(update.effective_user.id):
        return

    context.user_data.clear()

    await update.message.reply_text(
        "Панель управления:",
        reply_markup=admin_menu()
    )

# ==============================
# ЧАСТЬ 2. ТОВАРЫ И ГОРОДА
# ==============================

# ДОБАВЛЕНИЕ ТОВАРА

async def product_start(update, context):
    if not is_admin(update.effective_user.id):
        return

    context.user_data.clear()
    context.user_data["action"] = "product_name"

    await update.message.reply_text(
        "Введите название товара:"
    )


async def product_text(update, context):
    action = context.user_data.get("action")

    if not action or not is_admin(update.effective_user.id):
        return False

    text = update.message.text

    if action == "product_name":
        context.user_data["name"] = text
        context.user_data["action"] = "product_description"

        await update.message.reply_text(
            "Введите описание товара:"
        )
        return True

    if action == "product_description":
        context.user_data["description"] = text
        context.user_data["action"] = "product_photo"

        await update.message.reply_text(
            "Отправьте фотографию товара:"
        )
        return True

    if action == "product_prices":
        try:
            prices = {}

            for line in text.splitlines():
                weight, price = line.split("=")
                price = float(price.strip())

                if price < 0:
                    raise ValueError

                prices[weight.strip()] = price

            if not prices:
                raise ValueError

        except ValueError:
            await update.message.reply_text(
                "Неверный формат.\n"
                "Пример:\n"
                "1=550\n"
                "2=900\n"
                "5=2000"
            )
            return True

        with connect() as con:
            con.execute(
                """
                INSERT INTO products
                (name, description, photo, prices)
                VALUES (?, ?, ?, ?)
                """,
                (
                    context.user_data["name"],
                    context.user_data["description"],
                    context.user_data["photo"],
                    json.dumps(prices)
                )
            )

        context.user_data.clear()

        await update.message.reply_text(
            "Товар успешно добавлен!",
            reply_markup=admin_menu()
        )
        return True

    return False


# СОХРАНЕНИЕ ФОТОГРАФИИ

async def save_photo(update, context):
    if not is_admin(update.effective_user.id):
        return

    if context.user_data.get("action") != "product_photo":
        return

    photo = update.message.photo[-1].file_id

    context.user_data["photo"] = photo
    context.user_data["action"] = "product_prices"

    await update.message.reply_text(
        "Теперь укажите варианты и цены.\n\n"
        "Пример:\n"
        "1=550\n"
        "2=900\n"
        "3=1200\n"
        "5=2000"
    )


# СПИСОК ТОВАРОВ

async def products_list(update, context):
    if not is_admin(update.effective_user.id):
        return

    with connect() as con:
        products = con.execute(
            "SELECT id, name FROM products ORDER BY id"
        ).fetchall()

    if not products:
        await update.message.reply_text(
            "Товаров пока нет."
        )
        return

    keyboard = [
        [
            InlineKeyboardButton(
                name,
                callback_data=f"manage_product:{pid}"
            )
        ]
        for pid, name in products
    ]

    await update.message.reply_text(
        "Выберите товар:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# РЕДАКТИРОВАНИЕ ТОВАРА

async def edit_product_menu(query, product_id):
    if not is_admin(query.from_user.id):
        return

    with connect() as con:
        product = con.execute(
            "SELECT * FROM products WHERE id=?",
            (product_id,)
        ).fetchone()

    if not product:
        await query.message.reply_text(
            "Товар не найден."
        )
        return

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "Название",
                callback_data=f"edit_name:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "Описание",
                callback_data=f"edit_description:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "Цены",
                callback_data=f"edit_prices:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "Удалить",
                callback_data=f"remove_product:{product_id}"
            )
        ]
    ])

    await query.message.reply_text(
        f"Товар: {product[1]}\n"
        f"Описание: {product[2]}\n"
        f"Цены: {product[4]}",
        reply_markup=keyboard
    )


# ==============================
# ГОРОДА И РАЙОНЫ
# ==============================

async def city_start(update, context):
    context.user_data.clear()
    context.user_data["flow"] = "city_search"

    await update.message.reply_text(
        "Введите название города:"
    )


async def city_search(update, context):
    name = update.message.text.strip()

    if len(name) < 2:
        await update.message.reply_text(
            "Введите минимум две буквы."
        )
        return

    with connect() as con:
        cities = con.execute(
            """
            SELECT id, region, city
            FROM cities
            WHERE city LIKE ?
            ORDER BY city
            LIMIT 30
            """,
            (f"%{name}%",)
        ).fetchall()

    if not cities:
        await update.message.reply_text(
            "Город не найден в справочнике."
        )
        return

    keyboard = [
        [
            InlineKeyboardButton(
                f"{city} ({region})",
                callback_data=f"choose_city:{city_id}"
            )
        ]
        for city_id, region, city in cities
    ]

    await update.message.reply_text(
        "Выберите город:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ВЫБОР ГОРОДА

async def choose_city(query, context, city_id):
    with connect() as con:
        city = con.execute(
            "SELECT * FROM cities WHERE id=?",
            (city_id,)
        ).fetchone()

    if not city:
        await query.message.reply_text(
            "Город не найден."
        )
        return

    context.user_data["city"] = city[2]
    context.user_data["region"] = city[1]

    districts = [
        item.strip()
        for item in city[3].split(",")
        if item.strip()
    ]

    if not districts:
        await query.message.reply_text(
            "Районы пока не добавлены."
        )
        return

    keyboard = [
        [
            InlineKeyboardButton(
                district,
                callback_data=f"choose_district:{district}"
            )
        ]
        for district in districts
    ]

    await query.message.reply_text(
        f"Город: {city[2]}\n"
        f"Область: {city[1]}\n\n"
        "Выберите район:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ДОБАВЛЕНИЕ ГОРОДОВ АДМИНИСТРАТОРОМ

async def add_city(update, context):
    if not is_admin(update.effective_user.id):
        return

    try:
        value = update.message.text.replace(
            "/addcity", "", 1
        ).strip()

        region, city, districts = value.split("|")

        with connect() as con:
            con.execute(
                """
                INSERT INTO cities(region, city, districts)
                VALUES (?, ?, ?)
                """,
                (
                    region.strip(),
                    city.strip(),
                    districts.strip()
                )
            )

        await update.message.reply_text(
            f"Город {city.strip()} добавлен."
        )

    except ValueError:
        await update.message.reply_text(
            "Формат:\n"
            "/addcity Область|Город|Район 1,Район 2"
        )

# ==============================
# ЧАСТЬ 3. ОБРАБОТЧИКИ И ЗАПУСК
# ==============================

# РУЧНОЙ ОТВЕТ КЛИЕНТУ

async def send_reply(update, context):
    if not is_admin(update.effective_user.id):
        return

    target = context.user_data.get("reply_user")

    if not target:
        return

    try:
        await context.bot.send_message(
            target,
            "Ответ оператора:\n\n" + update.message.text
        )

        await update.message.reply_text(
            "Ответ отправлен клиенту."
        )

    except Exception:
        await update.message.reply_text(
            "Не удалось отправить сообщение."
        )

    context.user_data.pop("reply_user", None)


# ВЫБОР ОТВЕТА ДЛЯ РАЗДЕЛОВ

async def answers_menu(update, context):
    if not is_admin(update.effective_user.id):
        return

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("Чат", callback_data="answer:chat")],
        [InlineKeyboardButton("Форум", callback_data="answer:forum")],
        [InlineKeyboardButton("Доставка такси", callback_data="answer:taxi")],
        [InlineKeyboardButton("Доставка почтой", callback_data="answer:post")]
    ])

    await update.message.reply_text(
        "Какой ответ изменить?",
        reply_markup=keyboard
    )


# КНОПКИ

async def button_handler(update, context):
    query = update.callback_query
    data = query.data

    await query.answer()

    # АДМИН

    if data == "new_product":
        if not is_admin(query.from_user.id):
            return

        context.user_data.clear()
        context.user_data["action"] = "product_name"

        await query.message.reply_text(
            "Введите название товара:"
        )
        return

    if data == "all_products":
        if not is_admin(query.from_user.id):
            return

        await products_list_from_query(query, context)
        return

    if data.startswith("manage_product:"):
        if not is_admin(query.from_user.id):
            return

        await edit_product_menu(
            query,
            int(data.split(":")[1])
        )
        return

    if data.startswith("remove_product:"):
        if not is_admin(query.from_user.id):
            return

        product_id = int(data.split(":")[1])

        with connect() as con:
            con.execute(
                "DELETE FROM products WHERE id=?",
                (product_id,)
            )

        await query.message.reply_text(
            "Товар удалён."
        )
        return

    if data.startswith("edit_name:"):
        if not is_admin(query.from_user.id):
            return

        context.user_data["action"] = "edit_name"
        context.user_data["edit_id"] = int(data.split(":")[1])

        await query.message.reply_text(
            "Введите новое название:"
        )
        return

    if data.startswith("edit_description:"):
        if not is_admin(query.from_user.id):
            return

        context.user_data["action"] = "edit_description"
        context.user_data["edit_id"] = int(data.split(":")[1])

        await query.message.reply_text(
            "Введите новое описание:"
        )
        return

    if data.startswith("edit_prices:"):
        if not is_admin(query.from_user.id):
            return

        context.user_data["action"] = "edit_prices"
        context.user_data["edit_id"] = int(data.split(":")[1])

        await query.message.reply_text(
            "Введите новые цены:\n1=550\n2=900"
        )
        return

    if data.startswith("answer:"):
        if not is_admin(query.from_user.id):
            return

        key = data.split(":")[1]

        context.user_data["action"] = "edit_answer"
        context.user_data["answer_key"] = key

        await query.message.reply_text(
            "Текущий ответ:\n\n"
            + get_answer(key)
            + "\n\nОтправьте новый ответ:"
        )
        return

    if data.startswith("reply:"):
        if not is_admin(query.from_user.id):
            return

        context.user_data["reply_user"] = int(
            data.split(":")[1]
        )

        await query.message.reply_text(
            "Напишите сообщение клиенту:"
        )
        return

    # КЛИЕНТ

    if data.startswith("choose_city:"):
        await choose_city(
            query,
            context,
            int(data.split(":")[1])
        )
        return

    if data.startswith("choose_district:"):
        district = data.split(":", 1)[1]

        context.user_data["district"] = district

        await query.message.reply_text(
            f"Выбран район: {district}\n"
            "Теперь нажмите «Выбрать товар».",
            reply_markup=ReplyKeyboardMarkup(
                [[KeyboardButton("🛍 Выбрать товар")]],
                resize_keyboard=True
            )
        )
        return

    if data.startswith("product:"):
        await select_product(
            query,
            context,
            int(data.split(":")[1])
        )
        return

    if data.startswith("weight:"):
        await select_weight(
            query,
            context,
            data.split(":", 1)[1]
        )
        return

    if data == "send_request":
        user = query.from_user
        d = context.user_data

        with connect() as con:
            con.execute(
                """
                INSERT INTO requests
                (user_id, city, district, product)
                VALUES (?, ?, ?, ?)
                """,
                (
                    user.id,
                    d.get("city", ""),
                    d.get("district", ""),
                    d.get("product", "")
                )
            )

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "Ответить клиенту",
                callback_data=f"reply:{user.id}"
            )]
        ])

        await context.bot.send_message(
            ADMIN_ID,
            f"Новая заявка!\n\n"
            f"Клиент: {user.full_name}\n"
            f"ID: {user.id}\n"
            f"Город: {d.get('city', '')}\n"
            f"Район: {d.get('district', '')}\n"
            f"Товар: {d.get('product', '')}\n"
            f"Вариант: {d.get('weight', '')}",
            reply_markup=keyboard
        )

        await query.message.reply_text(
            "Заявка отправлена оператору."
        )

        context.user_data.clear()
        return


async def products_list_from_query(query, context):
    with connect() as con:
        rows = con.execute(
            "SELECT id, name FROM products"
        ).fetchall()

    if not rows:
        await query.message.reply_text(
            "Товаров пока нет."
        )
        return

    keyboard = [
        [InlineKeyboardButton(
            name,
            callback_data=f"manage_product:{pid}"
        )]
        for pid, name in rows
    ]

    await query.message.reply_text(
        "Выберите товар:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ==============================
# ОБРАБОТКА СООБЩЕНИЙ
# ==============================

async def message_handler(update, context):
    message = update.message

    if not message:
        return

    user = update.effective_user
    text = message.text or ""

    # АДМИН

    if is_admin(user.id):

        if context.user_data.get("reply_user"):
            await send_reply(update, context)
            return

        if context.user_data.get("action") == "product_photo":
            return

        if context.user_data.get("action") in (
            "product_name",
            "product_description",
            "product_prices"
        ):
            await product_text(update, context)
            return

        action = context.user_data.get("action")

        if action in (
            "edit_name",
            "edit_description",
            "edit_prices"
        ):
            product_id = context.user_data["edit_id"]

            if action == "edit_name":
                column = "name"
                value = text

            elif action == "edit_description":
                column = "description"
                value = text

            else:
                try:
                    prices = {}

                    for line in text.splitlines():
                        weight, price = line.split("=")
                        price = float(price.strip())

                        if price < 0:
                            raise ValueError

                        prices[weight.strip()] = price

                    value = json.dumps(prices)
                    column = "prices"

                except ValueError:
                    await message.reply_text(
                        "Формат цен: 1=550"
                    )
                    return

            with connect() as con:
                con.execute(
                    f"UPDATE products SET {column}=? WHERE id=?",
                    (value, product_id)
                )

            context.user_data.clear()

            await message.reply_text(
                "Изменения сохранены.",
                reply_markup=admin_menu()
            )
            return

        if action == "edit_answer":
            set_answer(
                context.user_data["answer_key"],
                text
            )

            context.user_data.clear()

            await message.reply_text(
                "Ответ сохранён.",
                reply_markup=admin_menu()
            )
            return

        if text == "📦 Товары":
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "➕ Добавить товар",
                    callback_data="new_product"
                )],
                [InlineKeyboardButton(
                    "📋 Все товары",
                    callback_data="all_products"
                )]
            ])

            await message.reply_text(
                "Управление товарами:",
                reply_markup=keyboard
            )
            return

        if text == "🏙 Города":
            await message.reply_text(
                "Добавление города:\n\n"
                "/addcity Область|Город|Район 1,Район 2"
            )
            return

        if text == "✏️ Ответы":
            await answers_menu(update, context)
            return

        if text == "📩 Заявки":
            with connect() as con:
                rows = con.execute(
                    """
                    SELECT id,user_id,city,district,product
                    FROM requests
                    ORDER BY id DESC LIMIT 20
                    """
                ).fetchall()

            if not rows:
                await message.reply_text(
                    "Заявок пока нет."
                )
                return

            for row in rows:
                await message.reply_text(
                    f"Заявка №{row[0]}\n"
                    f"Клиент: {row[1]}\n"
                    f"Город: {row[2]}\n"
                    f"Район: {row[3]}\n"
                    f"Товар: {row[4]}"
                )
            return

        if text == "👥 Клиенты":
            with connect() as con:
                rows = con.execute(
                    "SELECT * FROM customers LIMIT 50"
                ).fetchall()

            for row in rows:
                await message.reply_text(
                    f"Имя: {row[2]}\nID: {row[0]}"
                )
            return

        if text == "❌ Отмена":
            context.user_data.clear()

            await message.reply_text(
                "Отменено.",
                reply_markup=admin_menu()
            )
            return

        return

    # КЛИЕНТ

    flow = context.user_data.get("flow")

    if flow == "city_search":
        await city_search(update, context)
        return

    if flow == "operator":
        await operator_message(update, context)
        return

    if text == "🏙 Город":
        await city_start(update, context)
        return

    if text == "👨‍💻 Связь с оператором":
        context.user_data["flow"] = "operator"

        await message.reply_text(
            "Напишите сообщение оператору:"
        )
        return

    if text == "🛍 Выбрать товар":
        await show_products(update, context)
        return

    sections = {
        "💬 Чат": "chat",
        "👥 Форум": "forum",
        "🚕 Доставка такси": "taxi",
        "📦 Доставка почтой": "post"
    }

    if text in sections:
        await message.reply_text(
            get_answer(sections[text])
        )
        return


# ==============================
# ЗАПУСК БОТА
# ==============================

def main():
    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("admin", admin_start)
    )

    app.add_handler(
        CommandHandler("addcity", add_city)
    )

    app.add_handler(
        CallbackQueryHandler(button_handler)
    )

    app.add_handler(
        MessageHandler(
            filters.PHOTO,
            save_photo
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            message_handler
        )
    )

    log.info("BOT STARTED")

    app.run_polling()


if __name__ == "__main__":
    main()
