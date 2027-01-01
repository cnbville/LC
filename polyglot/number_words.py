"""Papiamentu number words: the simple ones, and the ones made of two (trinta + sinku = trintisinku, 35)."""

from __future__ import annotations

ONES = "un dos tres kuater sinku seis shete ocho nuebe".split()
TEENS = "dies diesun diesdos diestres dieskuater diessinku diesseis diesshete diesocho diesnuebe".split()
TENS = "binti trinta kuarenta sinkuenta sesenta setenta ochenta nobenta".split()

# In front of another number the ten ends in -i: bintiun, trintitres, kuarentidos (so in the official list, which
# has some of them and leaves the rest to the reader).
COMPOUND = {ten[:-1] + "i" + one: 10 * t + o for t, ten in enumerate(TENS, 2) for o, one in enumerate(ONES, 1)}
VALUE = ({w: n for n, w in enumerate(ONES, 1)} | {w: n for n, w in enumerate(TEENS, 10)} | {w: 10 * n for n, w in enumerate(TENS, 2)}
         | {"shen": 100, "mil": 1000} | COMPOUND)
NUMBERS = frozenset(VALUE) - {"un"}  # after these the noun has no -nan

_EN = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_EN_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def in_english(n: int) -> str:
    """35 -> thirty-five; nothing for a number the course has no word for."""
    if 1 <= n < 20:
        return _EN[n - 1]
    if 20 <= n < 100:
        return _EN_TENS[n // 10 - 2] + ("-" + _EN[n % 10 - 1] if n % 10 else "")
    return {100: "hundred", 1000: "thousand"}.get(n, "")
