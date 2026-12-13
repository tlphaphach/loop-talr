from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from backend.schemas import StickerItem, VideoTemplateConfig

CANVAS_W = 1920
CANVAS_H = 1080
THUMB_W = 1280
THUMB_H = 720

FONT_FILES: dict[str, str] = {
    "baloo2": "Baloo2-ExtraBold.ttf",
    "be_vietnam_pro": "BeVietnamPro-Bold.ttf",
    "nunito": "Nunito-Black.ttf",
    "patrick_hand": "PatrickHand-Regular.ttf",
    "playfair": "PlayfairDisplay-Bold.ttf",
}

_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/segoeuib.ttf"),
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    Path("/Library/Fonts/Arial Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
)


def resolve_font_path(assets_dir: Path | None = None, font_family: str = "be_vietnam_pro") -> Path | None:
    """Resolve a Vietnamese-capable TTF font, preferring bundled assets."""
    if assets_dir:
        preferred = FONT_FILES.get(font_family, "BeVietnamPro-Bold.ttf")
        candidate = assets_dir / "fonts" / preferred
        if candidate.exists() and candidate.is_file():
            return candidate
        fallback = assets_dir / "fonts" / "BeVietnamPro-Bold.ttf"
        if fallback.exists() and fallback.is_file():
            return fallback
    for candidate in _FONT_CANDIDATES:
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def _load_font(font_path: Path | None, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if font_path is not None:
        try:
            return ImageFont.truetype(str(font_path), size=size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _parse_hex_rgba(value: str, alpha: int = 255, fallback: tuple[int, int, int] = (255, 255, 255)) -> tuple[int, int, int, int]:
    raw = (value or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) == 6:
        try:
            r = int(raw[0:2], 16)
            g = int(raw[2:4], 16)
            b = int(raw[4:6], 16)
            return (r, g, b, alpha)
        except ValueError:
            pass
    return (*fallback, alpha)


def _measure_lines(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    stroke_width: int,
) -> tuple[int, int]:
    max_w = 0
    total_h = 0
    line_gap = max(6, int(getattr(font, "size", 32) * 0.2))
    for idx, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font, stroke_width=stroke_width)
        w = max(0, bbox[2] - bbox[0])
        h = max(0, bbox[3] - bbox[1])
        max_w = max(max_w, w)
        total_h += h + (line_gap if idx > 0 else 0)
    return max_w, total_h


def _wrap_two_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    stroke_width: int,
) -> list[str]:
    words = text.split()
    if len(words) <= 1:
        return [text]

    best_split: list[str] | None = None
    best_width = float("inf")
    for split_idx in range(1, len(words)):
        line1 = " ".join(words[:split_idx])
        line2 = " ".join(words[split_idx:])
        w1, _ = _measure_lines(draw, [line1], font, stroke_width)
        w2, _ = _measure_lines(draw, [line2], font, stroke_width)
        widest = max(w1, w2)
        if widest <= max_width and widest < best_width:
            best_width = widest
            best_split = [line1, line2]
    if best_split is not None:
        return best_split

    # Fallback: split near middle
    mid = max(1, len(words) // 2)
    return [" ".join(words[:mid]), " ".join(words[mid:])]


def _fit_channel_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: Path | None,
    base_size: int,
    max_width: int,
    stroke_width: int,
) -> tuple[list[str], ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    min_size = max(20, int(round(base_size * 0.55)))
    # Try single line shrinking from base_size down to min_size
    for size in range(base_size, min_size - 1, -2):
        font = _load_font(font_path, size)
        w, _ = _measure_lines(draw, [text], font, stroke_width)
        if w <= max_width:
            return [text], font

    # Try 2-line wrap shrinking from base_size down to 18px
    for size in range(base_size, 17, -2):
        font = _load_font(font_path, size)
        lines = _wrap_two_lines(draw, text, font, max_width, stroke_width)
        w, _ = _measure_lines(draw, lines, font, stroke_width)
        if w <= max_width:
            return lines, font

    font = _load_font(font_path, 18)
    lines = _wrap_two_lines(draw, text, font, max_width, stroke_width)
    return lines, font


def render_channel_overlay_png(
    config: VideoTemplateConfig,
    out_path: Path,
    assets_dir: Path | None = None,
    canvas_w: int = CANVAS_W,
    canvas_h: int = CANVAS_H,
) -> Path | None:
    """Render auto-fitting Vietnamese channel name onto a transparent 1920x1080 RGBA PNG."""
    channel_name = (config.channel_name or "").strip()
    if not channel_name:
        return None

    out_path.parent.mkdir(parents=True, exist_ok=True)
    font_path = resolve_font_path(assets_dir)

    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    probe_draw = ImageDraw.Draw(img)

    safe_max_w = max(240, int(canvas_w * 0.48) - config.channel_margin_x)
    lines, font = _fit_channel_text(
        probe_draw,
        channel_name,
        font_path,
        config.channel_font_size,
        safe_max_w,
        config.channel_stroke_width,
    )
    text_w, text_h = _measure_lines(probe_draw, lines, font, config.channel_stroke_width)

    if config.channel_position == "top_right":
        x = max(16, canvas_w - config.channel_margin_x - text_w)
        y = config.channel_margin_y
    elif config.channel_position == "bottom_left":
        x = config.channel_margin_x
        y = max(16, canvas_h - config.channel_margin_y - text_h)
    else:
        x = config.channel_margin_x
        y = config.channel_margin_y

    # Clamp inside canvas
    x = max(8, min(canvas_w - text_w - 8, x))
    y = max(8, min(canvas_h - text_h - 8, y))

    fill_rgba = _parse_hex_rgba(config.channel_text_color, 255, (255, 255, 255))
    stroke_rgba = _parse_hex_rgba(config.channel_stroke_color, 255, (0, 0, 0))
    line_gap = max(6, int(getattr(font, "size", 32) * 0.2))

    if config.channel_shadow:
        shadow_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow_layer)
        cur_y = y
        for line in lines:
            bbox = sdraw.textbbox((0, 0), line, font=font, stroke_width=config.channel_stroke_width)
            lh = max(0, bbox[3] - bbox[1])
            sdraw.text(
                (x + 3, cur_y + 4),
                line,
                font=font,
                fill=(0, 0, 0, 190),
                stroke_width=config.channel_stroke_width,
                stroke_fill=(0, 0, 0, 190),
            )
            cur_y += lh + line_gap
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=5))
        img = Image.alpha_composite(img, shadow_layer)

    draw = ImageDraw.Draw(img)
    cur_y = y
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font, stroke_width=config.channel_stroke_width)
        lh = max(0, bbox[3] - bbox[1])
        draw.text(
            (x, cur_y),
            line,
            font=font,
            fill=fill_rgba,
            stroke_width=config.channel_stroke_width,
            stroke_fill=stroke_rgba,
        )
        cur_y += lh + line_gap

    img.save(out_path, format="PNG")
    return out_path


