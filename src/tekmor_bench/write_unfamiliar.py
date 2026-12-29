"""Have Claude draft the Unfamiliar catalog: measures for an agency that does not exist.

Robert edits the draft by hand afterwards, so this never overwrites a file that is already there.
"""

from __future__ import annotations

import argparse
import csv
import random
from collections.abc import Sequence

import numpy as np

from tekmor_bench.asker import TEXT, Asker, list_of
from tekmor_bench.catalogs import SAMPLE_SEED, UNFAMILIAR
from tekmor_bench.embedders import closeness, menu_embedder
from tekmor_bench.models import kept_claude
from tekmor_bench.spend import project_guard

SIZE = 400
BATCH = 16
TOO_CLOSE = 0.88

AGENCY = """The Office of the Night Commons is a national agency in an invented country. Its mission: \
"Between dusk and dawn, the night belongs to everyone. We keep it dark enough, quiet enough, safe enough and \
open enough to share." """

# Duties and how many measures to ask for. Real catalogs are lopsided, so this one is too.
DUTIES = {
    "protecting darkness: lighting rules, lamp shielding, dark reserves, complaints about glare": 48,
    "protecting quiet: night noise limits, quiet streets, engine and freight curfews": 40,
    "helping people sleep: sleep clinics, shift-worker sleep, children's sleep, noise-proofing homes": 40,
    "people who work at night: pay, rest breaks, licenses, injuries, childcare": 48,
    "getting around at night: night buses, ferries, walking escorts, lit footpaths": 40,
    "night wardens: patrols, calls answered, training, use of lanterns and whistles": 32,
    "animals of the night: owls, bats, moths, road crossings, rescue": 32,
    "stargazing and public observatories: visits, telescopes on loan, school nights": 24,
    "night markets and food after dark: stall permits, inspections, waste": 32,
    "shelter for people outdoors at night: beds, warm rooms, blankets, referrals": 32,
    "night festivals, vigils and mourning: permits, crowd safety, small grants": 16,
    "tides, fog and storms after dark: beacons, warnings, rescue launches": 24,
    "power and lamps: outages, lamp repairs, energy used, oil lamp heritage": 24,
    "late libraries, baths and other public rooms open at night": 16,
    "running the office itself: hiring, budget, records requests, forms, audits": 32,
}

WRITE = """You draft performance measures for an invented agency, to test how well people find things in an \
unfamiliar list.

- Each measure has an official name of 4 to 14 words and a description of one or two plain sentences saying what \
is counted and why anyone cares.
- Every measure must be a different thing, not the same count with a small change. Mix how much was done, how \
fast, how well, how fairly, at what cost, and what changed for people.
- Vary how names begin. Few should start with "Percent", "Number" or "Share".
- Do not put the name of the duty in every measure, and never write the agency's name.
- Use ordinary words with a few of the agency's own terms, as a real agency would. Name no real agency, \
country, law or company.
- Some measures should reach across duties, as they do in real agencies."""

SHAPE = list_of("measures", {"name": TEXT, "description": TEXT})

ANGLES = (
    "Lean towards people served, fairness between places, and what changed.",
    "Lean towards speed, quality, safety, cost and staff.",
    "Lean towards the odd, specific measures only an insider would think of.",
)


def draft(asker: Asker) -> list[tuple[str, str]]:
    """Every measure Claude wrote. Each part of a duty is asked for with a different angle."""
    jobs = {
        f"{duty}|{part}": f"{AGENCY}\n\nDuty: {duty}\n{ANGLES[part % 3]}\nWrite {BATCH} measures."
        for duty, count in DUTIES.items()
        for part in range(-(-count * 5 // 4 // BATCH))
    }

    def ask(batch: Sequence[str]) -> dict[str, list[tuple[str, str]]]:
        rows = asker.rows(WRITE, jobs[batch[0]], SHAPE)
        return {batch[0]: [(r["name"].strip(), r["description"].strip()) for r in rows]}

    found = asker.in_batches(ask, list(jobs), 1)
    return [measure for key in jobs for measure in found.get(key, [])]


def distinct(measures: list[tuple[str, str]], size: int) -> list[tuple[str, str]]:
    """Up to ``size`` measures in random order, leaving out any that says nearly the same as another."""
    shuffled = list(measures)
    random.Random(SAMPLE_SEED).shuffle(shuffled)
    texts = [f"{name}. {description}" for name, description in shuffled]
    close = closeness(menu_embedder())
    kept: list[int] = []
    for i, text in enumerate(texts):
        if not kept or np.max(close([text], [texts[k] for k in kept])) < TOO_CLOSE:
            kept.append(i)
    print(f"{len(shuffled)} written, {len(shuffled) - len(kept)} near-copies left out")
    return [shuffled[i] for i in kept[:size]]


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    if UNFAMILIAR.exists():
        raise SystemExit(f"{UNFAMILIAR} is already there and may hold hand edits. Not touching it.")
    before = project_guard().spent_dollars()
    asker = Asker(kept_claude())
    measures = distinct(draft(asker), SIZE)
    UNFAMILIAR.parent.mkdir(exist_ok=True)
    with UNFAMILIAR.open("w", encoding="utf-8-sig", newline="") as file:
        sheet = csv.writer(file)
        sheet.writerow(["id", "name", "description"])
        for number, (name, description) in enumerate(measures, 1):
            sheet.writerow([f"N{number:03}", name, description])
    print(f"{len(measures)} measures, failed calls {asker.failed_calls}")
    print(f"cost ${project_guard().spent_dollars() - before:.4f}")


if __name__ == "__main__":
    main()
