from dataclasses import dataclass
from typing import Any

import pymupdf


@dataclass(frozen=True)
class PDFImage:
    data: bytes
    extension: str


@dataclass(frozen=True)
class PDFPage:
    page_number: int
    text: str
    tables: list[dict[str, Any]]
    images: list[PDFImage]


def load_pdf_pages(path: str) -> list[PDFPage]:
    pages: list[PDFPage] = []
    with pymupdf.open(path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            page_text = page.get_text("text")
            tables = [
                {"rows": table.extract()}
                for table in page.find_tables().tables
            ]
            images: list[PDFImage] = []
            seen_images: set[bytes] = set()
            for block in page.get_text("dict")["blocks"]:
                if block.get("type") != 1:
                    continue
                image_data = block.get("image")
                if not image_data or image_data in seen_images:
                    continue
                seen_images.add(image_data)
                images.append(
                    PDFImage(
                        data=image_data,
                        extension=str(block.get("ext", "png")).lower(),
                    )
                )
            pages.append(PDFPage(page_number, page_text, tables, images))
    return pages
