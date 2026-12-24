"""Write the course path (path.yaml): sections, units and the items each unit teaches.

Units follow items.yaml's teaching order inside each level. Titles and goals are written by hand
below; rerun after reordering items.yaml so new items land in a unit:

    python scripts/build_path.py
"""

from pathlib import Path

import yaml

from polyglot.langpack import PACKS_DIR, load_pack

PACK = "papiamentu_cw"

SECTIONS = {
    1: ("First words", "Greet people, say who you are, ask for coffee and say what you're doing today."),
    2: ("Yesterday and tomorrow", "Talk about what happened and what will happen, say no, count, talk about food and family."),
    3: ("Getting around", "Ask where, when, who and why; get to places; say what you can, must and like."),
    4: ("Home and body", "Talk about the house, your body, how you feel, colours, days and plurals."),
    5: ("Telling a story", "Tell what used to happen, what was going on, when and if; compare things."),
    6: ("Everyday detail", "Join ideas with 'that', 'after', 'until'; the kitchen, shopping, feelings and opinions."),
    7: ("Island life", "Passives, focus, 'let', 'never', 'have to'; family, celebrations and island life."),
    8: ("Making a point", "Although, unless, as soon as, the more ... the more; society, news and work."),
    9: ("Like a local", "Fast speech, emphasis, culture, history and the words you only hear on the island."),
    10: ("Sayings", "The idioms and proverbs people actually use."),
}

# (title, goal) for each unit, in order. Items are split evenly over a level's units.
UNITS = {
    1: [("Bon dia!", "Say hello and how you are"), ("Who's who", "Name people and things around the house"),
        ("Coffee and bread", "Ask for food and drink"), ("A day by the sea", "Say what's happening today")],
    2: [("Yesterday, tomorrow, no", "Talk about past and future, and say no"), ("This and that", "Point at things and people"),
        ("Counting and cooking", "Count to ten, talk about food"), ("Family", "Describe people in your family")],
    3: [("Where do you live?", "Say where you live and how you get around"), ("In town", "Buy, sell and go places"),
        ("Times of day", "Ask where, who and what time"), ("Why and how", "Ask why and how, say what you know"),
        ("I like it here", "Say what you must, can and like")],
    4: [("Around the house", "Plurals, every day, always and never"), ("Reading and writing", "Whose is it? School things"),
        ("Help!", "Ask for help, say you don't understand"), ("How much?", "Prices, how you feel, the body"),
        ("Going out", "Go in and out, colours, the neighbours"), ("Weather and fun", "Rain, wind, dancing and singing"),
        ("The week", "Days of the week, being hot and sleepy")],
    5: [("Back then", "What used to be, what was going on"), ("Already, still, since", "Talk about time"),
        ("When and if", "Join two ideas with when, if and so that"), ("Better or worse", "Compare things, remember and forget"),
        ("Starting out", "The most, starting, continuing"), ("Out in the country", "Places, nature, staying and changing"),
        ("Left and right", "Directions, paying, winning"), ("Up and down", "Lost things, sending and bringing, aches")],
    6: [("The one that ...", "Say which one with 'that', 'after', 'until'"), ("Just now", "What you've just done, start and stop"),
        ("In the kitchen", "Knives, forks, plates, 'as ... as'"), ("Seasoning", "Taste, salt, sugar, most and some"),
        ("Funchi and stew", "Half, full, empty, almost"), ("Are you sure?", "Choose, prefer, maybe, truth"),
        ("Rich and poor", "Borrow, owe, save, fear"), ("You're right", "Opinions, blame, the face"),
        ("Together", "Ideas, decisions, growing up"), ("Trust", "Trust, respect, travel")],
    7: [("It was done", "Passives and focus"), ("Freedom", "Do again, let someone, not any more"),
        ("Sky and land", "Never, without, have to"), ("Prices", "Cheap, expensive, careful, each other"),
        ("News and letters", "Whose, messages, newspapers"), ("Surprise!", "Everyone, nobody, everywhere, celebrations"),
        ("Family ties", "Parents, grandparents, sometimes"), ("Games and sport", "Cousins, football, examples"),
        ("Rules and law", "Thanks, forgiveness, government")],
    8: [("If only", "Would be, if ... would, although"), ("While and since", "Pay attention, find out, get ready"),
        ("Every time", "Not only ... but also, either ... or"), ("Rights and duties", "Neither ... nor, possible, forbidden"),
        ("However", "Besides, on the contrary, elections"), ("In the end", "Firstly, finally, business and tourism"),
        ("Probably", "Feelings, wages, taxes"), ("Hope", "Agreements, memory, projects"),
        ("Education and health", "In case, I agree, experience")],
    9: [("Would have", "Fast speech and emphasis"), ("Gossip", "Doubling words, wishes, island birds"),
        ("History", "Culture, history, festivals"), ("Nanzi", "Stories, folk beliefs, 'how lovely!'"),
        ("Yu di Kòrsou", "Identity and heritage")],
    10: [("Sayings I", "Idioms people use every day"), ("Sayings II", "Proverbs and what they mean")],
}


def main() -> None:
    pack = load_pack(PACK)
    sections = []
    for lvl in range(1, 11):
        its = [i for i in pack.items_by_difficulty() if i.difficulty == lvl]
        units = UNITS[lvl]
        size = len(its) / len(units)
        out_units = []
        for u, (title, goal) in enumerate(units):
            chunk = its[round(u * size): round((u + 1) * size)]
            out_units.append({"id": f"s{lvl}u{u + 1}", "title": title, "goal": goal, "items": [i.id for i in chunk]})
        title, goal = SECTIONS[lvl]
        sections.append({"n": lvl, "title": title, "goal": goal, "units": out_units})
    head = ("# The course path: sections (one per level), units, and the items each unit teaches, in order.\n"
            "# Written by scripts/build_path.py; edit titles there. The engine splits each unit into lessons.\n")
    path = PACKS_DIR / PACK / "path.yaml"
    path.write_text(head + yaml.safe_dump({"sections": sections}, allow_unicode=True, sort_keys=False, width=140), encoding="utf-8")
    print(path, sum(len(s["units"]) for s in sections), "units")


if __name__ == "__main__":
    main()
