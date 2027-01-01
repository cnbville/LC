"""Write the course path (path.yaml): sections, units and the items each unit teaches.

Titles, goals and the grammar of every unit are written by hand below. The words stay in the unit where
path.yaml has them, so nobody's finished lessons change under them; a word that is new in items.yaml joins
the unit of the word before it. Rerun after changing anything here or adding items:

    python scripts/build_path.py

A pattern gets its place as "after so many words of the unit". A lesson has four words, so 4 is between the
first and the second lesson. Every unit has at least one pattern: a course that brings its grammar in lumps
feels like a word list the rest of the time.
"""


import yaml

from polyglot.langpack import PACKS_DIR, load_pack

PACK = "papiamentu_cw"
END = 99  # after the last word of the unit

SECTIONS = {
    1: ("First words", "Greet people, say who you are, ask for coffee and say what you're doing today."),
    2: ("Yesterday and tomorrow", "Talk about what happened and what will happen, say no, ask, count, talk about food and family."),
    3: ("Getting around", "Ask where, when, who and why; get to places; tell the time; say what you can, must and like."),
    4: ("Home and body", "Talk about the house, your body, how you feel, colours and days; say whose, never, each other."),
    5: ("Telling a story", "Tell what used to happen, what was going on, when and if; compare things; say what you think."),
    6: ("Everyday detail", "Join ideas with 'that', 'after', 'since'; the kitchen, shopping, feelings and opinions."),
    7: ("Island life", "Say that things were done, again, without, even if; family, celebrations and island life."),
    8: ("Making a point", "If only, although, not only ... but also, as soon as; society, news and work."),
    9: ("Like a local", "Fast speech, emphasis, culture, history and the words you only hear on the island."),
    10: ("Sayings", "The idioms and proverbs people actually use."),
}