def _draw_bell_icon(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    color: tuple[int, int, int, int],
    wiggle_deg: float = 0.0,
) -> None:
    """Draw a crisp YouTube-style notification bell icon."""
    rad = math.radians(wiggle_deg)
    dx = math.sin(rad) * size * 0.14
    r = size * 0.34
    # Bell dome
    draw.pieslice(
        [cx - r + dx, cy - r * 1.15, cx + r + dx, cy + r * 0.85],
        start=180,
        end=360,
        fill=color,
    )
    # Bell body
    draw.rectangle(
        [cx - r + dx, cy - r * 0.18, cx + r + dx, cy + r * 0.55],
        fill=color,
    )
    # Bell flare
    draw.polygon(
        [
            (cx - r * 1.25 + dx, cy + r * 0.72),
            (cx + r * 1.25 + dx, cy + r * 0.72),
            (cx + r + dx, cy + r * 0.45),
            (cx - r + dx, cy + r * 0.45),
        ],
        fill=color,
    )
    # Clapper
    draw.ellipse(
        [cx - r * 0.28 + dx * 1.3, cy + r * 0.72, cx + r * 0.28 + dx * 1.3, cy + r * 1.15],
        fill=color,
    )


def _draw_subscribe_frame(
    box_w: int,
    box_h: int,
    scale_factor: float,
    y_offset: float,
    subscribed: bool,
    bell_wiggle: float,
    font_path: Path | None,
    base_scale: float,
) -> Image.Image:
    frame = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    pill_w = int(round(268 * base_scale * scale_factor))
    pill_h = int(round(72 * base_scale * scale_factor))
    cx = box_w // 2
    cy = int(round(box_h // 2 + y_offset))

    x0 = cx - pill_w // 2
    y0 = cy - pill_h // 2
    x1 = cx + pill_w // 2
    y1 = cy + pill_h // 2
    radius = pill_h // 2

    # Soft drop shadow
    shadow = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.rounded_rectangle([x0, y0 + 4, x1, y1 + 4], radius=radius, fill=(0, 0, 0, 145))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=6))
    frame = Image.alpha_composite(frame, shadow)

    draw = ImageDraw.Draw(frame)
    bg_color = (42, 42, 46, 245) if subscribed else (230, 33, 23, 248)
    border_color = (255, 255, 255, 110) if subscribed else (255, 255, 255, 180)
    draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=bg_color, outline=border_color, width=2)

    icon_x = x0 + int(round(36 * base_scale * scale_factor))
    icon_size = 28 * base_scale * scale_factor
    if subscribed:
        _draw_bell_icon(draw, icon_x, cy, icon_size, (255, 255, 255, 255), wiggle_deg=bell_wiggle)
        label = "Subscribed"
    else:
        # Play triangle inside small white circle/badge
        tr = icon_size * 0.42
        draw.polygon(
            [
                (icon_x - tr * 0.65, cy - tr),
                (icon_x - tr * 0.65, cy + tr),
                (icon_x + tr * 1.05, cy),
            ],
            fill=(255, 255, 255, 255),
        )
        label = "Subscribe"

    font_size = max(14, int(round(27 * base_scale * scale_factor)))
    font = _load_font(font_path, font_size)
    tb = draw.textbbox((0, 0), label, font=font)
    tw = tb[2] - tb[0]
    th = tb[3] - tb[1]
    text_x = icon_x + int(round(24 * base_scale * scale_factor))
    avail_w = x1 - text_x - int(round(18 * base_scale * scale_factor))
    if tw < avail_w:
        text_x += (avail_w - tw) // 2
    text_y = cy - th // 2 - tb[1]
    draw.text((text_x, text_y), label, font=font, fill=(255, 255, 255, 255))
    return frame


