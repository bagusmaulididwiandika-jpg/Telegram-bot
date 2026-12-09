from __future__ import annotations

from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, FSInputFile, Message

from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.utils import escape_html, extract_command_args
from services.media_service import media_service
from services.storage_service import storage_service

router = Router(name="file_converter")
router.message.filter(FeatureEnabledFilter("feature_file_converter"))
router.callback_query.filter(FeatureEnabledFilter("feature_file_converter"))


@router.callback_query(F.data == "tool:converter")
async def cb_tool_converter(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            "<b>File & Image Converter</b>\n\n"
            "• Reply to a photo/image with <code>/convert png</code>, <code>jpg</code>, <code>webp</code>, or <code>pdf</code>\n"
            "• Reply to a PDF document with <code>/pdftext</code> to extract text\n"
            "• <code>/txt2pdf &lt;text&gt;</code> (or reply to a message) to create a PDF\n"
            "• Reply to JSON/CSV text or file with <code>/json2csv</code> or <code>/csv2json</code>",
            reply_markup=back_to_menu_keyboard("menu:tools"),
        )
    await callback.answer()


@router.message(Command("convert"))
async def cmd_convert(message: Message) -> None:
    target_fmt = extract_command_args(message.text).lower().strip()
    if target_fmt not in {"png", "jpg", "jpeg", "webp", "pdf"}:
        await message.answer(
            "Reply to an image or image document with <code>/convert png</code>, <code>jpg</code>, <code>webp</code>, or <code>pdf</code>."
        )
        return

    src_msg = message.reply_to_message or message
    file_obj = None
    filename = "image.png"
    if src_msg.photo:
        file_obj = src_msg.photo[-1]
        filename = "photo.jpg"
    elif src_msg.document and (src_msg.document.mime_type or "").startswith("image/"):
        file_obj = src_msg.document
        filename = src_msg.document.file_name or "image.png"

    if not file_obj:
        await message.answer("Please reply to a photo or image document.")
        return

    job_dir = storage_service.create_job_dir("src_img")
    src_path = job_dir / Path(filename).name
    out_dir = None
    try:
        await message.bot.download(file_obj, destination=src_path)
        out_path, out_dir = await media_service.convert_image(src_path, target_fmt)
        await message.answer_document(
            FSInputFile(out_path),
            caption=f"Converted to <code>{escape_html(target_fmt.upper())}</code>.",
        )
    except Exception as exc:
        await message.answer(f"Conversion failed: {escape_html(exc)}")
    finally:
        storage_service.remove_dir_safe(job_dir)
        storage_service.remove_dir_safe(out_dir)


@router.message(Command("pdftext"))
async def cmd_pdf_text(message: Message) -> None:
    src_msg = message.reply_to_message or message
    doc = src_msg.document
    if not doc or not ((doc.file_name or "").lower().endswith(".pdf") or doc.mime_type == "application/pdf"):
        await message.answer("Reply to a PDF document with <code>/pdftext</code>.")
        return

    job_dir = storage_service.create_job_dir("src_pdf")
    src_path = job_dir / Path(doc.file_name or "document.pdf").name
    out_dir = None
    try:
        await message.bot.download(doc, destination=src_path)
        out_path, out_dir, page_count = await media_service.pdf_to_text(src_path)
        await message.answer_document(
            FSInputFile(out_path),
            caption=f"Extracted text from <code>{page_count}</code> page(s).",
        )
    except Exception as exc:
        await message.answer(f"PDF extraction failed: {escape_html(exc)}")
    finally:
        storage_service.remove_dir_safe(job_dir)
        storage_service.remove_dir_safe(out_dir)


@router.message(Command("txt2pdf"))
async def cmd_txt_to_pdf(message: Message) -> None:
    text = extract_command_args(message.text)
    if not text and message.reply_to_message and message.reply_to_message.text:
        text = message.reply_to_message.text
    if not text:
        await message.answer("Usage: <code>/txt2pdf &lt;text&gt;</code> or reply to a text message.")
        return

    out_dir = None
    try:
        out_path, out_dir = await media_service.text_to_pdf(text, filename_stem="text_document")
        await message.answer_document(FSInputFile(out_path), caption="Generated PDF document.")
    except Exception as exc:
        await message.answer(f"PDF creation failed: {escape_html(exc)}")
    finally:
        storage_service.remove_dir_safe(out_dir)


@router.message(Command("json2csv"))
async def cmd_json_to_csv(message: Message) -> None:
    raw = extract_command_args(message.text)
    if not raw and message.reply_to_message and message.reply_to_message.text:
        raw = message.reply_to_message.text
    if not raw:
        await message.answer("Usage: <code>/json2csv [{&quot;a&quot;:1}]</code> or reply to a JSON message.")
        return
    out_dir = None
    try:
        out_path, out_dir = await media_service.json_to_csv(raw)
        await message.answer_document(FSInputFile(out_path), caption="Converted JSON to CSV.")
    except Exception as exc:
        await message.answer(f"JSON to CSV failed: {escape_html(exc)}")
    finally:
        storage_service.remove_dir_safe(out_dir)


@router.message(Command("csv2json"))
async def cmd_csv_to_json(message: Message) -> None:
    raw = extract_command_args(message.text)
    if not raw and message.reply_to_message and message.reply_to_message.text:
        raw = message.reply_to_message.text
    if not raw:
        await message.answer("Usage: reply to CSV text with <code>/csv2json</code>.")
        return
    out_dir = None
    try:
        out_path, out_dir = await media_service.csv_to_json(raw)
        await message.answer_document(FSInputFile(out_path), caption="Converted CSV to JSON.")
    except Exception as exc:
        await message.answer(f"CSV to JSON failed: {escape_html(exc)}")
    finally:
        storage_service.remove_dir_safe(out_dir)
