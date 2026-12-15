"""Build the README demo from local Cloakix results.

Install the checkout, Playwright, Chrome and FFmpeg. Run with --gif for the
README animation or --movie for the MP4 and still. Without a format option,
write proof frames only. Open scripts/demo.html to preview offline.

Every scene is computed here: masking, file masking and a gateway round trip.
Only the model reply in the gateway scene is scripted.
"""

import argparse
import base64
import csv
import json
import re
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from cloakix import Masker
from cloakix.documents import FilePolicy, mask_file
from cloakix.gateway import Access, Gateway, Message, Policy

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT.parent / "docs" / "assets"
PLAYER = ROOT / "demo.html"
TAG = re.compile(r"<[A-Z_]+_\d+>")
PLACEHOLDER = r"\[\[cx_[a-z]+\]\]"
REDACTED = r"\[REDACTED\]"
RTL = re.compile("[؀-ۿ]")
# Each sample names the entity types Cloakix must find, so the demo cannot drift.
PAIR = [
    (
        "Arabic",
        "الدكتور خالد الحربي ممتاز، جوالي ٠٥٥١٢٣٤٥٦٧ ورقم الملف 778812",
        ["PERSON", "PHONE", "MRN"],
    ),
    (
        "English",
        "Dr. Sara Al-Qahtani, Iqama 2012345670, sara@example.com",
        ["PERSON", "NATIONAL_ID", "EMAIL"],
    ),
]
LANGUAGES = [
    ("Urdu", "میرا نام حنا ملک ہے۔", ["PERSON"]),
    ("Roman Urdu", "Mera naam Hina hai.", ["PERSON"]),
    ("Hindi", "मेरा नाम रवि है।", ["PERSON"]),
    ("French", "N° de dossier 67231", ["MRN"]),
    ("German", "Ich heiße Max Weber.", ["PERSON"]),
    ("Spanish", "Pasaporte AB1234567", ["PASSPORT"]),
]
VISITS = [
    ["visit", "account", "notes"],
    ["V-101", "SA0380000000608010167519", "Call back on 0551234567"],
    ["V-102", "AE070331234567890123456", "جوالي ٠٥٥٩٩٩٨٨٧٧ ورقم الملف 778812"],
]
FILE_COMMAND = "cloakix file visits.csv masked.csv --redact account --scan notes"
PROMPT = "Dr. Sara Al-Qahtani asked us to call 0551234567."
API_TEXT = "Call me on +971 50 123 4567"
# From the README performance table, measured on 750 synthetic comments.
STATS = [
    ["99.3%", "identifiers masked"],
    ["0 / 150", "clean texts changed"],
    ["~45 ms", "per request on CPU"],
]


def line(segs, lang=None):
    text = "".join(s.get("t", s.get("v", "")) for s in segs)
    return {"lang": lang, "direction": "rtl" if RTL.search(text) else "ltr", "segs": segs}


def tagged(masker, lang, text, expected):
    result = masker.mask(text)
    entities = sorted(result.entities, key=lambda e: e.start)
    assert [e.type for e in entities] == expected, (lang, entities)
    segs, pos, delta = [], 0, 0
    for e in entities:
        if e.start > pos:
            segs.append({"t": text[pos : e.start]})
        tag = TAG.match(result.text, e.start + delta).group()
        segs.append({"v": text[e.start : e.end], "k": tag})
        delta += len(tag) - (e.end - e.start)
        pos = e.end
    if pos < len(text):
        segs.append({"t": text[pos:]})
    assert "".join(s.get("t") or s["k"] for s in segs) == result.text
    return line(segs, lang)


def align(original, masked, marker):
    """Pair each marker in the masked text with the original value it replaced."""
    parts = re.split(f"({marker})", masked)
    segs, pos, last = [], 0, len(parts) - 1
    for i in range(0, len(parts), 2):
        text = parts[i]
        if i:
            assert text or i == last, "adjacent markers are ambiguous"
            end = len(original) - len(text) if i == last else original.index(text, pos + 1)
            segs.append({"v": original[pos:end], "k": parts[i - 1]})
            pos = end
        assert original.startswith(text, pos)
        if text:
            segs.append({"t": text})
        pos += len(text)
    assert pos == len(original)
    return segs


def file_story():
    with tempfile.TemporaryDirectory() as temp:
        source, target = Path(temp, "visits.csv"), Path(temp, "masked.csv")
        with source.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(VISITS)
        result = mask_file(source, target, fields=FilePolicy(redact=("account",), scan=("notes",)))
        with target.open(encoding="utf-8", newline="") as f:
            masked = list(csv.reader(f))
    assert masked[0] == VISITS[0]
    rows = [
        [
            line(align(cell, out, REDACTED)) if out != cell else line([{"t": cell}])
            for cell, out in zip(before, after, strict=True)
        ]
        for before, after in zip(VISITS[1:], masked[1:], strict=True)
    ]
    summary = (
        f"{result.records} records · {result.replacements} values masked · other columns unchanged"
    )
    return {"command": FILE_COMMAND, "header": VISITS[0], "rows": rows, "summary": summary}


