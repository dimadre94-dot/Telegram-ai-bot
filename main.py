
import os
import re
import logging
from collections import defaultdict

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)
from openai import AsyncOpenAI

# ---------------- SETTINGS ----------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

log = logging.getLogger(__name__)

TOKEN = os.environ["TELEGRAM_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

client = AsyncOpenAI(
    api_key=os.environ["OPENAI_API_KEY"]
)

INSTRUCTION = """
Ты помощник по продажам.
Отвечай коротко, обычно 1-3 предложения.
Отвечай только на вопрос покупателя.
Используй только информацию администратора.
Не выдумывай цены, скидки, наличие и условия.
Не добавляй ненужные подробности.
Если не знаешь ответа, напиши:
«Уточню этот вопрос у администратора».
Будь вежливым и естественным.
"""

AI_ENABLED = True

# ---------------- MEMORY ----------------

memory = defaultdict(list)

# Покупатели, которым отвечает администратор
paused_chats = set()

# Последнее сообщение покупателя
last_customer_message = {}

# Сообщения, ожидающие ответа после возврата ИИ
pending_ai = set()


def is_admin(update):
    return (
        update.effective_user is not None
        and update.effective_user.id == ADMIN_ID
    )


# ---------------- AI RESPONSE ----------------

async def generate_answer(chat_id):
    history = memory[chat_id]

    response = await client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {
                "role": "system",
                "content": INSTRUCTION
            },
            *history[-16:]
        ],
        temperature=0.4,
        max_tokens=250
    )

    answer = response.choices[0].message.content

    if not answer:
        answer = "Уточню этот вопрос у администратора."

    memory[chat_id].append({
        "role": "assistant",
        "content": answer
    })

    memory[chat_id] = memory[chat_id][-20:]

    return answer


# ---------------- START ----------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if is_admin(update):
        await update.message.reply_text(
            "Панель управления ботом\n\n"
            "/on - включить ИИ\n"
            "/off - выключить ИИ\n"
            "/instruction текст - изменить инструкции\n"
            "/showinstruction - посмотреть инструкции\n"
            "/takeover ID - отвечать самому\n"
            "/resume ID - вернуть ИИ\n"
            "/say ID текст - отправить сообщение покупателю\n\n"
            "Чтобы ответить лично, также можно "
            "нажать Ответить на уведомление покупателя."
        )
    else:
        await update.message.reply_text(
            "Здравствуйте! Чем могу вам помочь?"
        )


# ---------------- INSTRUCTIONS ----------------

async def instruction(update, context):
    global INSTRUCTION

    if not is_admin(update):
        return

    if not context.args:
        await update.message.reply_text(
            "Напиши /instruction и текст новых правил."
        )
        return

    INSTRUCTION = " ".join(context.args)

    await update.message.reply_text(
        "Инструкции успешно изменены!"
    )


async def showinstruction(update, context):
    if is_admin(update):
        await update.message.reply_text(INSTRUCTION)


# ---------------- GLOBAL AI ----------------

async def turn_on(update, context):
    global AI_ENABLED

    if not is_admin(update):
        return

    AI_ENABLED = True

    await update.message.reply_text(
        "Автоматические ответы включены!"
    )


async def turn_off(update, context):
    global AI_ENABLED

    if not is_admin(update):
        return

    AI_ENABLED = False

    await update.message.reply_text(
        "ИИ выключен для всех покупателей."
    )


# ---------------- MANUAL MODE ----------------

async def takeover(update, context):
    if not is_admin(update):
        return

    try:
        chat_id = int(context.args[0])

        paused_chats.add(chat_id)

        await update.message.reply_text(
            f"Ты отвечаешь покупателю {chat_id}.\n"
            "ИИ отключён для этого покупателя."
        )

    except (IndexError, ValueError):
        await update.message.reply_text(
            "Используй: /takeover ID"
        )


async def resume(update, context):
    if not is_admin(update):
        return

    try:
        chat_id = int(context.args[0])

        await resume_customer(chat_id, context)

        await update.message.reply_text(
            "Готово! Проверка последнего сообщения выполнена."
        )

    except (IndexError, ValueError):
        await update.message.reply_text(
            "Используй: /resume ID"
        )


async def resume_customer(chat_id, context):
    paused_chats.discard(chat_id)

    if not AI_ENABLED:
        await context.bot.send_message(
            ADMIN_ID,
            "Общий ИИ сейчас выключен. Сначала используй /on."
        )
        return

    # Отвечаем только если покупатель писал
    # во время ручного режима.
    if chat_id not in pending_ai:
        await context.bot.send_message(
            ADMIN_ID,
            f"ИИ возвращён для {chat_id}. "
            "Новых сообщений во время ручного режима не было."
        )
        return

    pending_ai.discard(chat_id)

    try:
        answer = await generate_answer(chat_id)

        await context.bot.send_message(
            chat_id=chat_id,
            text=answer
        )

        await context.bot.send_message(
            ADMIN_ID,
            f"ИИ ответил покупателю {chat_id}:\n{answer}"
        )

    except Exception:
        log.exception("Ошибка ответа после возврата ИИ")

        await context.bot.send_message(
            ADMIN_ID,
            "Не удалось сгенерировать ответ. "
            "Проверь баланс OpenAI и Deploy Logs."
        )


