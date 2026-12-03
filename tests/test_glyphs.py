import numpy as np
from tyg.perception.glyphs import GlyphLibrary, read_glyphs, segment
from tyg.perception.hud import parse_number

# A tiny synthetic 5-row pixel font (no game art in tests).
FONT = {
    "1": [".#.", "##.", ".#.", ".#.", "###"],
    "7": ["###", "..#", ".#.", ".#.", ".#."],
    "0": ["###", "#.#", "#.#", "#.#", "###"],
    ",": [".", ".", ".", "#", "#"],
    "A": [".#.", "#.#", "###", "#.#", "#.#"],
}


def render(text: str, gap: int = 1, space: int = 4) -> np.ndarray:
    cols = []
    for ch in text:
        if ch == " ":
            cols.append(np.zeros((5, space - gap), bool))
            continue
        cols.append(np.array([[c == "#" for c in row] for row in FONT[ch]]))
        cols.append(np.zeros((5, gap), bool))
    return np.pad(np.hstack(cols), ((2, 2), (3, 3)))


def trained() -> GlyphLibrary:
    lib = GlyphLibrary()
    for word in ["1,700", "A1"]:
        assert lib.learn(segment(render(word)), word)
    return lib


def test_segment_splits_at_empty_columns_and_keeps_line_height():
    gs = segment(render("10,7"))
    assert len(gs) == 4
    assert {g.bitmap.shape[0] for g in gs} == {5}
    assert gs[2].width == 1 and gs[2].bitmap[3:].all()  # comma sits low in the line


def test_read_known_text_with_spaces():
    lib = trained()
    r = read_glyphs(segment(render("A 17,0")), lib, space_gap=3)
    assert r.text == "A 17,0"
    assert r.ok and r.confidence == 1.0


def test_unknown_glyph_is_flagged():
    lib = trained()
    odd = np.zeros((9, 6), bool)
    odd[2:7, 3:6] = [[1, 0, 1], [0, 1, 0], [1, 0, 1], [0, 1, 0], [1, 0, 1]]
    r = read_glyphs(segment(odd), lib)
    assert not r.ok


def test_learn_rejects_count_mismatch():
    lib = GlyphLibrary()
    assert not lib.learn(segment(render("10")), "100")
    assert lib.templates == {}


def test_save_load_roundtrip(tmp_path):
    lib = trained()
    p = tmp_path / "lib.npz"
    lib.save(p)
    lib2 = GlyphLibrary.load(p)
    assert sorted(lib2.templates) == sorted(lib.templates)
    assert read_glyphs(segment(render("1,007")), lib2).text == "1,007"


def test_parse_number_requires_valid_grouping():
    assert parse_number("293,111") == 293111
    assert parse_number("4") == 4
    assert parse_number("29,3111") is None
    assert parse_number("") is None
    assert parse_number("1?0") is None
