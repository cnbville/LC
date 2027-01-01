"""Forms of English verbs: buy, buys, bought, bought, buying.

The word lists translate every form of a Papiamentu verb the same way ("kumprá: to buy"). With these the
dictionary can say what a form means (kumprá: bought), and find the verb when somebody looks up "bought".
"""

from __future__ import annotations

import re
from functools import lru_cache

# base: past, done. The same word twice is given once.
_IRREGULAR = {
    line.split(":")[0]: tuple(line.split(":")[1].split("/") * 2)[:2]
    for line in """arise:arose/arisen awake:awoke/awoken be:was/been bear:bore/borne beat:beat/beaten become:became/become begin:began/begun bend:bent
bet:bet bind:bound bite:bit/bitten bleed:bled blow:blew/blown break:broke/broken breed:bred bring:brought broadcast:broadcast build:built burn:burnt
burst:burst buy:bought cast:cast catch:caught choose:chose/chosen cling:clung come:came/come cost:cost creep:crept cut:cut deal:dealt dig:dug
do:did/done draw:drew/drawn dream:dreamt drink:drank/drunk drive:drove/driven eat:ate/eaten fall:fell/fallen feed:fed feel:felt fight:fought
find:found flee:fled fly:flew/flown forbid:forbade/forbidden foresee:foresaw/foreseen forget:forgot/forgotten forgive:forgave/forgiven freeze:froze/frozen
get:got give:gave/given go:went/gone grind:ground grow:grew/grown hang:hung have:had hear:heard hide:hid/hidden hit:hit hold:held hurt:hurt keep:kept
kneel:knelt know:knew/known lay:laid lead:led lean:leant learn:learnt leave:left lend:lent let:let light:lit lose:lost make:made mean:meant
meet:met mistake:mistook/mistaken overcome:overcame/overcome pay:paid put:put quit:quit read:read rebuild:rebuilt ride:rode/ridden ring:rang/rung
rise:rose/risen run:ran/run say:said see:saw/seen seek:sought sell:sold send:sent set:set sew:sewed/sewn shake:shook/shaken shed:shed shine:shone
shoot:shot show:showed/shown shrink:shrank/shrunk shut:shut sing:sang/sung sink:sank/sunk sit:sat sleep:slept slide:slid smell:smelt sow:sowed/sown
speak:spoke/spoken spell:spelt spend:spent spill:spilt spin:spun spit:spat split:split spoil:spoilt spread:spread spring:sprang/sprung stand:stood
steal:stole/stolen stick:stuck sting:stung stink:stank/stunk strike:struck swear:swore/sworn sweep:swept swell:swelled/swollen swim:swam/swum
swing:swung take:took/taken teach:taught tear:tore/torn tell:told think:thought throw:threw/thrown tread:trod/trodden undergo:underwent/undergone
understand:understood undertake:undertook/undertaken wake:woke/woken wear:wore/worn weave:wove/woven weep:wept win:won wind:wound withdraw:withdrew/withdrawn
write:wrote/written""".split("\n") for line in line.split()
}
# Stress on the last syllable, or only one: the last letter doubles (stop, stopping; admit, admitting).
_DOUBLES = set("""admit bar bat beg begin bet brag chat chop clap commit compel control cut dig dip dot drag drop drum equip fan fit flip forget get grab grin grip hit
hop hug jog knit knot lag let log map mop nap nod occur omit pat permit pin plan plot plug pop prefer propel put quit rebel refer regret rip rob rub run
scan scrub set shed ship shop shut sin sip sit skip slam slap slip snap sob spin spit split spot step stir stop strip submit swap swim tap tip top transfer
transmit trap trim tug wed whip win wrap zip""".split())


# Regular verbs that the word lists give without "to", so that "sell" can be told from "side".
VERBS = frozenset(_IRREGULAR) | frozenset("""accelerate accept acknowledge adapt adjust admire adopt adore advance affect annoy answer apply appreciate approve ask asphalt assess assume astonish
attract avoid award balance baptise behave believe boil bore call caress carry catch celebrate check cheer chill claim clean click climb comb combat
combine comfort comment commit communicate compare compete complain concentrate condemn confess confirm congratulate consecrate consider consist
console consume contaminate contribute convey cope copy cough count crawl cross crush cuddle cure dance decide decline defend define deliberate demand
deploy deposit deserve despise destroy detect deviate dip disappear discover dispatch display distribute disturb dive divert doubt dwell earn edit
emphasise emphasize enable encourage engage ensure envy equip evaluate examine excuse exist exploit export expose express face facilitate faint fear
figure finance fix fold follow form formalise generate glorify glow govern grant grip guarantee handle harvest heal help hesitate highlight honour hug
hurry identify imagine implement import impose impress include increase inherit insist inspire install institute intend interpret interrupt invest
investigate invite justify kiss lick lie lift light listen look love manipulate march master minimise moderate modernise motivate move multiply need
obey oblige obtain occupy open oppress optimise organise paint pardon park pee pick play please pollute postpone practise praise preach prepare
preserve press proclaim produce program promise prophesy protest purify raise realise receive recognise recognize recommend recover redeem reduce
refer reflect reform regard register regret reinforce reject release relieve remain render rent replace reply represent require rescue reserve resign
resist resolve restore restrict resume retain reveal rinse rub ruin sacrifice sail sanctify satisfy save scratch scream seal seize select shave shout
shower sign skip squeeze stay strengthen strive structure struggle suck suffer supply suppose surpass surround suspect switch talk tend thank tolerate
trace transfer transform translate transport travel tremble trigger turn twist update use vaccinate wait walk want wash whistle wish work worship yell""".split())
_WHOLE = {"lie down": ("lay down", "lain down")}  # but lie, to say what isn't true: lied


