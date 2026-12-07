"""Two competing decks, a loose copy and unassigned kit in each disposable collection."""
import csv
import json


def seed(fixture):
    from decklab.lib import accessories
    from decklab.lib.state import Actor

    magic = fixture.root / "magic"
    # Two decks sold in the same box, with a single label available from either page.
    (magic / "products/fixture-pair.csv").write_text(
        "deck,name,set,collector_number,finish,quantity,rarity,notes\n"
        "First deck,Forest,sft,4,nonfoil,1,common,\n"
        "Second deck,Forest,sft,4,nonfoil,1,common,\n", encoding="utf-8")
    with (magic / "products/status.csv").open("a", encoding="utf-8") as file:
        file.write("fixture-pair.csv,owned,yes,\n")
    order_id = "2000-01-01-fixture-pair"
    order = dict(version=1, id=order_id, seller="Fixture shop", ordered_on="2000-01-01", sources=[], notes="",
                 components=[dict(id="pair", kind="product", path="magic/products/fixture-pair.csv",
                                  status="received", received_on="2000-01-02", checks=[])])
    (magic / f"orders/records/{order_id}.json").write_text(json.dumps(order), encoding="utf-8")
    with (magic / "accessories.csv").open("a", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=accessories.FIELDS)
        for owner in ("home", "user2"):
            writer.writerow(dict(id=f"{owner}-packing-box", kind="deck_box", owner=owner, name="Packing box",
                                 quantity="1", capacity="100"))
            writer.writerow(dict(id=f"{owner}-packing-sleeves", kind="sleeves", owner=owner, name="Packing sleeves",
                                 quantity="80"))

    for root, player in ((magic, "matt"), (magic / "people/user2", "user2")):
        space = "home" if player == "matt" else player
        container = dict(id="box", name="Household box" if space == "home" else "Personal box",
                         kind="box", capacity=2, sections=[], order="name")
        containers = [container]
        if space == "home":
            containers.append(dict(id="dividers", name="Divider box", kind="box", order="colour-type",
                                   sections=["Row 1", "Row 2"], holds={"Row 1": "creatures", "Row 2": "spells"}))
        fixture.state.space_storage_put(space, {"default": "box", "containers": containers},
                                        0, Actor(player, player), "Seed fixture storage capacity")
        with (root / "collection.csv").open("a", encoding="utf-8", newline="") as file:
            file.write("Synthetic spare Elf,sft,11,nonfoil,1,,,\n")
        for slug in ("a", "b"):
            name = f"Packing deck {slug.upper()}"
            body = f"# {name}\n\n- **Format:** Casual 60-card, 1v1\n- **Status:** building\n"
            body += "\n## Decklist\n\n```\nDeck\n1 Synthetic spare Elf (SFT) 11\n```\n"
            alternative = "Synthetic spare Elf (SFT) 11" if slug == "a" else "Forest"
            body += f"\n## Substitutes\n\n### Owned-only version\n\n```\nDeck\n1 {alternative}\n```\n"
            path = root / "decks/casual" / f"packing-{slug}.md"
            path.write_text(body, encoding="utf-8")
            deck_id = ("" if player == "matt" else f"{player}/") + f"casual/packing-{slug}"
            fixture.inventory._remember(deck_id, body, player, "Seed disposable packing deck", "A")
