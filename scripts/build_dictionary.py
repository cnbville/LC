"""Build the offline dictionary and the sentence bank for the Papiamentu (Curaçao) pack.

Everything the app needs offline ends up in two plain files in the pack folder:

    dictionary.tsv   one row per word or phrase, Curaçao spelling, with translations and where they came from
    sentences.tsv    real Papiamentu sentences, with an English translation where one exists

Sources (download them first; none needs an account):

    git clone --depth 1 https://github.com/ARUBAGOV33/papiamento          # Aruban list with EN/NL/ES, CC BY 4.0
    git clone --depth 1 https://github.com/acesuares/papiamentu           # official Curaçao list with word classes
    curl -LO https://huggingface.co/datasets/google/smol/resolve/main/gatitos/pap_en.jsonl   # CC BY 4.0
    curl -LO https://huggingface.co/datasets/google/smol/resolve/main/gatitos/en_pap.jsonl
    SIB-200 pap_Latn and eng_Latn {train,dev,test}.tsv from https://huggingface.co/datasets/Davlan/sib200 (CC BY-SA 4.0)
    word-counts.tsv from the course builder (counts in Curaçao news, Èxtra, translated sentences and the Bible)

    python scripts/build_dictionary.py --aruba papiamento --buki papiamentu --gatitos . --sib sib --counts word-counts.tsv

After a change to dictionary_additions.tsv, dictionary_corrections.tsv or word_classes.txt the downloads aren't needed:

    python scripts/build_dictionary.py --by-hand
"""

from __future__ import annotations

import argparse
import collections
import csv
import glob
import io
import json
import re
import sys
import unicodedata
from pathlib import Path

from polyglot.langpack import Item, load_pack, read_yaml

PACK = Path(__file__).resolve().parent.parent / "polyglot" / "language_packs" / "papiamentu_cw"

POS = {"sus": "noun", "s": "noun", "v": "verb", "a": "adjective", "b": "adverb", "i": "interjection", "n": "number"}
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")


def bare(w: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c) or c == "\u0303")


def aruba_key(w: str) -> str:
    """Bring a Curaçao or an Aruban spelling to one rough key, so kas and cas meet."""
    w = w.lower().strip()
    w = re.sub(r"c+i[oó]n", "shon", w)
    w = re.sub(r"si[oó]n$", "shon", w)
    w = "".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c))
    w = re.sub(r"c(?=[ei])", "s", w)
    w = w.replace("ch", "#").replace("c", "k").replace("#", "ch").replace("qu", "k").replace("z", "s")
    w = w.replace("y", "i").replace("kk", "k")
    w = re.sub(r"d$", "t", w)
    w = re.sub(r"o$", "u", w)
    return w


def word_classes() -> dict[str, str]:
    """word_classes.txt: the class of the little words and others the lists leave open."""
    out: dict[str, str] = {}
    for ln in (PACK / "word_classes.txt").read_text(encoding="utf-8").splitlines():
        if ":" in ln and not ln.startswith("#"):
            cls, words = ln.split(":", 1)
            out |= dict.fromkeys(words.split(), cls.strip())
    return out


def split_gloss(s: str) -> list[str]:
    out = []
    for p in re.split(r"\s*[;|]\s*", s or ""):
        p = p.strip().strip(",")
        if p and p not in out:
            out.append(p)
    return out


def hand_table(name: str) -> list[dict]:
    lines = (PACK / name).read_text(encoding="utf-8").splitlines()
    return list(csv.DictReader((ln for ln in lines if not ln.startswith("#")), delimiter="\t"))


def norm(g: str) -> str:
    return re.sub(r"^\(?to\s+", "", g.lower().strip()).strip(" .()!")


def says(glosses: list[str], g: str) -> bool:
    """The glosses have this one already, or all its parts ("work, job")."""
    parts = lambda x: [norm(p) for p in re.split(r",\s*|\s*/\s*", x)]
    have = {norm(x) for x in glosses} | {p for x in glosses for p in parts(x)}
    return norm(g) in have or all(p in have for p in parts(g))


