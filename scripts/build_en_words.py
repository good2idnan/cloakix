"""Rebuild src/cloakix/data/en_words.txt from the pinned English NER model's vocabulary.

Run: HF_HUB_OFFLINE=1 python scripts/build_en_words.py   (needs cloakix[ner] and the cached model)
"""

from pathlib import Path

from transformers import AutoTokenizer

from cloakix.languages.en import NER_MODEL

HEADER = [
    "# English words (lower case, 2+ letters) from the WordPiece vocabulary of BERT base cased",
    "# (google-bert/bert-base-cased, Apache License 2.0; the vocabulary of dslim/bert-base-NER).",
    "# Used to tell everyday words from names. Regenerate with scripts/build_en_words.py.",
]


def main() -> None:
    tok = AutoTokenizer.from_pretrained(NER_MODEL.model_id, revision=NER_MODEL.revision)
    words = sorted(
        w for w in tok.get_vocab() if w.isascii() and w.isalpha() and w.islower() and len(w) >= 2
    )
    out = Path(__file__).resolve().parents[1] / "src" / "cloakix" / "data" / "en_words.txt"
    out.write_text("\n".join(HEADER + words) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(words)} words -> {out}")


if __name__ == "__main__":
    main()