def _split(verb: str) -> tuple[str, str]:
    """look for -> look, " for" """
    head, _, rest = verb.partition(" ")
    return head, " " + rest if rest else ""


def _ed(v: str) -> str:
    if v.endswith("e"):
        return v + "d"
    if re.search(r"[^aeiou]y$", v):
        return v[:-1] + "ied"
    return v + (v[-1] if v in _DOUBLES else "") + "ed"


def past(verb: str) -> str:
    if verb in _WHOLE:
        return _WHOLE[verb][0]
    v, rest = _split(verb)
    return (_IRREGULAR[v][0] if v in _IRREGULAR else _ed(v)) + rest


def done(verb: str) -> str:
    if verb in _WHOLE:
        return _WHOLE[verb][1]
    v, rest = _split(verb)
    return (_IRREGULAR[v][1] if v in _IRREGULAR else _ed(v)) + rest


def doing(verb: str) -> str:
    v, rest = _split(verb)
    if v.endswith("ie"):
        v = v[:-2] + "y"
    elif v.endswith("e") and not v.endswith(("ee", "oe", "ye")) and v != "be":
        v = v[:-1]
    elif v in _DOUBLES:
        v += v[-1]
    return v + "ing" + rest


def does(verb: str) -> str:
    v, rest = _split(verb)
    if v in ("be", "have"):
        return {"be": "is", "have": "has"}[v] + rest
    if re.search(r"[^aeiou]y$", v):
        return v[:-1] + "ies" + rest
    return v + ("es" if re.search(r"(s|x|z|ch|sh|o)$", v) else "s") + rest


_PLURALS = {line.split(":")[0]: line.split(":")[1] for line in """child:children person:people foot:feet tooth:teeth mouse:mice wife:wives knife:knives
leaf:leaves life:lives half:halves shelf:shelves thief:thieves loaf:loaves calf:calves wolf:wolves potato:potatoes tomato:tomatoes hero:heroes mango:mangoes echo:echoes
fish:fish sheep:sheep aircraft:aircraft series:series species:species crisis:crises analysis:analyses basis:bases bus:buses gas:gases human:humans""".split()}
_NO_PLURAL = set("""money food water rice bread milk meat news information advice furniture music homework work rain snow weather luggage equipment help police
hair fruit coffee tea sugar salt butter love luck peace health traffic electricity""".split()) | set(_PLURALS.values())


def plural(noun: str) -> str:
    """kid, child -> kids, children; piece of land -> pieces of land. What stands in brackets stays as it is."""
    parts = re.split(r"(\s*\([^)]*\)|,\s*|\s*/\s*|\s+of\s+.*$)", noun)  # the pieces in between are at the odd places
    return "".join(_plural_word(x) if i % 2 == 0 else x for i, x in enumerate(parts))


def _plural_word(phrase: str) -> str:
    if m := re.fullmatch(r"(\w+) or (\w+)", phrase):  # brother or sister
        return f"{_plural_word(m[1])} or {_plural_word(m[2])}"
    head, gap, w = phrase.rpartition(" ")
    if not re.fullmatch(r"[a-z-]+", w) or w in _NO_PLURAL:
        return phrase
    if w in _PLURALS:
        w = _PLURALS[w]
    elif w.endswith("man"):
        w = w[:-3] + "men"
    elif re.search(r"[^aeiou]y$", w):
        w = w[:-1] + "ies"
    elif re.search(r"(ss|x|z|ch|sh)$", w):
        w += "es"
    elif not w.endswith("s") and not w.endswith("men"):
        w += "s"
    return head + gap + w


def with_object(verb: str, what: str) -> str:
    """take off + it -> take it off; look for + it -> look for it."""
    v, rest = _split(verb)
    if verb == "listen":
        return f"listen to {what}"
    return f"{v} {what}{rest}" if rest[1:] in ("off", "out", "up", "down", "away", "in", "on", "over", "back", "together") else f"{verb} {what}"


@lru_cache(maxsize=4)
def bases(verbs: frozenset[str]) -> dict[str, str]:
    """Every other form of these verbs with the verb it belongs to: bought -> buy, went -> go, working -> work."""
    out: dict[str, str] = {}
    for v in sorted(verbs):
        for f in (past(v), done(v), doing(v), does(v), _ed(v) if v in ("burn", "learn", "dream", "spell", "spill", "lean", "smell", "spoil") else ""):
            if f and f not in verbs:
                out.setdefault(f, v)
    return out