# ---------------- SEND MANUAL MESSAGE ----------------

async def say(update, context):
    if not is_admin(update):
        return

    try:
        chat_id = int(context.args[0])
        answer = " ".join(context.args[1:])

        if not answer:
            raise ValueError()

        await context.bot.send_message(
            chat_id=chat_id,
            text=answer
        )

        memory[chat_id].append({
            "role": "assistant",
            "content": answer
        })

        memory[chat_id] = memory[chat_id][-20:]

        await update.message.reply_text(
            "Твоё сообщение отправлено покупателю!"
        )

    except (IndexError, ValueError):
        await update.message.reply_text(
            "Используй: /say ID текст"
        )

    except Exception:
        log.exception("Ошибка отправки сообщения")

        await update.message.reply_text(
            "Не удалось отправить сообщение."
        )


# ---------------- BUTTONS ----------------

async def buttons(update, context):
    query = update.callback_query

    if query.from_user.id != ADMIN_ID:
        await query.answer(
            "Нет доступа.",
            show_alert=True
        )
        return

    try:
        action, chat_id_text = query.data.split(":")
        chat_id = int(chat_id_text)

        if action == "pause":
            paused_chats.add(chat_id)

            await query.answer(
                "Теперь отвечаешь ты!"
            )

            await query.message.reply_text(
                f"Ручной режим включён для {chat_id}.\n"
                "Чтобы отправить ответ, нажми "
                "«Ответить» на уведомление покупателя."
            )

        elif action == "resume":
            await query.answer(
                "Возвращаю ИИ..."
            )

            await resume_customer(
                chat_id,
                context
            )

    except Exception:
        log.exception("Ошибка обработки кнопки")

        await query.answer(
            "Не удалось выполнить действие.",
            show_alert=True
        )


# ---------------- MESSAGES ----------------

async def handle_text(update, context):
    if not update.message or not update.message.text:
        return

    user = update.effective_user
    chat_id = update.effective_chat.id
    message = update.message.text

    # ADMIN MESSAGE
    if user.id == ADMIN_ID:

        reply = update.message.reply_to_message

        if reply:
            match = re.search(
                r"ID:\s*(-?\d+)",
                reply.text or ""
            )

            if not match:
                await update.message.reply_text(
                    "Не найден ID покупателя. "
                    "Ответь на уведомление с его сообщением."
                )
                return

            customer_id = int(match.group(1))

            try:
                await context.bot.send_message(
                    chat_id=customer_id,
                    text=message
                )

                memory[customer_id].append({
                    "role": "assistant",
                    "content": message
                })

                memory[customer_id] = memory[customer_id][-20:]

                await update.message.reply_text(
                    "Твой ответ отправлен покупателю!"
                )

            except Exception:
                log.exception("Ошибка личного ответа")

                await update.message.reply_text(
                    "Не удалось отправить сообщение покупателю."
                )

        else:
            await update.message.reply_text(
                "Чтобы ответить покупателю, используй "
                "функцию «Ответить» на его уведомление."
            )

        return

    # SAVE CUSTOMER MESSAGE
    last_customer_message[chat_id] = message

    memory[chat_id].append({
        "role": "user",
        "content": message
    })

    memory[chat_id] = memory[chat_id][-20:]

    # NOTIFY ADMIN
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "Отвечать самому",
                callback_data=f"pause:{chat_id}"
            ),
            InlineKeyboardButton(
                "Вернуть ИИ",
                callback_data=f"resume:{chat_id}"
            )
        ]
    ])

    try:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                f"Новое сообщение от покупателя\n"
                f"Имя: {user.first_name}\n"
                f"ID: {chat_id}\n"
                f"Сообщение:\n{message}"
            ),
            reply_markup=keyboard
        )

    except Exception:
        log.exception("Ошибка уведомления администратора")

    # MANUAL MODE
    if chat_id in paused_chats:
        pending_ai.add(chat_id)
        return

    # GLOBAL AI OFF
    if not AI_ENABLED:
        return

    # AUTOMATIC AI RESPONSE
    try:
        answer = await generate_answer(chat_id)

        await update.message.reply_text(answer)

    except Exception:
        log.exception("OpenAI error")

        await update.message.reply_text(
            "Уточню этот вопрос у администратора."
        )


# ---------------- MAIN ----------------

def main():
    app = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("instruction", instruction)
    )

    app.add_handler(
        CommandHandler("showinstruction", showinstruction)
    )

    app.add_handler(
        CommandHandler("on", turn_on)
    )

    app.add_handler(
        CommandHandler("off", turn_off)
    )

    app.add_handler(
        CommandHandler("takeover", takeover)
    )

    app.add_handler(
        CommandHandler("resume", resume)
    )

    app.add_handler(
        CommandHandler("say", say)
    )

    app.add_handler(
        CallbackQueryHandler(buttons)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_text
        )
    )

    log.info("Бот запущен!")

    app.run_polling()


if __name__ == "__main__":
    main()
