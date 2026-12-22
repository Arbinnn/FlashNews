"""Render pages, preprocess with OpenCV, OCR with Tesseract (nep+eng)."""
from __future__ import annotations

import shutil

import cv2
import numpy as np
import pymupdf
import pytesseract
from pydantic import BaseModel

from ..config import Preprocessing, Settings

INSTALL_HINT = "sudo apt install tesseract-ocr tesseract-ocr-nep tesseract-ocr-eng"


class OcrLine(BaseModel):
    text: str
    height: int
    block: int
    par: int


class OcrResult(BaseModel):
    text: str  # raw OCR text, lines as Tesseract found them, blank line between paragraphs
    confidence: float | None  # mean Tesseract word confidence, 0-100
    lines: list[OcrLine]
    preprocessing: str
    rotation: int = 0  # degrees the image was turned before OCR


def check_tesseract(language: str) -> None:
    """Raise RuntimeError with an install hint if Tesseract or a language model is missing."""
    if not shutil.which("tesseract"):
        raise RuntimeError(f"Tesseract is not installed. Install it with:\n  {INSTALL_HINT}")
    have = set(pytesseract.get_languages(config=""))
    missing = [lang for lang in language.split("+") if lang not in have]
    if missing:
        raise RuntimeError(
            f"Tesseract language model(s) missing: {', '.join(missing)} (installed: {', '.join(sorted(have))}).\n"
            f"Install with: sudo apt install " + " ".join(f"tesseract-ocr-{m}" for m in missing)
        )


def render(page: pymupdf.Page, dpi: int, clip: pymupdf.Rect | None = None) -> np.ndarray:
    """Grayscale render of a page (or a region of it)."""
    pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csGRAY, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)
    return img[:, : pix.width].copy()


def choose_mode(gray: np.ndarray) -> Preprocessing:
    """Clean renders are near-binary; scans and photos have many mid-gray pixels."""
    mid = float(((gray > 60) & (gray < 190)).mean())
    return Preprocessing.LIGHT if mid < 0.08 else Preprocessing.STANDARD


def _rotate(img: np.ndarray, angle: float, border: int = 255) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=border)


def estimate_skew(gray: np.ndarray, max_angle: float = 5.0, step: float = 0.25) -> float:
    """Angle (degrees) that makes text lines horizontal: maximizes row-profile variance."""
    scale = 1000 / max(gray.shape)
    small = cv2.resize(gray, None, fx=min(1, scale), fy=min(1, scale), interpolation=cv2.INTER_AREA)
    ink = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    if ink.mean() < 1:  # blank page
        return 0.0
    angles = np.arange(-max_angle, max_angle + step / 2, step)
    return float(max(angles, key=lambda a: np.var(_rotate(ink, a, border=0).sum(axis=1))))


def preprocess(gray: np.ndarray, mode: Preprocessing) -> np.ndarray:
    """NONE < LIGHT < STANDARD < AGGRESSIVE. Nothing here erodes strokes, so
    Devanagari matras and the head line survive; only AGGRESSIVE binarizes."""
    if mode in (Preprocessing.NONE, Preprocessing.AUTO):
        return gray
    img = gray
    if img.shape[1] < 1800:  # low-resolution source: upscale for Tesseract
        f = 1800 / img.shape[1]
        img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
    if mode == Preprocessing.LIGHT:
        return img
    img = cv2.fastNlMeansDenoising(img, h=10)
    angle = estimate_skew(img)
    if abs(angle) >= 0.3:
        img = _rotate(img, angle)
    img = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(img)
    if mode == Preprocessing.AGGRESSIVE:
        img = cv2.adaptiveThreshold(img, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
    return img


def fix_orientation(gray: np.ndarray, timeout: int) -> tuple[np.ndarray, int, float]:
    """Rotation Tesseract OSD suggests for pages scanned sideways or upside down.
    Returns (image, degrees turned, OSD confidence)."""
    try:
        osd = pytesseract.image_to_osd(gray, config="-c min_characters_to_try=10",
                                       output_type=pytesseract.Output.DICT, timeout=timeout)
    except (pytesseract.TesseractError, RuntimeError):  # too little text to decide
        return gray, 0, 0.0
    rotate, conf = int(osd["rotate"]), float(osd["orientation_conf"])
    if rotate == 0 or conf < 1.0:
        return gray, 0, conf
    return np.ascontiguousarray(np.rot90(gray, k=-rotate // 90)), rotate, conf


def _ocr(gray: np.ndarray, s: Settings, rotation: int) -> OcrResult:
    mode = choose_mode(gray) if s.preprocessing == Preprocessing.AUTO else s.preprocessing
    img = preprocess(gray, mode)
    data = pytesseract.image_to_data(
        img, lang=s.language, config=f"--psm {s.psm}", output_type=pytesseract.Output.DICT,
        timeout=s.ocr_timeout,
    )
    lines: dict[tuple[int, int, int], list[int]] = {}
    for i, word in enumerate(data["text"]):
        if word.strip():
            lines.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)

    out: list[OcrLine] = []
    confs: list[float] = []
    for (block, par, _), idx in lines.items():
        out.append(OcrLine(text=" ".join(data["text"][i] for i in idx),
                           height=max(data["height"][i] for i in idx), block=block, par=par))
        confs += [float(data["conf"][i]) for i in idx if float(data["conf"][i]) >= 0]

    raw, prev = [], None
    for line in out:
        if prev is not None and (line.block, line.par) != prev:
            raw.append("")
        raw.append(line.text)
        prev = (line.block, line.par)
    return OcrResult(text="\n".join(raw), confidence=round(sum(confs) / len(confs), 1) if confs else None,
                     lines=out, preprocessing=mode.value, rotation=rotation)


RETRY_BELOW_CONFIDENCE = 70


def _better(a: OcrResult, b: OcrResult) -> OcrResult:
    return b if (b.confidence or 0) > (a.confidence or 0) else a


def _ocr_auto(gray: np.ndarray, s: Settings, rotation: int) -> OcrResult:
    result = _ocr(gray, s, rotation)
    if s.preprocessing == Preprocessing.AUTO and (result.confidence or 0) < RETRY_BELOW_CONFIDENCE:
        # the guess can be wrong: contrast boosting also boosts watermarks behind the text
        other = Preprocessing.LIGHT if result.preprocessing == Preprocessing.STANDARD.value else Preprocessing.STANDARD
        result = _better(result, _ocr(gray, s.model_copy(update={"preprocessing": other}), rotation))
    return result


def ocr_image(gray: np.ndarray, s: Settings) -> OcrResult:
    if not s.auto_rotate:
        return _ocr_auto(gray, s, 0)
    turned, rotation, osd_conf = fix_orientation(gray, s.ocr_timeout)
    result = _ocr_auto(turned, s, rotation)
    if rotation and osd_conf < 5:  # unsure OSD (common for Devanagari-only pages): try both, keep the better
        result = _better(result, _ocr_auto(gray, s, 0))
    return result


def ocr_page(page: pymupdf.Page, s: Settings, clip: pymupdf.Rect | None = None) -> OcrResult:
    return ocr_image(render(page, s.dpi, clip), s)
