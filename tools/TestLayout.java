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
        int art = size.height - Math.round(3 * density) - Math.round(16 * titleLines * density)
                - Math.round(14 * density);
        int side = (w + gap) / columns - gap;
        check(art >= side * .75f - 1 && art <= side + gap, "Distorted cover at " + width);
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
