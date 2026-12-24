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
| Bible, 1997 translation | word counts only | No text is stored here. |
| [SIB-200](https://huggingface.co/datasets/Davlan/sib200) | word counts only | CC BY-SA 4.0. No text is stored here. |
| [GATITOS](https://huggingface.co/datasets/google/smol), Google | checking glosses | CC BY 4.0 |
| [Papiamento Open Data](https://github.com/ARUBAGOV33/papiamento) | `aruban_forms.yaml`, checking glosses | CC BY 4.0. "Papiamento Open Data contributors" |
| [APiCS, Papiamentu](https://apics-online.info/surveys/47) | grammar patterns | CC BY 4.0 |
| A collection of sayings on [DBNL, text lauf001mile01](https://www.dbnl.org/tekst/lauf001mile01_01/), [palabricks.nl](https://palabricks.nl/blog/antilliaanse-spreekwoorden-en-uitdrukkingen), [HubPages](https://discover.hubpages.com/education/weird-and-popular-sayings-in-papiamentu-translated-into-english-language-of-the-abc-islands) | which sayings and proverbs exist | Traditional sayings; glosses are our own words |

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
