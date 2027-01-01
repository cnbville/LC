# Where this language pack comes from

Checked by Claude on 24 December 2026 against the sources below. No native speaker has reviewed it yet.

## How an item gets in

1. Its spelling must be in the official word list, or be in steady use by Curaçao writers.
2. The word, phrase or pattern is searched for in about 55,000 real sentences and the 1997 Bible translation.
   The result is the `evidence` value in `items.yaml`.
3. Single words are compared with two independent translation lists. Where they disagreed, the gloss was
   looked at again. About 670 of the 891 items were covered by one of the two lists.

| evidence | meaning |
|---|---|
| `text` | found three or more times in real Curaçao text |
| `text_rare` | found once or twice, or only in Google's translation list |
| `web` | saying or phrase found on a page about Papiamentu, respelled in the official spelling |
| `grammar` | described in a published grammar |
| `spelling_only` | every word is official, but the phrase itself was not found: check these first |

What this cannot tell you: whether a line sounds natural to someone from Curaçao, and whether a gloss
misses a shade of meaning. News and government text is also more formal than everyday speech.

## Sources

| Source | Used for | Terms |
|---|---|---|
| [Landsbesluit schrijfwijze Papiamentu en Nederlands](https://gobiernu.cw/wp-content/uploads/2025/12/196-GT.-Lb-schrijfwijze-Papiamentu-en-Nederlands.pdf), annexes: spelling rules and "Lista di palabra" (FPI, 2007) | `official_words.txt`, spelling rules | A government decree. Article 11 of Curaçao's [copyright ordinance](https://gobiernu.cw/wp-content/uploads/2025/12/194-GT-Auteursverordening-1913.pdf) puts no copyright on decrees, but the annex itself prints "© FPI". |
| [Government of Curaçao news](https://gobiernu.cw/) (about 4,400 posts) | frequency, `examples.yaml` | © Gobièrnu di Kòrsou. Short quotations, each with its link. |
| [Èxtra](https://extra.cw/) (about 540 articles) | word counts only | No text is stored here. |
| [Papiamentu Wikipedia](https://pap.wikipedia.org/) | `readings.txt`, word counts | CC BY-SA 4.0, and so is `readings.txt`. The texts are shortened and lightly edited. Each one links to its article in the app. |
| Bible, 1997 translation | word counts only | No text is stored here. |
| [SIB-200](https://huggingface.co/datasets/Davlan/sib200) | word counts only | CC BY-SA 4.0. No text is stored here. |
| [GATITOS](https://huggingface.co/datasets/google/smol), Google | checking glosses | CC BY 4.0 |
| [Papiamento Open Data](https://github.com/ARUBAGOV33/papiamento) | `aruban_forms.yaml`, checking glosses | CC BY 4.0. "Papiamento Open Data contributors" |
| [APiCS, Papiamentu](https://apics-online.info/surveys/47) | grammar patterns | CC BY 4.0 |
| A collection of sayings on [DBNL, text lauf001mile01](https://www.dbnl.org/tekst/lauf001mile01_01/), [palabricks.nl](https://palabricks.nl/blog/antilliaanse-spreekwoorden-en-uitdrukkingen), [HubPages](https://discover.hubpages.com/education/weird-and-popular-sayings-in-papiamentu-translated-into-english-language-of-the-abc-islands) | which sayings and proverbs exist | Traditional sayings; glosses are our own words |

## Second check of the course sentences (24 December 2026)

The first check only proved that each word exists in the official or attested list. That misses a real word
used wrongly, an accent that turns one valid word into another, and phrasing nobody uses. So every line of
`course_sentences.txt` and the word items was checked again against:

- about 1 million words of Curaçao text: the government news (gobiernu.cw), Èxtra articles, Curaçao-spelling
  pages of pap.wikipedia.org and the 1997 Bible in its revised official spelling (word and word-pair counts only;
  no text is stored here);
- [Dushi Papiamentu](https://github.com/GoldMineY-hub/DushiPapiamentu), a free course whose 445 phrases were
  written and checked by two people from Curaçao: used to check everyday phrasing only, nothing copied;
- the spelling rules in the decree annex above.

What was wrong, and fixed:

| Kind of error | Lines |
|---|---|
| `e a` before the past marker: Curaçao writes `el a` (el a bai) | 10 |
| "it hurts" written `ta duele` (duele is grief); now `mi kabes ta hasi mi doló` | 7 |
| verb written with the participle accent: `kushiná` for `kushina` (to cook) | 6 + item |
| `si` for "yes": yes is `sí`, `si` means "if" | 5 |
| contractions: `hasi'é` → `hasié`, `p'e`/`pa e` → `p'é`, `bisa e` → `bis'é` | 7 + 2 items |
| `Bandabou` → `Bándabou` (official list) | 4 + item |
| weather: `tin kalor` / `ta kayente` → `ta hasi kalor` | 2 |
| `nèchi` (not in the official list, which has `nechi`) | 2 + item |
| `kon ta bo nòmber?` → `ki bo nòmber ta?`, as the locals write it | 2 + item |
| single phrasing fixes (`mi a pèrdè kaminda`, `awa ta kai`, `hopi wega`, `kontestá`, a proverb line) | 5 |

In `dictionary_additions.tsv` two glosses were wrong: `bishé` is a calf (not "tell him"), `asera` is a pavement
(not steel). `kushiná` (cooked) and `kushina` (to cook) had swapped meanings in `dictionary.tsv`.

What this still cannot prove: that every line sounds natural. The real text is mostly formal (news, Bible), so
everyday lines are checked against far less evidence.

## The offline dictionary and sentence bank

`dictionary.tsv` and `sentences.tsv` are built by `scripts/build_dictionary.py` (24 December 2026).

- Headwords: `official_words.txt` and `attested_words.txt`, plus every course item. Word classes and plurals come
  from the same official list as imported in [acesuares/papiamentu](https://github.com/acesuares/papiamentu).
- English, in this order: the course's own glosses; Google's [GATITOS](https://huggingface.co/datasets/google/smol)
  list (CC BY 4.0); the Aruban AB 2018 list in [Papiamento Open Data](https://github.com/ARUBAGOV33/papiamento)
  (CC BY 4.0), matched through its Curaçao-to-Aruba table or a spelling key. That list's own English is machine
  translated, and it also gives the Dutch and Spanish. `dictionary_additions.tsv` holds Claude's English for
  about 580 common words no list covers, marked "unchecked" in the app.
- How common: the word counts behind the course (government news, Èxtra, translated sentences, the Bible).
- Sentences: the 589 quotations in `examples.yaml`, and the Papiamentu and English sides of
  [SIB-200](https://huggingface.co/datasets/Davlan/sib200) (from FLORES-200, CC BY-SA 4.0; the `sib-*` rows of
  `sentences.tsv` are shared under the same licence). FLORES sentences are translated from English news and
  travel writing, so they read more formal than everyday speech.

## Grammar explanations (grammar.yaml)

One short rule per sentence pattern (75), written by Claude from published descriptions of Papiamentu grammar
(APiCS survey chapter 47 on Papiamentu, and the official Curaçao spelling rules) and checked against the real
sentences the pattern matcher finds. They are shown in the "How it works" lessons only after the learner has
had a go at working the pattern out from examples, and in each unit's guidebook once the pattern has been met.
The tense changes and the wrong versions used in "Change it" and "Which is right" are made by
`engine/grammar.py` from real and course sentences; it only works on short, simple sentences and leaves out
ones where a change would break the meaning (time words like ayera, or no ... mas). Not checked by a native speaker.

## Third check, and what was added with it (25 December 2026)

For this one the comparison text grew to about 4.1 million words: the whole news archive of gobiernu.cw, Èxtra
articles, and the pages of pap.wikipedia.org that are written in Curaçao spelling. The text itself is not stored
here. It is mostly news, so it is good evidence for grammar and thin evidence for kitchen-table phrases: a phrase
that isn't in it can still be right.

Every rule in `grammar.yaml` and every sentence in the pack was held against it. How often each form is found:

| The course teaches | Found | Not | Found |
|---|---|---|---|
| `nos lo`, `nan lo`, a noun + `lo` | 278, 187, 396 | `lo nos`, `lo nan` | hardly ever |
| `lo mi`, `lo bo` | 48, 46 | | |
| `lo no` | 358 | `no lo` | 34 |
| `el a` + verb | 1,178 | `e a` + verb | 105 |
| `mester di` + a thing | 259 | `mester un` | 1 |
| `bai skol`, `bai kas`, `bai laman` | 66 | `bai na skol`, `bai na kas` | 2 (both `na kas di ...`) |
| `mas ... ku` (than) | 90 | `mas ... ke` | 0 |
| person + `tin` + age, `rason`, ... | 13 | person + `ta` + age, `hamber`, ... | 0 |
| `no ta` | 2,002 | `ta no` | 7 |
| `tin`, `ke`, `por` without `ta` | always | `ta ke` | 0 |
| `tabatin` | 703 | `tabata tin` | 134 |
| `por a`, `mester a` (past) | 909, 268 | `a por`, `a mester` | hardly ever |
| `miéntras ku`, `komo ku`, `asina ku`, `sin ku` | 110, 173, 98, 69 | | |
| `mihó`, `famia`, `spesial`, `ainda` | 948, 5,080, 348, 570 | `mihor`, `familia`, `espesial`, `ahinda` | 18, 138, 32, 35 |

- **`item_sentences.txt`** (about 2,900 lines) and **`story.txt`** (63 scenes) were written by Claude so that every
  word and pattern shows up in several situations. **`writing.txt`** has the 49 questions of the Write page with the
  characters' answers. Each line passed the spelling gate and the grammar check, and every pair of neighbouring words
  that the real text doesn't have was read again by hand. They are marked "written for the course" in the app.
- **`grammar.yaml`** now also holds, for each pattern, the question that lets the learner find the rule, sentences
  built wrong on purpose, and changes to make. The wrong ones are only ever shown as choices with an explanation.
- Nine everyday patterns came in later that day. What the real text shows for them: `e ... aki` 6,359 times and
  `e ... ei` 445; `bisa / kere / sa / pensa / spera ku` + a sentence 515, and never without the `ku`; `mi konosé` 18
  without `ta` and 0 with it; a number + `or di mainta / mèrdia / atardi / anochi` 714, and never with `na` in front
  (the question `Kuant'or tin?` is from the locals' phrase list); `esun ku` 99 and `esnan ku` 545; about 60 different
  words in `-dó` and as many in `-mente`; a plain verb as the subject about a dozen times (`Traha huntu ta éksito`,
  `Paga ku kèsh no ta aseptá`).
- **`lab.yaml`** holds the sentences of the grammar lab.
- **The grammar check** (`engine/lint.py`) has about 25 rules. A rule is only in it if real text (almost) never does
  what it flags; on 36,000 lines of real text it flags about 1 in 350, most of them `-nan` after a number.
- **The dictionary** got 1,095 more translations by Claude for common words (marked "unchecked"), then 2,446 for
  everyday words, after a pass through all 6,800 headwords without English in which Claude left out every word it
  wasn't sure of (`apelsina`, `lamunchi`, `botika`, `lombrishi` …). It also got the word forms
  (done-forms such as `kumprá`, `-ndo`, glued forms such as `kumpr'é`), `dictionary_corrections.tsv` (rows where the
  source lists gave the wrong word class or sense) and `word_classes.txt` (the class of little words such as `di` and
  `esaki`, which the lists leave open).

- **The commonest words that were missing.** Counted over the 4.1 million words, 72% of the running words in real text
  were taught by the course. The 104 commonest everyday ones it lacked came in after that (`pero`, `siudat`, `kuenta`,
  the numbers above ten, the months, languages, `Kuantu aña bo tin?` …), each with three to eight
  sentences, which makes it 77%. Numbers such as `trintisinku` follow the ones in the official list (`bintiun`,
  `trintitres`, `kuarentidos`); the ones it leaves out are made by the same rule in `polyglot/number_words.py`.
- **`readings.txt`** has 21 short texts from the Papiamentu Wikipedia, only from articles its editors marked as written
  in the Curaçao spelling (`{{Variante|c}}`). Sentences were cut and a few reworded, and slips against the official word
  list put right (`Bandabou` → `Bándabou`, `komersio` → `komèrsio`, `ambos` → `ámbos`, `kada uno` → `kada unu`). The
  English and the questions are Claude's. A test checks that every word that isn't a name is in the dictionary.
- **Done-forms.** Verbs in -e end in -í, whatever the accent on the e: the official list has `bendí` (sold), `skondí`,
  `konosí`, `pèrdí`, `skirbí` and `habrí`, and no such form in -é. In the news both `bendí` and `bendé` turn up
  six times; the app teaches the official one.
- **"Better" is `mihó`**: `mas mihó` 127 times against `mas bon` 2. The grammar check now says so when a learner
  writes `mas bon`.
- **Own sentences.** For each pattern `patterns.yaml` can say in `own:` what a sentence of the learner's own has to
  have, which is wider than what the pattern finder looks for in the course (any subject, any name). `grammar.yaml` has
  two questions to write about for each pattern, each with an answer that shows one way. `first_names.txt` is a list
  of first names, so that a name isn't taken for a spelling mistake.

As before, no native speaker has read any of this.

## Everyday usage (1 January 2027)

`everyday_usage.yaml` compares the forms the course teaches with how Papiamentu is written in everyday and
artistic text. For 62 points (contractions, short forms, accents, tense, focus, particles, borrowed words) it
counts the standard form and the everyday variant in each source. Counts only: no lyrics, poems or articles
are stored.

| Source | Words | Terms |
|---|---|---|
| Song lyrics on [Genius](https://genius.com/) (179 songs in Curaçao spelling, 57 in Aruban spelling, 58 artists, mostly 2015-2025) | 71,552 | Counts only; lyrics © their writers |
| Song lyrics on [LyricsTranslate](https://lyricstranslate.com/en/language/papiamento-lyrics) not already on Genius (127 + 22 songs) | 32,466 | Counts only |
| Poems in the magazine Watapana (1968-1971) and by Pierre Lauffer, on [DBNL](https://www.dbnl.org/) | 4,308 | Counts only; older spelling |
| [FineWeb-2](https://huggingface.co/datasets/HuggingFaceFW/fineweb-2) and [GlotCC](https://huggingface.co/datasets/cis-lmu/GlotCC-V1) `pap_Latn` web crawls, split by site into news, Wikipedia, blogs, other pages and quoted speech | 9.1 million (Curaçao spelling) | ODC-By; counts only |
| [Dushi Papiamentu](https://github.com/GoldMineY-hub/DushiPapiamentu) phrases | 1,016 | Counts only |

How: each page or song is put under Curaçao or Aruba by its spelling (ku, kon, kos, i against cu, con, cos, y),
not by the artist or site. In songs only the lines that are Papiamentu count, so Dutch, English and Spanish
lines don't dilute the rates; borrowed words inside Papiamentu lines do count. The patterns are word matches,
not a parser, so a few points are rough (`kiko_ki` also counts standard uses such as "ki bo nòmber"). Lyrics are
typed by fans, so their spelling is the transcriber's. As before, no native speaker has checked this.

`everyday.yaml` is what the app makes of it: each short form with what it stands for, so that a typed answer may
have either, and the ten "ways" on the Grammar page with examples written for the app. The percentages there are
worked out from the counts above.

## Twenty more units (1 January 2027)

Fruit, animals, the snack bar, the road, the beach, the doctor, cleaning, school, clothes, the phone, cooking, work,
love, Karnaval, travel, money and housing, street talk, and three units on how people really say things. Written by
Claude: 255 words, 27 steps on how a sentence is built, about 1,300 sentences for them, 20 chats (`chats.txt`), and
about 390 more sentences for the words of the first units, so that the same few don't keep coming back.

- Words: each one is in the official word list or was counted in the real text above; the meaning was read off
  sentences around it, never guessed from Spanish or Dutch.
- Sentences and chats: spelling checked against the official list, grammar with the app's own check, and each pair of
  neighbouring words compared with the real text. Pairs that never occur there were looked at one by one. That also
  turned up older sentences that were put right: you go to a place without `na` (`bai banko`, `bai botika`).
- Patterns: each was counted in the real text first (`por a yama` = could call, `mester a bai` = had to go,
  `a ser matá`, `bin kome`, `no ta asina?`), and every exercise made from it was read.

No native speaker has read any of this either.