def taught() -> dict[str, list[tuple[Item, str]]]:
    """Every word, phrase and pattern the course teaches, with the meaning it has there."""
    out: dict[str, list[tuple[Item, str]]] = collections.defaultdict(list)
    for it in load_pack(PACK.name).items.values():
        for form, gloss in (it.senses or {it.form.lower(): it.gloss}).items():
            out[form].append((it, gloss))
    return out


def link_course(rows: list[dict]) -> None:
    """Which words are in the course, from which level, and the course's meaning of them first."""
    lessons = taught()
    rows[:] = [r for r in rows if r["word"].lower() in lessons or r["en_source"] != "course" or " " not in r["word"]]  # phrases it had once
    have = {r["word"].lower() for r in rows}
    rows += [dict.fromkeys(rows[0], "") | {"word": w, "pos": "phrase", "count": "0"} for w in lessons if " " in w and w not in have]
    for r in rows:
        its = lessons.get(r["word"].lower(), [])
        r["items"] = ",".join(it.id for it, _ in its)
        r["level"] = min((it.difficulty for it, _ in its), default="")
        glosses = split_gloss(r["en"])
        new = [g for _, meaning in its for g in split_gloss(meaning) if not says(glosses, g)]
        if new:
            r["en"] = "; ".join((new + [g for g in glosses if not says(new, g)])[:6])
            r["en_source"] = ",".join(sorted({"course", *filter(None, r["en_source"].split(","))}))


# The official list has these as part of a name (Ghana, Gran Bretaña); as a word of their own they are written small.
SMALL = {"Franses", "Gana", "Gran", "Habitante", "Hende", "Ingles", "Internet", "Kosta", "Marino", "Reunion"}


def by_hand(rows: list[dict]) -> None:
    """Corrections by hand, over whatever the lists said."""
    fixed = {r["word"]: r for r in hand_table("dictionary_corrections.tsv")}
    classes = word_classes()
    for r in rows:
        r["word"] = r["word"].lower() if r["word"] in SMALL else r["word"]
        r.update(fixed.get(r["word"], {}))
        r["pos"] = r["pos"] or classes.get(r["word"], "phrase" if " " in r["word"] else "")


