"""Crisp vector SVG icon renderer (CairoSVG -> RGBA Pillow Image) for Likhitfa.

Renders:
- Real T-shirt SVG icons (solid, dual-color split, or avoid slash) for 06:00 lucky colors
- 12 authentic Zodiac glyph SVG icons (ราศีเมษ–มีน) for 11:30 daily zodiac rankings
- Crisp Gold / Silver / Bronze Crown & Medal SVG badges (replacing ugly raw numbered circles)
"""
from __future__ import annotations

from io import BytesIO
from PIL import Image

try:
    import cairosvg  # type: ignore
except Exception:  # pragma: no cover
    cairosvg = None

# Minimal, unmistakable crisp vector SVG paths for all 12 Zodiac signs (24x24 viewBox)
ZODIAC_SVG_PATHS: dict[str, str] = {
    "เมษ": '<path d="M12 20V9M12 9c0-3-2-5-4.5-5S3 6 3 8.5c0 1.5.8 2.5 2 2.5M12 9c0-3 2-5 4.5-5S21 6 21 8.5c0 1.5-.8 2.5-2 2.5" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>',
    "พฤษภ": '<circle cx="12" cy="14" r="6" stroke="{c}" stroke-width="2.2" fill="none"/><path d="M6 4c0 3 2.5 4.5 6 4.5S18 7 18 4" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>',
    "เมถุน": '<path d="M5 4h14M5 20h14M9 4v16M15 4v16" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>',
    "กรกฎ": '<circle cx="7.5" cy="9" r="3" stroke="{c}" stroke-width="2.2" fill="none"/><circle cx="16.5" cy="15" r="3" stroke="{c}" stroke-width="2.2" fill="none"/><path d="M9.5 7c4-2 8.5-1 11 2.5M14.5 17c-4 2-8.5 1-11-2.5" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>',
    "สิงห์": '<circle cx="7.5" cy="14.5" r="3.5" stroke="{c}" stroke-width="2.2" fill="none"/><path d="M10.5 12c0-4 2.5-7 5.5-7s4.5 2.5 4.5 5-2 4.5-2 7.5c0 1.5 1 2.5 2.2 2.5" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>',
    "กันย์": '<path d="M4 6v10M4 10c0-3 3-4 4-1v7M8 10c0-3 3-4 4-1v7M12 10c0-3 3.5-4 4.5-1v6c0 3 2 5 4.5 5M16.5 12c2.5-1 4.5 1 3 4-1.5 3-5 4.5-7.5 4.5" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round"/>',
    "ตุลย์": '<path d="M4 18h16M4 14h4.5a3.5 3.5 0 1 1 7 0H20" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>',
    "พิจิก": '<path d="M4 6v10M4 10c0-3 3-4 4-1v7M8 10c0-3 3-4 4-1v7M12 10c0-3 3-4 4-1v8c0 2 1.2 3 3 3l2-2m0 0-3-1m3 1-1 3" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    "ธนู": '<path d="M5 19 19 5M12 5h7v7M7 12l5 5" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    "มังกร": '<path d="M4 6v9M4 9c0-2.5 3.5-3.5 4.5 0v8c0 2 1.5 3 3 3M8.5 9c0-2.5 4-3.5 4.5 0v5a4 4 0 1 0 7 2c0-2.5-2-3.5-4-2" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round"/>',
    "กุมภ์": '<path d="m3 9 3-3 3 3 3-3 3 3 3-3 3 3M3 16l3-3 3 3 3-3 3 3 3-3 3 3" stroke="{c}" stroke-width="2.1" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    "มีน": '<path d="M6 4c4 4 4 12 0 16M18 4c-4 4-4 12 0 16M4 12h16" stroke="{c}" stroke-width="2.2" fill="none" stroke-linecap="round"/>',
}

_FALLBACK_ORDER = ("เมษ", "สิงห์", "ตุลย์", "มังกร", "กรกฎ", "ธนู")


def render_svg_to_image(svg: str, size: tuple[int, int]) -> Image.Image:
    """Rasterizes SVG markup cleanly into an RGBA Pillow image."""
    w, h = size
    if cairosvg is not None:
        png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=w, output_height=h)
        return Image.open(BytesIO(png)).convert("RGBA")
    return Image.new("RGBA", (w, h), (0, 0, 0, 0))


