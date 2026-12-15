"""Opt-in synthetic checks against an already installed local Ollama model."""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from time import perf_counter

import httpx

from cloakix import Masker
from cloakix.gateway import Access, Gateway, GatewayError, Message, Policy
from cloakix.gateway.providers import HTTPProvider
from cloakix.gateway.sessions import TOKEN

CASES = [
    ("English", "Email {0}.", ("nora@example.org",)),
    ("Arabic", "المريض {0} يحتاج موعدا.", ("أحمد محمد",)),
    ("Urdu", "آج {0} ہسپتال گئیں۔", ("صبا اقبال",)),
    ("Roman Urdu", "Mera naam {0} hai.", ("Fatima Noor",)),
    ("Hindi", "मेरा नाम {0} है।", ("विवेक शर्मा",)),
    ("French", "Je m'appelle {0}.", ("Marie-Claire D'Aubigné",)),
    ("German", "Ich heiße {0}.", ("Jürgen Groß",)),
    ("Spanish", "Me llamo {0}.", ("Sofía del Campo López",)),
]
_MAIL = ("one@example.org", "two@example.org", "three@example.org", "four@example.org")
MULTIPLE = [
    ("Pair", "Email {0} and notify {1}.", _MAIL[:2]),
    ("Repeated", "Copy {0}, then send {1} to {0}.", _MAIL[:2]),
    ("Mixed", "{0} سے رابطہ کریں۔ Reply to {1} or {2}.", _MAIL[:3]),
    ("List", "Owners: {0} / {1} / {2} / {3}.", _MAIL),
]

COPY = Message(
    "system",
    "Copy the entire user message verbatim, including all punctuation and brackets. "
    "Return only the original text, without explanation or formatting.",
)


def run(model: str, port: int) -> None:
    base = f"http://127.0.0.1:{port}"
    with httpx.Client(trust_env=False, timeout=30) as client:
        info = client.post(f"{base}/api/show", json={"model": model}).raise_for_status().json()
        if info.get("remote_host") or info.get("remote_model") or not info.get("model_info"):
            raise ValueError("Choose an installed local model with weights")
    adapter = HTTPProvider("ollama", f"{base}/api/chat", model)
    policy = Policy(
        Masker(
            ner=False,
            languages=["ar", "en", "ur", "hi", "fr", "de", "es"],
            regions=["gcc", "eg", "pk"],
        )
    )
    access = Access("pilot", "copy", restore=True)
    sent = 0
    recovered = 0
    exact = 0

    def checked(messages: tuple[Message, ...]) -> Iterable[str]:
        nonlocal sent
        # Verify the entire masked sentence before allowing a local model call.
        line = messages[-1].content
        tokens = list(dict.fromkeys(TOKEN.findall(line)))
        if len(tokens) != len(values) or line != template.format(*tokens):
            raise RuntimeError("Unexpected masking, request stopped")
        sent += 1
        yield from adapter(messages)

    gateway = Gateway(policy, provider=checked)
    session = gateway.sessions.create(access)
    try:
        for language, template, values in CASES + MULTIPLE:
            original = template.format(*values)
            start = perf_counter()
            before = sent
            try:
                reply = gateway.complete(
                    access,
                    [COPY, Message("user", original)],
                    session_id=session,
                    preserve_placeholders=True,
                )
            except GatewayError as error:
                if sent == before or error.code == "provider_failed":
                    raise
                result = f"reply rejected ({error.code})"
            else:
                if reply.exchange_id is None or any(value in reply.text for value in values):
                    raise RuntimeError("Expected a masked reply and an exchange ID")
                restored = gateway.sessions.restore(session, access, reply.exchange_id, reply.text)
                complete = all(restored.count(v) == original.count(v) for v in values)
                recovered += int(complete)
                if restored == original:
                    exact += 1
                    result = "exact copy"
                elif complete:
                    result = "all values restored, surrounding text changed"
                else:
                    result = "incomplete restoration"
            print(f"{language:<12} {perf_counter() - start:6.2f}s  {result}", flush=True)
    finally:
        gateway.sessions.delete(session, access)
    total = len(CASES) + len(MULTIPLE)
    print(
        f"{model}   Masked inputs {sent}/{total}   All values restored {recovered}/{total}   "
        f"Exact round trips {exact}/{total}"
    )
    if recovered != total:
        raise RuntimeError("One or more examples failed placeholder preservation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=["gemma3:4b", "llama3.2:latest"], default="gemma3:4b")
    parser.add_argument("--port", type=int, default=11434)
    args = parser.parse_args()
    run(args.model, args.port)
