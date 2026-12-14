"""Build the README demo from local Cloakix masking results.

Install the checkout, Playwright, Chrome and FFmpeg. Run with --gif for the
README animation or --movie for the MP4 and still. Without a format option,
write proof frames only. Open scripts/demo.html to preview offline.
"""

import argparse
import base64
import json
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from cloakix import Masker

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT.parent / "docs" / "assets"
PLAYER = ROOT / "demo.html"
EXAMPLES = [
    ("English", "Email nora@example.org"),
    ("Arabic", "جوالي ٠٥٥١٢٣٤٥٦٧"),
    ("Urdu", "میرا نام حنا ملک ہے۔"),
    ("Roman Urdu", "Mera naam Hina hai."),
    ("Hindi", "मेरा नाम रवि है।"),
    ("French", "N° de dossier 67231"),
    ("German", "Ich heiße Max Weber."),
    ("Spanish", "Pasaporte AB1234567"),
]


def compose():
    masker = Masker(languages=["ar", "en", "ur", "hi", "fr", "de", "es"], ner=False)
    rows = []
    for lang, line in EXAMPLES:
        result = masker.mask(line)
        (entity,) = result.entities
        prefix, suffix = line[: entity.start], line[entity.end :]
        tag = result.text.removeprefix(prefix).removesuffix(suffix)
        assert tag == f"<{entity.type}_1>"
        rows.append(
            dict(
                lang=lang,
                prefix=prefix,
                suffix=suffix,
                value=line[entity.start : entity.end],
                token=tag,
                direction="rtl" if lang in ("Urdu", "Arabic") else "ltr",
            )
        )
    # Keep the player standalone. Refresh only its embedded logo and sample data.
    html = PLAYER.read_text("utf8")
    logo = (ASSETS / "cloakix.svg").read_text("utf8").rstrip()
    start = html.index("<svg ")
    end = html.index("</svg>", start) + len("</svg>")
    demo = html[:start] + logo + html[end:]
    start = demo.index("const samples=") + len("const samples=")
    end = demo.index(";\n", start)
    demo = demo[:start] + json.dumps(rows) + demo[end:]
    if demo != html:
        PLAYER.write_text(demo, "utf8")


def capture(page, t, png=False):
    uri = page.evaluate(
        """([time, png])=>{
        draw(time);
        return canvas.toDataURL(png?'image/png':'image/jpeg',.975);
    }""",
        [t, png],
    )
    return base64.b64decode(uri.split(",", 1)[1])


def make_gif(page):
    # Lossless captures let the encoder skip stationary details between frames.
    fps = 20
    page.evaluate("canvas.width=896;canvas.height=504")
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        folder = Path(temp)
        for i in range(16 * fps):
            (folder / f"{i:03}.png").write_bytes(capture(page, i / fps, True))
        common = [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-framerate",
            str(fps),
            "-i",
            str(folder / "%03d.png"),
        ]
        palette = str(folder / "palette.png")
        subprocess.run(
            [*common, "-vf", "palettegen=max_colors=224", "-frames:v", "1", palette], check=True
        )
        subprocess.run(
            [
                *common,
                "-i",
                palette,
                "-lavfi",
                "paletteuse=dither=none:diff_mode=rectangle",
                "-loop",
                "0",
                str(ASSETS / "demo.gif"),
            ],
            check=True,
        )


def render(args):
    compose()
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome")
        page = b.new_page()
        page.on("pageerror", lambda err: print(err))
        page.goto(PLAYER.as_uri() + "?frame=0")
        if args.gif:
            make_gif(page)
        elif not args.movie:
            folder = ROOT.parent / ".venv" / "motion-review"
            folder.mkdir(exist_ok=True)
            page.evaluate("canvas.width=1024;canvas.height=576")
            for t in args.proofs:
                (folder / f"{t:g}.png").write_bytes(capture(page, t, True))
        else:
            fps = 30
            cmd = [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "image2pipe",
                "-framerate",
                str(fps),
                "-vcodec",
                "mjpeg",
                "-i",
                "pipe:0",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "16",
                "-threads",
                "5",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(ASSETS / "demo.mp4"),
            ]
            with subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:
                for i in range(16 * fps):
                    ff.stdin.write(capture(page, i / fps))
                    if i % 90 == 0:
                        print("frame", i, flush=True)
                ff.stdin.close()
                if ff.wait():
                    raise RuntimeError("Video encode failed")
            (ASSETS / "demo-still.png").write_bytes(capture(page, 0.1, True))
        b.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--movie", action="store_true")
    parser.add_argument("--gif", action="store_true")
    parser.add_argument(
        "--proofs",
        nargs="+",
        type=float,
        default=[0, 1.9, 2.4, 3.1, 4.2, 5.6, 6.9, 8.25, 10.6, 14.6],
    )
    render(parser.parse_args())