def render_tshirt_icon(
    color_left: str,
    color_right: str | None = None,
    *,
    avoid: bool = False,
    size: int = 180,
) -> Image.Image:
    """Renders a sleek vector T-shirt SVG (solid or dual-color split) with optional avoid badge."""
    c1 = color_left
    c2 = color_right or color_left
    shirt_path = (
        "M72 24 C84 40 116 40 128 24 L154 34 L184 72 L156 96 L142 78 L142 178 "
        "Q142 186 134 186 L66 186 Q58 186 58 178 L58 78 L44 96 L16 72 L46 34 Z"
    )
    if c2 != c1:
        fill_def = (
            '<defs><linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="0%">'
            f'<stop offset="50%" stop-color="{c1}"/><stop offset="50%" stop-color="{c2}"/>'
            '</linearGradient></defs>'
        )
        fill_attr = "url(#g)"
        split_line = '<line x1="100" y1="36" x2="100" y2="185" stroke="#ffffff" stroke-width="2.5" stroke-opacity="0.7"/>'
    else:
        fill_def = ""
        fill_attr = c1
        split_line = ""

    avoid_overlay = ""
    if avoid:
        avoid_overlay = (
            '<circle cx="152" cy="150" r="32" fill="#dc2626" stroke="#ffffff" stroke-width="5"/>'
            '<line x1="136" y1="134" x2="168" y2="166" stroke="#ffffff" stroke-width="6" stroke-linecap="round"/>'
            '<line x1="168" y1="134" x2="136" y2="166" stroke="#ffffff" stroke-width="6" stroke-linecap="round"/>'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">
      {fill_def}
      <path d="{shirt_path}" transform="translate(0, 8)" fill="#020617" opacity="0.45"/>
      <path d="{shirt_path}" fill="{fill_attr}" stroke="#ffffff" stroke-width="6" stroke-linejoin="round"/>
      {split_line}
      <path d="M74 26 C86 44 114 44 126 26" fill="none" stroke="#0f172a" stroke-opacity="0.38" stroke-width="5" stroke-linecap="round"/>
      <path d="M62 80 L62 176" stroke="#ffffff" stroke-opacity="0.22" stroke-width="5" stroke-linecap="round"/>
      {avoid_overlay}
    </svg>"""
    return render_svg_to_image(svg, (size, size))


def render_zodiac_icon(text_or_sign: str, color: str = "#ffe08c", bg: str = "#172544", size: int = 128) -> Image.Image:
    """Renders an unmistakable gold Zodiac glyph inside a royal circular medallion."""
    sign_key = next((k for k in ZODIAC_SVG_PATHS if k in (text_or_sign or "")), _FALLBACK_ORDER[0])
    inner = ZODIAC_SVG_PATHS[sign_key].format(c=color)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
      <circle cx="32" cy="34" r="28" fill="#020617" opacity="0.45"/>
      <circle cx="32" cy="32" r="28" fill="{bg}" stroke="{color}" stroke-width="3.2"/>
      <circle cx="32" cy="32" r="22.5" fill="none" stroke="{color}" stroke-width="1" stroke-opacity="0.45"/>
      <g transform="translate(15, 15) scale(1.42)">{inner}</g>
    </svg>"""
    return render_svg_to_image(svg, (size, size))


def render_rank_crown_icon(rank: int, size: int = 64) -> Image.Image:
    """Renders a crisp Crown (#1), Silver Star-Medal (#2), or Bronze Ribbon (#3) SVG badge."""
    if rank == 1:
        svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
          <path d="M8 46 6 20l14 11 12-18 12 18 14-11-2 26z" fill="#facc15" stroke="#78350f" stroke-width="3" stroke-linejoin="round"/>
          <rect x="8" y="46" width="48" height="9" rx="4" fill="#eab308" stroke="#78350f" stroke-width="3"/>
          <circle cx="32" cy="12" r="4" fill="#fff7ed" stroke="#78350f" stroke-width="2"/>
          <circle cx="6" cy="19" r="3.5" fill="#fde047" stroke="#78350f" stroke-width="2"/>
          <circle cx="58" cy="19" r="3.5" fill="#fde047" stroke="#78350f" stroke-width="2"/>
        </svg>"""
    elif rank == 2:
        svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
          <path d="M22 36 16 58l16-8 16 8-6-22" fill="#38bdf8" stroke="#0c4a6e" stroke-width="2.5"/>
          <circle cx="32" cy="24" r="18" fill="#e2e8f0" stroke="#475569" stroke-width="3"/>
          <path d="m32 13 3.5 7 7.7 1.1-5.6 5.4 1.3 7.7L32 30.6l-6.9 3.6 1.3-7.7-5.6-5.4 7.7-1.1z" fill="#64748b"/>
        </svg>"""
    else:
        svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
          <path d="M22 36 16 58l16-8 16 8-6-22" fill="#fb7185" stroke="#881337" stroke-width="2.5"/>
          <circle cx="32" cy="24" r="18" fill="#f59e0b" stroke="#78350f" stroke-width="3"/>
          <path d="m32 13 3.5 7 7.7 1.1-5.6 5.4 1.3 7.7L32 30.6l-6.9 3.6 1.3-7.7-5.6-5.4 7.7-1.1z" fill="#fffbeb"/>
        </svg>"""
    return render_svg_to_image(svg, (size, size))
