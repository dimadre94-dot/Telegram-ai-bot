
import os
import sqlite3
import logging

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)

# =============== SETTINGS ===============

TOKEN = os.environ["TELEGRAM_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
DB = "shop.db"

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)


# =============== DATABASE ===============

def db():
    return sqlite3.connect(DB)


def init_db():
    with db() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            price REAL NOT NULL,
            photo TEXT
        )
        """)
        con.execute("""
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            product TEXT,
            quantity INTEGER,
            price REAL,
            city TEXT,
            address TEXT,
            payment TEXT,
            status TEXT DEFAULT 'Новый'
        )
        """)


def is_admin(user_id):
    return user_id == ADMIN_ID


# =============== KEYBOARDS ===============

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛍 Каталог товаров", callback_data="catalog")],
        [InlineKeyboardButton("ℹ️ Информация", callback_data="info")]
    ])


def admin_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📦 Товары", callback_data="products_admin")],
        [InlineKeyboardButton("➕ Добавить товар", callback_data="add_product")],
        [InlineKeyboardButton("📩 Заказы", callback_data="orders_admin")]
    ])


def back_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад", callback_data="catalog")]
    ])


# =============== START ===============

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "Добро пожаловать!\nВыберите нужный раздел:",
        reply_markup=main_menu()
    )


async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("Доступ запрещён.")
        return

    context.user_data.clear()
    await update.message.reply_text(
        "⚙️ Панель администратора",
        reply_markup=admin_menu()
    )


# =============== CATALOG ===============

async def show_catalog(message):
    with db() as con:
        products = con.execute(
            "SELECT id,name,price FROM products ORDER BY id DESC"
        ).fetchall()

    if not products:
        await message.reply_text("Каталог пока пуст.")
        return

    buttons = [
        [InlineKeyboardButton(
            f"{name} — {price:.2f}",
            callback_data=f"product:{pid}"
        )]
        for pid, name, price in products
    ]

    await message.reply_text(
        "🛍 Выберите товар:",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


async def show_product(query, pid):
    with db() as con:
        p = con.execute(
            "SELECT name,description,price,photo FROM products WHERE id=?",
            (pid,)
        ).fetchone()

    if not p:
        await query.message.reply_text("Товар не найден.")
        return

    name, description, price, photo = p

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "🛒 Выбрать товар",
            callback_data=f"choose:{pid}"
        )],
        [InlineKeyboardButton("⬅️ Каталог", callback_data="catalog")]
    ])

    caption = (
        f"📦 {name}\n\n"
        f"{description or ''}\n\n"
        f"Цена: {price:.2f}"
    )

    if photo:
        await query.message.reply_photo(
            photo=photo,
            caption=caption,
            reply_markup=keyboard
        )
    else:
        await query.message.reply_text(
            caption,
            reply_markup=keyboard
        )


# =============== BUTTON HANDLER ===============

async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    uid = q.from_user.id

    if data.startswith(("products_admin", "add_product",
                        "orders_admin", "del_product:", "reply:")):
        if not is_admin(uid):
            return

    if data == "catalog":
        await show_catalog(q.message)
        return

    if data == "info":
        await q.message.reply_text(
            "Для вопросов и помощи напишите администратору."
        )
        return

    if data == "products_admin":
        with db() as con:
            rows = con.execute(
                "SELECT id,name,price FROM products"
            ).fetchall()

        buttons_list = [
            [InlineKeyboardButton(
                f"❌ {name} ({price:.2f})",
                callback_data=f"del_product:{pid}"
            )]
            for pid, name, price in rows
        ]

        buttons_list.append([
            InlineKeyboardButton("⬅️ Назад", callback_data="admin_back")
        ])

        await q.message.reply_text(
            "Товары. Нажмите на товар, чтобы удалить:",
            reply_markup=InlineKeyboardMarkup(buttons_list)
        )
        return

    if data == "admin_back":
        await q.message.reply_text(
            "Панель администратора:",
            reply_markup=admin_menu()
        )
        return

    if data.startswith("del_product:"):
        pid = int(data.split(":")[1])
        with db() as con:
            con.execute("DELETE FROM products WHERE id=?", (pid,))

        await q.message.reply_text("Товар удалён.")
        return

    if data == "add_product":
        context.user_data["action"] = "name"
        await q.message.reply_text("Введите название товара:")
        return

    if data == "orders_admin":
        with db() as con:
            rows = con.execute(
                "SELECT id,product,status FROM orders ORDER BY id DESC LIMIT 20"
            ).fetchall()

        if not rows:
            await q.message.reply_text("Заказов пока нет.")
            return

        for oid, product, status in rows:
            await q.message.reply_text(
                f"Заказ #{oid}\n{product}\nСтатус: {status}",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        "✉️ Ответить",
                        callback_data=f"reply:{oid}"
                    )
                ]])
            )
        return

    if data.startswith("reply:"):
        oid = int(data.split(":")[1])
        with db() as con:
            row = con.execute(
                "SELECT user_id FROM orders WHERE id=?", (oid,)
            ).fetchone()

        if not row:
            await q.message.reply_text("Заказ не найден.")
            return

        context.user_data["action"] = "reply"
        context.user_data["reply_uid"] = row[0]
        await q.message.reply_text("Напишите ответ клиенту:")
        return

    if data.startswith("product:"):
        await show_product(q, int(data.split(":")[1]))
        return

    if data.startswith("choose:"):
        pid = int(data.split(":")[1])

        with db() as con:
            p = con.execute(
                "SELECT name,price FROM products WHERE id=?", (pid,)
            ).fetchone()

        if not p:
            await q.message.reply_text("Товар не найден.")
            return

        context.user_data["pid"] = pid
        context.user_data["product"] = p[0]
        context.user_data["price"] = p[1]

        keyboard = [
            [InlineKeyboardButton(
                str(n), callback_data=f"quantity:{n}"
            ) for n in (1, 2, 3, 4, 5)]
        ]

        await q.message.reply_text(
            "Выберите количество:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return

    if data.startswith("quantity:"):
        qty = int(data.split(":")[1])

        if qty < 1 or qty > 5:
            return

        context.user_data["quantity"] = qty
        context.user_data["action"] = "city"

        await q.message.reply_text("Введите город доставки:")
        return

    if data.startswith("payment:"):
        payment = data.split(":")[1]

        if payment not in ("transfer", "delivery"):
            return

        product = context.user_data.get("product")
        price = context.user_data.get("price")
        qty = context.user_data.get("quantity")
        city = context.user_data.get("city")
        address = context.user_data.get("address")

        if not all((product, price, qty, city, address)):
            await q.message.reply_text("Заказ заполнен не полностью.")
            return

        total = price * qty

        with db() as con:
            cur = con.execute("""
                INSERT INTO orders(
                    user_id,product,quantity,price,city,address,payment
                ) VALUES(?,?,?,?,?,?,?)
            """, (
                uid, product, qty, total, city, address, payment
            ))
            oid = cur.lastrowid

        payment_name = (
            "Банковский перевод" if payment == "transfer"
            else "Оплата при получении"
        )

        await context.bot.send_message(
            ADMIN_ID,
            f"📩 НОВЫЙ ЗАКАЗ #{oid}\n\n"
            f"Клиент: {uid}\n"
            f"Товар: {product}\n"
            f"Количество: {qty}\n"
            f"Сумма: {total:.2f}\n"
            f"Город: {city}\n"
            f"Адрес: {address}\n"
            f"Оплата: {payment_name}",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    "✉️ Ответить клиенту",
                    callback_data=f"reply:{oid}"
                )
            ]])
        )

        await q.message.reply_text(
            f"✅ Заказ #{oid} оформлен!\n\n"
            f"Товар: {product}\n"
            f"Количество: {qty}\n"
            f"Сумма: {total:.2f}\n"
            f"Город: {city}\n"
            f"Адрес: {address}\n"
            f"Оплата: {payment_name}\n\n"
            "Ожидайте ответа администратора."
        )

        context.user_data.clear()
        return


# =============== TEXT HANDLER ===============

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    text = update.message.text
    action = context.user_data.get("action")

    if is_admin(uid):

        if action == "reply":
            target = context.user_data["reply_uid"]

            try:
                await context.bot.send_message(
                    target, f"Сообщение администратора:\n\n{text}"
                )
                await update.message.reply_text("Ответ отправлен.")
            except Exception:
                await update.message.reply_text(
                    "Не удалось отправить сообщение."
                )

            context.user_data.clear()
            return

        if action == "name":
            context.user_data["new_name"] = text
            context.user_data["action"] = "description"
            await update.message.reply_text("Введите описание товара:")
            return

        if action == "description":
            context.user_data["new_description"] = text
            context.user_data["action"] = "price"
            await update.message.reply_text("Введите цену числом:")
            return

        if action == "price":
            try:
                price = float(text.replace(",", "."))
                if price <= 0:
                    raise ValueError
            except ValueError:
                await update.message.reply_text("Введите правильную цену.")
                return

            context.user_data["new_price"] = price
            context.user_data["action"] = "photo"

            await update.message.reply_text(
                "Отправьте фотографию товара.\n"
                "Или напишите ПРОПУСТИТЬ."
            )
            return

    if action == "photo" and is_admin(uid):
        if text.upper() == "ПРОПУСТИТЬ":
            with db() as con:
                con.execute("""
                    INSERT INTO products(name,description,price)
                    VALUES(?,?,?)
                """, (
                    context.user_data["new_name"],
                    context.user_data["new_description"],
                    context.user_data["new_price"]
                ))

            context.user_data.clear()
            await update.message.reply_text("✅ Товар добавлен.")
        else:
            await update.message.reply_text(
                "Отправьте фото или напишите ПРОПУСТИТЬ."
            )
        return

    if action == "city":
        context.user_data["city"] = text
        context.user_data["action"] = "address"
        await update.message.reply_text("Введите адрес доставки:")
        return

    if action == "address":
        context.user_data["address"] = text
        context.user_data["action"] = None

        await update.message.reply_text(
            "Выберите способ оплаты:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(
                    "💳 Банковский перевод",
                    callback_data="payment:transfer"
                )],
                [InlineKeyboardButton(
                    "📦 Оплата при получении",
                    callback_data="payment:delivery"
                )]
            ])
        )
        return

    await update.message.reply_text(
        "Выберите раздел меню:",
        reply_markup=main_menu()
    )


# =============== PHOTO HANDLER ===============

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return

    if context.user_data.get("action") != "photo":
        return

    photo = update.message.photo[-1].file_id

    with db() as con:
        con.execute("""
            INSERT INTO products(name,description,price,photo)
            VALUES(?,?,?,?)
        """, (
            context.user_data["new_name"],
            context.user_data["new_description"],
            context.user_data["new_price"],
            photo
        ))

    context.user_data.clear()
    await update.message.reply_text("✅ Товар с фотографией добавлен!")


# =============== ERROR HANDLER ===============

async def error_handler(update, context):
    log.exception("Bot error", exc_info=context.error)


# =============== RUN ===============

def main():
    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))

    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler)
    )

    app.add_error_handler(error_handler)

    log.info("BOT STARTED")
    app.run_polling()


if __name__ == "__main__":
    main()
