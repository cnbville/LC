# Interactive Polyglot

A one-on-one AI language tutor that never hands over what you could work out yourself.
Every new word or pattern shows up inside a real scene; you figure it out, say how you know,
then use it with a character. The system measures how much help you needed and learns, per
learner, which ways of teaching actually make things stick.

The first language is **Papiamentu as written on Curaçao** (not Aruban Papiamento).
The course works on its own, offline. The live tutor is an extra on top of it.

## What is in it

| Part | Where |
|---|---|
| **Learn**: the course path, 10 sections, 83 units, 404 lessons (102 of them on how a sentence is built, at least one in every unit), a check that finishes each unit, and jump-ahead tests | `polyglot/engine/course.py`, `lesson.py`, `exercises.py`, `pattern_tasks.py`, `typed.py` |
| **Story**: one story in 63 scenes and 20 chats with the people in it, one at the end of each unit | `polyglot/engine/story.py`, `scene_play.py` |
| **Grammar**: a sentence lab, "How people really say it", a map of all 102 patterns, and "Change one thing" | `polyglot/engine/lab.py`, `grammar_map.py`, `polyglot/everyday.py` |
| **Write**: short texts about your own days, read over offline and turned around as practice | `polyglot/engine/desk.py`, `proof.py`, `lint.py` |
| **Read**: a library of real texts, the story so far, and texts of your own | `polyglot/engine/readings.py` |
| **Dictionary** and **Practice** | `polyglot/dictionary.py`, `polyglot/engine/offline.py` |
| **Progress**: the last seven days, what stuck and what slipped | `polyglot/engine/week.py` |
| **Tutor**: the live six-step loop (scene, gist, puzzle with hint ladder, transfer, use with a character, delayed check) | `polyglot/engine/loop.py`, `prompts.py`, `placement.py`, `strategy.py` |
| What the tutor costs, the monthly limit, and what the app says when a call fails | `polyglot/spend.py`, `polyglot/trouble.py` |
| Learner profile: mastery per item, skills, hint dependence, spacing | `polyglot/engine/profile.py` |
| Swappable model adapter (Claude, plus an offline scripted one) | `polyglot/adapters/llm.py` |
| Weekly review that writes the learner's teaching notes | `polyglot/review.py` |
| Language pack: words, patterns, sentences, story and questions ([where it all comes from](polyglot/language_packs/papiamentu_cw/SOURCES.md)) | `polyglot/language_packs/papiamentu_cw/` |
| The interface, in the Showtime design system | `polyglot/web/` |
| Mac app: native window around the same app, built by GitHub Actions | `polyglot/desktop.py`, `packaging/`, `.github/workflows/mac-app.yml` |

Left out on purpose: voice, accounts, a second language pack.

## What works offline

Everything except the live tutor works with no internet and no API key.

- **Learn**: 1,294 words, phrases and sentence patterns, about three quarters of the running words in a real text. A new word is met in a sentence first and worked out from
  there. Each pattern has a "How it works" lesson: a few sentences side by side and the question what changes
  between them, then the rule, then the learner changes and builds sentences with it. Later lessons bring the
  pattern back with other words. What a learner knows well comes back as a whole sentence to type, checked word by
  word (`polyglot/engine/typed.py`). Each unit has a guidebook that starts with its grammar. Skipping ahead is a
  test, not a button. The top of the page says which unit and step the learner is in. Only what was done here counts
  as progress: a unit is finished when its check is passed (8 of 10), and what a test skipped is shown as skipped. A
  check that was missed is mended first, and the second go asks only what slipped. A word that was right today isn't
  asked again in the same day's reviews.
- **The story**: "Un aña na Otrobanda". The learner is in every scene and has things to say in it. A scene uses
  only what the course has taught by then, plus a few words that are explained on the spot. Twenty units end with a
  chat on the phone instead, and from unit 19 on people text there the way they really do. A scene that has been
  read can be played again from memory: the learner types the lines, their own and a few of the others'.
- **Grammar**: in the lab a sentence stands in its parts, and changing one part (who, when, not, asking) shows what
  else moves. The map has every pattern in ten groups with how well it sits. "Change one thing" is a chain of eight
  sentences, each the one before with one thing different. "How people really say it" shows ten ways in which people
  shorten things (m'a, mi'n, awo, fo'i), with how often each was found in songs, blogs and the news. Short forms
  count as right wherever something is typed, with a note on what they stand for.
- **Write**: 49 questions about the learner's own life, from "Who are you?" to "What did somebody teach you?", each
  also answered by somebody from the story. The text is read over while it is being typed: spelling, accents and
  about 25 common grammar slips. A slip gets a hint first and the answer only on request. A saved text comes back
  as practice: the learner's own sentences, now in the past, about somebody else, or as a question.
- **Dictionary**: 24,300 words and word forms, 10,100 of them with English (many also Dutch and Spanish), word
  class, how common a word is, the Aruban spelling, and example sentences. Forms are explained: kumprá is "bought",
  from kumpra. Aruban spellings (cas, amigo) and missing accents (manan) find the Curaçao word.
- **Read**: 21 short texts from the Papiamentu Wikipedia, about places, animals, music and people of the island, with
  how much of each one the learner has met the words of. A tap looks a word up and the English of each sentence is one
  tap away. A few questions follow; a wrong answer marks the sentence to read again. The scenes of the story that
  have been played can be read back here, and so can any text that is pasted in.
- **Practice**: single words in real sentences, or eight whole sentences to write from the English, for a spare minute.

The grammar check was held against four million words of real Curaçao text. It knows spelling and common slips; it
can't tell whether a sentence says what the learner meant, and the app says so. Translations marked "unchecked" are
Claude's own; the rest come from published lists.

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

"Add a text" on the Read page takes song lyrics, clip transcripts or stories with a link. When the
strategy learner picks "song" or "clip" for an item, the tutor builds the scene from a piece
of material that contains the item. If none does, it falls back to a character chat and logs
that, so it never invents a fake song.

## Fine-tuning a learner

The Progress page shows the week, every word and pattern with how well it sits, and, under "The AI
tutor's notes about you", what the strategy learner currently thinks works. Pinned notes there go into
every session and are never overwritten; the weekly notes are rewritten by the review.

## Adding a language

Copy `polyglot/language_packs/papiamentu_cw/`, change `pack.yaml` (spelling rules,
characters, support languages, hint ladder) and `items.yaml`, and set
`POLYGLOT_LANGUAGE_PACK`. The engine does not change. `examples.yaml`, `official_words.txt`,
`attested_words.txt` and the Aruban list are optional; without a word list the word check is off.

## Known limits

- The course was checked against the official word list, about four million words of real text and two
  translation lists, but not by a native speaker. `evidence: spelling_only` in `items.yaml`
  marks the items to look at first.
- The spelling gate catches Aruban spellings, wrong accents and words nobody on Curaçao seems to
  use. It cannot judge whether a sentence sounds natural.
- With one learner the strategy learner learns slowly, because each reward arrives at the
  delayed check days later. It needs weeks of sessions before its leanings mean much.
