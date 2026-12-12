import os
from collections import defaultdict

from telegram import Update
from telegram.ext import (
    Application,
    MessageHandler,
    ContextTypes,
    filters,
)
from openai import AsyncOpenAI

client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])

memory = defaultdict(list)

async def reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    message = update.message.text

    await context.bot.send_chat_action(
        chat_id=chat_id,
        action="typing"
    )

    memory[chat_id].append({
        "role": "user",
        "content": message
    })

    memory[chat_id] = memory[chat_id][-20:]

    try:
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Ты дружелюбный собеседник. "
                        "Общайся естественно, как человек. "
                        "Отвечай на языке пользователя. "
                        "Поддерживай контекст разговора."
                    )
                },
                *memory[chat_id]
            ]
        )

        answer = response.choices[0].message.content
        memory[chat_id].append({
            "role": "assistant",
            "content": answer
        })

        await update.message.reply_text(answer)

    except Exception as e:
        print("Ошибка:", e)
        await update.message.reply_text(
            "Извини, сейчас не могу ответить. Попробуй немного позже."
        )

def main():
    app = (
        Application.builder()
        .token(os.environ["TELEGRAM_TOKEN"])
        .build()
    )

    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, reply)
    )

    print("Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()
