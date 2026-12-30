from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations
from typing import Literal


class DesignCode(StrEnum):
    NSR_10 = 'NSR-10'
    ACI_318 = 'ACI-318'


class Category(StrEnum):
    D = 'D'
    L = 'L'
    S = 'S'
    W = 'W'
    E = 'E'
    EV = 'Ev'


@dataclass(frozen=True)
class Combination:
    id: str
    kind: Literal['ultimate', 'service']
    factors: dict[Category, float]
    reference: str
    leading: tuple[Category, ...]
    optional: tuple[Category, ...] = ()


def list_combinations(code: DesignCode) -> list[Combination]:
    dead, live, snow, wind_load, quake, vertical_quake = Category
    nsr = code == DesignCode.NSR_10
    result: list[Combination] = []

    def strength(number: str, factors: dict[Category, float], leading: tuple[Category, ...], optional: tuple[Category, ...] = (), suffix: str = '') -> None:
        reference = f'NSR-10 B.2.4-{number}' if nsr else f'ASCE 7-22 §{"2.3.6" if number in ("6", "7") else "2.3.1"} ({number})'
        result.append(Combination(f'U{number}{suffix}', 'ultimate', factors, reference, leading, optional))

    strength('1', {dead: 1.4}, (dead,))
    strength('2', {dead: 1.2, live: 1.6, snow: 0.5 if nsr else 0.3}, (live,), (snow,))
    strength('3', {dead: 1.2, snow: 1.6 if nsr else 1.0, live: 1.0}, (snow,), (live,))
    wind = 1.6 if nsr else 1.0
    for sign, suffix in ((1.0, '+'), (-1.0, '-')):
        strength('3', {dead: 1.2, snow: 1.6 if nsr else 1.0, wind_load: sign * (0.8 if nsr else 0.5)},
                 (snow, wind_load), (), f'W{suffix}')
        strength('4', {dead: 1.2, live: 1.0, wind_load: sign * wind, snow: 0.5 if nsr else 0.3},
                 (wind_load,), (live, snow), suffix)
        strength('6' if nsr else '5', {dead: 0.9, wind_load: sign * wind}, (wind_load,), (), suffix)
        if nsr:
            strength('5', {dead: 1.2, live: 1.0, quake: sign}, (quake,), (live,), suffix)
            strength('7', {dead: 0.9, quake: sign}, (quake,), (), suffix)
        else:
            strength('6', {dead: 1.2, live: 1.0, quake: sign, vertical_quake: 1.0, snow: 0.15},
                     (quake, vertical_quake), (live, snow), suffix)
            strength('7', {dead: 0.9, quake: sign, vertical_quake: -1.0}, (quake, vertical_quake), (), suffix)
    reference = 'NSR-10 Table C.9.5(b)' if nsr else 'ACI 318-19 Table 24.2.2'
    result.extend((
        Combination('S-DL', 'service', {dead: 1.0, live: 1.0}, reference, (dead, live)),
        Combination('S-L', 'service', {live: 1.0}, reference, (live,)),
    ))
    return result


def active_combinations(code: DesignCode, categories: set[Category]) -> list[Combination]:
    result: list[Combination] = []
    seen: set[tuple[str, tuple[tuple[Category, float], ...]]] = set()
    for combo in list_combinations(code):
        if combo.id.startswith('U3W'):
            if not set(combo.leading) <= categories:
                continue
        elif not categories.intersection(combo.leading):
            continue
        optional = tuple(category for category in combo.optional if category in categories)
        for count in range(len(optional) + 1):
            for omitted in combinations(optional, count):
                factors = {key: value for key, value in combo.factors.items() if key in categories and key not in omitted}
                signature = (combo.kind, tuple(sorted(factors.items())))
                if signature in seen and combo.kind == 'ultimate':
                    continue
                seen.add(signature)
                suffix = '-no-' + '-'.join(omitted) if omitted else ''
                result.append(Combination(combo.id + suffix, combo.kind, factors, combo.reference, combo.leading))
    return result
