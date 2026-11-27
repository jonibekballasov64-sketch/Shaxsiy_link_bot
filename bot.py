import asyncio
import os
import html as html_lib
import re

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
CHANNEL_ID = os.getenv("CHANNEL_ID")  # masalan -1001234567890 yoki @kanal_username

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def parse_names(text: str):
    parts = text.split("✳️")
    blocks = []
    for part in parts:
        cleaned = part.strip()
        if cleaned:
            blocks.append(cleaned)
    return blocks


def parse_links(text: str):
    links = [line.strip() for line in text.split("\n") if line.strip()]
    return links


class NewPost(StatesGroup):
    waiting_names = State()
    waiting_links = State()


class FilterPost(StatesGroup):
    waiting_post = State()


TAG_STRIP_PATTERN = re.compile(r"<[^>]+>")
LEADING_NOISE_PATTERN = re.compile(r"^[^A-Za-z]+")
GRADE_PATTERN = re.compile(r"(A\+|A|B\+|B|C\+|C|D\+|D)(?![A-Za-z])", re.IGNORECASE)
KEEP_GRADES = {"A", "A+"}


def detect_grade(block_html: str):
    """Blok ichidan bahoni topadi — oldida havola (<a>...</a>), emoji yoki

    boshqa belgilar bo'lsa ham e'tiborga olmaydi (ularni avval olib tashlaydi).
    """
    plain = TAG_STRIP_PATTERN.sub("", block_html)
    plain = LEADING_NOISE_PATTERN.sub("", plain)
    match = GRADE_PATTERN.match(plain)
    return match.group(1).upper() if match else None


def filter_post_by_grade(text: str):
    """Postni A+/A/B+... baholariga qarab filtrlaydi.

    Har bir QATOR alohida yozuv deb hisoblanadi (postda har bir o'quvchi
    bitta qatorda, havolalangan belgi + baho ko'rinishida keladi).

    Har bir qatorning ichidan (havola/emoji va h.k.ni chetlab o'tib) bahosi
    aniqlanadi. Faqat A va A+ bo'lgan qatorlar saqlanadi (linki bilan birga),
    boshqa baho (B+, B, C va h.k.) bo'lgan qatorlar butunlay o'chiriladi.
    Baho aniqlanmagan qatorlar (sarlavha, bo'sh qator va shunga o'xshash)
    tegilmasdan saqlanadi.
    """
    lines = text.split("\n")

    kept = []
    kept_count = 0
    removed_count = 0
    for line in lines:
        stripped = line.strip()
        if not stripped:
            kept.append(line)
            continue
        grade = detect_grade(stripped)
        if grade:
            if grade in KEEP_GRADES:
                kept.append(line)
                kept_count += 1
            else:
                removed_count += 1
        else:
            kept.append(line)

    return "\n".join(kept), kept_count, removed_count


@dp.message(CommandStart())
async def cmd_start(message: Message):
    if is_admin(message.from_user.id):
        await message.answer(
            "Salom, Admin!\n\n"
            "/newpost — yangi post yaratish\n"
            "/tozalash — postdan faqat A / A+ qatorlarini qoldirib, qolganlarini o'chirish\n"
            "/cancel — jarayonni bekor qilish"
        )
    else:
        await message.answer("Salom!")


