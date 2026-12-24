"""Show how many sentences each grammar pattern finds, with a few examples, to check patterns.yaml.

    python scripts/check_patterns.py            # all patterns, 3 examples each
    python scripts/check_patterns.py tabata 10  # one pattern, 10 examples
"""

import sys

from polyglot.dictionary import load_dictionary
from polyglot.engine.patterns import load_patterns
from polyglot.langpack import load_pack

PACK = "papiamentu_cw"


def main() -> None:
    pack = load_pack(PACK)
    bank = load_patterns(load_dictionary(PACK), PACK)
    only = sys.argv[1] if len(sys.argv) > 1 else None
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    for it in pack.items_by_difficulty():
        if it.kind != "pattern" or (only and it.id != only):
            continue
        hits = bank.sentences_for(it.id)
        course = [h for h in hits if h[0].authored]
        print(f"{it.difficulty} {it.id:22} {len(hits):5} found ({len(course)} course sentences)")
        for s, m in (course[:n] or hits[:n]):
            print("      ", " ".join(f"[{w}]" if i in m.keys else w for i, w in enumerate(s.words)))
    missing = [it.id for it in pack.items.values() if it.kind == "pattern" and it.id not in bank.specs]
    if missing:
        print("no spec:", missing)


if __name__ == "__main__":
    main()
