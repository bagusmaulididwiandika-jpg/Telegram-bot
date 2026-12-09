from __future__ import annotations

import asyncio
from pathlib import Path

import qrcode
from PIL import Image

from services.storage_service import storage_service


class QRService:
    """QR Code generator producing PNG files in isolated job directories."""

    async def generate_qr(self, data: str, box_size: int = 10, border: int = 4) -> tuple[Path, Path]:
        job_dir = storage_service.create_job_dir("qr")
        out_path = job_dir / "qrcode.png"

        def _render() -> None:
            qr = qrcode.QRCode(
                version=None,
                error_correction=qrcode.constants.ERROR_CORRECT_M,
                box_size=box_size,
                border=border,
            )
            qr.add_data(data)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
            img.save(out_path, format="PNG")

        await asyncio.to_thread(_render)
        return out_path, job_dir

    async def inspect_image_info(self, image_path: Path) -> str:
        def _info() -> str:
            with Image.open(image_path) as img:
                return f"Format: {img.format}, Size: {img.width}x{img.height}px, Mode: {img.mode}"

        return await asyncio.to_thread(_info)


qr_service = QRService()
