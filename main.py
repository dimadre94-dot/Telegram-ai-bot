

import os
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

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

TOKEN = os.environ["TELEGRAM_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])

INSTRUCTION = (
    "Ты помощник по продажам. Отвечай только на основании "
    "информации, предоставленной администратором. "
    "Не придумывай цены, наличие, скидки и условия. "
    "Если не знаешь ответа, скажи, что уточнишь у администратора."
)

AI_ENABLED = True
paused_chats = set()
memory = defaultdict(list)


def is_admin(update):
    return (
        update.effective_user is not None
        and update.effective_user.id == ADMIN_ID
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if is_admin(update):
        await update.message.reply_text(
            "Панель управления готова!\n\n"
            "/instruction текст — изменить правила\n"
            "/showinstruction — посмотреть правила\n"
            "/on — включить ИИ\n"
            "/off — выключить ИИ\n"
            "/takeover ID — забрать диалог\n"
            "/resume ID — вернуть ИИ\n"
            "/say ID текст — ответить покупателю"
        )
    else:
        await update.message.reply_text(
            "Здравствуйте! Чем могу вам помочь?"
        )


async def instruction(update, context):
    global INSTRUCTION

    if not is_admin(update):
        return

    if not context.args:
        await update.message.reply_text(
            "Напиши /instruction и текст своих правил."
        )
        return

    INSTRUCTION = " ".join(context.args)
    await update.message.reply_text("Инструкции обновлены!")


async def showinstruction(update, context):
    if is_admin(update):
        await update.message.reply_text(INSTRUCTION)


async def turn_on(update, context):
    global AI_ENABLED

    if is_admin(update):
        AI_ENABLED = True
        await update.message.reply_text("ИИ включён!")


async def turn_off(update, context):
    global AI_ENABLED

    if is_admin(update):
        AI_ENABLED = False
        await update.message.reply_text("ИИ выключен для всех.")


async def takeover(update, context):
    if not is_admin(update):
        return

    try:
        chat_id = int(context.args[0])
        paused_chats.add(chat_id)
        await update.message.reply_text(
            f"Ты отвечаешь покупателю {chat_id}. ИИ отключён для него."
        )
    except (IndexError, ValueError):
        await update.message.reply_text("/takeover ID")


async def resume(update, context):
    if not is_admin(update):
        return

    try:
        chat_id = int(context.args[0])
        paused_chats.discard(chat_id)
        await update.message.reply_text(
            f"ИИ снова отвечает покупателю {chat_id}."
        )
    except (IndexError, ValueError):
        await update.message.reply_text("/resume ID")


async def say(update, context):
    if not is_admin(update):
        return

    try:
        chat_id = int(context.args[0])
        answer = " ".join(context.args[1:])

        if not answer:
            raise ValueError()

        await context.bot.send_message(chat_id, answer)
        await update.message.reply_text("Сообщение отправлено!")
    except (IndexError, ValueError):
        await update.message.reply_text("/say ID текст ответа")
    except Exception:
        await update.message.reply_text(
            "Не удалось отправить сообщение. Проверь ID."
        )


async def buttons(update, context):
    query = update.callback_query

    if query.from_user.id != ADMIN_ID:
        await query.answer("Нет доступа.", show_alert=True)
        return

    action, chat_id_text = query.data.split(":")
    chat_id = int(chat_id_text)

    if action == "pause":
        paused_chats.add(chat_id)
        await query.answer("ИИ отключён для этого покупателя.")
        await query.message.reply_text(
            f"Ручной режим включён для {chat_id}. "
            "Теперь можешь отвечать на сообщения покупателей "
            "ответом на уведомления в этом чате."
        )

    elif action == "resume":
        paused_chats.discard(chat_id)
        await query.answer("ИИ снова включён.")
        await query.message.reply_text(
            f"Автоматические ответы возвращены для {chat_id}."
        )


async def handle_text(update, context):
    if not update.message or not update.message.text:
        return

    user = update.effective_user
    chat_id = update.effective_chat.id
    message = update.message.text

    # Сообщения администратора
    
    # Сообщения администратора
    if user.id == ADMIN_ID:
        reply = update.message.reply_to_message

        if not reply:
            await update.message.reply_text(
                "Чтобы ответить покупателю, нажми «Ответить» "
                "на его уведомлении."
            )
            return

        import re

        match = re.search(
            r"ID:\s*(-?\d+)",
            reply.text or ""
        )

        if not match:
            await update.message.reply_text(
                "Не удалось определить покупателя. "
                "Ответь непосредственно на уведомление."
            )
            return

        customer_id = int(match.group(1))

        try:
            await context.bot.send_message(
                chat_id=customer_id,
                text=update.message.text
            )
            await update.message.reply_text(
                "Готово! Твой ответ отправлен покупателю."
            )
        except Exception:
            log.exception("Ошибка отправки личного ответа")
            await update.message.reply_text(
                "Не удалось отправить сообщение. "
                "Проверь, не заблокировал ли покупатель бота."
            )

        return

    # Уведомляем администратора о каждом сообщении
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
        notice = await context.bot.send_message(
            ADMIN_ID,
            f"Новое сообщение от покупателя\n"
            f"Имя: {user.first_name}\n"
            f"ID: {chat_id}\n"
            f"Сообщение:\n{message}\n\n"
            f"Чтобы ответить лично, нажми кнопку ниже, "
            f"а затем ответь на это уведомление.",
            reply_markup=keyboard
        )

        context.bot_data.setdefault(
            "admin_notices", {}
        )[notice.message_id] = chat_id

    except Exception:
        log.exception("Не удалось уведомить администратора")

    # Проверяем режимы
    if not AI_ENABLED or chat_id in paused_chats:
        return

    memory[chat_id].append({
        "role": "user",
        "content": message
    })

    memory[chat_id] = memory[chat_id][-16:]

    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": INSTRUCTION
                },
                *memory[chat_id]
            ]
        )

        answer = response.choices[0].message.content

        if not answer:
            answer = "Уточню этот вопрос у администратора."

        memory[chat_id].append({
            "role": "assistant",
            "content": answer
        })

        await update.message.reply_text(answer)

    except Exception:
        log.exception("Ошибка OpenAI")
        await update.message.reply_text(
            "Уточню этот вопрос у администратора."
        )


def main():
    app = (
        Application.builder()
        .token(TOKEN)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("instruction", instruction))
    app.add_handler(CommandHandler("showinstruction", showinstruction))
    app.add_handler(CommandHandler("on", turn_on))
    app.add_handler(CommandHandler("off", turn_off))
    app.add_handler(CommandHandler("takeover", takeover))
    app.add_handler(CommandHandler("resume", resume))
    app.add_handler(CommandHandler("say", say))

    app.add_handler(CallbackQueryHandler(buttons))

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
