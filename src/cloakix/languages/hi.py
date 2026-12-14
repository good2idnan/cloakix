"""Hindi introductions, titles and identifier labels."""

from __future__ import annotations

import re

from cloakix.packs import LanguagePack
from cloakix.recognizers.introductions import IntroductionRecognizer, SubjectNameRecognizer

_CUE = re.compile(
    r"(?<![\w\u0900-\u0963])(?:मेरा\s+नाम|(?:मरीज़?|रोगी|उनका|इनका)(?:\s+का)?\s+नाम"
    r"|डॉक्टर|डॉ|श्रीमान|श्रीमती|श्री|सुश्री|मरीज़?|रोगी|नाम(?=[ \t]*[:：]))"
    r"(?:[.॰]?[ \t]*[:：][ \t]*|[.॰]?[ \t]+|[.॰])"
)
# Devanagari vowel signs, virama, nukta and other combining marks stay with each word.
_WORD = re.compile(r"[\u0904-\u0939\u0958-\u0961][\u0900-\u0963]{1,47}(?![\u0900-\u0963])")
_STOP = frozenset(
    """
है हैं हूं हूँ था थी थे आज कल से को में ने के की का और पर भी तो एक तक इस यह वह
लिए अच्छा अच्छी अच्छे बहुत नहीं दर्द दवा कैसे क्या कब अब यहाँ यहां नाम नंबर संख्या
रोगी मरीज मरीज़ डॉक्टर साहब जी देख ठीक आए आई आया आएंगे गई रहा रही बुलाएँ कृपया
लिखें बताएं बताइए अस्पताल समय चाहिए उपलब्ध इलाज पास मेरा
""".split()
)

_SUBJECT_STOP = _STOP.union(
    "दो कुछ सब लोग कई बहुत सभी बच्चे रक्त खून जाँच जांच परीक्षण टेस्ट लैब टीम हम आप वे "
    "मेरी आपकी उसकी हमारे उनके हमारी उनकी घर फ़ोन फोन रिपोर्ट श्रीमान श्रीमती श्री सुश्री डॉ".split()
)
_PREDICATE = (
    r"(?:अस्पताल[ \t]+)?(?:आए|आयीं?|आईं?|आया|आएंगे|आएँगे|गईं?|गए|गया|जाएंगे|जाएँगे)"
    r"|घर[ \t]+पर|की[ \t]+(?:रिपोर्ट|फ़ाइल|फाइल)"
    r"|ने[ \t]+(?:फ़ोन|फोन|कॉल|कहा)|से[ \t]+बात|को[ \t]+बुलाएँ"
)

PACK = LanguagePack(
    code="hi",
    name="Hindi",
    context={
        "PHONE": ["फ़ोन", "फोन", "मोबाइल", "संपर्क", "दूरभाष"],
        "PASSPORT": ["पासपोर्ट"],
        "ADDRESS": ["पिन कोड", "पिनकोड", "डाक कोड"],
        "REFERENCE": ["बुकिंग नंबर", "रसीद संख्या", "संदर्भ संख्या", "टिकट नंबर"],
        "BANK_ACCOUNT": ["खाता संख्या", "खाता नंबर"],
    },
    recognizers=lambda: [
        IntroductionRecognizer("hi_introduction", _CUE, _WORD, _STOP),
        SubjectNameRecognizer("hi_subject", _WORD, _SUBJECT_STOP, "आज|कल", _PREDICATE),
    ],
)