# unit: (title, goal, {pattern: how many of the unit's words come before it})
UNITS = {
    "s1u1": ("Bon dia!", "Say hello and how you are", {"ta_be_adj": 4}),
    "s1u2": ("Who's who", "Name people and things around the house", {"mi_nomber_ta": 0, "pronouns": 4}),
    "s1u3": ("Coffee and bread", "Ask for food and drink", {"e_the": 0, "ke_verb": 4}),
    "s1u4": ("A day by the sea", "Say what's happening today", {"ta_present": 0, "adj_after_noun": 4}),
    "s1u5": ("Fruit and juice", "Ask for fruit and something cold to drink", {"di_kind": 4}),

    "s2u1": ("Yesterday, tomorrow, no", "Talk about past and future, and say no", {"a_past": 1, "lo_future": 4, "no_negation": 8}),
    "s2u2": ("This and that", "Ask questions, point at things and people", {"questions": 0, "e_aki": 4}),
    "s2u5": ("Animals", "Say which animal it is, and where you saw it", {"ta_it_is": 4}),
    "s2u3": ("Counting and cooking", "Count to ten, say what there is, tell someone what to do", {"tin_have": 4, "imperative": 8}),
    "s2u4": ("Family", "Describe people in your family, one or more of them", {"plural_nan": 8}),
    "s2u6": ("At the snèk", "Order at the snack bar: a piece of this, one more of that", {"number_mas": 4}),

    "s3u1": ("Where do you live?", "Say where you live and how you get around", {"el_a": 4}),
    "s3u2": ("In town", "Go and buy, sell, go places", {"bai_verb": 4}),
    "s3u3": ("Times of day", "Ask where and who, tell the time", {"number_no_nan": 4, "clock": END}),
    "s3u4": ("Why and how", "Ask why and how, say what you know and have to do", {"tin_ku": 4, "bare_verbs": END}),
    "s3u5": ("I like it here", "Say what you like, invite people along", {"ban_lets": 8}),
    "s3u6": ("On the road", "Streets, cars, and how far it is", {"kon_adj": 4, "ordinal_di": 8}),
    "s3u7": ("At the beach", "Come swim, sit in the shade, look out for the waves", {"bin_verb": 4}),
    "s3u8": ("How people say it", "m'a, b'a, mi'n: the short forms you hear everywhere", {"ma_ba": 2, "n_contraction": 4}),

    "s4u1": ("Around the house", "Every day, always and never", {"nunka_no": END}),
    "s4u2": ("Reading and writing", "Whose is it? School things", {"di_possession": 4}),
    "s4u3": ("Help!", "Ask people to help you, say you don't understand", {"object_after_verb": 8}),
    "s4u4": ("How much?", "Prices, how you feel, the body; buy it, look for it", {"verb_e_contraction": 8, "tens_ones": END}),
    "s4u5": ("Going out", "Go in and out, colours, the neighbours, each other", {"otro_reciprocal": 12}),
    "s4u8": ("At the doctor's", "Say what hurts, get a prescription, take it three times a day", {"pa_dia": 4}),
    "s4u6": ("Weather and fun", "Rain, wind, dancing and singing; so hot, so much", {"asina_adj": 8}),
    "s4u7": ("The week", "Days of the week, and what you don't do any more", {"no_mas": 4}),
    "s4u9": ("Cleaning day", "What you need, and who does what: you sweep, I wash", {"mester_di": 4, "strong_ami": 8}),

    "s5u1": ("Back then", "What used to be, what was going on", {"tabata": 4}),
    "s5u2": ("Already, still, since", "Say when, and what's done already", {"ya_kaba": 4, "ora_when": 8}),
    "s5u9": ("Back at school", "Lessons, homework, marks, and how many years ago that was", {"ago_pasa": 4}),
    "s5u3": ("If you ask me", "Say if, and say what you think, know and hope", {"si_if": 4, "bisa_ku": END}),
    "s5u4": ("Better or worse", "Compare things, remember and forget", {"mas_ku": 4}),
    "s5u10": ("What shall I wear?", "Clothes and colours, and whose they are", {"ki_noun": 4, "di_mi": 12}),
    "s5u5": ("Starting out", "Start, go on, stop; the countryside", {"phase_verbs": END}),
    "s5u6": ("Out in the country", "Places and nature: the biggest, the most beautiful", {"esun_di_mas": 4}),
    "s5u7": ("Left and right", "Directions, away and towards you, paying, winning", {"directional_serial": 4}),
    "s5u8": ("Up and down", "Lost things, aches, letting someone do it", {"laga_causative": 4}),
    "s5u11": ("On the phone", "Call, text, charge, and say why you couldn't", {"por_a": 4}),

    "s6u1": ("The one that ...", "Say which one with 'that', 'after', 'until'", {"relative_ku": 4}),
    "s6u2": ("Just now", "What you've just done, easy and difficult", {"kaba_di": 4}),
    "s6u3": ("In the kitchen", "Knives, forks, plates; what you want someone to do", {"pa_clause": 4}),
    "s6u4": ("Seasoning", "Taste, salt, sugar, some, most and much more", {"hopi_mas": 4}),
    "s6u5": ("Funchi and stew", "Half, full, empty, cooked and open", {"participle": 8}),
    "s6u11": ("Cooking a recipe", "Fry, boil, mix and pour, and what comes before what", {"before_after_verb": 4}),
    "s6u6": ("Are you sure?", "Choose, prefer, maybe, one way or the other", {"sea_of": 4}),
    "s6u7": ("Rich and poor", "Borrow, owe, save, and say because of what", {"komo_ku": 4}),
    "s6u12": ("At work", "Who does what, where, and how well", {"job_no_un": 4, "bare_adverb": 8}),
    "s6u8": ("You're right", "Opinions, blame, and exactly who it was", {"ta_focus": 4}),
    "s6u9": ("Together", "Ideas, decisions, what you'll be doing", {"lo_ta": 4}),
    "s6u10": ("Trust", "Trust and respect, on it, in it, for them", {"dje_forms": 4}),
    "s6u13": ("Love", "Falling in love, missing someone, making up", {"as_as": 4, "feel_prep": 8}),
    "s6u14": ("How people say it II", "p'abo, t'ami, mane: what songs and messages do to words", {"t_contraction": 4, "pk_contraction": 4}),

    "s7u1": ("It was done", "Say that something was done; work and community", {"wordu_passive": 4}),
    "s7u2": ("Freedom", "Freedom and struggle, doing it again", {"bolbe_verb": 4}),
    "s7u3": ("Sky and land", "Light, soil and sand; without doing something", {"sin_verb": 4}),
    "s7u4": ("Prices", "Cheap, expensive, careful, even if", {"maske": 4}),
    "s7u5": ("News and letters", "Messages, newspapers, and how it ended up", {"keda_passive": 4}),
    "s7u6": ("Surprise!", "Everyone, nobody, everywhere, right in the middle of it", {"gerund_ndo": 4}),
    "s7u7": ("Family ties", "Parents, grandparents, every time that ...", {"kada_biaha_ku": 8}),
    "s7u10": ("Karnaval and music", "Costumes, drums and stages, and what people are doing", {"tin_hende_ta": 4}),
    "s7u8": ("Games and sport", "Cousins, football, and the one who does it", {"do_doer": 4}),
    "s7u9": ("Rules and law", "Thanks, forgiveness, government; the more, the more", {"kuantu_mas": 4}),
    "s7u11": ("How people say it III", "fo'i, kant'i, yu'i: what happens to di", {"i_short": 4}),

    "s8u1": ("If only", "What you would do if ...; chances and dangers", {"si_lo": 4}),
    "s8u2": ("Meanwhile", "While, pay attention, find out, get ready", {"mientras_ku": 4}),
    "s8u3": ("Not only that", "Not only ... but also; conditions and offers", {"no_solamente": 4}),
    "s8u4": ("Rights and duties", "Neither ... nor, possible, forbidden", {"ni_ni": 4}),
    "s8u5": ("However", "Although, besides, on the contrary", {"ounke": 4}),
    "s8u6": ("In the end", "As soon as, finally, business and tourism", {"asina_ku": 4}),
    "s8u10": ("Travel", "Flights, suitcases, customs, and asking without asking", {"indirect_question": 4}),
    "s8u7": ("Probably", "Probably, really, mainly; feelings, wages, taxes", {"mente_adverb": 8}),
    "s8u11": ("House and money", "Moving, building, borrowing, paying", {"nan_people": 4}),
    "s8u8": ("Hope", "Wishes, agreements, memory, projects", {"ku_wish": 4}),
    "s8u9": ("Education and health", "In case, I agree, without anyone knowing", {"sin_ku": 4}),

    "s9u1": ("Would have", "What would have happened; the island's places", {"lo_mi_a": 4}),
    "s9u2": ("Gossip", "Doubling words, gossip, island birds", {"reduplication": 4}),
    "s9u3": ("History", "Culture, history, festivals, and how a newspaper says it was done", {"ser_passive": 4}),
    "s9u4": ("Nanzi", "Stories, folk beliefs, 'how lovely!', and saying it with force", {"verb_fronting": 4}),
    "s9u5": ("Yu di Kòrsou", "Identity and heritage, and asking: isn't it?", {"tag_question": 4}),
    "s9u6": ("Street talk", "Kumbai, swa: how friends talk to each other", {"numa_soft": 4}),

    "s10u1": ("Sayings I", "Idioms people use every day, and the one who ...", {"esun_ku": 4}),
    "s10u2": ("Sayings II", "Proverbs and what they mean; doing as a thing", {"verb_subject": 8}),
}


