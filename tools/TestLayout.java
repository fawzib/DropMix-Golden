package com.hasbro.dropmix.preservation;

/** Window and grid regressions. No Android runtime or installed APK required. */
public final class TestLayout {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    private static void grid(int width, int height, float density, int columns, int rows, int titleLines) {
        int w = Math.round(width * density), h = Math.round(height * density);
        int gap = Math.round(8 * density);
        Golden.CardSize size = new Golden.CardSize(w, h, density);
        check(size.columns == columns, "Column count at " + width);
        check(size.titleLines == titleLines, "Title space at " + width);
        check(size.capacity == rows * columns, "Scrollbar threshold at " + width + "x" + height);
        int spare = h - rows * size.height - (rows - 1) * gap;
        check(spare >= 0 && spare < rows, "Clipped or partial rows at " + height);
        check(size.header >= Math.round(16 * density) && size.header <= Math.round(20 * density),
                "Part and power strip at " + width);
        int border = Math.round(density);
        int art = size.height - size.header - 3 * border - Math.round(16 * titleLines * density)
                - Math.round(14 * density);
        int side = (w + gap) / columns - gap - 2 * border;
        check(art >= side * .60f - 1 && art <= side, "Artwork cropped too far at " + width);
    }

    private static void pair(int width, int height, boolean stack, float density) {
        int w = Math.round(width * density), h = Math.round(height * density);
        Golden.PairSize size = new Golden.PairSize(w, h, density);
        check(size.stack == stack, "Wrong swap arrow direction");
        check(size.width >= Math.round(68 * density) && Math.abs(size.height - 1.45f * size.width) <= 1,
                "Card proportions at " + width + "x" + height);
        check(size.gap >= Math.round(24 * density) && size.gap > 2 * size.inset, "Arrows obscured");
        int across = stack ? size.width : 2 * size.width + size.gap;
        int down = stack ? 2 * size.height + size.gap : size.height;
        check(across + 2 * size.inset <= w && down + 2 * size.inset <= h, "Clipped remove buttons");
    }

    private static void comparison(int width, int height, boolean tall, float density) {
        int w = Math.round(width * density), h = Math.round(height * density);
        int padding = 2 * Math.round(10 * density);
        for (boolean warning : new boolean[]{false, true}) {
            Golden.ComparisonSize size = new Golden.ComparisonSize(w, h, warning, density);
            check(size.tall == tall && (size.note > 0) == warning, "Comparison layout");
            check(size.width >= Math.round(80 * density) && Math.abs(size.height - 1.45f * size.width) <= 1,
                    "Printed card proportions at " + width + "x" + height);
            int details = size.header + size.result;
            int used = tall ? details + size.height + Math.round(8 * density) : Math.max(details, size.height);
            check(used + padding + size.note <= h, "Clipped change warning");
            check(size.result >= Math.round(78 * density), "No room for a two-line title");
            int beside = tall ? 0 : Math.round(9 * density) + Math.round(109 * density);
            check(size.width + padding + beside <= w, "Clipped Plays as details");
        }
    }

    private static void saved(int width, int height, int columns, int rows, boolean beside, float density) {
        int w = Math.round(width * density), h = Math.round(height * density);
        Golden.SavedSize size = new Golden.SavedSize(w, h, density);
        check(size.columns == columns && size.beside == beside, "Saved swap controls at " + width + "x" + height);
        check(size.width >= Math.round(88 * density) && Math.abs(size.height - 1.45f * size.width) <= 1,
                "Saved card proportions at " + width);
        check(size.arrow >= Math.round(32 * density), "Saved swap arrows too small");
        int cell = 2 * size.width + size.arrow + 2 * size.gap + (beside ? Math.round(98 * density) : 0);
        check(columns * cell + (columns - 1) * size.gap <= w, "Saved swap too wide at " + width);
        int controls = beside ? 0 : Math.round(52 * density);
        check(size.itemHeight >= size.height + controls + 2 * size.gap, "Missing switch or remove button");
        check(rows * size.itemHeight + (rows - 1) * size.gap <= h, "Partial saved swap at " + height);
    }

    private static void sets(int available, int rows, float density) {
        int height = Math.round(available * density);
        int tile = Golden.setTileHeight(height, density);
        int spare = height - tile * rows - (rows - 1) * Math.round(8 * density);
        check(tile >= Math.round(72 * density), "Set tile too small");
        check(spare >= 0 && spare < rows, "Partial set row at " + available);
    }

    public static void main(String[] args) {
        check(Golden.Viewport.scale(720, 360, 1) == 1, "Phone baseline");
        check(Golden.Viewport.scale(720, 360, 1.5f) > 1, "Large text");
        for (float density : new float[]{1, 1.5f, 1.75f, 2, 2.625f, 3}) {
            float w = 2960 / density, h = 1848 / density;
            float scale = Golden.Viewport.scale(w, h, 1);
            check(scale > 1 && scale <= 1.75f, "Tablet controls at density " + density);
            check(scale == Golden.Viewport.scale(h, w, 1), "Orientation changed control size");
            grid(421, 202, density, 5, 2, 1);
            grid(421, 242, density, 4, 2, 1);
            grid(570, 482, density, 5, 3, 2);
            pair(180, 139, false, density);
            pair(255, 163, false, density);
            pair(328, 157, false, density);
            pair(346, 403, true, density);
            comparison(225, 180, false, density);
            comparison(325, 240, false, density);
            comparison(268, 174, false, density);
            comparison(430, 480, true, density);
            comparison(481, 680, true, density);
            saved(688, 236, 2, 1, false, density);
            saved(928, 476, 3, 2, false, density);
            saved(488, 176, 1, 1, true, density);
            saved(608, 176, 1, 1, true, density);
            saved(688, 196, 2, 1, true, density);
            saved(328, 596, 1, 2, false, density);
            sets(180, 2, density);
            sets(240, 3, density);
            sets(420, 5, density);
            sets(480, 6, density);
            Golden.CardSize shortGrid = new Golden.CardSize(Math.round(421 * density),
                    Math.round(180 * density), density);
            check(shortGrid.capacity == 5, "Partly visible second row still needs a scrollbar");
        }
        for (int w = 240; w <= 2000; w += 31) {
            for (int h = 240; h <= 1300; h += 29) {
                float scale = Golden.Viewport.scale(w, h, 2);
                check(Math.min(w, h) / scale >= 299.99f && Math.max(w, h) / scale >= 519.99f,
                        "Missing action space at " + w + "x" + h);
            }
        }
    }
}
