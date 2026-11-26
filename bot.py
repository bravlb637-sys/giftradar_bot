import asyncio
import logging
import aiohttp
from bs4 import BeautifulSoup
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.enums import ParseMode

# ================= ВСТАВТЕ СВІЙ ТОКЕН НИЖЧЕ =================
BOT_TOKEN = 9085050991:AAGqoCCg4ujDAL2uXdA-ESjPDZ5Fhax86Oc

# Список популярних бюджетних колекцій (назви як у посиланнях t.me/nft/...)
COLLECTIONS = [
    "LolPop",
    "HomemadeCake",
    "SantaHat",
    "JingleBells",
]

SUBSCRIBERS = set()
logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


# ================= ПАРСЕР СТОРІНОК T.ME/NFT =================
async def fetch_nft_info(session: aiohttp.ClientSession, slug: str, number: int):
    """Перевіряє, чи існує покращений подарунок з таким номером, і дістає деталі"""
    url = f"https://t.me/nft/{slug}-{number}"
    headers = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}

    try:
        async with session.get(url, headers=headers, timeout=10) as resp:
            if resp.status != 200:
                return None
            html = await resp.text()

            # Якщо подарунок ще не випущений, на сторінці немає таблиці характеристик
            if "tgme_gift_table" not in html and "Owner" not in html:
                return None

            soup = BeautifulSoup(html, "html.parser")

            # Витягуємо дані з таблиці характеристик Telegram
            details = {}
            for row in soup.find_all("tr"):
                cols = row.find_all(["th", "td"])
                if len(cols) >= 2:
                    key = cols[0].get_text(strip=True)
                    val = cols[1].get_text(strip=True)
                    # Шукаємо посилання на власника, якщо є @username
                    link = cols[1].find("a")
                    if link and link.get("href"):
                        href = link.get("href")
                        if "t.me/" in href:
                            username = href.split("t.me/")[-1]
                            val = f"{val} (@{username})"
                    details[key] = val

            if not details:
                return None

            return {
                "name": f"{slug} #{number}",
                "url": url,
                "owner": details.get("Owner", "Прихований / Без юзернейму"),
                "model": details.get("Model", "—"),
                "backdrop": details.get("Backdrop", "—"),
                "symbol": details.get("Symbol", "—"),
            }
    except Exception:
        return None


async def find_latest_number(session: aiohttp.ClientSession, slug: str) -> int:
    """Швидкий бінарний пошук останнього випущеного номера в колекції"""
    low = 1
    high = 500000  # Верхня межа пошуку

    # Спочатку звужуємо діапазон стрибками
    step = 10000
    curr = 1
    while await fetch_nft_info(session, slug, curr) is not None:
        low = curr
        curr += step
        if curr > high:
            break
    high = curr

    # Точний бінарний пошук межі
    while low <= high:
        mid = (low + high) // 2
        info = await fetch_nft_info(session, slug, mid)
        if info is not None:
            low = mid + 1
        else:
            high = mid - 1

    return high


# ================= МОНІТОРИНГ У РЕАЛЬНОМУ ЧАСІ =================
async def monitor_gifts():
    async with aiohttp.ClientSession() as session:
        current_numbers = {}
        logging.info("Визначаю останні номери подарунків...")

        for slug in COLLECTIONS:
            latest = await find_latest_number(session, slug)
            current_numbers[slug] = latest
            logging.info(f"[{slug}] Останній випущений номер: #{latest}")

        while True:
            for slug in COLLECTIONS:
                next_num = current_numbers[slug] + 1
                info = await fetch_nft_info(session, slug, next_num)

                if info:
                    current_numbers[slug] = next_num
                    logging.info(f"ЗНАЙДЕНО НОВИЙ NFT: {info['name']}")
                    await send_alert(info)

            # Пауза 2 секунди між циклами перевірки, щоб не отримати бан за спам
            await asyncio.sleep(2)


async def send_alert(info: dict):
    """Відправка сповіщення всім підписникам"""
    if not SUBSCRIBERS:
        return

    text = (
        f"🔥 <b>Щойно оновлено до NFT!</b>\n\n"
        f"🎁 <b>Подарунок:</b> <a href='{info['url']}'>{info['name']}</a>\n"
        f"👤 <b>Власник:</b> {info['owner']}\n"
        f"🎨 <b>Модель:</b> {info['model']}\n"
        f"🖼 <b>Фон:</b> {info['backdrop']}\n"
        f"✨ <b>Візерунок:</b> {info['symbol']}"
    )

    for user_id in list(SUBSCRIBERS):
        try:
            await bot.send_message(
                chat_id=user_id,
                text=text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=False
            )
        except Exception as e:
            logging.error(f"Помилка відправки {user_id}: {e}")


# ================= КОМАНДИ БОТА =================
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    SUBSCRIBERS.add(message.from_user.id)
    tracked = ", ".join(COLLECTIONS)
    await message.answer(
        f"🟢 <b>Сканер NFT-подарунків запущено!</b>\n\n"
        f"Відстежуються колекції:\n<code>{tracked}</code>\n\n"
        f"Щойно хтось покращить один із цих подарунків, ви миттєво отримаєте повідомлення з контактом власника.",
        parse_mode=ParseMode.HTML
    )


@dp.message(Command("stop"))
async def cmd_stop(message: types.Message):
    SUBSCRIBERS.discard(message.from_user.id)
    await message.answer("🔴 Сповіщення вимкнено. Натисніть /start, щоб увімкнути знову.")


async def main():
    asyncio.create_task(monitor_gifts())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