def words_by_unit(pack, old: dict) -> dict[str, list[str]]:
    """The words of each unit as path.yaml has them; a word it doesn't know yet joins the unit of the word before it."""
    out = {u["id"]: [i for i in u["items"] if i in pack.items and pack.items[i].kind != "pattern"] for s in old["sections"] for u in s["units"]}
    unit_of = {i: u for u, ids in out.items() for i in ids}
    before = None
    for it in pack.items_by_difficulty():
        if it.kind == "pattern":
            continue
        if it.id not in unit_of:
            same = before if before and pack.items[before].difficulty == it.difficulty else None
            u = unit_of[same] if same else next(x for x in UNITS if x.startswith(f"s{it.difficulty}u"))
            out[u].insert(out[u].index(same) + 1 if same else 0, it.id)
            unit_of[it.id] = u
            print("new:", it.id, "in", u)
        before = it.id
    return out


def main() -> None:
    pack = load_pack(PACK)
    path = PACKS_DIR / PACK / "path.yaml"
    words = words_by_unit(pack, yaml.safe_load(path.read_text(encoding="utf-8")))
    placed = [p for _, _, grammar in UNITS.values() for p in grammar]
    patterns = {i.id for i in pack.items.values() if i.kind == "pattern"}
    if set(placed) != patterns or len(placed) != len(set(placed)):
        raise SystemExit(f"patterns without one place in UNITS: {sorted(patterns ^ set(placed)) or 'one is there twice'}")
    sections = []
    for n, (title, goal) in SECTIONS.items():
        units = []
        for uid, (utitle, ugoal, grammar) in UNITS.items():
            if not uid.startswith(f"s{n}u"):
                continue
            items = list(words[uid])
            for p, after in sorted(grammar.items(), key=lambda x: -x[1]):  # from the back, so the places before it stay right
                items.insert(min(after, len(items)), p)
            units.append({"id": uid, "title": utitle, "goal": ugoal, "items": items})
        sections.append({"n": n, "title": title, "goal": goal, "units": units})
    head = ("# The course path: sections (one per level), units, and the items each unit teaches, in order.\n"
            "# Written by scripts/build_path.py; edit titles and the place of the grammar there. The engine splits each unit into lessons.\n")
    path.write_text(head + yaml.safe_dump({"sections": sections}, allow_unicode=True, sort_keys=False, width=140), encoding="utf-8")
    print(path, len(UNITS), "units", len(placed), "patterns")


if __name__ == "__main__":
    main()
