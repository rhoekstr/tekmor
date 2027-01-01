"""A menu that a coding agent wrote itself. It calls no language model and needs no key.

    python examples/written_by_an_agent.py

It is for the website of a town library. The agent read the pages and wrote ``library_pages.json``:
for each page what it is, the words that people would type for it, and the heading they would look
under. Tekmor does the rest. The first run downloads the embedding model, about 30 MB.
"""

import json
from pathlib import Path

import tekmor
from tekmor import lab

# The agent's work is in this file, so the next build needs no agent.
pages = json.loads((Path(__file__).parent / "library_pages.json").read_text(encoding="utf-8"))
menu = tekmor.fit(
    (
        {
            "id": page["id"],
            "name": page["name"],
            "text": f"{page['about']}\n{page['words']}",
            "fields": {"heading": page["heading"], "type": page["type"]},
        }
        for page in pages
    ),
    heading_field="heading",  # these are the whole menu, and nothing is added to them
    type_field="type",
)
about = {page["id"]: page["about"] for page in pages}  # what people get to read, without the words

print("The menu")
for heading in menu.top.options:
    print(f"   › {heading.label} ({len(heading.distinct())})")

for typed in ("evicted", "somthing for my toddler", "laid off"):
    screen = menu.screen(typed)
    print(f'\nSomeone types "{typed}"')
    for entry in screen.results:
        if entry.id not in screen.guesses:  # far behind, and no word in common
            print(f"   {entry.label} ({entry.type}): {about[entry.id]}")
    print("   › " + "  › ".join(heading.label for heading in screen.menus))

# Check the work. Write down what strangers would type, and the page that answers it.
health = menu.health()
print(f"\n{len(health.unplaced)} pages need another heading, {len(health.crowded)} lists are long")
cases = [
    lab.Case("evicted", "/legal"),
    lab.Case("somthing for my toddler", "/storytime"),
    lab.Case("laid off", "/jobs"),
    lab.Case("internet at home", "/wifi"),
    lab.Case("i forgot my password", "/pin"),
    lab.Case("learn to use a laptop", "/computers"),
    lab.Case("cheap day out", "/passes"),
    lab.Case("can't pay my rent", ["/benefits", "/legal"]),
]
for case in cases:
    if not case.answers & {entry.id for entry in menu.screen(case.typed[0]).results}:
        print(f'"{case.typed[0]}" does not show {", ".join(case.answers)}: add words to that page')
print(lab.score(menu, cases))

menu.save("library.tekmor.json")
