"""Rebuild the README animation and reduced-motion still from the local rules engine.

Install with `pip install -e . pillow playwright`, then `playwright install chromium`.
Run `python scripts/render_demo.py` or pass `--channel chrome` to use installed Chrome.
"""

from __future__ import annotations

import argparse
from io import BytesIO
from pathlib import Path
from unicodedata import bidirectional

from PIL import Image
from playwright.sync_api import Page, sync_playwright

from cloakix import Masker

TEMPLATE = Path(__file__).with_name("demo.html").resolve()
ASSETS = TEMPLATE.parent.parent / "docs" / "assets"
SCENES = [
    (
        ["Arabic", "English"],
        ["ar", "ar", "en"],
        "اسمي نورة الحربي\nجوالي ٠٥٥١٢٣٤٥٦٧\nEmail nora@example.org",
    ),
    (
        ["Urdu", "Roman Urdu", "Hindi"],
        ["ur", "ur-Latn", "hi"],
        "میرا نام صبا اقبال ہے۔\nMera naam Ali Khan hai.\nफ़ाइल नंबर ४८२१३",
    ),
    (
        ["French", "German", "Spanish"],
        ["fr", "de", "es"],
        "N° de dossier 67231\nIch heiße Max Weber.\nPasaporte AB1234567",
    ),
]


def demo_rows(masker: Masker, text: str) -> list[dict[str, str]]:
    """Each storyboard line highlights one identifier from a single masking call."""
    result = masker.mask(text)
    rows = []
    start = 0
    for line, masked, entity in zip(
        text.splitlines(), result.text.splitlines(), result.entities, strict=True
    ):
        if not start <= entity.start < entity.end <= start + len(line):
            raise ValueError("Update the storyboard to match the detected spans")
        prefix, suffix = line[: entity.start - start], line[entity.end - start :]
        # Values of the same type may recur as scenes evolve. Read the actual tag.
        token = masked.removeprefix(prefix).removesuffix(suffix)
        if masked != prefix + token + suffix or not token.startswith(f"<{entity.type}_"):
            raise ValueError("The masked line no longer matches its detected entity")
        rows.append(
            dict(
                prefix=prefix,
                value=text[entity.start : entity.end],
                suffix=suffix,
                token=token,
                direction="rtl" if bidirectional(line[0]) in {"R", "AL"} else "ltr",
            )
        )
        start += len(line) + 1
    return rows


def capture(page: Page, time: float) -> Image.Image:
    page.evaluate("drawFrame", time)
    return Image.open(BytesIO(page.screenshot())).convert("RGB")


def brand_exports(page: Page, dest: Path) -> None:
    """Export the editable mark and transparent wordmarks from the same master."""
    source = (ASSETS / "cloakix.svg").read_text(encoding="utf-8")
    icon = source.split('  <g class="type"', 1)[0].replace("444 100", "100 100")
    (dest / "cloakix-mark.svg").write_text(icon + "</svg>\n", encoding="utf-8")
    page.set_viewport_size({"width": 1776, "height": 400})
    page.set_content('<body style="margin:0">' + source + "</body>")
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        page.screenshot(path=dest / f"cloakix-{theme}.png", omit_background=True)


def render(channel: str | None, previews: Path | None) -> None:
    masker = Masker(languages=["ar", "en", "ur", "hi", "fr", "de", "es"], ner=False)
    if previews:
        previews.mkdir(exist_ok=True, parents=True)
    frames = []
    delays = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        page = browser.new_page(viewport={"width": 1120, "height": 480}, color_scheme="light")
        page.goto(TEMPLATE.as_uri())
        for index, (languages, codes, text) in enumerate(SCENES):
            rows = demo_rows(masker, text)
            for row, code in zip(rows, codes, strict=True):
                row["lang"] = code
            page.evaluate(
                "showScene",
                dict(languages=languages, rows=rows, index=index, total=len(SCENES)),
            )
            if previews:
                for t in [0.65, 1.55]:
                    capture(page, t).save(previews / f"{index}-{t}.png")
                continue
            for tick in range(40):
                frame = capture(page, tick / 20)
                if index == 0 and tick == 31:
                    frame.save(ASSETS / "demo-still.png", optimize=True)
                if not frames:
                    palette = capture(page, 1.55).quantize(colors=128)
                frames.append(frame.quantize(palette=palette, dither=Image.Dither.NONE))
                delays.append(2650 if tick == 31 else 50)
        brand_exports(page, previews or ASSETS)
        browser.close()

    if not previews:
        # Viewers that show only frame zero see the complete first comparison.
        frames = frames[31:] + frames[:31]
        delays = delays[31:] + delays[:31]
        frames[0].save(
            ASSETS / "demo.gif",
            save_all=True,
            append_images=frames[1:],
            duration=delays,
            loop=0,
            disposal=1,
            optimize=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", help="Installed Chromium channel, such as chrome or msedge")
    parser.add_argument("--previews", type=Path, help="Write proof frames only to this directory")
    args = parser.parse_args()
    render(args.channel, args.previews)
