package com.hasbro.dropmix.preservation;

import android.content.*;
import android.graphics.*;
import android.net.Uri;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.text.style.RelativeSizeSpan;
import android.text.style.StyleSpan;
import android.util.TypedValue;
import android.view.*;
import android.widget.*;

import static com.hasbro.dropmix.preservation.Golden.GOLD;
import static com.hasbro.dropmix.preservation.Golden.INK;
import static com.hasbro.dropmix.preservation.Golden.MINT;

/** Offline About screen. Only an explicit tap on a link leaves the game. */
final class About extends FrameLayout {
    private static final int MUTED = 0xffceced6;
    private static final Typeface MEDIUM = Typeface.create("sans-serif-medium", Typeface.NORMAL);
    private final FrameLayout page, info;
    private boolean stacked;

    private enum Link {
        AUTHOR(accent("Developed by ", "Fawzi", MINT, true), "https://github.com/fawzib"),
        REPO("GitHub repository", Release.PROJECT),
        NOTES("Release notes", Release.PROJECT + "/releases/tag/" + BuildConfig.RELEASE_TAG),
        WIKI("Project wiki", Release.PROJECT + "/wiki"),
        COFFEE("Buy me a coffee", "https://buymeacoffee.com/fawzib");

        final CharSequence label;
        final String url;
        Link(CharSequence label, String url) { this.label = label; this.url = url; }

        void open(Context context) {
            try {
                context.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
            } catch (ActivityNotFoundException | SecurityException unavailable) {
                Toast.makeText(context, "Could not open " + url, Toast.LENGTH_LONG).show();
            }
        }
    }

