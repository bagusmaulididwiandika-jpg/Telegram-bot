from __future__ import annotations

import asyncio
import csv
import io
import json
from pathlib import Path

from PIL import Image
from pypdf import PdfReader

from services.storage_service import storage_service


class MediaService:
    """File and image conversion helpers (PNG/JPG/WEBP/PDF/TXT/JSON/CSV)."""

    async def convert_image(
        self,
        src_path: Path,
        target_format: str,
        quality: int = 85,
        max_width: int | None = None,
    ) -> tuple[Path, Path]:
        fmt = target_format.strip().lower()
        pil_fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "pdf": "PDF"}.get(fmt)
        if not pil_fmt:
            raise ValueError(f"Unsupported image output format: {target_format}")

        job_dir = storage_service.create_job_dir("conv")
        out_ext = "jpg" if pil_fmt == "JPEG" else fmt
        out_path = job_dir / f"{src_path.stem}.{out_ext}"

        def _convert() -> None:
            with Image.open(src_path) as img:
                if max_width and img.width > max_width:
                    ratio = max_width / float(img.width)
                    new_h = max(1, int(img.height * ratio))
                    img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
                if pil_fmt in {"JPEG", "PDF"} and img.mode in {"RGBA", "P", "LA"}:
                    img = img.convert("RGB")
                save_kwargs = {}
                if pil_fmt in {"JPEG", "WEBP"}:
                    save_kwargs["quality"] = max(10, min(95, quality))
                img.save(out_path, format=pil_fmt, **save_kwargs)

        await asyncio.to_thread(_convert)
        return out_path, job_dir

    async def pdf_to_text(self, pdf_path: Path) -> tuple[Path, Path, int]:
        job_dir = storage_service.create_job_dir("pdf")
        out_path = job_dir / f"{pdf_path.stem}.txt"

        def _extract() -> int:
            reader = PdfReader(str(pdf_path))
            pages: list[str] = []
            for idx, page in enumerate(reader.pages, start=1):
                pages.append(f"--- Page {idx} ---\n{(page.extract_text() or '').strip()}")
            out_path.write_text("\n\n".join(pages), encoding="utf-8")
            return len(reader.pages)

        page_count = await asyncio.to_thread(_extract)
        return out_path, job_dir, page_count

    async def text_to_pdf(self, text_content: str, filename_stem: str = "document") -> tuple[Path, Path]:
        from PIL import ImageDraw, ImageFont

        job_dir = storage_service.create_job_dir("txtpdf")
        out_path = job_dir / f"{filename_stem}.pdf"

        def _render() -> None:
            lines = text_content.splitlines() or [""]
            width, height = 1240, 1754
            margin = 70
            line_h = 28
            max_lines_per_page = (height - margin * 2) // line_h
            font = ImageFont.load_default()
            pages: list[Image.Image] = []

            for i in range(0, len(lines), max_lines_per_page):
                chunk = lines[i : i + max_lines_per_page]
                page = Image.new("RGB", (width, height), "white")
                draw = ImageDraw.Draw(page)
                y = margin
                for line in chunk:
                    draw.text((margin, y), line[:140], fill="black", font=font)
                    y += line_h
                pages.append(page)

            pages[0].save(
                out_path,
                format="PDF",
                save_all=True,
                append_images=pages[1:] if len(pages) > 1 else [],
            )

        await asyncio.to_thread(_render)
        return out_path, job_dir

    async def json_to_csv(self, raw_json: str) -> tuple[Path, Path]:
        data = json.loads(raw_json)
        if not isinstance(data, list) or not data or not all(isinstance(row, dict) for row in data):
            raise ValueError("JSON must be a non-empty array of objects to convert to CSV.")
        job_dir = storage_service.create_job_dir("jsoncsv")
        out_path = job_dir / "converted.csv"
        fieldnames: list[str] = []
        for row in data:
            for k in row.keys():
                if k not in fieldnames:
                    fieldnames.append(str(k))
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for row in data:
            writer.writerow({str(k): row.get(k, "") for k in fieldnames})
        out_path.write_text(buf.getvalue(), encoding="utf-8")
        return out_path, job_dir

    async def csv_to_json(self, raw_csv: str) -> tuple[Path, Path]:
        reader = csv.DictReader(io.StringIO(raw_csv))
        rows = list(reader)
        job_dir = storage_service.create_job_dir("csvjson")
        out_path = job_dir / "converted.json"
        out_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        return out_path, job_dir


media_service = MediaService()
