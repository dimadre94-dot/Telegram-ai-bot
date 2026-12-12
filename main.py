
import os
import logging
from collections import defaultdict

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from openai import AsyncOpenAI

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

TOKEN = os.environ["TELEGRAM_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])

client = AsyncOpenAI(
    api_key=os.environ["OPENAI_API_KEY"]
)

# Настройки бота
INSTRUCTION = (
    "Отвечай покупателям только на основании "
    "информации, предоставленной администратором. "
    "Не выдумывай цены, характеристики и условия. "
    "Если информации недостаточно, предложи "
    "уточнить ответ у администратора."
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
            "Привет! Ты администратор бота.\n\n"
            "/instruction текст — задать инструкции\n"
            "/showinstruction — посмотреть инструкции\n"
            "/on — включить ИИ\n"
            "/off — выключить ИИ\n"
            "/takeover ID — забрать диалог\n"
            "/say ID текст — ответить покупателю\n"
            "/resume ID — вернуть ИИ"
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
            "Напиши: /instruction и свои правила."
        )
        return

    INSTRUCTION = " ".join(context.args)

    await update.message.reply_text(
        "Инструкция обновлена! Теперь ИИ будет "
        "использовать твои правила."
    )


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
        await update.message.reply_text(
            "ИИ выключен. Теперь отвечаешь ты."
        )


async def takeover(update, context):
    if not is_admin(update):
        return

    try:
        chat_id = int(context.args[0])
        paused_chats.add(chat_id)

        await update.message.reply_text(
            f"Ты забрал диалог {chat_id}. "
            "ИИ больше не отвечает этому человеку.\n"
            f"Для ответа используй /say {chat_id} текст"
        )
    except (IndexError, ValueError):
        await update.message.reply_text(
            "Используй: /takeover ID"
        )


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

        await update.message.reply_text("Сообщение отправлено!")
    except (IndexError, ValueError):
        await update.message.reply_text(
            "Используй: /say ID текст ответа"
        )
    except Exception:
        await update.message.reply_text(
            "Не удалось отправить сообщение."
        )


async def resume(update, context):
    if not is_admin(update):
        return

    try:
        chat_id = int(context.args[0])
        paused_chats.discard(chat_id)
        memory[chat_id] = []

        await update.message.reply_text(
            "ИИ снова включён для этого покупателя!"
        )
    except (IndexError, ValueError):
        await update.message.reply_text(
            "Используй: /resume ID"
        )


async def handle_message(update, context):
    if not update.message or not update.message.text:
        return

    chat_id = update.effective_chat.id
    user = update.effective_user
    message = update.message.text

    if is_admin(update):
        return

    # Уведомляем администратора о сообщении
    try:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                f"Новое сообщение от покупателя\n"
                f"Имя: {user.first_name}\n"
                f"ID: {chat_id}\n"
                f"Сообщение: {message[:3000]}\n\n"
                f"Чтобы забрать диалог:\n"
                f"/takeover {chat_id}"
            )
        )
    except Exception as e:
        log.error("Admin notification error: %s", e)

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
            answer = "Не могу сейчас подготовить ответ. Уточню у администратора."

        memory[chat_id].append({
            "role": "assistant",
            "content": answer
        })

        await update.message.reply_text(answer)

    except Exception:
        log.exception("OpenAI response error")

        await update.message.reply_text(
            "Сейчас не могу ответить. "
            "Я передам вопрос администратору."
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
    app.add_handler(CommandHandler("say", say))
    app.add_handler(CommandHandler("resume", resume))

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message
        )
    )

    log.info("Бот запущен!")
    app.run_polling()


if __name__ == "__main__":
    main()
