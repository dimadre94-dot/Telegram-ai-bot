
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

# =========================
# НАСТРОЙКИ
# =========================

TOKEN = os.environ["TELEGRAM_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
OPENAI_KEY = os.environ["OPENAI_API_KEY"]

ai = AsyncOpenAI(api_key=OPENAI_KEY)

DB = "bot_database.db"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

PAGE_SIZE = 8


# =========================
# БАЗА ДАННЫХ
# =========================

def connect():
    return sqlite3.connect(DB)


def init_db():
    with connect() as con:

        con.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            photo TEXT,
            prices TEXT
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
        CREATE TABLE IF NOT EXISTS answers (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            name TEXT
        )
        """)

        con.execute("""
        CREATE TABLE IF NOT EXISTS requests (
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
                "INSERT OR IGNORE INTO answers VALUES (?, ?)",
                (key, value)
            )


# =========================
# ПРОВЕРКА АДМИНИСТРАТОРА
# =========================

def is_admin(user_id):
    return user_id == ADMIN_ID


# =========================
# ОТВЕТЫ
# =========================

def get_answer(key):
    with connect() as con:
        row = con.execute(
            "SELECT value FROM answers WHERE key=?",
            (key,)
        ).fetchone()

    return row[0] if row else "Ответ пока не настроен."


def set_answer(key, value):
    with connect() as con:
        con.execute(
            "INSERT OR REPLACE INTO answers VALUES (?, ?)",
            (key, value)
        )


# =========================
# МЕНЮ КЛИЕНТА
# =========================

def client_menu():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("🏙 Город")],
            [KeyboardButton("👨‍💻 Связь с оператором")],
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


# =========================
# МЕНЮ АДМИНИСТРАТОРА
# =========================

def admin_menu():
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("📦 Товары")],
            [KeyboardButton("🏙 Города")],
            [KeyboardButton("✏️ Ответы")],
            [KeyboardButton("📩 Заявки")],
            [KeyboardButton("👥 Клиенты")],
            [KeyboardButton("⬅️ Назад")]
        ],
        resize_keyboard=True
    )


# =========================
# КОМАНДА START
# =========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    context.user_data.clear()

    user = update.effective_user

    if is_admin(user.id):
        await update.message.reply_text(
            "Добро пожаловать в панель администратора!",
            reply_markup=admin_menu()
        )
        return

    with connect() as con:
        con.execute(
            """
            INSERT OR REPLACE INTO customers
            VALUES (?, ?, ?)
            """,
            (
                user.id,
                user.username or "",
                user.full_name
            )
        )

    await update.message.reply_text(
        "Добро пожаловать!\n\nВыберите нужный раздел:",
        reply_markup=client_menu()
    )


# =========================
# КОМАНДА ADMIN
# =========================

async def admin_start(update, context):

    if not is_admin(update.effective_user.id):
        return

    context.user_data.clear()

    await update.message.reply_text(
        "Панель администратора:",
        reply_markup=admin_menu()
    )

# ==========================================
# ЧАСТЬ 2. ТОВАРЫ, ОБЛАСТИ, ГОРОДА И РАЙОНЫ
# ==========================================


# ==========================================
# ДОБАВЛЕНИЕ ТОВАРА
# ==========================================

async def product_start(update, context):
    if not is_admin(update.effective_user.id):
        return

    context.user_data.clear()
    context.user_data["action"] = "product_name"

    await update.message.reply_text(
        "Введите название товара:"
    )


async def product_text(update, context):
    if not is_admin(update.effective_user.id):
        return False

    action = context.user_data.get("action")
    text = update.message.text

    if action == "product_name":
        context.user_data["name"] = text
        context.user_data["action"] = "product_description"

        await update.message.reply_text(
            "Введите описание:"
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
                    json.dumps(prices, ensure_ascii=False)
                )
            )

        context.user_data.clear()

        await update.message.reply_text(
            "Товар добавлен!",
            reply_markup=admin_menu()
        )
        return True

    return False


# ==========================================
# СОХРАНЕНИЕ ФОТОГРАФИИ
# ==========================================

async def save_photo(update, context):
    if not is_admin(update.effective_user.id):
        return

    if context.user_data.get("action") != "product_photo":
        return

    if not update.message.photo:
        await update.message.reply_text(
            "Отправьте фотографию."
        )
        return

    photo = update.message.photo[-1].file_id

    context.user_data["photo"] = photo
    context.user_data["action"] = "product_prices"

    await update.message.reply_text(
        "Введите варианты и цены.\n\n"
        "Пример:\n"
        "1=550\n"
        "2=900\n"
        "3=1200"
    )