    About(Context context, Runnable close) {
        super(context);
        setBackgroundColor(Color.BLACK);
        setLayoutDirection(LAYOUT_DIRECTION_LTR);
        // Keep the same artwork and controls in both arrangements.
        page = new FrameLayout(context) {
            @Override protected void onDraw(Canvas canvas) { drawBackdrop(canvas); }
        };
        page.setWillNotDraw(false);
        // Rasterize the fixed-size page as a single layer. Compiling all the foil
        // and record shaders on the first frame can stall the focus change.
        page.setLayerType(View.LAYER_TYPE_SOFTWARE, null);
        addView(page, new LayoutParams(1440, 720, Gravity.CENTER));
        TextView heading = label("ABOUT", 35, INK);
        heading.setGravity(Gravity.CENTER);
        heading.setLetterSpacing(.14f);
        heading.setTypeface(Typeface.create("sans-serif-light", Typeface.NORMAL));
        page.addView(heading, new LayoutParams(-1, 80, Gravity.TOP));
        page.addView(new Golden.HeaderIcon(context, Golden.Icon.BACK, v -> close.run()),
                new LayoutParams(80, 80, Gravity.TOP | Gravity.LEFT));

        TextView backup = label("Backup & restore", 26, MINT);
        backup.setTypeface(MEDIUM);
        backup.setGravity(Gravity.CENTER);
        backup.setFocusable(true);
        backup.setOnClickListener(v -> {
            close.run();
            context.startActivity(new Intent(context, Backups.class));
        });
        page.addView(backup, new LayoutParams(260, 80, Gravity.TOP | Gravity.RIGHT));

        info = new FrameLayout(context);
        page.addView(info, new LayoutParams(605, 510, Gravity.TOP | Gravity.LEFT));
        TextView title = label(accent("DropMix ", "Golden", GOLD, false), 63, INK);
        title.setTypeface(MEDIUM);
        title.setLetterSpacing(-.01f);
        place(title, 0, 0, 605, 74);

        TextView version = label("Version " + BuildConfig.RELEASE_TAG, 28, MUTED);
        float width = version.getPaint().measureText(version.getText().toString());
        if (width > 265) version.setTextScaleX(265 / width);
        int divider = Math.round(Math.min(265, width)) + 17;
        place(version, 0, 68, divider, 69);
        View line = new View(context);
        line.setBackgroundColor(0xff777777);
        place(line, divider, 83, 1, 35);
        TextView author = link(Link.AUTHOR);
        author.setContentDescription("Developed by Fawzi. Open GitHub profile");
        place(author, divider + 17, 68, LayoutParams.WRAP_CONTENT, 69);

        int top = 138;
        for (Link item : new Link[]{Link.REPO, Link.NOTES, Link.WIKI, Link.COFFEE}) {
            place(link(item), 0, top, 605, 72);
            top += 72;
        }

        Golden app = (Golden) context.getApplicationContext();
        Switch logging = new Switch(context);
        String titleText = "Clone Card logging · 10 MB";
        SpannableString caption = new SpannableString(titleText + "\nTurning off deletes all Clone Card logs.");
        caption.setSpan(new RelativeSizeSpan(.78f), titleText.length(), caption.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        caption.setSpan(new ForegroundColorSpan(MUTED), titleText.length(), caption.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        logging.setSingleLine(false);
        logging.setText(caption);
        logging.setTextColor(INK);
        logging.setTextSize(TypedValue.COMPLEX_UNIT_PX, 28);
        logging.setGravity(Gravity.CENTER_VERTICAL);
        logging.setShowText(false);
        logging.setChecked(app.cloneLog != null);
        logging.setOnCheckedChangeListener((button, on) -> {
            boolean ok = app.setCloneLogging(on);
            if (!ok) button.setChecked(false);
            Toast.makeText(context, ok ? (on ? "Clone Card logging enabled." : "Clone Card logs deleted.")
                    : on ? "Log storage unavailable." : "Logging stopped. Could not delete all logs.",
                    Toast.LENGTH_LONG).show();
        });
        place(logging, 0, top, 605, 84);
    }

    @Override protected void onMeasure(int width, int height) {
        int w = MeasureSpec.getSize(width), h = MeasureSpec.getSize(height);
        stacked = h > w;
        // Landscape includes 80 units of artwork bleed on both sides of the game.
        LayoutParams canvas = (LayoutParams) page.getLayoutParams();
        canvas.width = stacked ? 720 : 1440;
        canvas.height = stacked ? 1220 : 720;
        page.setPadding(stacked ? 10 : 100, 0, stacked ? 10 : 90, 0);
        LayoutParams block = (LayoutParams) info.getLayoutParams();
        block.leftMargin = stacked ? 48 : 606;
        block.topMargin = stacked ? 670 : 150;
        float scale = Math.min(w / (stacked ? 720f : 1280f), h / (float) canvas.height);
        page.setScaleX(scale);
        page.setScaleY(scale);
        super.onMeasure(width, height);
    }

    private void place(View view, int x, int y, int width, int height) {
        LayoutParams params = new LayoutParams(width, height, Gravity.TOP | Gravity.LEFT);
        params.leftMargin = x;
        params.topMargin = y;
        info.addView(view, params);
    }

    private static CharSequence accent(String prefix, String name, int color, boolean bold) {
        SpannableString text = new SpannableString(prefix + name);
        text.setSpan(new ForegroundColorSpan(color), prefix.length(), text.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        if (bold) text.setSpan(new StyleSpan(Typeface.BOLD), prefix.length(), text.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        return text;
    }

    private TextView label(CharSequence text, int size, int color) {
        TextView view = new TextView(getContext());
        view.setText(text);
        view.setTextSize(TypedValue.COMPLEX_UNIT_PX, size);
        view.setTextColor(color);
        view.setGravity(Gravity.CENTER_VERTICAL);
        view.setIncludeFontPadding(false);
        return view;
    }

    private TextView link(Link item) {
        boolean author = item == Link.AUTHOR;
        TextView view = new TextView(getContext()) {
            final Paint pen = new Paint(Paint.ANTI_ALIAS_FLAG);
            @Override protected void onDraw(Canvas canvas) {
                if (isPressed() || isFocused()) canvas.drawColor(0x2556e6d2);
                super.onDraw(canvas);
                pen.setColor(0x38ffffff);
                pen.setStyle(Paint.Style.FILL);
                if (!author) {
                    canvas.drawRect(0, 0, getWidth(), 1, pen);
                    canvas.save();
                    canvas.translate(0, (getHeight() - 35) / 2f);
                    canvas.scale(35 / 24f, 35 / 24f);
                    drawIcon(canvas, pen, item);
                    canvas.restore();
                }
                int size = author ? 22 : 29;
                canvas.save();
                canvas.translate(getWidth() - size, (getHeight() - size) / 2f);
                canvas.scale(size / 24f, size / 24f);
                pen.setColor(MINT);
                pen.setStrokeWidth(2.2f);
                pen.setStrokeCap(Paint.Cap.ROUND);
                canvas.drawLine(5, 19, 19, 5, pen);
                canvas.drawLine(6, 5, 19, 5, pen);
                canvas.drawLine(19, 5, 19, 18, pen);
                canvas.restore();
            }
        };
        view.setText(item.label);
        view.setTextSize(TypedValue.COMPLEX_UNIT_PX, author ? 28 : 30);
        view.setTypeface(author ? Typeface.DEFAULT : MEDIUM);
        view.setTextColor(author ? MUTED : INK);
        view.setIncludeFontPadding(false);
        view.setGravity(Gravity.CENTER_VERTICAL);
        if (author) view.setPadding(0, 0, 29, 0);
        else view.setPadding(57, 0, 36, 0);
        view.setFocusable(true);
        view.setOnClickListener(v -> item.open(getContext()));
        return view;
    }

    private static void drawIcon(Canvas c, Paint p, Link item) {
        p.setColor(item == Link.COFFEE ? GOLD : INK);
        p.setStrokeWidth(1.8f);
        p.setStrokeJoin(Paint.Join.ROUND);
        p.setStrokeCap(Paint.Cap.ROUND);
        p.setStyle(Paint.Style.STROKE);
        Path path = new Path();
        switch (item) {
            case REPO:
                p.setStyle(Paint.Style.FILL);
                path.moveTo(9, 23);
                path.cubicTo(-4, 19, -1, .7f, 12, .7f);
                path.cubicTo(25, .7f, 28, 19, 15, 23);
                path.lineTo(15, 20); path.quadTo(15, 18, 14, 17);
                path.cubicTo(19, 16.5f, 21, 12, 18, 8.5f);
                path.quadTo(18.6f, 7, 18, 5.5f); path.quadTo(17, 5.5f, 15, 6.7f);
                path.quadTo(12, 6, 9, 6.7f); path.quadTo(7, 5.5f, 6, 5.5f);
                path.quadTo(5.4f, 7, 6, 8.5f);
                path.cubicTo(3, 12, 5, 16.5f, 10, 17);
                path.cubicTo(9, 18, 10, 20, 7, 19);
                path.quadTo(5, 16, 4, 17); path.quadTo(5, 17, 6, 20);
                path.quadTo(7, 21, 9, 20.5f); path.close();
                break;
            case NOTES:
                path.moveTo(3, 3); path.lineTo(12, 3); path.lineTo(21, 12);
                path.quadTo(22, 13, 21, 14); path.lineTo(14, 21);
                path.quadTo(13, 22, 12, 21); path.lineTo(3, 12); path.close();
                c.drawCircle(8, 8, 1.2f, p);
                break;
            case WIKI:
                path.moveTo(12, 6); path.quadTo(8, 3, 2, 4); path.lineTo(2, 19);
                path.quadTo(8, 18, 12, 21); path.quadTo(16, 18, 22, 19); path.lineTo(22, 4);
                path.quadTo(16, 3, 12, 6); path.lineTo(12, 21);
                break;
            case COFFEE:
                path.moveTo(3, 8); path.lineTo(17, 8); path.lineTo(17, 15);
                path.quadTo(17, 21, 11, 21); path.lineTo(9, 21); path.quadTo(3, 21, 3, 15); path.close();
                path.moveTo(17, 9); path.lineTo(19, 9); path.arcTo(15.5f, 9, 22.5f, 16, -90, 180, false);
                path.lineTo(17, 16);
                for (int x = 6; x <= 14; x += 4) c.drawLine(x, 2, x, 4, p);
                break;
        }
        c.drawPath(path, p);
    }

    // Keep the artwork local and resolution-independent. The static page is recorded
    // separately from its buttons, so focus and press changes only redraw the controls.
    private void drawBackdrop(Canvas c) {
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        Bitmap dots = Bitmap.createBitmap(10, 10, Bitmap.Config.ARGB_8888);
        Canvas tile = new Canvas(dots);
        p.setColor(0xff1b1b1b);
        tile.drawCircle(2.5f, 2.5f, 2, p);
        p.setColor(0xff141414);
        tile.drawCircle(7.5f, 7.5f, 2, p);
        p.setShader(new BitmapShader(dots, Shader.TileMode.REPEAT, Shader.TileMode.REPEAT));
        int width = stacked ? 720 : 1440, height = stacked ? 1220 : 720;
        c.drawRect(0, 0, width, height, p);
        c.save();
        c.scale(width / 720f, height / 720f);
        p.setShader(new RadialGradient(360, 360, 448, new int[]{0, 0xff000000},
                new float[]{.41f, 1}, Shader.TileMode.CLAMP));
        c.drawRect(0, 0, 720, 720, p);
        c.restore();
        p.setShader(null);
        p.setColor(0xff141414);
        c.drawRect(stacked ? 0 : 80, 0, stacked ? 720 : 1360, 80, p);
        c.save();
        c.translate(stacked ? 360 : 396, stacked ? 384 : 400);
        p.setShader(new RadialGradient(0, 0, 264, 0x38ffc658, 0x00ffc658, Shader.TileMode.CLAMP));
        c.drawCircle(0, 0, 264, p);
        sleeve(c, p, -18, new LinearGradient(-112, -193, 112, 193,
                new int[]{0xff68f4e1, 0xff00afd8, 0xff2458b1, 0xff1e2865},
                new float[]{0, .32f, .70f, 1}, Shader.TileMode.CLAMP));
        sleeve(c, p, 18, new LinearGradient(112, -193, -112, 193,
                new int[]{0xffff9b80, 0xffff3278, 0xffb12180, 0xff6027ae},
                new float[]{0, .32f, .72f, 1}, Shader.TileMode.CLAMP));
        c.translate(0, -27);
        sleeve(c, p, 0, new LinearGradient(-173, -121, 173, 121,
                new int[]{0xfffff4ae, 0xffe89528, 0xffffcd62, 0xfffff4ab, 0xffedac41, 0xfffcc358, 0xffffe39b},
                new float[]{0, .25f, .38f, .52f, .69f, .83f, 1}, Shader.TileMode.CLAMP));
        record(c, p);
        c.restore();
    }

    private static void sleeve(Canvas c, Paint p, int angle, Shader foil) {
        c.save();
        c.rotate(angle, 0, 127);
        p.setStyle(Paint.Style.FILL);
        // Draw the shadow without the foil shader, which would tint its edges.
        p.setShader(null);
        p.setColor(Color.BLACK);
        p.setShadowLayer(22, 0, 10, 0x99000000);
        c.drawRoundRect(-127, -186, 127, 186, 19, 19, p);
        p.clearShadowLayer();
        p.setShader(foil);
        c.drawRoundRect(-127, -186, 127, 186, 19, 19, p);
        p.setShader(null);
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(1.7f);
        p.setColor(0x66ffffff);
        c.drawRoundRect(-126, -185, 126, 185, 18, 18, p);
        Path inset = new Path();
        inset.addRoundRect(-118, -177, 118, 177, 12, 12, Path.Direction.CW);
        p.setColor(0x8511132a);
        c.drawPath(inset, p);
        c.clipPath(inset);
        p.setColor(0x16261100);
        p.setStrokeWidth(1);
        for (int x = -470; x < 120; x += 7) c.drawLine(x, 177, x + 354, -177, p);
        c.restore();
    }

    private static void record(Canvas c, Paint p) {
        p.setStyle(Paint.Style.FILL);
        p.setColor(0xff24191a);
        c.save();
        c.skew(-.22f, 0);
        for (int i = 0; i < 3; i++) c.drawRect(-116 + 12 * i, -147 - 6 * i, -109 + 12 * i, -138, p);
        c.restore();
        Path star = new Path();
        star.moveTo(72, -163); star.quadTo(73, -150, 86, -149); star.quadTo(73, -148, 72, -135);
        star.quadTo(71, -148, 58, -149); star.quadTo(71, -150, 72, -163);
        c.drawPath(star, p);
        Path wave = new Path();
        wave.moveTo(-86, 146); wave.lineTo(-37, 146); wave.lineTo(-31, 139); wave.lineTo(-24, 151);
        wave.lineTo(-17, 130); wave.lineTo(-9, 158); wave.lineTo(0, 123); wave.lineTo(9, 158);
        wave.lineTo(17, 130); wave.lineTo(24, 151); wave.lineTo(31, 139); wave.lineTo(37, 146); wave.lineTo(86, 146);
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeJoin(Paint.Join.ROUND);
        p.setStrokeWidth(3);
        c.drawPath(wave, p);
        p.setStyle(Paint.Style.FILL);
        p.setColor(0xff111119);
        p.setShadowLayer(6, 0, 3, 0x88683400);
        c.drawCircle(0, 0, 103, p);
        p.clearShadowLayer();
        c.save();
        c.rotate(-76);
        p.setShader(new SweepGradient(0, 0,
                new int[]{0xff101019, 0xff484550, 0xff171722, 0xff08080d, 0xff101019,
                        0xff484550, 0xff171722, 0xff08080d, 0xff101019},
                new float[]{0, .097f, .147f, .278f, .5f, .597f, .647f, .778f, 1}));
        c.drawCircle(0, 0, 97, p);
        c.restore();
        p.setShader(null);
        p.setColor(0x20ffffff);
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(1.2f);
        for (float r = 41; r < 97; r += 5.2f) c.drawCircle(0, 0, r, p);
        p.setStyle(Paint.Style.FILL);
        p.setColor(0xff14121c);
        c.drawCircle(0, 0, 37, p);
        p.setShader(new RadialGradient(0, 0, 31, 0xfff6b947, 0xffffe88a, Shader.TileMode.CLAMP));
        c.drawCircle(0, 0, 31, p);
        p.setShader(null);
        c.drawCircle(0, 0, 8, p);
        p.setColor(0xfffff5b9);
        c.drawCircle(0, 0, 4, p);
    }
}
