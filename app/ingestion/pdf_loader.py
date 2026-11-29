from dataclasses import dataclass
import re
from typing import Any

import pymupdf


_FIGURE_CAPTION = re.compile(r"^\s*Figure\s+(\d+)\s*[:.]", re.IGNORECASE)
_FIGURE_CLUSTER_GAP = 24
_FIGURE_CAPTION_GAP = 60
_FIGURE_RENDER_SCALE = 2


@dataclass(frozen=True)
class PDFImage:
    data: bytes
    extension: str
    figure_number: int | None = None


@dataclass(frozen=True)
class PDFPage:
    page_number: int
    text: str
    tables: list[dict[str, Any]]
    images: list[PDFImage]


def _block_text(block: dict[str, Any]) -> str:
    return "".join(
        span["text"]
        for line in block.get("lines", [])
        for span in line.get("spans", [])
    )


def _vertical_graphic_clusters(rectangles: list[pymupdf.Rect]) -> list[pymupdf.Rect]:
    clusters: list[pymupdf.Rect] = []
    for rect in sorted(rectangles, key=lambda item: item.y0):
        if rect.is_empty:
            continue
        if clusters and rect.y0 <= clusters[-1].y1 + _FIGURE_CLUSTER_GAP:
            current = clusters[-1]
            clusters[-1] = pymupdf.Rect(
                min(current.x0, rect.x0),
                current.y0,
                max(current.x1, rect.x1),
                max(current.y1, rect.y1),
            )
        else:
            clusters.append(pymupdf.Rect(rect))
    return clusters


def _rect_key(rect: pymupdf.Rect) -> tuple[float, float, float, float]:
    return rect.x0, rect.y0, rect.x1, rect.y1


def _extract_figure_images(
    page: pymupdf.Page,
    blocks: list[dict[str, Any]],
) -> tuple[list[tuple[PDFImage, pymupdf.Rect]], list[pymupdf.Rect]]:
    captions: list[tuple[int, pymupdf.Rect]] = []
    for block in blocks:
        if block.get("type") != 0:
            continue
        match = _FIGURE_CAPTION.match(_block_text(block))
        if match:
            captions.append((int(match.group(1)), pymupdf.Rect(block["bbox"])))
    if not captions:
        return [], []

    graphics = [
        pymupdf.Rect(drawing["rect"])
        for drawing in page.get_drawings()
        if not pymupdf.Rect(drawing["rect"]).is_empty
    ]
    image_blocks = [block for block in blocks if block.get("type") == 1]
    graphics.extend(pymupdf.Rect(block["bbox"]) for block in image_blocks)

    figures: list[tuple[PDFImage, pymupdf.Rect]] = []
    figure_regions: list[pymupdf.Rect] = []
    used_clusters: set[tuple[float, float, float, float]] = set()
    for figure_number, caption_rect in captions:
        candidates = [
            cluster
            for cluster in _vertical_graphic_clusters(
                [rect for rect in graphics if rect.y1 <= caption_rect.y0]
            )
            if 0 <= caption_rect.y0 - cluster.y1 <= _FIGURE_CAPTION_GAP
            and _rect_key(cluster) not in used_clusters
        ]
        if not candidates:
            continue

        artwork = max(candidates, key=lambda rect: rect.y1)
        used_clusters.add(_rect_key(artwork))
        x0, y0, x1, y1 = artwork
        for block in blocks:
            if block.get("type") != 0:
                continue
            text_rect = pymupdf.Rect(block["bbox"])
            if text_rect.y1 >= y0 - 8 and text_rect.y0 <= y1 + 22:
                x0 = min(x0, text_rect.x0)
                x1 = max(x1, text_rect.x1)

        clip = pymupdf.Rect(
            x0 - 3,
            y0 - 3,
            x1 + 3,
            caption_rect.y1 + 3,
        ) & page.rect
        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(_FIGURE_RENDER_SCALE, _FIGURE_RENDER_SCALE),
            clip=clip,
            alpha=False,
        )
        figures.append(
            (
                PDFImage(pixmap.tobytes("png"), "png", figure_number),
                clip,
            )
        )
        figure_regions.append(clip)
    return figures, figure_regions


def load_pdf_pages(path: str) -> list[PDFPage]:
    pages: list[PDFPage] = []
    with pymupdf.open(path) as pdf:
        for page_number, page in enumerate(pdf, start=1):
            page_text = page.get_text("text")
            tables = [
                {"rows": table.extract()}
                for table in page.find_tables().tables
            ]
            blocks = page.get_text("dict")["blocks"]
            figures, figure_regions = _extract_figure_images(page, blocks)
            images = [image for image, _ in figures]
            seen_images: set[bytes] = set()
            for block in blocks:
                if block.get("type") != 1 or any(
                    pymupdf.Rect(block["bbox"]).intersects(region)
                    for region in figure_regions
                ):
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