# ==========================================
# СПИСОК ТОВАРОВ АДМИНИСТРАТОРА
# ==========================================

async def products_list(update, context):
    if not is_admin(update.effective_user.id):
        return

    with connect() as con:
        rows = con.execute(
            "SELECT id, name FROM products ORDER BY id DESC"
        ).fetchall()

    if not rows:
        await update.message.reply_text(
            "Каталог пока пуст."
        )
        return

    keyboard = [
        [InlineKeyboardButton(
            name,
            callback_data=f"manage_product:{pid}"
        )]
        for pid, name in rows
    ]

    keyboard.append([
        InlineKeyboardButton(
            "⬅️ Назад",
            callback_data="admin_home"
        )
    ])

    await update.message.reply_text(
        "Выберите товар для редактирования:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def products_list_from_query(query):
    with connect() as con:
        rows = con.execute(
            "SELECT id, name FROM products ORDER BY id DESC"
        ).fetchall()

    if not rows:
        await query.message.reply_text(
            "Каталог пока пуст."
        )
        return

    keyboard = [
        [InlineKeyboardButton(
            name,
            callback_data=f"manage_product:{pid}"
        )]
        for pid, name in rows
    ]

    keyboard.append([
        InlineKeyboardButton(
            "⬅️ Назад",
            callback_data="admin_home"
        )
    ])

    await query.message.reply_text(
        "Выберите товар:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ==========================================
# РЕДАКТИРОВАНИЕ ТОВАРА
# ==========================================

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
        [InlineKeyboardButton(
            "Изменить название",
            callback_data=f"edit_name:{product_id}"
        )],
        [InlineKeyboardButton(
            "Изменить описание",
            callback_data=f"edit_description:{product_id}"
        )],
        [InlineKeyboardButton(
            "Изменить цены",
            callback_data=f"edit_prices:{product_id}"
        )],
        [InlineKeyboardButton(
            "Удалить товар",
            callback_data=f"remove_product:{product_id}"
        )],
        [InlineKeyboardButton(
            "⬅️ Назад к товарам",
            callback_data="all_products"
        )]
    ])

    await query.message.reply_text(
        f"Товар: {product[1]}\n"
        f"Описание: {product[2]}\n"
        f"Цены: {product[4]}",
        reply_markup=keyboard
    )


# ==========================================
# СПИСОК ОБЛАСТЕЙ
# ==========================================

def get_regions():
    with connect() as con:
        return [
            row[0] for row in con.execute(
                "SELECT name FROM regions ORDER BY name"
            ).fetchall()
        ]


def region_keyboard(page=0):
    regions = get_regions()

    start = page * PAGE_SIZE
    items = regions[start:start + PAGE_SIZE]

    buttons = []

    for i, name in enumerate(items):
        buttons.append([
            InlineKeyboardButton(
                name,
                callback_data=f"region:{start+i}"
            )
        ])

    navigation = []

    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data=f"regions_page:{page-1}"
            )
        )

    if start + PAGE_SIZE < len(regions):
        navigation.append(
            InlineKeyboardButton(
                "Далее ➡️",
                callback_data=f"regions_page:{page+1}"
            )
        )

    if navigation:
        buttons.append(navigation)

    buttons.append([
        InlineKeyboardButton(
            "🏠 Главное меню",
            callback_data="client_home"
        )
    ])

    return InlineKeyboardMarkup(buttons)


# ==========================================
# СПИСОК ГОРОДОВ ОБЛАСТИ
# ==========================================

def city_keyboard(region_id, page=0):
    with connect() as con:
        cities = con.execute(
            """
            SELECT id, name
            FROM cities
            WHERE region_id=?
            ORDER BY name
            """,
            (region_id,)
        ).fetchall()

    start = page * PAGE_SIZE
    items = cities[start:start + PAGE_SIZE]

    buttons = [
        [InlineKeyboardButton(
            name,
            callback_data=f"citypick:{city_id}"
        )]
        for city_id, name in items
    ]

    navigation = []

    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data=f"cities_page:{page-1}"
            )
        )

    if start + PAGE_SIZE < len(cities):
        navigation.append(
            InlineKeyboardButton(
                "Далее ➡️",
                callback_data=f"cities_page:{page+1}"
            )
        )

    if navigation:
        buttons.append(navigation)

    buttons.append([
        InlineKeyboardButton(
            "⬅️ К областям",
            callback_data="back_regions"
        )
    ])

    buttons.append([
        InlineKeyboardButton(
            "🏠 Главное меню",
            callback_data="client_home"
        )
    ])

    return InlineKeyboardMarkup(buttons)