def render_subscribe_animation(
    config: VideoTemplateConfig,
    tmp_dir: Path,
    assets_dir: Path | None,
    cycle_dur_sec: float,
    fps: int = 30,
) -> tuple[Path, int, int] | None:
    """Render phase-locked English Subscribe/Subscribed RGBA animation frames."""
    if config.subscribe_style == "none":
        return None

    frames_dir = tmp_dir / "sub_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    font_path = resolve_font_path(assets_dir)

    base_scale = float(config.subscribe_scale)
    box_w = int(round(320 * base_scale))
    box_h = int(round(112 * base_scale))
    # Ensure even dimensions for clean overlay compositing
    box_w += box_w % 2
    box_h += box_h % 2

    num_frames = max(12, int(round(max(0.5, cycle_dur_sec) * fps)))
    style = config.subscribe_style

    for idx in range(num_frames):
        t = idx / float(num_frames)
        subscribed = False
        scale_factor = 1.0
        y_offset = 0.0
        bell_wiggle = 0.0

        if style == "state_toggle":
            if t < 0.44:
                scale_factor = 1.0 + 0.03 * math.sin(2.0 * math.pi * (t / 0.44))
            elif t < 0.52:
                # Press-in dip before switching state
                p = (t - 0.44) / 0.08
                scale_factor = 1.0 - 0.10 * math.sin(math.pi * p)
                subscribed = p >= 0.5
            elif t < 0.92:
                subscribed = True
                p = (t - 0.52) / 0.40
                bell_wiggle = 16.0 * math.sin(6.0 * math.pi * p) * (1.0 - p)
                scale_factor = 1.0 + 0.02 * math.sin(2.0 * math.pi * p)
            else:
                # Smooth transition back to Subscribe so frame[0] == frame[N]
                p = (t - 0.92) / 0.08
                scale_factor = 1.0 - 0.08 * math.sin(math.pi * p)
                subscribed = p < 0.5
        elif style == "bounce":
            y_offset = -9.0 * abs(math.sin(2.0 * math.pi * t))
            scale_factor = 1.0 + 0.02 * math.sin(2.0 * math.pi * t)
        else:  # pulse
            scale_factor = 1.0 + 0.06 * math.sin(2.0 * math.pi * t)

        frame = _draw_subscribe_frame(
            box_w=box_w,
            box_h=box_h,
            scale_factor=scale_factor,
            y_offset=y_offset,
            subscribed=subscribed,
            bell_wiggle=bell_wiggle,
            font_path=font_path,
            base_scale=base_scale,
        )
        frame.save(frames_dir / f"frame_{idx + 1:04d}.png", format="PNG")

    return frames_dir, box_w, box_h


