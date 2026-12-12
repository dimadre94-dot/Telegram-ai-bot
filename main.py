
# ==========================================
# TELEGRAM BOT — НОВАЯ ВЕРСИЯ
# ЧАСТЬ 1 ИЗ 4
# ОСНОВА И БАЗА ДАННЫХ
# ==========================================

import os
import json
import logging
import sqlite3

from datetime import datetime

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
)

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ==========================================
# НАСТРОЙКИ
# ==========================================

TOKEN = os.getenv("TELEGRAM_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

DB_NAME = "bot_database.db"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# ==========================================
# БАЗА ДАННЫХ
# ==========================================

def connect():
    return sqlite3.connect(DB_NAME)


def init_db():
    with connect() as con:

        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                name TEXT
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS regions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS cities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                region_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                FOREIGN KEY(region_id) REFERENCES regions(id)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS districts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                city_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                FOREIGN KEY(city_id) REFERENCES cities(id)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                photo TEXT DEFAULT '',
                active INTEGER DEFAULT 1
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS product_options (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                option_name TEXT NOT NULL,
                price REAL NOT NULL,
                FOREIGN KEY(product_id) REFERENCES products(id)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS answers (
                answer_key TEXT PRIMARY KEY,
                answer_text TEXT NOT NULL
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                region TEXT,
                city TEXT,
                district TEXT,
                product TEXT,
                option_name TEXT,
                price REAL DEFAULT 0,
                status TEXT DEFAULT 'Новая',
                created_at TEXT
            )
        """)

        defaults = {
            "chat": "Раздел чата пока настраивается.",
            "forum": "Раздел форума пока настраивается.",
            "taxi": "Информация о доставке такси пока настраивается.",
            "post": "Информация о доставке почтой пока настраивается.",
        }

        for key, value in defaults.items():
            con.execute(
                """
                INSERT OR IGNORE INTO answers
                (answer_key, answer_text)
                VALUES (?, ?)
                """,
                (key, value)
            )

        con.commit()


# ==========================================
# ПРОВЕРКА АДМИНИСТРАТОРА
# ==========================================

def is_admin(user_id):
    return user_id == ADMIN_ID and ADMIN_ID != 0


# ==========================================
# СОХРАНЕНИЕ ПОЛЬЗОВАТЕЛЕЙ
# ==========================================

def save_user(user):
    with connect() as con:
        con.execute(
            """
            INSERT OR REPLACE INTO users
            (user_id, username, name)
            VALUES (?, ?, ?)
            """,
            (
                user.id,
                user.username or "",
                user.full_name or ""
            )
        )


# ==========================================
# ПОЛУЧЕНИЕ ОТВЕТОВ
# ==========================================

def get_answer(key):
    with connect() as con:
        result = con.execute(
            "SELECT answer_text FROM answers WHERE answer_key=?",
            (key,)
        ).fetchone()

    return result[0] if result else "Ответ пока не настроен."


def set_answer(key, value):
    with connect() as con:
        con.execute(
            """
            INSERT OR REPLACE INTO answers
            (answer_key, answer_text)
            VALUES (?, ?)
            """,
            (key, value)
        )


# ==========================================
# КЛИЕНТСКОЕ МЕНЮ
# ==========================================

def client_menu():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("🏙 Город")],
            [KeyboardButton("🛍 Выбрать товар")],
            [KeyboardButton("👨‍💻 Связь с оператором")],
            [
                KeyboardButton("💬 Чат"),
                KeyboardButton("👥 Форум")
            ],
            [
                KeyboardButton("🚕 Доставка такси"),
                KeyboardButton("📦 Доставка почтой")
            ],
        ],
        resize_keyboard=True
    )


# ==========================================
# АДМИНСКОЕ МЕНЮ
# ==========================================

def admin_menu():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("📦 Товары")],
            [KeyboardButton("🏙 Города")],
            [KeyboardButton("✏️ Ответы")],
            [KeyboardButton("📩 Заявки")],
            [KeyboardButton("👥 Клиенты")],
            [KeyboardButton("⬅️ Назад")],
        ],
        resize_keyboard=True
    )


# ==========================================
# КНОПКА НАЗАД
# ==========================================

def back_button(callback):
    return [
        InlineKeyboardButton(
            "⬅️ Назад",
            callback_data=callback
        )
    ]


# ==========================================
# СПИСОК ОБЛАСТЕЙ
# ==========================================

def get_regions():
    with connect() as con:
        return con.execute(
            "SELECT id, name FROM regions ORDER BY name"
        ).fetchall()


# ==========================================
# СПИСОК ГОРОДОВ
# ==========================================

def get_cities(region_id):
    with connect() as con:
        return con.execute(
            """
            SELECT id, name
            FROM cities
            WHERE region_id=?
            ORDER BY name
            """,
            (region_id,)
        ).fetchall()


# ==========================================
# СПИСОК РАЙОНОВ
# ==========================================

def get_districts(city_id):
    with connect() as con:
        return con.execute(
            """
            SELECT id, name
            FROM districts
            WHERE city_id=?
            ORDER BY name
            """,
            (city_id,)
        ).fetchall()


# ==========================================
# КЛАВИАТУРА ОБЛАСТЕЙ
# ==========================================

def region_keyboard(page=0):
    regions = get_regions()

    per_page = 10
    start = page * per_page
    selected = regions[start:start + per_page]

    keyboard = []

    for region_id, name in selected:
        keyboard.append([
            InlineKeyboardButton(
                name,
                callback_data=f"region:{region_id}"
            )
        ])

    navigation = []

    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                "⬅️",
                callback_data=f"regions_page:{page - 1}"
            )
        )

    if start + per_page < len(regions):
        navigation.append(
            InlineKeyboardButton(
                "➡️",
                callback_data=f"regions_page:{page + 1}"
            )
        )

    if navigation:
        keyboard.append(navigation)

    keyboard.append(back_button("client_home")[0])

    return InlineKeyboardMarkup(keyboard)


# ==========================================
# КЛАВИАТУРА ГОРОДОВ
# ==========================================

def city_keyboard(region_id, page=0):
    cities = get_cities(region_id)

    per_page = 10
    start = page * per_page
    selected = cities[start:start + per_page]

    keyboard = []

    for city_id, name in selected:
        keyboard.append([
            InlineKeyboardButton(
                name,
                callback_data=f"city:{city_id}"
            )
        ])

    navigation = []

    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                "⬅️",
                callback_data=f"cities_page:{page - 1}"
            )
        )

    if start + per_page < len(cities):
        navigation.append(
            InlineKeyboardButton(
                "➡️",
                callback_data=f"cities_page:{page + 1}"
            )
        )

    if navigation:
        keyboard.append(navigation)

    keyboard.append(back_button("back_regions")[0])

    return InlineKeyboardMarkup(keyboard)


# ==========================================
# КЛАВИАТУРА РАЙОНОВ
# ==========================================

def district_keyboard(city_id):
    districts = get_districts(city_id)

    keyboard = []

    for district_id, name in districts:
        keyboard.append([
            InlineKeyboardButton(
                name,
                callback_data=f"district:{district_id}"
            )
        ])

    keyboard.append([
        InlineKeyboardButton(
            "Продолжить без выбора района",
            callback_data="no_district"
        )
    ])

    keyboard.append(back_button("back_cities"))

    return InlineKeyboardMarkup(keyboard)


# ==========================================
# КЛАВИАТУРА ТОВАРОВ
# ==========================================

def product_keyboard(page=0):
    with connect() as con:
        products = con.execute(
            """
            SELECT id, name
            FROM products
            WHERE active=1
            ORDER BY name
            """
        ).fetchall()

    per_page = 10
    start = page * per_page
    selected = products[start:start + per_page]

    keyboard = []

    for product_id, name in selected:
        keyboard.append([
            InlineKeyboardButton(
                name,
                callback_data=f"product:{product_id}"
            )
        ])

    navigation = []

    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                "⬅️",
                callback_data=f"products_page:{page - 1}"
            )
        )

    if start + per_page < len(products):
        navigation.append(
            InlineKeyboardButton(
                "➡️",
                callback_data=f"products_page:{page + 1}"
            )
        )

    if navigation:
        keyboard.append(navigation)

    keyboard.append(back_button("client_home"))

    return InlineKeyboardMarkup(keyboard)


# ==========================================
# КЛАВИАТУРА АДМИНИСТРАТОРА
# ==========================================

def admin_product_keyboard(product_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "Изменить название",
                callback_data=f"edit_name:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "Изменить описание",
                callback_data=f"edit_description:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "Изменить фото",
                callback_data=f"edit_photo:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "Изменить цены",
                callback_data=f"edit_prices:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "Удалить товар",
                callback_data=f"delete_product:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data="admin_products"
            )
        ]
    ])

# ==========================================
# ЧАСТЬ 2 ИЗ 4
# КЛИЕНТСКАЯ ЧАСТЬ
# ==========================================


# ==========================================
# ВЫБОР ОБЛАСТИ
# ==========================================

async def show_regions(update, context):
    await update.message.reply_text(
        "🇺🇦 Выберите область:",
        reply_markup=region_keyboard(0)
    )


# ==========================================
# ВЫБОР ГОРОДА
# ==========================================

async def show_cities(query, region_id, page=0):
    with connect() as con:
        region = con.execute(
            "SELECT name FROM regions WHERE id=?",
            (region_id,)
        ).fetchone()

    if not region:
        await query.edit_message_text("Область не найдена.")
        return

    context = query.message.reply_text

    await query.edit_message_text(
        f"🏙 Область: {region[0]}\n\nВыберите город:",
        reply_markup=city_keyboard(region_id, page)
    )


# ==========================================
# ВЫБОР РАЙОНА
# ==========================================

async def show_districts(query, city_id):
    with connect() as con:
        city = con.execute(
            """
            SELECT cities.name, regions.name
            FROM cities
            JOIN regions ON regions.id=cities.region_id
            WHERE cities.id=?
            """,
            (city_id,)
        ).fetchone()

    if not city:
        await query.edit_message_text("Город не найден.")
        return

    await query.edit_message_text(
        f"🏙 {city[0]}\n"
        f"Область: {city[1]}\n\n"
        "Выберите район:",
        reply_markup=district_keyboard(city_id)
    )


# ==========================================
# СОХРАНЕНИЕ ВЫБРАННОГО ГОРОДА
# ==========================================

async def select_city(query, context, city_id):
    with connect() as con:
        city = con.execute(
            """
            SELECT cities.name, regions.name, regions.id
            FROM cities
            JOIN regions ON regions.id=cities.region_id
            WHERE cities.id=?
            """,
            (city_id,)
        ).fetchone()

    if not city:
        await query.answer("Город не найден", show_alert=True)
        return

    context.user_data["city_id"] = city_id
    context.user_data["city"] = city[0]
    context.user_data["region"] = city[1]
    context.user_data["region_id"] = city[2]
    context.user_data["district"] = ""

    await show_districts(query, city_id)


# ==========================================
# ВЫБОР РАЙОНА
# ==========================================

async def select_district(query, context, district_id):
    with connect() as con:
        district = con.execute(
            """
            SELECT districts.name, cities.id
            FROM districts
            JOIN cities ON cities.id=districts.city_id
            WHERE districts.id=?
            """,
            (district_id,)
        ).fetchone()

    if not district:
        await query.answer("Район не найден", show_alert=True)
        return

    context.user_data["district"] = district[0]

    await show_products(query)


# ==========================================
# ПРОПУСК РАЙОНА
# ==========================================

async def skip_district(query, context):
    context.user_data["district"] = ""
    await show_products(query)


# ==========================================
# СПИСОК ТОВАРОВ
# ==========================================

async def show_products(query, page=0):
    with connect() as con:
        products = con.execute(
            """
            SELECT id, name
            FROM products
            WHERE active=1
            ORDER BY name
            """
        ).fetchall()

    if not products:
        await query.edit_message_text(
            "Пока товары не добавлены администратором."
        )
        return

    await query.edit_message_text(
        "🛍 Выберите товар:",
        reply_markup=product_keyboard(page)
    )


# ==========================================
# ИНФОРМАЦИЯ О ТОВАРЕ
# ==========================================

async def show_product(query, context, product_id):
    with connect() as con:
        product = con.execute(
            """
            SELECT id, name, description, photo
            FROM products
            WHERE id=? AND active=1
            """,
            (product_id,)
        ).fetchone()

        options = con.execute(
            """
            SELECT id, option_name, price
            FROM product_options
            WHERE product_id=?
            ORDER BY id
            """,
            (product_id,)
        ).fetchall()

    if not product:
        await query.answer("Товар не найден", show_alert=True)
        return

    context.user_data["product_id"] = product[0]
    context.user_data["product"] = product[1]

    text = (
        f"📦 {product[1]}\n\n"
        f"{product[2] or 'Описание пока не добавлено.'}\n\n"
        "Выберите вариант:"
    )

    keyboard = []

    for option_id, name, price in options:
        keyboard.append([
            InlineKeyboardButton(
                f"{name} — {price:.2f}",
                callback_data=f"option:{option_id}"
            )
        ])

    keyboard.append(back_button("client_products"))

    markup = InlineKeyboardMarkup(keyboard)

    if product[3]:
        await query.message.reply_photo(
            photo=product[3],
            caption=text,
            reply_markup=markup
        )
        await query.delete_message()
    else:
        await query.edit_message_text(
            text,
            reply_markup=markup
        )


# ==========================================
# ВЫБОР ВАРИАНТА
# ==========================================

async def select_option(query, context, option_id):
    with connect() as con:
        option = con.execute(
            """
            SELECT product_id, option_name, price
            FROM product_options
            WHERE id=?
            """,
            (option_id,)
        ).fetchone()

    if not option:
        await query.answer("Вариант не найден", show_alert=True)
        return

    if context.user_data.get("product_id") != option[0]:
        await query.answer("Сначала выберите товар заново.", show_alert=True)
        return

    context.user_data["option_id"] = option_id
    context.user_data["option_name"] = option[1]
    context.user_data["price"] = option[2]

    await show_order_summary(query, context)


# ==========================================
# ИТОГ ВЫБОРА
# ==========================================

async def show_order_summary(query, context):
    data = context.user_data

    text = (
        "📋 Ваш выбор:\n\n"
        f"Область: {data.get('region', '—')}\n"
        f"Город: {data.get('city', '—')}\n"
        f"Район: {data.get('district') or 'Не выбран'}\n"
        f"Товар: {data.get('product', '—')}\n"
        f"Вариант: {data.get('option_name', '—')}\n"
        f"Стоимость: {data.get('price', 0):.2f}\n\n"
        "Выберите дальнейшее действие:"
    )

    keyboard = [
        [
            InlineKeyboardButton(
                "Связаться с оператором",
                callback_data="contact_operator"
            )
        ],
        [
            InlineKeyboardButton(
                "Вернуться к товарам",
                callback_data="client_products"
            )
        ],
        back_button("client_home")
    ]

    await query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ==========================================
# СОЗДАНИЕ ЗАЯВКИ
# ==========================================

async def create_request(query, context):
    data = context.user_data

    required = [
        "city",
        "region",
        "product",
        "option_name",
        "price"
    ]

    if any(key not in data for key in required):
        await query.answer(
            "Сначала завершите выбор города и товара.",
            show_alert=True
        )
        return

    with connect() as con:
        con.execute(
            """
            INSERT INTO requests (
                user_id,
                region,
                city,
                district,
                product,
                option_name,
                price,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                query.from_user.id,
                data["region"],
                data["city"],
                data.get("district", ""),
                data["product"],
                data["option_name"],
                data["price"],
                datetime.now().isoformat()
            )
        )

    await query.edit_message_text(
        "Ваша заявка сохранена.\n"
        "Оператор сможет связаться с вами через бота."
    )

    if ADMIN_ID:
        await context.bot.send_message(
            ADMIN_ID,
            "📩 Новая заявка!\n\n"
            f"Клиент: {query.from_user.id}\n"
            f"Город: {data['city']}\n"
            f"Товар: {data['product']}\n"
            f"Вариант: {data['option_name']}"
        )


# ==========================================
# ДОПОЛНИТЕЛЬНЫЕ РАЗДЕЛЫ
# ==========================================

async def show_answer(query, key):
    await query.edit_message_text(
        get_answer(key),
        reply_markup=InlineKeyboardMarkup([
            back_button("client_home")
        ])
    )


# ==========================================
# ВОЗВРАТ В ГЛАВНОЕ МЕНЮ
# ==========================================

async def return_client_home(query):
    await query.message.reply_text(
        "Главное меню:",
        reply_markup=client_menu()
    )

# ==========================================
# ЧАСТЬ 3 ИЗ 4 — АДМИН-ПАНЕЛЬ
# ==========================================

def admin_inline_menu():
    items = [
        ("📦 Товары", "adm_products"),
        ("🏙 Города", "adm_regions"),
        ("✏️ Ответы", "adm_answers"),
        ("📩 Заявки", "adm_requests"),
        ("⬅️ Выход", "client_home")
    ]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(n, callback_data=c)]
        for n, c in items
    ])