# ==========================================
# СПИСОК РАЙОНОВ ГОРОДА
# ==========================================

def district_keyboard(city_id):
    with connect() as con:
        districts = con.execute(
            """
            SELECT id, name
            FROM districts
            WHERE city_id=?
            ORDER BY name
            """,
            (city_id,)
        ).fetchall()

    buttons = [
        [InlineKeyboardButton(
            name,
            callback_data=f"districtpick:{district_id}"
        )]
        for district_id, name in districts
    ]

    buttons.append([
        InlineKeyboardButton(
            "⬅️ К городам",
            callback_data="back_cities"
        )
    ])

    buttons.append([
        InlineKeyboardButton(
            "🏠 Главное меню",
            callback_data="client_home"
        )
    ])

    return InlineKeyboardMarkup(buttons)


# ==========================================
# ПОКАЗ ОБЛАСТЕЙ
# ==========================================

async def show_regions(update, context, page=0):
    await update.message.reply_text(
        "🇺🇦 Выберите область:",
        reply_markup=region_keyboard(page)
    )


# ==========================================
# ПОКАЗ ГОРОДОВ
# ==========================================

async def show_cities(query, context, page=0):
    region_id = context.user_data.get("region_id")
    region_name = context.user_data.get("region_name")

    if region_id is None:
        await query.message.reply_text(
            "Сначала выберите область."
        )
        return

    await query.edit_message_text(
        f"Область: {region_name}\n\n"
        "Выберите город:",
        reply_markup=city_keyboard(region_id, page)
    )


# ==========================================
# ПОКАЗ РАЙОНОВ
# ==========================================

async def show_districts(query, context, city_id):
    with connect() as con:
        city = con.execute(
            """
            SELECT cities.name, regions.name, regions.id
            FROM cities
            JOIN regions ON cities.region_id=regions.id
            WHERE cities.id=?
            """,
            (city_id,)
        ).fetchone()

    if not city:
        await query.message.reply_text(
            "Город не найден."
        )
        return

    context.user_data["city_id"] = city_id
    context.user_data["city"] = city[0]
    context.user_data["region_name"] = city[1]

    with connect() as con:
        districts = con.execute(
            "SELECT id FROM districts WHERE city_id=?",
            (city_id,)
        ).fetchall()

    if not districts:
        await query.message.reply_text(
            "Для этого города районы ещё не добавлены."
        )
        return

    await query.edit_message_text(
        f"Область: {city[1]}\n"
        f"Город: {city[0]}\n\n"
        "Выберите район:",
        reply_markup=district_keyboard(city_id)
    )


# ==========================================
# ДОБАВЛЕНИЕ ОБЛАСТИ АДМИНИСТРАТОРОМ
# ==========================================

async def add_region(update, context):
    if not is_admin(update.effective_user.id):
        return

    name = update.message.text.replace(
        "/addregion", "", 1
    ).strip()

    if not name:
        await update.message.reply_text(
            "Использование:\n/addregion Название области"
        )
        return

    with connect() as con:
        con.execute(
            "INSERT OR IGNORE INTO regions(name) VALUES (?)",
            (name,)
        )

    await update.message.reply_text(
        f"Область добавлена: {name}"
    )


# ==========================================
# ДОБАВЛЕНИЕ ГОРОДА АДМИНИСТРАТОРОМ
# ==========================================

async def add_city(update, context):
    if not is_admin(update.effective_user.id):
        return

    value = update.message.text.replace(
        "/addcity", "", 1
    ).strip()

    try:
        region_name, city_name = [
            part.strip() for part in value.split("|", 1)
        ]

        if not region_name or not city_name:
            raise ValueError

    except ValueError:
        await update.message.reply_text(
            "Формат:\n"
            "/addcity Область|Город"
        )
        return

    with connect() as con:
        region = con.execute(
            "SELECT id FROM regions WHERE name=?",
            (region_name,)
        ).fetchone()

        if not region:
            await update.message.reply_text(
                "Сначала добавьте область:\n"
                f"/addregion {region_name}"
            )
            return

        con.execute(
            """
            INSERT INTO cities(region_id, name)
            VALUES (?, ?)
            """,
            (region[0], city_name)
        )

    await update.message.reply_text(
        f"Город добавлен: {city_name}"
    )