def short(placeholder):
    return placeholder[:9] + "…]]"


def gateway_story():
    sent = {}

    def scripted_model(messages):
        # Stands in for an LLM and answers with the placeholders it received.
        sent["prompt"] = messages[-1].content
        name, phone = re.findall(PLACEHOLDER, sent["prompt"])
        yield f"Please call {name} on {phone} today."

    access = Access("demo", "summary", restore=True)
    gateway = Gateway(Policy(Masker(ner=False)), provider=scripted_model)
    session = gateway.sessions.create(access)
    try:
        answer = gateway.complete(access, [Message("user", PROMPT)], session_id=session)
        restored = gateway.sessions.restore(session, access, answer.exchange_id, answer.text)
    finally:
        gateway.sessions.delete(session, access)
    user = [
        {"v": s["v"], "k": short(s["k"])} if "v" in s else s
        for s in align(PROMPT, sent["prompt"], PLACEHOLDER)
    ]
    reply = []
    for i, part in enumerate(re.split(f"({PLACEHOLDER})", answer.text)):
        if i % 2:
            reply.append({"v": short(part), "k": short(part), "vs": "tag"})
        elif part:
            reply.append({"t": part})
    back = [
        {"v": short(s["k"]), "k": s["v"], "vs": "tag", "ks": "restored"} if "v" in s else s
        for s in align(restored, answer.text, PLACEHOLDER)
    ]
    return {"user": line(user), "reply": line(reply), "restored": line(back)}


def api_story(masker):
    masked = json.dumps(masker.mask(API_TEXT).text, ensure_ascii=False)
    return {
        "command": "docker run -d -p 8000:8000 cloakix",
        "request": json.dumps({"text": API_TEXT}, ensure_ascii=False),
        "response": '{"masked_text": ' + masked + ', "entities": […]}',
        "stats": STATS,
    }


def compose():
    masker = Masker(languages=["ar", "en", "ur", "hi", "fr", "de", "es"], ner=False)
    story = {
        "pair": [tagged(masker, *row) for row in PAIR],
        "langs": [tagged(masker, *row) for row in LANGUAGES],
        "file": file_story(),
        "gateway": gateway_story(),
        "api": api_story(masker),
    }
    # Keep the player standalone. Refresh only its embedded logo and story data.
    html = PLAYER.read_text("utf8")
    logo = (ASSETS / "cloakix.svg").read_text("utf8").rstrip()
    start = html.index("<svg ")
    end = html.index("</svg>", start) + len("</svg>")
    demo = html[:start] + logo + html[end:]
    start = demo.index("const story=") + len("const story=")
    end = demo.index(";\n", start)
    demo = demo[:start] + json.dumps(story) + demo[end:]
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


def make_gif(page, fps):
    # Lossless captures let the encoder skip stationary details between frames.
    page.evaluate("canvas.width=896;canvas.height=504")
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        folder = Path(temp)
        for i in range(round(page.evaluate("DUR") * fps)):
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


def make_movie(page):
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
        for i in range(round(page.evaluate("DUR") * fps)):
            ff.stdin.write(capture(page, i / fps))
            if i % 90 == 0:
                print("frame", i, flush=True)
        ff.stdin.close()
        if ff.wait():
            raise RuntimeError("Video encode failed")
    (ASSETS / "demo-still.png").write_bytes(capture(page, 0.1, True))


def render(args):
    compose()
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome")
        page = b.new_page()
        page.on("pageerror", lambda err: print(err))
        page.goto(PLAYER.as_uri() + "?frame=0")
        if args.gif:
            make_gif(page, args.fps)
        elif args.movie:
            make_movie(page)
        else:
            folder = ROOT.parent / ".venv" / "motion-review"
            folder.mkdir(exist_ok=True)
            page.evaluate("canvas.width=1024;canvas.height=576")
            for t in args.proofs:
                (folder / f"{t:g}.png").write_bytes(capture(page, t, True))
        b.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--movie", action="store_true")
    parser.add_argument("--gif", action="store_true")
    parser.add_argument("--fps", type=int, default=20, help="GIF frame rate")
    parser.add_argument(
        "--proofs",
        nargs="+",
        type=float,
        default=[0, 4.6, 5.8, 9.4, 13.2, 14.2, 17.6, 19.2, 21.6, 22.9],
    )
    render(parser.parse_args())
