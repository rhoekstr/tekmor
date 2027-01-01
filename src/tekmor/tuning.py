"""What an app may set its own way. Everything has a default that did well in our tests."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from typing import Any

from tekmor import _core


@dataclass(frozen=True, kw_only=True)
class Tuning:
    """How a menu ranks things, opens, and learns. Name only what should differ from the default.

    The weights count next to each other, so doubling all of them only makes a menu surer of itself.
    """

    # What decides the order of things

    meaning: float = 15.0
    """Weight of closeness in meaning to what was typed."""
    words: float = 3.0
    """Weight of the words it shares with what was typed."""
    spelling: float = 0.85
    """What a word counts for that is spelled nearly like one typed, when nothing here has the one
    typed. 0 takes every word as it is."""
    visits: float = 8.0
    """Weight of what others opened after typing something like it. 0 leaves earlier visits out."""
    likes: float = 2.0
    """Weight of what a recommender says this person likes."""
    fade: float = 0.4
    """How much each layer of a context counts, next to the one before it."""
    doubt: float = 0.8
    """How far to distrust closeness in meaning when what was typed shares no word with anything.
    In tests the right thing was then among the 20 closest one time in five."""

    # What earlier visits say

    split: float = 0.5
    """What happens when people who typed the same opened different things. At 0 those things divide
    the weight of ``visits``, so each gets little. At 1 every one that is opened as often as the first
    gets all of it. More helps things with visits, and holds back those nobody has opened yet."""
    caution: float = 2.0
    """How many visits that opened nothing to add, so that one or two do not decide. In tests 0.5
    helped a little more, but pushed down things that nobody had opened yet."""
    alike: float = 0.3
    """Words less close in meaning than this have nothing to do with each other."""
    remembered: int = 20_000
    """The latest visits count. Older ones make room for them."""

    # The start screen of ``place``

    shortest: int = 5
    """It has at least this many lines, with the last one, which opens the whole menu."""
    longest: int = 20
    """And at most this many."""
    things: float = 0.5
    """Things against headings: 0 shows headings only, and 1 things only. It is how often people are
    taken to pick the wrong heading. It counts for the headings of ``screen`` too."""
    trust: float = 0.5
    """How much a language model's guess counts, against going by meaning alone."""
    suggestions: int = 5
    """At most this many things that serve the same need, but were not asked for."""
    related: float = 0.35
    """A suggestion must serve a need at least this close to what was typed."""
    copies: float = 0.85
    """Of suggestions closer to each other than this, only one shows."""

    # How the menu changes at a retrain

    people: int = 20
    """This many must have browsed to a thing before visits can give it another home."""
    share: float = 0.1
    """And this share of them, beyond luck, must have looked there first."""
    way: float = 0.1
    """Another way to look, such as by author, needs this share of people to get a branch. This
    counts when a menu is first built, too."""
    guess: float = 50.0
    """The model's guess at that share counts as much as this many visits."""

    def __post_init__(self) -> None:
        self._for_core()

    def _for_core(self) -> _core.Tuning:
        settings = asdict(self)
        for name, value in settings.items():
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"{name} must be a number, not {value}.")
        return _core.Tuning(json.dumps(settings))

    @classmethod
    def _from_core(cls, tuning: _core.Tuning) -> Tuning:
        return cls(**json.loads(tuning.settings(False)))

    def changed(self) -> dict[str, Any]:
        """Only what differs from the default."""
        settings: dict[str, Any] = json.loads(self._for_core().settings(True))
        return settings
