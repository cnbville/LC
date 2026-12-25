# Interactive Polyglot

A one-on-one AI language tutor that never hands over what you could work out yourself.
Every new word or pattern shows up inside a real scene; you figure it out, say how you know,
then use it with a character. The system measures how much help you needed and learns, per
learner, which ways of teaching actually make things stick.

The first language is **Papiamentu as written on Curaçao** (not Aruban Papiamento).
The design doc is the source of truth for the method; this repo is phase 1 of its build order.

## What is in phase 1

| Part | Where |
|---|---|
| The six-step teaching loop (scene, gist, puzzle with hint ladder, transfer, use with a character, delayed check) | `polyglot/engine/loop.py` |
| Learner profile: mastery per item, skills, hint dependence, spacing, 70-85% success band | `polyglot/engine/profile.py` |
| Placement from zero or from fluent (staircase, settles in 10-15 exchanges) | `polyglot/engine/placement.py` |
| Strategy learner: 7 dials, Thompson sampling, 1 in 5 explore, 1-2 dials at a time, starts after 14 days of data, rewarded by the delayed check | `polyglot/engine/strategy.py` |
| Prompts and structured-output schemas for the live tutor | `polyglot/engine/prompts.py` |
| Swappable model adapter (Claude, plus an offline scripted one) | `polyglot/adapters/llm.py` |
| What the tutor costs, the monthly limit, and what the app says when a call fails | `polyglot/spend.py`, `polyglot/trouble.py` |
| Language pack: 891 items over 10 levels with real example sentences, characters, hint ladder, and a spelling gate built on the official Curaçao word list ([sources](polyglot/language_packs/papiamentu_cw/SOURCES.md)) | `polyglot/language_packs/papiamentu_cw/` |
| Weekly review that writes each learner's teaching notes (Batch API, half price) | `polyglot/review.py` |
| Papiamentu quality audit + sample sheet for a native speaker | `polyglot/audit.py` |
| Offline mode: dictionary, reader and practice with no model and no internet (below) | `polyglot/dictionary.py`, `polyglot/engine/offline.py` |
| The interface, in the Showtime design system | `polyglot/web/` |
| Mac app: native window around the same app, built by GitHub Actions | `polyglot/desktop.py`, `packaging/`, `.github/workflows/mac-app.yml` |

Left out on purpose: voice (Cain decided the tutor stays text only), accounts, a second language pack.

## Offline mode

Everything except the live tutor works with no internet and no API key.

- **Dictionary**: 17,600 words from the official Curaçao list plus words in common use, about 4,900 with
  English (most also Dutch and Spanish), word class, how common it is, the Aruban spelling, and real example
  sentences. Search in Papiamentu or English; Aruban spellings (cas, amigo) and missing accents (manan) find the
  Curaçao word. Save words to My words.
- **Read**: open a song, clip transcript or story from your library, or paste any text, and tap a word to look
  it up. Words you haven't learned yet are underlined, and the side panel lists them.
- **Practice**: real sentences with no model behind them, and still no drilling. "Find the word" shows a
  sentence with its English translation and asks which word means X; "What does it mean" marks one word and
  asks you to work it out from the rest; "Fill the gap" takes a word you've met out of a new sentence. Each has
  a short hint ladder that ends in the answer. Results go into the same profile and review schedule as the
  tutor's. 658 of the 891 course items have a sentence to practise with; patterns and the rest are tutor-only.

The data is two files in the language pack, `dictionary.tsv` and `sentences.tsv`, rebuilt with
`scripts/build_dictionary.py` (sources and licences in [SOURCES.md](polyglot/language_packs/papiamentu_cw/SOURCES.md)).
Translations marked "unchecked" are Claude's own; the rest come from published lists.

## The Mac app

GitHub builds a Mac app (Apple silicon) as a .dmg on every push to `main`. To build a branch before it's merged: Actions → Mac app → Run workflow, and type the branch name.