def write_dictionary(rows: list[dict]) -> None:
    out = io.StringIO(newline="")
    out.write("# Offline dictionary, Curaçao spelling. Built by scripts/build_dictionary.py; see SOURCES.md.\n")
    wr = csv.DictWriter(out, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
    wr.writeheader()
    wr.writerows(rows)
    (PACK / "dictionary.tsv").write_text(out.getvalue(), encoding="utf-8", newline="")  # all of it or, after a mistake in a table, nothing


def only_by_hand() -> None:
    """Put the tables that are kept by hand over the dictionary as it is."""
    rows = hand_table("dictionary.tsv")
    have = {r["word"].lower(): r for r in rows}
    for r in hand_table("dictionary_additions.tsv"):
        w = r["word"].lower()
        if w not in have:
            have[w] = dict.fromkeys(rows[0], "") | {"word": r["word"], "count": "0"}
            rows.append(have[w])
        if not have[w]["en"]:
            have[w] |= {"en": r["en"], "en_source": "claude"}
    link_course(rows)
    by_hand(rows)
    write_dictionary(sorted(rows, key=lambda r: bare(r["word"].lower())))


def main() -> None:
    ap = argparse.ArgumentParser()
    for name in ("--aruba", "--buki", "--gatitos", "--sib", "--counts"):
        ap.add_argument(name, type=Path, required="--by-hand" not in sys.argv)
    ap.add_argument("--by-hand", action="store_true", help="only put the tables kept by hand over the dictionary as it is")
    a = ap.parse_args()
    if a.by_hand:
        return only_by_hand()

    official = [ln.strip() for ln in (PACK / "official_words.txt").read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")]
    # Three wrong matches this script once made were taken out by hand: años (Spanish for years), ko (only co-) and bano (baño).
    attested = [ln.strip() for ln in (PACK / "attested_words.txt").read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")]

    # Word classes and plurals from the official list (the "Buki di Oro" import).
    pos: dict[str, set[str]] = collections.defaultdict(set)
    plural_of: dict[str, str] = {}
    src = (a.buki / "db/migrate/20150716042350_import_buki.rb").read_text(encoding="utf-8")
    for m in re.finditer(r'VALUES \("","([^"]*)","([^"]*)","([^"]*)","([^"]*)","([^"]*)"', src):
        w, p = m.group(1).strip(), m.group(3).strip()
        if p in POS:
            pos[w.lower()].add(POS[p])
        if "-nan" in m.group(5):
            plural_of[w.lower() + "nan"] = w.lower()

    counts: dict[str, int] = {}
    with open(a.counts, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            counts[r["word"]] = sum(int(r[k] or 0) for k in ("government", "extra_news", "translated_sentences", "bible"))

    # Translations, best first: the course's own checked glosses, Google's GATITOS list (Curaçao spelling),
    # then the Aruban AB 2018 list matched through its Curaçao mapping or a spelling key (machine translated there).
    en: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)  # word -> [(gloss, source)]
    nl: dict[str, list[str]] = collections.defaultdict(list)
    es: dict[str, list[str]] = collections.defaultdict(list)

    def add(w: str, gloss: str, source: str) -> None:
        w = w.lower()
        for g in split_gloss(gloss):
            if not says([x for x, _ in en[w]], g):
                en[w].append((g, source))

    for w, its in taught().items():
        for _, gloss in its:
            add(w, gloss, "course")

    # The file name says the direction; the "sl" field inside is not reliable.
    for name in ("pap_en.jsonl", "en_pap.jsonl"):
        for line in (a.gatitos / name).read_text(encoding="utf-8").splitlines():
            x = json.loads(line)
            if name.startswith("pap"):
                for t in x["trgs"]:
                    add(x["src"], t, "gatitos")
            else:
                for t in x["trgs"]:
                    add(t, x["src"], "gatitos")

    aru_rows: dict[str, list[dict]] = collections.defaultdict(list)  # aruban lemma (lower) -> rows
    for f in sorted(glob.glob(str(a.aruba / "lexicon/words/*/words.tsv"))):
        with open(f, encoding="utf-8") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                if r.get("en"):
                    aru_rows[r["lemma"].lower()].append(r)
    for f in sorted(glob.glob(str(a.aruba / "lexicon/closed-classes/*.tsv")) + glob.glob(str(a.aruba / "lexicon/calendar/*.tsv"))
                    + glob.glob(str(a.aruba / "lexicon/numbers/cardinals.tsv")) + glob.glob(str(a.aruba / "lexicon/numbers/ordinals.tsv"))):
        with open(f, encoding="utf-8") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                if r.get("en") and r.get("pap"):
                    aru_rows[r["pap"].lower()].append(r)
    cw_to_aw: dict[str, str] = {}
    with open(a.aruba / "lexicon/variants/curacao-aruba.tsv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            cw_to_aw[r["curacao"].lower()] = r["aruba"].lower()
    by_key: dict[str, list[str]] = collections.defaultdict(list)
    for lemma in aru_rows:
        by_key[aruba_key(lemma)].append(lemma)

    headwords: dict[str, str] = {}  # lower -> display form
    for w in official + attested:
        headwords.setdefault(w.lower(), w)
    for w in taught():
        headwords.setdefault(w, w)

    aruban_form: dict[str, str] = {}
    for w in headwords:
        if " " in w:
            continue
        if w in cw_to_aw and cw_to_aw[w] in aru_rows:
            cands = [cw_to_aw[w]]
        elif w in aru_rows:
            cands = [w]
        else:
            cands = by_key.get(aruba_key(w), [])
        if len(cands) != 1:
            continue
        aw = cands[0]
        if aw != w:
            aruban_form[w] = aw
        for r in aru_rows[aw]:
            add(w, r["en"].replace("(", "").replace(")", "") if r["en"].startswith("(") else r["en"], "aruba")
            for col, store in (("nl", nl), ("es", es)):
                for g in split_gloss(r.get(col, "")):
                    if g not in store[w]:
                        store[w].append(g)

    # Claude's own English for common words no list covers (unchecked, marked as such).
    for r in hand_table("dictionary_additions.tsv"):
        w = r["word"].lower()
        if not en.get(w):
            add(w, r["en"], "claude")
        headwords.setdefault(w, r["word"])

    # Plurals point at their singular instead of repeating it.
    rows = []
    for w, disp in sorted(headwords.items(), key=lambda kv: bare(kv[0])):
        base = plural_of.get(w) or (w[:-3] if w.endswith("nan") and w[:-3] in headwords and w not in en else None)
        glosses = en.get(w, [])
        rows.append({
            "word": disp,
            "pos": ", ".join(sorted(pos.get(w, set()))) or ("phrase" if " " in w else ""),
            "en": "; ".join(g for g, _ in glosses[:6]),
            "en_source": ",".join(sorted({s for _, s in glosses[:6]})),
            "nl": "; ".join(nl.get(w, [])[:4]),
            "es": "; ".join(es.get(w, [])[:4]),
            "plural_of": base or "",
            "aruba": aruban_form.get(w, ""),
            "items": "",
            "level": "",
            "count": counts.get(w, 0),
            "official": "yes" if w in {x.lower() for x in official} else "",
        })

    link_course(rows)
    by_hand(rows)
    write_dictionary(rows)

    # Sentences: the course's real examples (no translation) and SIB-200 (FLORES) with its English line.
    sents = []
    ex = read_yaml(PACK / "examples.yaml")["examples"]
    for item_id, e in ex.items():
        sents.append({"id": f"gob-{item_id}", "pap": e["text"].strip(), "en": "", "source": e["url"]})
    for split in ("train", "dev", "test"):
        p = {r["index_id"]: r["text"] for r in csv.DictReader(open(a.sib / f"pap_Latn_{split}.tsv", encoding="utf-8"), delimiter="\t")}
        e = {r["index_id"]: r["text"] for r in csv.DictReader(open(a.sib / f"eng_Latn_{split}.tsv", encoding="utf-8"), delimiter="\t")}
        for k in sorted(p, key=int):
            if k in e:
                sents.append({"id": f"sib-{k}", "pap": p[k].strip(), "en": e[k].strip(), "source": "sib200"})
    seen = set()
    with open(PACK / "sentences.tsv", "w", encoding="utf-8", newline="") as fh:
        fh.write("# Real sentences for offline reading and practice. gob-* are short quotations from gobiernu.cw (link in source);\n")
        fh.write("# sib-* are from SIB-200 / FLORES-200 (CC BY-SA 4.0, https://huggingface.co/datasets/Davlan/sib200).\n")
        wr = csv.DictWriter(fh, fieldnames=["id", "pap", "en", "source"], delimiter="\t", lineterminator="\n")
        wr.writeheader()
        for s in sents:
            if s["pap"] in seen or "\t" in s["pap"]:
                continue
            seen.add(s["pap"])
            wr.writerow(s)

    have = sum(1 for r in rows if r["en"])
    print(f"{len(rows)} entries, {have} with English, {sum(1 for r in rows if r['plural_of'])} plurals, "
          f"{sum(1 for r in rows if r['aruba'])} with an Aruban spelling, {len(seen)} sentences", file=sys.stderr)
    print(collections.Counter(s for r in rows for s in r["en_source"].split(",") if s), file=sys.stderr)


if __name__ == "__main__":
    main()
