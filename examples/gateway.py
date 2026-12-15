"""Local round trip. Run python examples/gateway.py from an installed checkout."""

from cloakix import Masker
from cloakix.gateway import Access, Gateway, Message, Policy


def main() -> None:
    # SDK identities belong to trusted application code. Use the authenticated
    # HTTP gateway if the client is outside this trust boundary.
    access = Access("demo", "summary", restore=True)
    gateway = Gateway(Policy(Masker(ner=False)))
    session = gateway.sessions.create(access)
    try:
        original = "Send the report to nora@example.org."
        answer = gateway.complete(access, [Message("user", original)], session_id=session)
        assert "nora@example.org" not in answer.text
        assert answer.exchange_id is not None
        restored = gateway.sessions.restore(session, access, answer.exchange_id, answer.text)
        assert restored == original
        print("Local echo received masked text. One-time restoration matched the original.")
    finally:
        gateway.sessions.delete(session, access)


if __name__ == "__main__":
    main()
