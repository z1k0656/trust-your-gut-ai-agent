from tyg.perception.item_icons import load_knowledge
from tyg.perception.item_panel import match_name

VOCAB = {n: e.get("rarity") for n, e in load_knowledge().items() if e["kind"] in ("memento", "ball")}


def words(title: str, sure: str) -> list[list[str | None]]:
    """Per-word letters of `title`, keeping only the letters in `sure` (the reader knows 16 letters today)."""
    return [[c if c in sure else None for c in w] for w in title.split()]


KNOWN = set("ABDEGIKLNOPSUVXY")  # letters in the item-panel glyph library (2026-12-02)


def test_partly_read_title_is_matched_to_the_known_name():
    assert match_name(words("MOUSE TRAP", KNOWN), "Rare", VOCAB)[0] == "MOUSE TRAP"   # vs SHOCK DISK, CLONE DISK
    assert match_name(words("SEALED CONTRACT", KNOWN), "Common", VOCAB)[0] == "SEALED CONTRACT"
    assert match_name(words("JAWBREAKER BALL", KNOWN), "Common", VOCAB)[0] == "JAWBREAKER BALL"


def test_a_confident_wrong_letter_rules_a_name_out():
    w = words("SILVER SKULL BALL", KNOWN)
    w[0][4] = "B"  # the old reader saw R as B ("SILVEB")
    assert match_name(w, "Rare", VOCAB)[0] is None


def test_ambiguous_titles_stay_unknown():
    # FUZZY DICE / RESIN CUBE are both Common 5+4: with no letter known they cannot be told apart
    assert match_name([[None] * 5, [None] * 4], "Common", VOCAB)[0] is None


def test_word_lengths_and_rarity_alone_can_name_a_unique_item():
    assert match_name([[None] * 10, [None] * 5], "Common", VOCAB)[0] == "CHATTERING TEETH"


def test_unknown_items_are_not_forced_onto_a_known_name():
    assert match_name(words("NOT A REAL ITEM NAME", KNOWN), "Common", VOCAB)[0] is None