1. Open the repo's **Releases** and download `Interactive-Polyglot.dmg` from "Mac app (latest build)".
   ("Mac app preview" is a build of a branch that isn't merged yet.)
2. Open the .dmg and drag **Interactive Polyglot** onto Applications. Eject it and delete the .dmg.
3. The first time, double-click it. macOS says it can't check the app, because it isn't signed and
   notarized with a paid Apple developer ID. Click **Done**, open **System Settings → Privacy & Security**,
   scroll down and click **Open Anyway** next to Interactive Polyglot, then confirm with your password.
   You only do this once. (On macOS 15 and later, right-click → Open no longer works for this.)

The app uses the same Claude sign-in as Terminal (`ant auth login`). Your learner data lives in
`~/Library/Application Support/Interactive Polyglot/`. On first launch the app copies in the
`polyglot.db` from a Terminal install it finds in your home folder (for example `~/lc`), so your
profile carries over. To point it at a specific file, start it once with
`POLYGLOT_IMPORT_DB=/path/to/polyglot.db open -a "Interactive Polyglot"`.

## Run it from Terminal

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"

# Without an API key: dictionary, reader and practice work fully; the tutor tab runs a scripted demo
POLYGLOT_LLM_PROVIDER=scripted uvicorn polyglot.api:app --reload

# With Claude
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
uvicorn polyglot.api:app --reload
```

Open http://localhost:8000, add a learner, and start a session. The first session is the
placement. On a phone on the same network, run with `--host 0.0.0.0`, open the address and
use "Add to Home Screen". If the server is reachable by anyone else, set
`POLYGLOT_ACCESS_TOKEN` and open the app once with `?token=...`.

Check the real API once (a few cents): `python scripts/live_smoke.py`

Weekly teaching notes, e.g. from cron on Sunday night: `python -m polyglot.review`
Papiamentu audit for a native speaker: `python -m polyglot.audit --sample 30`

Tests: `pytest`

## Settings

Every setting in `polyglot/config.py` can be set with an environment variable
`POLYGLOT_<NAME>`. The ones you are most likely to touch:

| Setting | Default | Notes |
|---|---|---|
| `LIVE_MODEL` | `claude-opus-5-6` | Week-one comparison model. `claude-sonnet-5-6` costs about half. |
| `LIVE_EFFORT` | `medium` | `low` is cheaper and faster; test before switching. |
| `REVIEW_MODEL` | `claude-opus-5-6` | Teaching notes: Progress → "Write new notes from this week", or weekly from Terminal through the Batch API. |
| `MONTHLY_LIMIT_USD` | 30 | The live tutor stops at this total until the 1st. Change it on the Tutor page; 0 = no limit. |
| `SUCCESS_BAND_LOW/HIGH` | 0.70 / 0.85 | The sweet spot the planner aims for. |
| `REWARD_RETENTION/ENGAGEMENT/RATING` | 0.60 / 0.25 / 0.15 | What "working" means to the strategy learner. |
| `EXPLORE_RATE` | 0.20 | Share of teaching decisions that try an alternative. |
| `STRATEGY_START_AFTER_DAYS` | 14 | Experiments start once there is data. Logging starts on day one. |
| `DATABASE_URL` | SQLite file | Any SQLAlchemy URL, e.g. Postgres, when it outgrows SQLite. |

The app counts what every call to Claude costs (also a failed one) and stops the tutor at the monthly limit. For a hard
stop on Anthropic's side as well, set a cap in the Claude Console.

## Adding real material

The Material tab takes song lyrics, clip transcripts or stories with a link. When the
strategy learner picks "song" or "clip" for an item, the tutor builds the scene from a piece
of material that contains the item. If none does, it falls back to a character chat and logs
that, so it never invents a fake song.

## Fine-tuning a learner

The Profile tab shows the level, success rate, hints needed, every item's mastery, what the
strategy learner currently thinks works, and the model cost so far. Pinned notes there go into
every session and are never overwritten; the weekly notes are rewritten by the review.

## Adding a language

Copy `polyglot/language_packs/papiamentu_cw/`, change `pack.yaml` (spelling rules,
characters, support languages, hint ladder) and `items.yaml`, and set
`POLYGLOT_LANGUAGE_PACK`. The engine does not change. `examples.yaml`, `official_words.txt`,
`attested_words.txt` and the Aruban list are optional; without a word list the word check is off.

## Known limits

- The course was checked against the official word list, about 55,000 real sentences and two
  translation lists, but not yet by a native speaker. `evidence: spelling_only` in `items.yaml`
  marks the items to look at first.
- The spelling gate catches Aruban spellings, wrong accents and words nobody on Curaçao seems to
  use. It cannot judge whether a sentence sounds natural.
- With one learner the strategy learner learns slowly, because each reward arrives at the
  delayed check days later. It needs weeks of sessions before its leanings mean much.