# ==========================================
# ДОБАВЛЕНИЕ РАЙОНА АДМИНИСТРАТОРОМ
# ==========================================

async def add_district(update, context):
    if not is_admin(update.effective_user.id):
        return

    value = update.message.text.replace(
        "/adddistrict", "", 1
    ).strip()

    try:
        city_name, district_name = [
            part.strip() for part in value.split("|", 1)
        ]

        if not city_name or not district_name:
            raise ValueError

    except ValueError:
        await update.message.reply_text(
            "Формат:\n"
            "/adddistrict Город|Район"
        )
        return

    with connect() as con:
        city = con.execute(
            "SELECT id FROM cities WHERE name=?",
            (city_name,)
        ).fetchone()

        if not city:
            await update.message.reply_text(
                "Город не найден."
            )
            return

        con.execute(
            """
            INSERT INTO districts(city_id, name)
            VALUES (?, ?)
            """,
            (city[0], district_name)
        )

    await update.message.reply_text(
        f"Район добавлен: {district_name}"
    )

# ==========================================
# ЧАСТЬ 3. КАТАЛОГ И ТЕСТОВЫЕ ЗАЯВКИ
# ==========================================

# ПОКАЗ КАТАЛОГА

async def show_products(update, context):
    with connect() as con:
        products = con.execute(
            """
            SELECT id, name
            FROM products
            ORDER BY id DESC
            """
        ).fetchall()

    if not products:
        await update.message.reply_text(
            "Каталог пока пуст.\n"
            "Администратор ещё не добавил товары."
        )
        return

    keyboard = []

    for product_id, name in products:
        keyboard.append([
            InlineKeyboardButton(
                name,
                callback_data=f"product:{product_id}"
            )
        ])

    keyboard.append([
        InlineKeyboardButton(
            "⬅️ Главное меню",
            callback_data="client_home"
        )
    ])

    await update.message.reply_text(
        "📦 Каталог демонстрационных товаров:\n\n"
        "Выберите позицию:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# ПОКАЗ ВЫБРАННОГО ТОВАРА

async def select_product(query, context, product_id):

    with connect() as con:
        product = con.execute(
            """
            SELECT id, name, description, photo, prices
            FROM products
            WHERE id=?
            """,
            (product_id,)
        ).fetchone()

    if not product:
        await query.message.reply_text(
            "Товар не найден."
        )
        return

    context.user_data["product_id"] = product[0]
    context.user_data["product"] = product[1]

    prices = json.loads(product[4] or "{}")

    keyboard = []

    for weight, price in prices.items():
        keyboard.append([
            InlineKeyboardButton(
                f"{weight} — {price} грн",
                callback_data=f"weight:{weight}"
            )
        ])

    keyboard.append([
        InlineKeyboardButton(
            "⬅️ Назад к каталогу",
            callback_data="back_products"
        )
    ])

    description = (
        f"📦 {product[1]}\n\n"
        f"{product[2] or 'Описание отсутствует'}\n\n"
        "Выберите демонстрационный вариант:"
    )

    markup = InlineKeyboardMarkup(keyboard)

    if product[3]:
        await query.message.reply_photo(
            photo=product[3],
            caption=description,
            reply_markup=markup
        )
    else:
        await query.message.reply_text(
            description,
            reply_markup=markup
        )


# ВЫБОР ВАРИАНТА

async def select_weight(query, context, weight):

    product_id = context.user_data.get("product_id")

    if not product_id:
        await query.message.reply_text(
            "Сначала выберите товар."
        )
        return

    with connect() as con:
        product = con.execute(
            """
            SELECT name, prices
            FROM products
            WHERE id=?
            """,
            (product_id,)
        ).fetchone()

    if not product:
        await query.message.reply_text(
            "Товар не найден."
        )
        return

    prices = json.loads(product[1] or "{}")

    if weight not in prices:
        await query.message.reply_text(
            "Вариант больше недоступен."
        )
        return

    context.user_data["weight"] = weight
    context.user_data["price"] = prices[weight]

    city = context.user_data.get("city", "Не выбран")
    district = context.user_data.get("district", "Не выбран")

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📋 Подтвердить тестовую заявку",
                callback_data="confirm_demo"
            )
        ],
        [
            InlineKeyboardButton(
                "⬅️ Назад",
                callback_data=f"product:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                "🏠 Главное меню",
                callback_data="client_home"
            )
        ]
    ])

    await query.message.reply_text(
        "Ваш выбор:\n\n"
        f"Область: {context.user_data.get('region_name', '')}\n"
        f"Город: {city}\n"
        f"Район: {district}\n"
        f"Товар: {product[0]}\n"
        f"Вариант: {weight}\n"
        f"Демонстрационная цена: {prices[weight]} грн\n\n"
        "Это тестовая заявка. Оплата и доставка "
        "не производятся.",
        reply_markup=keyboard
    )


