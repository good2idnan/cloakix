# Register a recognizer for one application

Pass trusted Python code to `Masker` at construction. This example adds a staff badge.
The pattern alone scores 0.25. A nearby label adds 0.35 and clears the default 0.5 threshold.

```python
from cloakix import EntityInfo, Masker, RecognizerPack
from cloakix.recognizers.base import Pattern, PatternRecognizer

badges = RecognizerPack(
    entities=[EntityInfo("BADGE", "Staff badge")],
    context={"BADGE": ["badge", "بطاقة"]},
    recognizers=lambda: [
        PatternRecognizer(
            "staff_badge", "BADGE", [Pattern(r"\bB[0-9]{4}\b", 0.25)],
            context_key="BADGE",
        )
    ],
    priority_before={"BADGE": "ID_NUMBER"},
)
masker = Masker(ner=False, custom_packs=[badges])
assert masker.mask("badge B1234").text == "badge <BADGE_1>"
assert masker.mask("B1234").entities == []
```

A factory creates fresh recognizers for each instance. For more complex logic, subclass
`Recognizer` and implement `analyze(data)` returning a list of `Detection` objects in
normalized `data.text` coordinates. `data.segments` has the routed language spans.
Use nonempty half-open offsets and scores from zero through one. Cloakix maps those
spans back to the original text. A custom type can precede a built-in type on equal
coverage and score. Higher scores and full coverage still win. New types follow the
built-in list by default.

The read-only `masker.entity_catalog` drives the injected FastAPI app
(`create_app(masker)`), including `/v1/entities` and known-value validation.
The module-level registry and other instances stay unchanged. Keep app extensions
in trusted server configuration. Do not accept Python or patterns from API requests.
