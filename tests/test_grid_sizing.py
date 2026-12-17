# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Each grid column as wide as its widest item, each row as tall as its
tallest — and the bands beside the diagram as wide as what stands in
them (issue #78).

Run with:  python3 -m unittest discover -s tests -v

What was wrong: every cell of a diagram's grid was the size of the
biggest unit on the sheet. One unit with a 16-way and an 11-way
connector made every cell 67 x 70 mm — the cells holding a two-line box
or a single terminal symbol included — and a seven-column diagram needed
542 mm of width its contents did not. And a band at the side of the
diagram was a fixed share of the sheet whatever stood in it, so a
pin-out wider than that share stepped its text down or failed, and the
only place left for it was above or below the boxes.

What is pinned here:

  * a big unit sizes ITS OWN column and ITS OWN row, and the small boxes
    elsewhere keep small cells;
  * a diagram with no connectors is the diagram it always was, cell for
    cell;
  * two items in one row still share a centre line, so the arrows
    between them meet the edges square;
  * the margin the boxes keep from the border (issue #68) still holds;
  * a diagram that does not fit names its columns and rows;
  * a band beside the diagram grows to the table or legend in it, up to
    SIDE_MAX_FRAC of the area, and keeps the old width where the old
    width held it; panels stacked in one band share it by what each
    needs when equal shares would not hold them; a band above or below
    grows to its panels;
  * samples/sample_grid.py, through the real builder, passes both checks.
"""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))

import diagram                     # noqa: E402
import layout_check                # noqa: E402
import verify                      # noqa: E402

UNIT = lambda v: v          # noqa: E731  — one sheet unit is one mm here

BIG = {"id": "big", "label": ["CONTROLLER", "-A1"],
       "ports": [{"ref": "-X1", "side": "left", "ways": 16,
                  "terminals": [f"T{i}" for i in range(1, 17)]},
                 {"ref": "-X2", "side": "right", "ways": 11,
                  "terminals": [f"K{i}" for i in range(1, 12)]}]}


def small(bid, r, c):
    return {"id": bid, "at": [r, c], "label": [bid.upper(), "-B1"]}


# one large unit among small boxes: three columns, two rows
MIXED = [small("a", 0, 0), dict(BIG, at=[0, 1]), small("b", 0, 2),
         small("c", 1, 0), small("d", 1, 2)]
AREA = (0.0, 0.0, 400.0, 260.0)


def size(r):
    return (round(r[2] - r[0], 6), round(r[3] - r[1], 6))


class OneBigUnitAmongSmallBoxesTest(unittest.TestCase):
    def setUp(self):
        self.geom, problem = diagram.grid_geom(MIXED, AREA, UNIT)
        self.assertIsNone(problem)
        self.plain = diagram.plain_size(MIXED, UNIT)
        self.big = diagram.block_size(BIG, UNIT)

    def cell(self, bid):
        return diagram.cell_rect(self.geom, *self.geom["places"][bid])

    def test_the_big_unit_is_bigger_than_a_plain_box(self):
        """The premise: otherwise nothing here would be tested."""
        self.assertGreater(self.big[0], self.plain[0] + 5.0)
        self.assertGreater(self.big[1], self.plain[1] + 20.0)

    def test_its_own_column_is_as_wide_as_it(self):
        self.assertAlmostEqual(self.geom["cw"][1], self.big[0], places=6)

    def test_its_own_row_is_as_tall_as_it(self):
        self.assertAlmostEqual(self.geom["rh"][0], self.big[1], places=6)

    def test_a_small_box_in_another_column_keeps_a_small_cell(self):
        for bid in ("c", "d"):
            self.assertEqual(size(self.cell(bid)),
                             (round(self.plain[0], 6),
                              round(self.plain[1], 6)), bid)

    def test_a_column_of_small_boxes_is_not_as_wide_as_the_big_one(self):
        self.assertAlmostEqual(self.geom["cw"][0], self.plain[0], places=6)
        self.assertAlmostEqual(self.geom["cw"][2], self.plain[0], places=6)

    def test_a_row_of_small_boxes_is_not_as_tall_as_the_big_one(self):
        self.assertAlmostEqual(self.geom["rh"][1], self.plain[1], places=6)

    def test_the_small_boxes_are_still_one_size(self):
        """Boxes of different sizes read as a hierarchy nobody stated."""
        rects, _p = diagram.lay_grid(MIXED, AREA, UNIT)
        sizes = {size(rects[b]) for b in "abcd"}
        self.assertEqual(len(sizes), 1)

    def test_and_the_big_unit_is_drawn_at_its_own_size(self):
        rects, _p = diagram.lay_grid(MIXED, AREA, UNIT)
        self.assertEqual(size(rects["big"]),
                         (round(self.big[0], 6), round(self.big[1], 6)))

    def test_the_grid_needs_less_room_than_one_cell_for_all(self):
        cols, rows = 3, 2
        g = UNIT(diagram.MIN_GAP_MM)
        bw, bh = diagram.box_size(MIXED, UNIT)
        old = (cols * bw + (cols - 1) * g, rows * bh + (rows - 1) * g)
        new = (sum(self.geom["cw"]) + (cols - 1) * g,
               sum(self.geom["rh"]) + (rows - 1) * g)
        self.assertLess(new[0], old[0] - 10.0)
        self.assertLess(new[1], old[1] - 20.0)

    def test_a_grid_one_cell_for_all_could_not_hold_now_fits(self):
        """The blocking case: an area the old uniform grid overflowed."""
        bw, bh = diagram.box_size(MIXED, UNIT)
        g = UNIT(diagram.MIN_GAP_MM)
        m = 2 * UNIT(diagram.BOX_MARGIN_MM)
        need_new = (sum(self.geom["cw"]) + 2 * g + m,
                    sum(self.geom["rh"]) + g + m)
        tight = (0.0, 0.0, need_new[0] + 1.0, need_new[1] + 1.0)
        self.assertGreater(3 * bw + 2 * g + m, tight[2])
        _geom, problem = diagram.grid_geom(MIXED, tight, UNIT)
        self.assertIsNone(problem)

    def test_items_in_one_row_share_a_centre_line(self):
        """So an arrow between them meets both edges square."""
        rects, _p = diagram.lay_grid(MIXED, AREA, UNIT)
        mid = [(rects[b][1] + rects[b][3]) / 2.0 for b in ("a", "big", "b")]
        self.assertAlmostEqual(mid[0], mid[1], places=6)
        self.assertAlmostEqual(mid[1], mid[2], places=6)
        self.assertEqual(len(diagram.route(rects["a"], rects["big"])), 2)

    def test_items_in_one_column_share_a_centre_line(self):
        rects, _p = diagram.lay_grid(MIXED, AREA, UNIT)
        self.assertAlmostEqual((rects["a"][0] + rects["a"][2]) / 2.0,
                               (rects["c"][0] + rects["c"][2]) / 2.0,
                               places=6)

    def test_no_two_cells_overlap(self):
        cells = [diagram.cell_rect(self.geom, r, c)
                 for r in range(2) for c in range(3)]
        for i, p in enumerate(cells):
            for q in cells[i + 1:]:
                self.assertFalse(p[0] < q[2] - 1e-6 and q[0] < p[2] - 1e-6
                                 and p[1] < q[3] - 1e-6
                                 and q[1] < p[3] - 1e-6, (p, q))

    def test_the_boxes_keep_their_margin_from_the_border(self):
        """Issue #68: a box on the border line has no side of its own."""
        bw, _bh = diagram.box_size(MIXED, UNIT)
        g = UNIT(diagram.MIN_GAP_MM)
        width = (sum(self.geom["cw"]) + 2 * g
                 + 2 * UNIT(diagram.BOX_MARGIN_MM))
        tight = (0.0, 0.0, width, 400.0)
        rects, problem = diagram.lay_grid(MIXED, tight, UNIT)
        self.assertIsNone(problem)
        m = UNIT(diagram.BOX_MARGIN_MM)
        self.assertGreaterEqual(min(r[0] for r in rects.values()), m - 1e-6)
        self.assertLessEqual(max(r[2] for r in rects.values()),
                             width - m + 1e-6)

    def test_a_symbol_cell_past_the_items_is_a_plain_one(self):
        geom, _p = diagram.grid_geom(MIXED, AREA, UNIT, cells=[(1, 3)])
        self.assertEqual(geom["cols"], 4)
        c = diagram.cell_rect(geom, 1, 3)
        self.assertAlmostEqual(c[2] - c[0], self.plain[0], places=6)


class ADiagramWithNoConnectorsTest(unittest.TestCase):
    """Every column and row is the plain box, so the grid is the uniform
    one it always was, cell for cell."""
    PLAIN = [small(f"p{i}", i // 3, i % 3) for i in range(6)]

    def test_every_column_and_row_is_the_plain_box(self):
        geom, _p = diagram.grid_geom(self.PLAIN, AREA, UNIT)
        pw, ph = diagram.plain_size(self.PLAIN, UNIT)
        self.assertEqual(set(geom["cw"]), {pw})
        self.assertEqual(set(geom["rh"]), {ph})

    def test_each_cell_is_where_the_uniform_arithmetic_puts_it(self):
        geom, _p = diagram.grid_geom(self.PLAIN, AREA, UNIT)
        for r in range(2):
            for c in range(3):
                bx = geom["x0"] + c * (geom["bw"] + geom["gx"])
                by = geom["y1"] - r * (geom["bh"] + geom["gy"])
                self.assertEqual(diagram.cell_rect(geom, r, c),
                                 (bx, by - geom["bh"], bx + geom["bw"], by))


class WhenItDoesNotFitTest(unittest.TestCase):
    def test_it_names_the_columns_and_rows(self):
        _g, problem = diagram.grid_geom(MIXED, (0.0, 0.0, 100.0, 60.0),
                                        UNIT)
        self.assertIn("3 columns of", problem)
        self.assertIn("2 rows of", problem)
        self.assertIn("bigger paper", problem)

    def test_a_uniform_grid_says_what_it_always_said(self):
        plain = [small(f"p{i}", 0, i) for i in range(9)]
        _g, problem = diagram.grid_geom(plain, (0.0, 0.0, 100.0, 60.0),
                                        UNIT)
        self.assertIn("9 x 1 boxes of", problem)


# ------------------------------------------- the bands beside the diagram

def wide_table(at="right", rows=4):
    return diagram.tables({"tables": [{
        "at": at, "heading": "-X1 PIN-OUT",
        "columns": ["WAY", "SIGNAL", "DESCRIPTION OF THE WAY",
                    "CABLE AND CORE", "DESTINATION TERMINAL"],
        "rows": [[str(i), f"SIG{i}", "A DESCRIPTION OF THIS WAY",
                  f"W{i} CORE {i}", f"-A2-X{i}:{i}"]
                 for i in range(rows)]}]})[0]


def legend(at="right"):
    return {"at": at, "heading": "SIGNAL TYPES", "_legend": True,
            "items": ["SUPPLY", "MEASUREMENT", "CONTROL"]}


class ABandBesideTheDiagramTest(unittest.TestCase):
    AREA = (0.0, 0.0, 400.0, 250.0)

    def test_a_wide_table_gets_its_own_width(self):
        t = wide_table()
        nat = diagram.band_need(t, 1e9, UNIT)[0]
        self.assertGreater(nat, 400.0 * diagram.PANEL_FRAC)
        bands, rest = diagram.panel_regions([t], self.AREA, UNIT)
        band = bands[0][1]
        self.assertAlmostEqual(band[2] - band[0], nat, places=6)
        self.assertLess(rest[2], band[0])

    def test_so_it_prints_at_its_full_text_size(self):
        t = wide_table()
        bands, _rest = diagram.panel_regions([t], self.AREA, UNIT)
        band = bands[0][1]
        pad = UNIT(diagram.PANEL_PAD_MM)
        *_x, h = diagram.table_block(t, band[2] - band[0] - 2 * pad, UNIT)
        self.assertAlmostEqual(h, UNIT(diagram.PANEL_TEXT_MM), places=6)

    def test_but_never_more_than_its_share_of_the_area(self):
        t = wide_table()
        narrow = (0.0, 0.0, 200.0, 250.0)
        bands, _rest = diagram.panel_regions([t], narrow, UNIT)
        band = bands[0][1]
        self.assertLessEqual(band[2] - band[0],
                             200.0 * diagram.SIDE_MAX_FRAC + 1e-6)

    def test_on_the_left_too(self):
        t = wide_table("left")
        bands, rest = diagram.panel_regions([t], self.AREA, UNIT)
        band = bands[0][1]
        self.assertAlmostEqual(band[0], 0.0)
        self.assertAlmostEqual(band[2] - band[0],
                               diagram.band_need(t, 1e9, UNIT)[0], places=6)
        self.assertGreater(rest[0], band[2])

    def test_a_band_its_contents_fit_keeps_the_old_width(self):
        bands, _rest = diagram.panel_regions([legend()], self.AREA, UNIT)
        band = bands[0][1]
        self.assertEqual(band[2] - band[0], 400.0 * diagram.PANEL_FRAC)

    def test_a_tall_table_and_a_legend_share_the_band_by_need(self):
        """Half the band each would not hold the table; the two together
        fit the whole."""
        t = wide_table(rows=24)
        lg = legend()
        bands, _rest = diagram.panel_regions([t, lg], self.AREA, UNIT)
        (_p1, tb), (_p2, lb) = bands
        self.assertGreater(tb[3] - tb[1], 125.0)
        self.assertGreaterEqual(tb[3] - tb[1],
                                diagram.band_need(t, tb[2] - tb[0],
                                                  UNIT)[1] - 1e-6)
        self.assertGreaterEqual(lb[3] - lb[1],
                                diagram.band_need(lg, lb[2] - lb[0],
                                                  UNIT)[1] - 1e-6)
        self.assertAlmostEqual(tb[1], lb[3], places=6)

    def test_equal_shares_where_they_hold_both(self):
        bands, _rest = diagram.panel_regions(
            [legend(), {"at": "right", "items": ["X"]}], self.AREA, UNIT)
        (_p1, a), (_p2, b) = bands
        self.assertAlmostEqual(a[3] - a[1], b[3] - b[1], places=9)

    def test_a_band_below_grows_to_a_table_taller_than_its_share(self):
        t = wide_table("bottom", rows=24)
        bands, rest = diagram.panel_regions([t], self.AREA, UNIT)
        band = bands[0][1]
        need = diagram.band_need(t, band[2] - band[0], UNIT)[1]
        self.assertGreater(need, 250.0 * diagram.PANEL_FRAC)
        self.assertAlmostEqual(band[3] - band[1], need, places=6)
        self.assertAlmostEqual(band[1], 0.0)
        self.assertGreater(rest[1], band[3])

    def test_and_a_band_above_grows_downwards(self):
        t = wide_table("top", rows=24)
        bands, rest = diagram.panel_regions([t], self.AREA, UNIT)
        band = bands[0][1]
        self.assertAlmostEqual(band[3], 250.0)
        self.assertLess(rest[3], band[1])


# ------------------------------------------------- the finished sheet

class TheFinishedSheetTest(unittest.TestCase):
    """samples/sample_grid.py through the real builder: a controller
    with a 16-way and an 11-way connector among nine plain boxes on A3
    landscape, with its pin-out and the legend beside the diagram."""

    @classmethod
    def setUpClass(cls):
        import sample_grid
        cls.sample = sample_grid
        cls.tmp = TemporaryDirectory()
        cls.info = sample_grid.build(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_nothing_was_left_unplaced(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])
        self.assertEqual(self.info["layout"].get("faults") or [], [])

    def test_the_value_check_finds_nothing(self):
        values, _faults = self.sample.check(self.info)
        self.assertEqual(values, [], verify.report(values))

    def test_the_layout_check_finds_nothing(self):
        _values, faults = self.sample.check(self.info)
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_one_cell_for_all_would_not_have_fitted(self):
        ctx, spec = self.info["ctx"], self.info["spec"]
        panels = [diagram.legend_spec(spec)] + diagram.tables(spec)
        _bands, free = diagram.panel_regions(panels, ctx.draw_area, ctx.mm)
        m = 2 * ctx.mm(diagram.BOX_MARGIN_MM)
        room = (free[2] - free[0] - m, free[3] - free[1] - m)
        old = self.sample.grid_need(spec, ctx.mm, True)
        new = self.sample.grid_need(spec, ctx.mm, False)
        self.assertTrue(old[0] > room[0] or old[1] > room[1])
        self.assertLessEqual(new[0], room[0])
        self.assertLessEqual(new[1], room[1])

    def test_the_pin_out_beside_it_prints_at_full_size(self):
        ctx, spec = self.info["ctx"], self.info["spec"]
        panels = [diagram.legend_spec(spec)] + diagram.tables(spec)
        bands, _free = diagram.panel_regions(panels, ctx.draw_area, ctx.mm)
        band = [b for p, b in bands if p.get("_table")][0]
        pad = ctx.mm(diagram.PANEL_PAD_MM)
        *_x, h = diagram.table_block(diagram.tables(spec)[0],
                                     band[2] - band[0] - 2 * pad, ctx.mm,
                                     height=band[3] - band[1] - 2 * pad)
        self.assertAlmostEqual(h, ctx.mm(diagram.PANEL_TEXT_MM), places=6)


if __name__ == "__main__":
    unittest.main()