# ПОДТВЕРЖДЕНИЕ ТЕСТОВОЙ ЗАЯВКИ

async def confirm_demo(query, context):

    user = query.from_user
    data = context.user_data

    if not data.get("product_id"):
        await query.message.reply_text(
            "Выберите товар заново."
        )
        return

    with connect() as con:
        cursor = con.execute(
            """
            INSERT INTO requests
            (user_id, city, district, product)
            VALUES (?, ?, ?, ?)
            """,
            (
                user.id,
                data.get("city", ""),
                data.get("district", ""),
                (
                    f"{data.get('product', '')} / "
                    f"{data.get('weight', '')} / "
                    f"{data.get('price', '')} грн"
                )
            )
        )

        request_id = cursor.lastrowid

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✉️ Ответить клиенту",
                callback_data=f"reply:{user.id}"
            )
        ]
    ])

    await context.bot.send_message(
        ADMIN_ID,
        f"🧪 Новая тестовая заявка №{request_id}\n\n"
        f"Клиент: {user.full_name}\n"
        f"ID: {user.id}\n"
        f"Область: {data.get('region_name', '')}\n"
        f"Город: {data.get('city', '')}\n"
        f"Район: {data.get('district', '')}\n"
        f"Товар: {data.get('product', '')}\n"
        f"Вариант: {data.get('weight', '')}\n"
        f"Цена: {data.get('price', '')} грн\n\n"
        "Статус: демонстрационная заявка.",
        reply_markup=keyboard
    )

    await query.message.reply_text(
        "✅ Тестовая заявка сохранена!\n"
        "Администратор получил уведомление.",
        reply_markup=client_menu()
    )

    context.user_data.clear()


# ВОЗВРАТ К КАТАЛОГУ

async def back_to_products(query, context):
    with connect() as con:
        products = con.execute(
            "SELECT id, name FROM products ORDER BY id DESC"
        ).fetchall()

    if not products:
        await query.message.reply_text(
            "Каталог пуст."
        )
        return

    keyboard = [
        [
            InlineKeyboardButton(
                name,
                callback_data=f"product:{product_id}"
            )
        ]
        for product_id, name in products
    ]

    keyboard.append([
        InlineKeyboardButton(
            "🏠 Главное меню",
            callback_data="client_home"
        )
    ])

    await query.message.reply_text(
        "Выберите товар:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

# ==========================================
# ЧАСТЬ 4. КНОПКИ, АДМИН-ПАНЕЛЬ И ЗАПУСК
# ==========================================


# ==========================================
# ОБЩАЯ ОБРАБОТКА КНОПОК
# ==========================================

async def button_handler(update, context):
    query = update.callback_query
    data = query.data

    await query.answer()

    user_id = query.from_user.id
    admin = is_admin(user_id)

    # ГЛАВНОЕ МЕНЮ

    if data == "client_home":
        context.user_data.clear()
        await query.message.reply_text(
            "Главное меню:",
            reply_markup=client_menu()
        )
        return

    
    if data == "admin_home":
        if not admin:
            return

        context.user_data.clear()
        await query.message.reply_text(
            "Панель администратора:",
            reply_markup=admin_menu()
        )
        return

    # ОБЛАСТИ

    if data.startswith("regions_page:"):
        page = int(data.split(":")[1])

        await query.edit_message_text(
            "🇺🇦 Выберите область:",
            reply_markup=region_keyboard(page)
        )
        return

# ==========================================
# ЗАПУСК TELEGRAM BOT
# ==========================================

def main():
    init_db()

    app = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_start))

    logger.info("BOT STARTED SUCCESSFULLY")

    app.run_polling()


if __name__ == "__main__":
    main()
