from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from app.contracts import DomainError


def configured_font(cfg, size):
    if not cfg.chinese_font_path or not Path(cfg.chinese_font_path).is_file():
        raise DomainError(409, "font_missing", "请配置可用的中文字体路径")
    try:
        return ImageFont.truetype(cfg.chinese_font_path, size)
    except (OSError, ValueError):
        raise DomainError(409, "font_invalid", "配置的中文字体无法读取") from None


def caption_cover(path, text, cfg):
    if not text:
        return
    with Image.open(path) as frame:
        image = frame.convert("RGB")
        w, h = image.size
    font = configured_font(cfg, max(14, round(min(w, h) * 0.055)))
    draw = ImageDraw.Draw(image)
    lines = []
    line = ""
    for char in text.replace("\r", ""):
        if char == "\n" or draw.textlength(line + char, font=font) > w * 0.84:
            lines.append(line)
            line = "" if char == "\n" else char
        else:
            line += char
    if line:
        lines.append(line)
    value = "\n".join(lines[:4])
    box = draw.multiline_textbbox((0, 0), value, font=font, spacing=6)
    height = box[3] - box[1]
    top = max(0, h - height - round(h * 0.12))
    draw.rectangle((0, max(0, top - 15), w, h), fill="#191c23")
    draw.multiline_text((w * 0.08, top), value, fill="white", font=font, spacing=6)
    image.save(path, "PNG")
