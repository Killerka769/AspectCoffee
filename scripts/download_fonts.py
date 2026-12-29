"""Скачивает локальные .woff2 шрифты (латиница + кириллица) в static/asset/fonts/.

Для каждого веса Roboto Condensed и Open Sans берёт латиницу и кириллицу из
Google Fonts (CSS2 API) и объединяет их в один woff2-файл через fontTools,
чтобы каждое имя из static/css/fonts.css покрывало оба набора символов.

Запуск (нужен Python + fonttools):
    pip install "fonttools[woff]"
    python scripts/download_fonts.py
"""

import io
import os
import urllib.request

from fontTools.merge import Merger
from fontTools.ttLib import TTFont

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE_DIR, "static", "asset", "fonts")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# slug -> требуемые веса (имена файлов берутся из static/css/fonts.css).
FONTS = {
    "roboto-condensed": [400, 500, 700, 900],
    "open-sans": [400, 500, 600, 700],
}

URL_TEMPLATE = (
    "https://cdn.jsdelivr.net/fontsource/fonts/{slug}@latest/"
    "{subset}-{weight}-normal.woff2"
)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def merge_latin_cyrillic(latin_bytes, cyrillic_bytes, out_path):
    latin_tt = TTFont(io.BytesIO(latin_bytes))
    cyrillic_tt = TTFont(io.BytesIO(cyrillic_bytes))
    merged = Merger().merge([latin_tt, cyrillic_tt])
    merged.flavor = "woff2"
    merged.save(out_path)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for slug, weights in FONTS.items():
        for weight in weights:
            try:
                latin = fetch(URL_TEMPLATE.format(slug=slug, subset="latin", weight=weight))
                cyrillic = fetch(URL_TEMPLATE.format(slug=slug, subset="cyrillic", weight=weight))
            except urllib.error.HTTPError as exc:
                print(f"[skip] {slug} {weight}: {exc}")
                continue
            out_path = os.path.join(OUT_DIR, f"{slug}-{weight}.woff2")
            merge_latin_cyrillic(latin, cyrillic, out_path)
            print(f"[ok] {out_path}")


if __name__ == "__main__":
    main()