async def show_admin_panel(query):
    await query.edit_message_text(
        "⚙️ ПАНЕЛЬ АДМИНИСТРАТОРА",
        reply_markup=admin_inline_menu()
    )


# ТОВАРЫ

async def admin_products_screen(query):
    with connect() as con:
        rows = con.execute(
            "SELECT id,name FROM products ORDER BY id DESC"
        ).fetchall()

    keyboard = [
        [InlineKeyboardButton(
            name, callback_data=f"adm_product:{pid}"
        )]
        for pid, name in rows
    ]

    keyboard += [
        [InlineKeyboardButton("➕ Добавить товар", callback_data="adm_add_product")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="adm_panel")]
    ]

    await query.edit_message_text(
        "📦 Управление товарами:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_product_screen(query, pid):
    with connect() as con:
        p = con.execute(
            "SELECT name,description,photo FROM products WHERE id=?",
            (pid,)
        ).fetchone()

    if not p:
        await query.answer("Товар не найден", show_alert=True)
        return

    keyboard = [
        [InlineKeyboardButton("Название", callback_data=f"edit_name:{pid}")],
        [InlineKeyboardButton("Описание", callback_data=f"edit_description:{pid}")],
        [InlineKeyboardButton("Фото", callback_data=f"edit_photo:{pid}")],
        [InlineKeyboardButton("Цены", callback_data=f"edit_prices:{pid}")],
        [InlineKeyboardButton("Удалить", callback_data=f"delete_product:{pid}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="adm_products")]
    ]

    await query.edit_message_text(
        f"📦 {p[0]}\nОписание: {p[1] or 'Нет'}\n"
        f"Фото: {'Есть' if p[2] else 'Нет'}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_add_product_start(query, context):
    context.user_data["admin_action"] = "product_name"
    await query.edit_message_text("Отправьте название товара:")


# ЦЕНЫ

async def admin_prices_screen(query, pid):
    with connect() as con:
        rows = con.execute(
            "SELECT id,option_name,price FROM product_options WHERE product_id=?",
            (pid,)
        ).fetchall()

    keyboard = [
        [InlineKeyboardButton(
            f"{name} — {price:.2f}",
            callback_data=f"adm_option:{oid}"
        )]
        for oid, name, price in rows
    ]

    keyboard += [
        [InlineKeyboardButton("➕ Добавить вариант", callback_data=f"adm_addoption:{pid}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data=f"adm_product:{pid}")]
    ]

    await query.edit_message_text(
        "💰 Варианты и цены:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_option_screen(query, oid):
    with connect() as con:
        row = con.execute(
            "SELECT product_id,option_name,price FROM product_options WHERE id=?",
            (oid,)
        ).fetchone()

    if not row:
        await query.answer("Вариант не найден", show_alert=True)
        return

    pid, name, price = row

    keyboard = [
        [InlineKeyboardButton("Изменить название", callback_data=f"adm_option_name:{oid}")],
        [InlineKeyboardButton("Изменить цену", callback_data=f"adm_option_price:{oid}")],
        [InlineKeyboardButton("Удалить", callback_data=f"adm_delete_option:{oid}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data=f"adm_prices:{pid}")]
    ]

    await query.edit_message_text(
        f"{name}\nЦена: {price:.2f}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ОБЛАСТИ И ГОРОДА

async def admin_regions_screen(query):
    rows = get_regions()

    keyboard = [
        [InlineKeyboardButton(name, callback_data=f"adm_region:{rid}")]
        for rid, name in rows
    ]

    keyboard += [
        [InlineKeyboardButton("➕ Добавить область", callback_data="adm_add_region")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="adm_panel")]
    ]

    await query.edit_message_text(
        "🏙 Области:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_region_screen(query, rid):
    with connect() as con:
        row = con.execute(
            "SELECT name FROM regions WHERE id=?", (rid,)
        ).fetchone()

    if not row:
        await query.answer("Область не найдена", show_alert=True)
        return

    cities = get_cities(rid)

    keyboard = [
        [InlineKeyboardButton(name, callback_data=f"adm_city:{cid}")]
        for cid, name in cities
    ]

    keyboard += [
        [InlineKeyboardButton("➕ Добавить город", callback_data=f"adm_add_city:{rid}")],
        [InlineKeyboardButton("Изменить область", callback_data=f"adm_edit_region:{rid}")],
        [InlineKeyboardButton("Удалить область", callback_data=f"adm_delete_region:{rid}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="adm_regions")]
    ]

    await query.edit_message_text(
        f"Область: {row[0]}\nГородов: {len(cities)}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_city_screen(query, cid):
    with connect() as con:
        row = con.execute(
            "SELECT name,region_id FROM cities WHERE id=?", (cid,)
        ).fetchone()

    if not row:
        await query.answer("Город не найден", show_alert=True)
        return

    districts = get_districts(cid)

    keyboard = [
        [InlineKeyboardButton(name, callback_data=f"adm_district:{did}")]
        for did, name in districts
    ]

    keyboard += [
        [InlineKeyboardButton("➕ Добавить район", callback_data=f"adm_add_district:{cid}")],
        [InlineKeyboardButton("Изменить город", callback_data=f"adm_edit_city:{cid}")],
        [InlineKeyboardButton("Удалить город", callback_data=f"adm_delete_city:{cid}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data=f"adm_region:{row[1]}")]
    ]

    await query.edit_message_text(
        f"Город: {row[0]}\nРайонов: {len(districts)}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_district_screen(query, did):
    with connect() as con:
        row = con.execute(
            "SELECT name,city_id FROM districts WHERE id=?", (did,)
        ).fetchone()

    if not row:
        await query.answer("Район не найден", show_alert=True)
        return

    keyboard = [
        [InlineKeyboardButton("Изменить район", callback_data=f"adm_edit_district:{did}")],
        [InlineKeyboardButton("Удалить район", callback_data=f"adm_delete_district:{did}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data=f"adm_city:{row[1]}")]
    ]

    await query.edit_message_text(
        f"Район: {row[0]}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ДОБАВЛЕНИЕ ГОРОДОВ

async def admin_add_region_start(query, context):
    context.user_data["admin_action"] = "region_name"
    await query.edit_message_text("Название новой области:")


async def admin_add_city_start(query, context, rid):
    context.user_data["admin_action"] = "city_name"
    context.user_data["admin_region_id"] = rid
    await query.edit_message_text("Название нового города:")


async def admin_add_district_start(query, context, cid):
    context.user_data["admin_action"] = "district_name"
    context.user_data["admin_city_id"] = cid
    await query.edit_message_text("Название нового района:")


# ОТВЕТЫ

ANSWER_NAMES = {
    "chat": "💬 Чат",
    "forum": "👥 Форум",
    "taxi": "🚕 Такси",
    "post": "📦 Почта"
}


async def admin_answers_screen(query):
    keyboard = [
        [InlineKeyboardButton(name, callback_data=f"adm_answer:{key}")]
        for key, name in ANSWER_NAMES.items()
    ]

    keyboard.append([
        InlineKeyboardButton("⬅️ Назад", callback_data="adm_panel")
    ])

    await query.edit_message_text(
        "✏️ Выберите ответ для изменения:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_answer_edit_start(query, context, key):
    if key not in ANSWER_NAMES:
        await query.answer("Неизвестный ответ", show_alert=True)
        return

    context.user_data["admin_action"] = "answer_edit"
    context.user_data["answer_key"] = key

    await query.edit_message_text(
        f"Текущий ответ:\n{get_answer(key)}\n\n"
        "Отправьте новый текст:"
    )


# ЗАЯВКИ

async def admin_requests_screen(query):
    with connect() as con:
        rows = con.execute(
            "SELECT id,user_id,city,product,status FROM requests ORDER BY id DESC LIMIT 30"
        ).fetchall()

    keyboard = [
        [InlineKeyboardButton(
            f"#{r[0]} | {r[2] or '—'} | {r[4]}",
            callback_data=f"adm_request:{r[0]}"
        )]
        for r in rows
    ]

    keyboard.append([
        InlineKeyboardButton("⬅️ Назад", callback_data="adm_panel")
    ])

    await query.edit_message_text(
        f"📩 Заявки: {len(rows)}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_request_screen(query, rid):
    with connect() as con:
        row = con.execute(
            "SELECT user_id,region,city,district,product,option_name,price,status "
            "FROM requests WHERE id=?", (rid,)
        ).fetchone()

    if not row:
        await query.answer("Заявка не найдена", show_alert=True)
        return

    uid, region, city, district, product, option, price, status = row

    keyboard = [
        [InlineKeyboardButton("✉️ Ответить", callback_data=f"adm_reply:{uid}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="adm_requests")]
    ]

    await query.edit_message_text(
        f"Заявка #{rid}\nКлиент: {uid}\n"
        f"Область: {region}\nГород: {city}\nРайон: {district}\n"
        f"Товар: {product}\nВариант: {option}\n"
        f"Цена: {price}\nСтатус: {status}",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def admin_reply_start(query, context, uid):
    context.user_data["admin_action"] = "manual_reply"
    context.user_data["reply_user_id"] = uid
    await query.edit_message_text(
        f"Напишите сообщение для клиента {uid}:"
    )


# ПРОВЕРКА ПРАВ

async def admin_only(query):
    if not is_admin(query.from_user.id):
        await query.answer("Доступ запрещён", show_alert=True)
        return False
    return True


# КОНЕЦ ЧАСТИ 3

# ==========================================
# ЧАСТЬ 4 ИЗ 4 — ОБРАБОТЧИКИ И ЗАПУСК
# ==========================================

# START

async def start(update, context):
    save_user(update.effective_user)
    context.user_data.clear()

    await update.message.reply_text(
        "Добро пожаловать!\n\nВыберите раздел:",
        reply_markup=client_menu()
    )


async def admin_start(update, context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Доступ запрещён.")
        return

    await update.message.reply_text(
        "⚙️ Панель администратора:",
        reply_markup=admin_menu()
    )

    await update.message.reply_text(
        "Выберите управление:",
        reply_markup=admin_inline_menu()
    )


# ==========================================
# ОБРАБОТКА КНОПОК
# ==========================================

async def button_handler(update, context):
    query = update.callback_query
    data = query.data
    admin = is_admin(query.from_user.id)

    if data.startswith("adm_") and not admin:
        await query.answer("Доступ запрещён", show_alert=True)
        return

    await query.answer()

    # ГЛАВНОЕ МЕНЮ

    if data == "client_home":
        context.user_data.clear()
        await query.message.reply_text(
            "Главное меню:",
            reply_markup=client_menu()
        )
        return

    if data == "admin_home" or data == "adm_panel":
        if
