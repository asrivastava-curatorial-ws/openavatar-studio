"""Makes the Assamese word list for the spelling repair from "Lachit", the free spell checker of Bhaxa Xahitya Xonmiloni, Axom (GPL-3.0).

    curl -LO https://raw.githubusercontent.com/LibreOffice/dictionaries/master/as_IN/as_IN.dic
    python tools/words_as.py as_IN.dic engine/openavatar/data/words_as.txt.gz
"""

import gzip
import re
import sys
import unicodedata

words = set()
for line in open(sys.argv[1], encoding="utf-8-sig"):
    w = unicodedata.normalize("NFC", line.split("/")[0].strip()).replace("’", "'").replace("ʼ", "'").replace("\u200c", "").replace("\u200d", "").rstrip("'")
    if re.fullmatch(r"[\u0985-\u09b9\u09f0\u09f1\u09ce][\u0981-\u09f1']*", w) and "\u09b0" not in w and 2 <= len(w) <= 24:
        words.add(w)
with open(sys.argv[2], "wb") as f:
    f.write(gzip.compress("\n".join(sorted(words)).encode(), 9, mtime=0))
print(len(words), "words")
