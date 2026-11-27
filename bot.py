import asyncio
import os
import random
import time

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    ChatJoinRequest,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

# ================= НАСТРОЙКИ =================
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_GROUP_ID = -1005606285141      # группа админов для алертов об антирейде
SUGGEST_BOT = "panchekibasbot"       # юзернейм бота-предложки (без @)

CAPTCHA_TIMEOUT = 180                # секунд на прохождение капчи (3 мин)
RAID_LIMIT = 15                      # сколько заявок подряд = рейд
RAID_WINDOW = 10                     # за сколько секунд
# =============================================

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

EMOJIS = ["🍎", "🍌", "🍇", "🍒", "🍉", "🍋", "🥝", "🍑"]

# (chat_id, user_id) -> {"answer": str, "task": asyncio.Task}
pending: dict[tuple[int, int], dict] = {}
join_timestamps: list[float] = []
raid_mode = False


def captcha_keyboard(chat_id: int, options: list[str]) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(text=em, callback_data=f"cap:{chat_id}:{em}")
        for em in options
    ]
    return InlineKeyboardMarkup(inline_keyboard=[buttons[:3], buttons[3:]])


async def expire_captcha(chat_id: int, user_id: int, msg_id: int) -> None:
    await asyncio.sleep(CAPTCHA_TIMEOUT)
    key = (chat_id, user_id)
    if key in pending:
        pending.pop(key, None)
        try:
            await bot.decline_chat_join_request(chat_id=chat_id, user_id=user_id)
        except Exception:
            pass
        try:
            await bot.edit_message_text(
                chat_id=user_id,
                message_id=msg_id,
                text="⏳ Время вышло. Проверка не пройдена — заявка аннулирована. Подайте заявку заново.",
            )
        except Exception:
            pass


@dp.chat_join_request()
async def on_join_request(event: ChatJoinRequest):
    global raid_mode

    chat_id = event.chat.id
    user_id = event.from_user.id

    # ---------- АНТИРЕЙД ----------
    now = time.time()
    join_timestamps[:] = [t for t in join_timestamps if now - t <= RAID_WINDOW]
    join_timestamps.append(now)

    if len(join_timestamps) >= RAID_LIMIT and not raid_mode:
        raid_mode = True
        try:
            await bot.send_message(
                ADMIN_GROUP_ID,
                f"🚨 <b>Тревога! Зафиксирован рейд</b> ({RAID_LIMIT}+ заявок за {RAID_WINDOW} сек).\n"
                f"КПП закрыт, автоприём на паузе. Чтобы открыть проход: /resume",
            )
        except Exception:
            pass

    if raid_mode:
        return

    # ---------- КАПЧА ----------
    options = random.sample(EMOJIS, 6)
    target = random.choice(options)

    key = (chat_id, user_id)
    if key in pending:
        pending[key]["task"].cancel()

    try:
        sent = await bot.send_message(
            chat_id=user_id,
            text=(
                f"👮‍♂️ Здравия желаю, гражданин!\n"
                f"Мне приказано провести проверку личности: вы человек или бот? "
                f"Чтобы пройти в <b>{event.chat.title}</b>, нажмите на кнопку с <b>{target}</b>.\n\n"
                f"Не задерживаем очередь — у вас {CAPTCHA_TIMEOUT // 60} мин."
            ),
            reply_markup=captcha_keyboard(chat_id, options),
        )
        task = asyncio.create_task(expire_captcha(chat_id, user_id, sent.message_id))
        pending[key] = {"answer": target, "task": task}
    except Exception as e:
        print(f"Не удалось написать пользователю {user_id}: {e}")


@dp.callback_query(F.data.startswith("cap:"))
async def on_captcha_click(callback: CallbackQuery):
    _, chat_id_str, chosen = callback.data.split(":", 2)
    chat_id = int(chat_id_str)
    user_id = callback.from_user.id
    key = (chat_id, user_id)

    data = pending.pop(key, None)
    if not data:
        await callback.answer("Проверка уже неактуальна, гражданин.", show_alert=True)
        return

    data["task"].cancel()

    if chosen == data["answer"]:
        try:
            await bot.approve_chat_join_request(chat_id=chat_id, user_id=user_id)
            await callback.message.edit_text(
                f"✅ Личность подтверждена, вопросов не имею. Проходите!\n\n"
                f"📩 Скинуть анонимный панч: @{SUGGEST_BOT}"
            )
            await callback.answer("Проходите!")
        except Exception as e:
            await callback.answer(f"Ошибка одобрения: {e}", show_alert=True)
    else:
        try:
            await bot.decline_chat_join_request(chat_id=chat_id, user_id=user_id)
        except Exception:
            pass
        await callback.message.edit_text(
            "❌ Ошибка, гражданин. Подозрение на бота — в проходе отказано. Подайте заявку повторно."
        )
        await callback.answer("Отказано!")


@dp.message(Command("resume"), F.chat.id == ADMIN_GROUP_ID)
async def cmd_resume(message: Message):
    global raid_mode
    raid_mode = False
    join_timestamps.clear()
    await message.reply("✅ Так точно! Режим тревоги снят, КПП снова открыт.")


async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    print("Дежурный КПП заступил на пост!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())