def _fit_image_to_canvas(
    src: Image.Image,
    target_w: int,
    target_h: int,
    fit_mode: str,
    blur_strength: int,
) -> Image.Image:
    if fit_mode == "contain_black":
        canvas = Image.new("RGB", (target_w, target_h), (0, 0, 0))
        fg = ImageOps.contain(src, (target_w, target_h), method=Image.Resampling.LANCZOS)
        canvas.paste(fg, ((target_w - fg.width) // 2, (target_h - fg.height) // 2))
        return canvas
    if fit_mode == "contain_blur":
        bg = ImageOps.fit(src, (target_w, target_h), method=Image.Resampling.LANCZOS)
        bg = bg.filter(ImageFilter.GaussianBlur(radius=max(8, blur_strength)))
        fg = ImageOps.contain(src, (target_w, target_h), method=Image.Resampling.LANCZOS)
        bg.paste(fg, ((target_w - fg.width) // 2, (target_h - fg.height) // 2))
        return bg
    return ImageOps.fit(src, (target_w, target_h), method=Image.Resampling.LANCZOS)


def render_thumbnail_images(
    source_path: Path,
    export_1280_path: Path,
    intro_1920_path: Path | None = None,
    fit_mode: str = "cover",
    blur_strength: int = 28,
) -> tuple[int, int]:
    """Export 1280x720 YouTube thumbnail JPG and optional 1920x1080 intro PNG."""
    with Image.open(source_path) as raw:
        img = ImageOps.exif_transpose(raw).convert("RGB")
        src_w, src_h = img.size

        export_1280_path.parent.mkdir(parents=True, exist_ok=True)
        thumb_1280 = _fit_image_to_canvas(img, THUMB_W, THUMB_H, fit_mode, blur_strength)
        thumb_1280.save(export_1280_path, format="JPEG", quality=92, optimize=True)

        if intro_1920_path is not None:
            intro_1920_path.parent.mkdir(parents=True, exist_ok=True)
            intro_1920 = _fit_image_to_canvas(img, CANVAS_W, CANVAS_H, fit_mode, blur_strength)
            intro_1920.save(intro_1920_path, format="PNG")

    return src_w, src_h


def _wrap_multiline_text(
    draw: ImageDraw.ImageDraw,
    raw_text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_w: int,
) -> list[str]:
    lines: list[str] = []
    for para in raw_text.splitlines() or [""]:
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for word in words[1:]:
            trial = f"{cur} {word}"
            bbox = draw.textbbox((0, 0), trial, font=font)
            if (bbox[2] - bbox[0]) <= max_w:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines or [""]


def _apply_sticker_transforms(
    sticker_img: Image.Image,
    mirror: bool,
    rotation: float,
    opacity: float,
) -> Image.Image:
    out = sticker_img
    if mirror:
        out = ImageOps.mirror(out)
    if abs(rotation) > 0.1:
        out = out.rotate(-rotation, expand=True, resample=Image.Resampling.BICUBIC)
    if opacity < 0.999:
        r, g, b, a = out.split()
        a = a.point(lambda p: int(round(p * max(0.05, min(1.0, opacity)))))
        out = Image.merge("RGBA", (r, g, b, a))
    return out


def _render_text_sticker_surface(
    st: StickerItem,
    assets_dir: Path | None,
    canvas_w: int,
) -> Image.Image | None:
    content = (st.text or "").strip()
    if not content:
        return None

    target_w = max(80, int(round(canvas_w * (st.width_pct / 100.0))))
    font_path = resolve_font_path(assets_dir, st.font_family)
    pad_x = max(20, int(round(st.font_size * 0.65)))
    pad_y = max(14, int(round(st.font_size * 0.42)))
    inner_max_w = max(48, target_w - 2 * pad_x)

    probe = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    font = _load_font(font_path, st.font_size)
    lines = _wrap_multiline_text(probe, content, font, inner_max_w)
    text_w, text_h = _measure_lines(probe, lines, font, 0)

    # Shrink slightly only if a single unbroken word is wider than inner_max_w
    if text_w > inner_max_w:
        for sz in range(st.font_size - 2, 16, -2):
            f_try = _load_font(font_path, sz)
            l_try = _wrap_multiline_text(probe, content, f_try, inner_max_w)
            tw, th = _measure_lines(probe, l_try, f_try, 0)
            font, lines, text_w, text_h = f_try, l_try, tw, th
            if tw <= inner_max_w:
                break

    box_w = max(target_w, text_w + 2 * pad_x) if st.shape != "none" else max(40, text_w + 16)
    box_h = text_h + 2 * pad_y if st.shape != "none" else max(30, text_h + 16)
    if st.shape == "circle":
        side = max(box_w, box_h)
        box_w = side
        box_h = side

    surf = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(surf)

    if st.shape != "none":
        bg_rgba = _parse_hex_rgba(st.sticker_color, 255, (201, 166, 172))
        if st.shape == "pill":
            radius = box_h // 2
            draw.rounded_rectangle([0, 0, box_w - 1, box_h - 1], radius=radius, fill=bg_rgba)
        elif st.shape == "rounded_rect":
            radius = min(28, box_h // 3)
            draw.rounded_rectangle([0, 0, box_w - 1, box_h - 1], radius=radius, fill=bg_rgba)
        elif st.shape == "circle":
            draw.ellipse([0, 0, box_w - 1, box_h - 1], fill=bg_rgba)

    text_rgba = _parse_hex_rgba(st.text_color, 255, (92, 22, 36))
    line_gap = max(6, int(getattr(font, "size", 32) * 0.2))
    cur_y = (box_h - text_h) // 2
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        lw = max(0, bbox[2] - bbox[0])
        lh = max(0, bbox[3] - bbox[1])
        lx = (box_w - lw) // 2 - bbox[0]
        draw.text((lx, cur_y - bbox[1]), line, font=font, fill=text_rgba)
        cur_y += lh + line_gap

    return _apply_sticker_transforms(surf, st.mirror, st.rotation, st.opacity)


def render_static_stickers_png(
    stickers: list[StickerItem],
    stickers_dir: Path | None,
    out_path: Path,
    assets_dir: Path | None = None,
    canvas_w: int = CANVAS_W,
    canvas_h: int = CANVAS_H,
) -> Path | None:
    """Composite all static text & image stickers onto a single 1920x1080 RGBA PNG."""
    static_items = [s for s in stickers if s.kind in ("text", "image")]
    if not static_items:
        return None

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    rendered_any = False

    for st in static_items:
        surf: Image.Image | None = None
        if st.kind == "text":
            surf = _render_text_sticker_surface(st, assets_dir, canvas_w)
        elif st.kind == "image" and st.asset_filename and stickers_dir:
            asset_path = stickers_dir / Path(st.asset_filename).name
            if asset_path.exists() and asset_path.is_file():
                with Image.open(asset_path) as raw:
                    img = ImageOps.exif_transpose(raw).convert("RGBA")
                    target_w = max(32, int(round(canvas_w * (st.width_pct / 100.0))))
                    ratio = target_w / max(1, img.width)
                    target_h = max(16, int(round(img.height * ratio)))
                    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                    surf = _apply_sticker_transforms(img, st.mirror, st.rotation, st.opacity)

        if surf is None:
            continue

        cx = int(round(canvas_w * (st.x_pct / 100.0)))
        cy = int(round(canvas_h * (st.y_pct / 100.0)))
        paste_x = cx - surf.width // 2
        paste_y = cy - surf.height // 2

        layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        layer.paste(surf, (paste_x, paste_y), surf)
        canvas = Image.alpha_composite(canvas, layer)
        rendered_any = True

    if not rendered_any:
        return None

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return out_path
