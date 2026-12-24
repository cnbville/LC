"""Papiamentu quality audit: how well does the tutor keep to Curaçao spelling?

    python -m polyglot.audit              # flagged lines + a random sample for a native speaker
    python -m polyglot.audit --sample 30  # bigger sample, written to audit_sample.md

The design calls for measuring this in week one, because nobody has measured how well
Claude keeps to Curaçao spelling and word choice. Send the sample file to a native speaker."""

from __future__ import annotations

import argparse
import random
from pathlib import Path

from sqlalchemy import select

from .config import settings
from .db import Turn, make_session_factory
from .langpack import load_pack


def main(sample: int) -> None:
    pack = load_pack(settings.language_pack)
    Session = make_session_factory(settings.database_url)
    with Session() as db:
        tutor_turns = db.scalars(select(Turn).where(Turn.role == "tutor")).all()
    lines = []
    for t in tutor_turns:
        lines.extend((t.id, ln) for ln in (t.assessment or {}).get("papiamentu_lines", []) or [])
    flagged = [(tid, ln, pack.spelling_flags(ln)) for tid, ln in lines]
    flagged = [f for f in flagged if f[2]]
    total = len(tutor_turns)
    print(f"Tutor messages: {total}. Messages with spelling flags: {sum(1 for t in tutor_turns if t.spelling_flags)}")
    for tid, ln, fl in flagged[:50]:
        print(f"  turn {tid}: {ln}\n    -> " + "; ".join(f"{f['found']}: {f['note']}" + (f" (use {f['suggest']})" if f["suggest"] else "") for f in fl))
    pick = random.sample(lines, min(sample, len(lines)))
    out = Path("audit_sample.md")
    out.write_text(
        "# Papiamentu sample for a native speaker (Curaçao)\n\n"
        "For each line: is it natural Curaçao Papiamentu? If not, how would you say it?\n\n"
        + "\n".join(f"{i + 1}. {ln}\n   - natural? yes / no\n   - better:\n" for i, (_, ln) in enumerate(pick)),
        encoding="utf-8",
    )
    print(f"Wrote {len(pick)} lines to {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=20)
    main(ap.parse_args().sample)