@dp.message(Command("newpost"))
async def cmd_newpost(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.set_state(NewPost.waiting_names)
    await message.answer(
        "Materiallar nomlarini yuboring.\n\n"
        "Har bir nomni ✳️ belgisi bilan boshlang, masalan:\n\n"
        "✳️5-sinf ona tili darsligi\n📤 PDF shaklda\n"
        "✳️6-sinf ona tili darsligi\n📤 PDF shaklda"
    )


@dp.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Bekor qilindi.")


TELEGRAM_MSG_LIMIT = 4000


def split_long_text(text: str, limit: int = TELEGRAM_MSG_LIMIT):
    """Uzun matnni Telegram xabar chegarasidan (4096) oshmaydigan qismlarga
    bo'ladi, imkon qadar qator chegarasida bo'lib (so'z/havolani uzib
    qo'ymaslik uchun)."""
    if len(text) <= limit:
        return [text]

    chunks = []
    current = ""
    for line in text.split("\n"):
        candidate = (current + "\n" + line) if current else line
        if len(candidate) > limit:
            if current:
                chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


@dp.message(Command("tozalash"))
async def cmd_filter(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await state.set_state(FilterPost.waiting_post)
    await message.answer(
        "📋 Filtrlamoqchi bo'lgan post(lar)ni menga <b>forward</b> qiling (yoki shu yerga nusxalab joylang).\n\n"
        "Ikki xil post bilan ishlayman:\n"
        "• <b>Ro'yxat post</b> (bir nechta o'quvchi, har biri alohida qatorda, bahosi bilan) — "
        "faqat <b>A</b> / <b>A+</b> qatorlarini qoldirib, qolganlarini (B+, B va h.k.) o'chiraman, linklar saqlanadi.\n"
        "• <b>Bitta sertifikat posti</b> (rasm/video + tagida bitta umumiy baho, masalan \"A daraja\") — "
        "daraja A yoki A+ bo'lsa butun postni SAQLANSIN deb qaytaraman, boshqa daraja bo'lsa OLIB TASHLANSIN deb aytaman.\n\n"
        "👉 Bir nechta postni ketma-ket yuboraverishingiz mumkin — har birini alohida javob qilib beraman.\n\n"
        "Tugatganingizda /cancel bosing."
    )


@dp.message(FilterPost.waiting_post)
async def filter_post_received(message: Message, state: FSMContext):
    # html_text o'zi caption'ga ham tushadi (rasm/video tagidagi matn),
    # shuning uchun oddiy matn postlar ham, rasm/video + tag postlar ham ishlaydi.
    source_text = message.html_text or message.text or message.caption or ""
    if not source_text.strip():
        await message.answer("⚠️ Matn/tag topilmadi. Boshqa post yuboring yoki /cancel bosing.")
        return

    lines = [line.strip() for line in source_text.split("\n") if line.strip()]
    grades_found = [detect_grade(line) for line in lines]
    grade_count = sum(1 for g in grades_found if g)

    if grade_count == 0:
        await message.answer(
            "⚠️ Hech qanday baho (A, A+, B, B+ va h.k.) topilmadi — hech narsa qilinmadi."
        )
        return

    if grade_count == 1:
        # BITTA POST REJIMI: butun post (rasm/video bilan birga) bitta talabaga tegishli,
        # bitta umumiy bahosi bor — demak butun post saqlanadi yoki butunlay olib tashlanadi.
        grade = next(g for g in grades_found if g)
        if grade in KEEP_GRADES:
            await message.answer(
                f"✅ Bu post SAQLANADI (daraja: {grade}).\n\nNusxasini pastda yuboryapman — shu yerdan kanalga forward qilishingiz mumkin."
            )
            await message.copy_to(message.chat.id)
        else:
            await message.answer(
                f"❌ Bu post OLIB TASHLANADI (daraja: {grade}) — kanalga joylamang."
            )
        return

    # RO'YXAT REJIMI: bir nechta baholi qator bor — har birini alohida filtrlaydi.
    filtered_text, kept_count, removed_count = filter_post_by_grade(source_text)

    if not filtered_text.strip():
        await message.answer("⚠️ Hech qanday A / A+ qatori topilmadi — hech narsa o'zgartirilmadi.")
        return

    header = f"✅ {removed_count} ta qator o'chirildi, {kept_count} ta (A / A+) qoldirildi.\n\nNatija:\n\n"
    full_text = header + filtered_text

    for chunk in split_long_text(full_text):
        await message.answer(chunk, disable_web_page_preview=True)


@dp.message(NewPost.waiting_names)
async def names_received(message: Message, state: FSMContext):
    names = parse_names(message.text)
    if not names:
        await message.answer(
            "Kamida bitta nom yuboring, har birini ✳️ belgisi bilan boshlang."
        )
        return

    await state.update_data(names=names, links=[])
    await state.set_state(NewPost.waiting_links)

    preview = "\n".join(f"{i+1}. {n.splitlines()[0]}" for i, n in enumerate(names))
    await message.answer(
        f"✅ {len(names)} ta nom qabul qilindi:\n\n{preview}\n\n"
        f"Endi shu {len(names)} ta nomga mos fayl linklarini yuboring.\n"
        f"Istasangiz bittadan, istasangiz bir nechtasini birga (har birini yangi qatorda) yuboraverishingiz mumkin — tartib nomlar bilan bir xil bo'lsin.\n\n"
        f"Link olish uchun: kanalda xabarni ushlab turib «Copy Link»ni bosing."
    )


@dp.message(NewPost.waiting_links)
async def links_received(message: Message, state: FSMContext):
    data = await state.get_data()
    names = data["names"]
    collected = data.get("links", [])

    new_links = parse_links(message.text)
    collected.extend(new_links)

    if len(collected) < len(names):
        await state.update_data(links=collected)
        qolgan = len(names) - len(collected)
        await message.answer(
            f"✅ {len(new_links)} ta link qabul qilindi.\n"
            f"Jami: {len(collected)}/{len(names)}.\n"
            f"Yana {qolgan} ta link yuboring (bittadan ham, bir nechtadan ham bo'ladi)."
        )
        return

    if len(collected) > len(names):
        extra = len(collected) - len(names)
        await message.answer(
            f"⚠️ {extra} ta ortiqcha link keldi, ular e'tiborga olinmaydi."
        )
        collected = collected[: len(names)]

    lines = ["📚 Yangi materiallar:\n"]
    for name_block, link in zip(names, collected):
        parts = name_block.splitlines()
        title = html_lib.escape(parts[0])
        rest = "\n".join(parts[1:])
        entry = f'<a href="{link}">{title}</a>'
        if rest:
            entry += f"\n{rest}"
        lines.append(entry)

    text = "\n\n".join(lines)
    await state.clear()

    try:
        await bot.send_message(CHANNEL_ID, text, disable_web_page_preview=True)
        await message.answer("🎉 Post tayyor va kanalga avtomatik joylandi ✅")
    except Exception as e:
        await message.answer(
            f"⚠️ Kanalga joylay olmadim ({e}).\n\n"
            f"Quyidagi matnni qo'lda joylang:\n\n{text}"
        )


async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    print("Bot ishga tushdi, polling boshlandi...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
