"""A menu for a library that lends things instead of books. No language model and no key.

    python examples/quickstart.py

This needs Tekmor with its ``embed`` extra. The README says how to install that. The first run
downloads the embedding model, about 30 MB.
"""

import tekmor

# One line for each thing: what it is called, what people borrow it for, and what it does.
THINGS = """
Cordless drill | Home repair | Drills holes and drives screws in wood
Hammer drill | Home repair | Drills holes in brick and concrete
Circular saw | Home repair | Cuts boards and plywood in straight lines
Jigsaw | Home repair | Saw for cutting curves in wood
Hand saw | Home repair | Cuts wood without power
Orbital sander | Home repair | Sands wood smooth before painting
Claw hammer | Home repair | Drives and pulls nails
Rubber hammer | Home repair | Taps tiles and tent pegs into place
Screwdriver set | Home repair | Turns screws of every common size
Spirit level | Home repair | Shows whether a shelf is straight before you drill
Stud finder | Home repair | Finds the wood behind a wall, for screws that hold
Pipe wrench | Home repair | Turns pipes under a sink
Socket wrench | Home repair | Tightens nuts and bolts
Stepladder | Home repair | Ladder for reaching a ceiling or a high shelf
Extension ladder | Home repair | Ladder for reaching a roof or a gutter
Two-person tent | Weekend away | Small tent with a rain cover
Family tent | Weekend away | Tent with room for six people
Camping stove | Weekend away | Boils water on a small can of gas
Camping lantern | Weekend away | Light for a tent or a picnic table, on batteries
Camping chair | Weekend away | Folds up into a bag you can carry
Camping cookware | Weekend away | Pots and pans that stack, for four people
Sleeping bag | Weekend away | Keeps you warm in a tent on cold nights
Sleeping mat | Weekend away | Goes under a sleeping bag in a tent
Hiking backpack | Weekend away | Carries food and clothes for three days
Hiking poles | Weekend away | Spare your knees on steep trails
Inflatable kayak | Weekend away | Boat for two on lakes and slow rivers
Kayak paddle | Weekend away | Spare paddle for a kayak or canoe
Life jacket, adult | Weekend away | Keeps a grown-up afloat in a kayak or canoe
Life jacket, child | Weekend away | Keeps a child afloat in a kayak or canoe
Bike trailer | Weekend away | Pulls two small children behind a bike
Bike rack | Weekend away | Carries three bikes on the back of a car
Bike pump | Weekend away | Fills bike tires, with a gauge
Bike repair kit | Weekend away | Patches and tire levers for a flat bike tire
Garden spade | Garden day | Digs holes for plants and shrubs
Garden rake | Garden day | Gathers leaves and cut grass
Garden tiller | Garden day | Turns over soil before planting
Garden hose | Garden day | Waters plants up to 80 feet away
Hedge trimmer | Garden day | Shapes hedges and bushes
Hedge shears | Garden day | Trims small hedges by hand
Lawn mower | Garden day | Cuts the grass
Lawn spreader | Garden day | Spreads grass seed evenly
Leaf blower | Garden day | Clears leaves from paths and lawns
Wheelbarrow | Garden day | Moves soil, plants and stones
Stand mixer | Party | Kneads dough and beats eggs for baking
Hand mixer | Party | Whips cream and cake batter
Cake pans | Party | Bakes round and square cakes
Cake stand | Party | Shows off a cake with three layers
Cookie cutters | Party | Forty shapes for baking cookies
Waffle maker | Party | Bakes two waffles at a time
Pasta maker | Party | Rolls dough into thin sheets
Ice cream maker | Party | Freezes cream and fruit into ice cream
Popcorn maker | Party | Pops a big bowl of corn in five minutes
Food processor | Party | Chops and slices vegetables
Slow cooker | Party | Cooks stew or soup all day
Folding table | Party | Seats eight guests
Folding chairs | Party | Twelve chairs for guests
Party lights | Party | Fifty small lights to hang outdoors
Party speaker | Party | Plays music from a phone
Karaoke machine | Party | Speaker with two microphones for singing
Acoustic guitar | Rainy day | Six steel strings, with a songbook for beginners
Electric guitar | Rainy day | Comes with a small amplifier and headphones
Bass guitar | Rainy day | Four thick strings for low notes
Ukulele | Rainy day | Small guitar with four strings, easy to start on
Digital piano | Rainy day | Keyboard with 88 keys and headphones
Chess game | Rainy day | Board game for two, with wooden pieces
Trading game | Rainy day | Board game about building towns, for three or four
Word game | Rainy day | Board game of spelling words with letter tiles
Card game | Rainy day | Quick game for the whole family
Puzzle game | Rainy day | Board game of fitting shapes together, for one or two
Dice game | Rainy day | Quick game of luck for two to six players
"""

rows = [line.split(" | ") for line in THINGS.strip().splitlines()]
items = [
    {"id": f"thing-{number}", "name": name, "text": text, "fields": {"occasion": occasion}}
    for number, (name, occasion, text) in enumerate(rows, 1)
]


def show(title: str, options: tuple[tekmor.Entry | tekmor.Category, ...]) -> None:
    """Print options the way an app would list them. A category gets an arrow and a count."""
    print(f"\n{title}")
    for option in options:
        if isinstance(option, tekmor.Category):
            print(f"  › {option.label} ({len(option.distinct())})")
        else:
            print(f"  {option.label}")


if __name__ == "__main__":
    menu = tekmor.fit(items)
    show("The whole menu", menu.top.options)

    screen = menu.screen("put up a shelf")
    show('Someone types "put up a shelf"', screen.options)

    chosen = screen.menus[0]
    opened = menu.open(chosen.id, "put up a shelf", limit=5)
    show(f"They open {chosen.label}", opened.options)
    print(f"  ... and {len(opened.rest)} more")

    start = menu.place(tekmor.context(now="baking for a birthday", person="has two children"))
    show("Before anyone types, for a parent who is baking for a birthday", start.menu.options)
