import com.hasbro.dropmix.preservation.Swaps;
import com.hasbro.dropmix.preservation.CardArt;
import java.io.*;
import java.nio.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

/** Exercise the actual on-device state and export its buffers for the CPU tests. */
public class TestSwaps {
    static final ByteBuffer memory = ByteBuffer.allocate(Swaps.SIZE).order(ByteOrder.LITTLE_ENDIAN);
    static void snapshot(Swaps swaps, String name) throws IOException {
        swaps.publish(memory);
        Files.write(Path.of(name), memory.array());
    }

    static void previewTests(Swaps s) {
        Swaps.Card lead = s.cards.get(21211), wild = s.cards.get(58231);
        if (!lead.title.equals("Chandelier") || !lead.performer.equals("Sia")
                || !lead.illustrator.equals("Lisk Feng") || !lead.instruments.equals("Vocals")
                || !lead.tempo.equals("87") || !lead.key.equals("D♭ major") || !lead.bars.equals("32")
                || !lead.genre.equals("Pop") || !lead.year.equals("2014")
                || !lead.position(15).equals("#3 of 15") || !lead.series().equals("Starter  ·  Season 1"))
            throw new AssertionError("Chandelier preview");
        if (!wild.instruments.equals("Synth, Drums, Vocals") || !wild.genre.equals("Pop, R&B")
                || !s.cards.get(45134).instruments.equals("Horns") || !s.cards.get(28800).key.isEmpty())
            throw new AssertionError("Wild, Loop or unpitched Beat preview");
        if (!s.cards.get(45835).position(16).equals("#20") || !s.cards.get(49600).series().equals("Promo"))
            throw new AssertionError("Special set numbering");
        int pitched = 0, dated = 0;
        for (Swaps.Card c : s.cards.values()) {
            if (c.performer.isEmpty() || c.illustrator.isEmpty() || c.tempo.isEmpty() || c.bars.isEmpty()
                    || c.genre.isEmpty() || c.genre.contains("genre_") || c.fx() != c.instruments.isEmpty())
                throw new AssertionError("Invalid preview metadata for " + c.id);
            if (!c.key.isEmpty()) pitched++;
            if (!c.year.isEmpty()) dated++;
        }
        if (pitched != 326 || dated != 377) throw new AssertionError("Unexpected optional fields");
    }

    static void setTests(Swaps s) throws IOException {
        int combinations = 0;
        int[] differences = new int[3];
        for (var left : s.sets.entrySet()) for (var right : s.sets.entrySet()) {
            boolean allowed = left.getValue().size() == 15 && right.getValue().size() == 15
                    && !left.getKey().equals(right.getKey());
            Swaps.Plan plan;
            try {
                plan = s.match(left.getKey(), right.getKey());
                if (!allowed) throw new AssertionError("Invalid set accepted");
            } catch (IllegalArgumentException invalid) {
                if (allowed) throw invalid;
                continue;
            }
            combinations++;
            int colors = left.getValue().get(0).category.equals("Discovery")
                    == right.getValue().get(0).category.equals("Discovery") ? 0 : 2;
            if (plan.colorChanges != colors || plan.left.size() != 15 ||
                    !new HashSet<>(plan.right).equals(new HashSet<>(right.getValue())))
                throw new AssertionError("Lost or mispaired cards");
            // Independent upper bound on equal powers, regardless of part or order.
            int equal = 0;
            for (String power : List.of("1", "2", "3")) {
                long a = left.getValue().stream().filter(c -> c.power.equals(power)).count();
                long b = right.getValue().stream().filter(c -> c.power.equals(power)).count();
                long matched = 0;
                for (int i = 0; i < 15; i++)
                    if (plan.left.get(i).power.equals(power) && plan.right.get(i).power.equals(power)) matched++;
                if (matched != Math.min(a, b))
                    throw new AssertionError(left.getKey() + " / " + right.getKey() + " missed power " + power);
                equal += (int) matched;
            }
            if (plan.powerChanges != 0 || plan.fxPowerChanges != 15 - equal)
                throw new AssertionError("Power summary differs");
            differences[plan.fxPowerChanges]++;
            s.add(plan);
            s.restore(s.save());
            for (int i = 0; i < 15; i++) {
                Swaps.Card a = plan.left.get(i), b = plan.right.get(i);
                if (s.partner(a.cti) != b || s.partner(b.cti) != a)
                    throw new AssertionError("Non-reversible set");
                if (!a.power.equals(b.power) && !("FX".equals(a.type) && "FX".equals(b.type)))
                    throw new AssertionError("Unexpected power change");
                if (a.fx() != b.fx() || a.fx() && (plan.changed(i) || !a.warning(b).isEmpty()))
                    throw new AssertionError("FX flagged as a mismatch");
                if (a.warning(b).isEmpty() == plan.changed(i))
                    throw new AssertionError("Pair warning disagrees with preview");
            }
            s.remove(plan.id());
        }
        if (combinations != 28 * 27) throw new AssertionError("Incomplete set coverage");
        if (!Arrays.equals(differences, new int[]{266, 438, 52}))
            throw new AssertionError("FX distribution changed " + Arrays.toString(differences));
        Swaps.Plan one = s.match("Sweets", "Energy"), two = s.match("Controller", "Dapper");
        if (one.fxPowerChanges != 2 || two.fxPowerChanges != 0) throw new AssertionError("FX power");
        s.add(39314, 49600); // Conflict on the final card, even when disabled
        s.setEnabled(39314, false);
        String original = s.save();
        try {
            s.add(one);
            throw new AssertionError("Accepted conflict");
        } catch (IllegalArgumentException expected) {
            if (!s.save().equals(original) || s.reserved("Sweets") != 1 || s.reserved("Energy") != 0)
                throw new AssertionError("Partial change");
        }
        s.clear();
        s.add(one);
        snapshot(s, "set");
        s.add(two);
        s.add(49600, 17592);
        s.restore(s.save());
        snapshot(s, "two_sets");
        s.setEnabled(one.id(), false);
        s.restore(s.save());
        if (s.count() != 3 || s.enabledCount() != 2 || s.reserved("Energy") != 15)
            throw new AssertionError("Set switch not saved");
        snapshot(s, "set_off");
        s.setEnabled(one.id(), true);
        s.remove(two.id());
        snapshot(s, "set_undo");
        s.clear();
        snapshot(s, "set_reset");
    }

    public static void main(String[] args) throws Exception {
        String prefix = "assets/bin/Data/sharedassets0.assets.split";
        try (ZipFile zip = new ZipFile(args[0])) {
            Swaps s = new Swaps(zip.getInputStream(zip.getEntry(prefix + 243)),
                    zip.getInputStream(zip.getEntry(prefix + 244)),
                    zip.getInputStream(zip.getEntry("assets/bin/Data/level0.split4")));
            if (s.sets.size() != 30) throw new AssertionError("Incomplete sets");
            previewTests(s);
            try (PrintWriter index = new PrintWriter("previews.tsv", "UTF-8")) {
                for (var entry : s.sets.entrySet()) {
                    String icon = entry.getValue().get(0).icon;
                    int pos = CardArt.symbol(icon);
                    try (InputStream source = zip.getInputStream(zip.getEntry(prefix + (pos >>> 20)))) {
                        source.skipNBytes(pos & 0xfffff);
                        Files.write(Path.of("i_" + icon), source.readNBytes(32768));
                    }
                    int last = 0;
                    for (Swaps.Card card : entry.getValue()) {
                        if (card.number <= last || !card.playlist.equals(entry.getKey()))
                            throw new AssertionError(card.id);
                    for (int p = 1; p <= 3; p++) {
                        if (card.matches(Swaps.Card.terms("Power " + p)) != card.power.equals("" + p))
                            throw new AssertionError("Power filter " + card.id);
                    }
                    if (!card.matches(Swaps.Card.terms(card.id.replace(" ", ""))) ||
                            !card.matches(Swaps.Card.terms(card.id)) ||
                            !card.matches(Swaps.Card.terms(card.playlist + " #" + card.number)) ||
                            card.matches(Swaps.Card.terms("#" + (card.number + 1))))
                        throw new AssertionError("Set and ID filters " + card.id);
                        last = card.number;
                        index.println(card.id + "\t" + card.playlist + "\t" + card.art);
                        byte[] mip = CardArt.thumbnail(new File(args[1], card.art));
                        Files.write(Path.of(card.art), mip);
                    }
                }
            }
            snapshot(s, "stock");
            if (!s.cards.get(45134).warning(s.cards.get(2084)).equals("Red → Yellow   ·   Power 1 → 3") ||
                    !s.cards.get(64664).warning(s.cards.get(21376)).equals("Power 3 → 2"))
                throw new AssertionError("Single-card warning");
            s.add(64664, 21376); // Sweets #13 <-> Highness #12, Bass 3 <-> Bass 2
            snapshot(s, "bass");
            s.clear();
            setTests(s);
            s.add(45134, 2084);
            s.add(39238, 879);
            snapshot(s, "paired");
            String saved = s.save();
            for (int id : new int[]{45134, 2084, 39238, 879, 0, 40759}) {
                try {
                    s.add(id, 40759);
                    throw new AssertionError("Invalid pair accepted");
                } catch (IllegalArgumentException expected) {}
            }
            s.clear();
            s.restore(saved);
            if (!s.save().equals(saved) || s.partner(45134).cti != 2084) throw new AssertionError();
            snapshot(s, "reopened");
            s.setEnabled(45134, false);
            if (!s.used(2084) || s.count() != 2 || s.enabledCount() != 1) throw new AssertionError();
            snapshot(s, "off");
            s.restore(s.save());
            if (s.enabled(45134) || !s.enabled(39238)) throw new AssertionError();
            snapshot(s, "off_reopened");
            s.setEnabled(39238, false);
            snapshot(s, "both_off");
            s.setEnabled(45134, true);
            snapshot(s, "on");
            s.setEnabled(39238, true);
            s.setEnabled(45134, false);
            s.remove(45134);
            if (s.used(2084) || s.enabledCount() != 1) throw new AssertionError();
            snapshot(s, "undo");
            s.setEnabled(39238, false);
            s.clear();
            if (s.enabledCount() != 0 || !s.save().isEmpty()) throw new AssertionError();
            snapshot(s, "reset");
            Integer[] ids = s.cards.keySet().toArray(new Integer[0]);
            for (int i = 0; i < 440; i += 2) s.add(ids[i], ids[i + 1]);
            s.restore(s.save());
            snapshot(s, "full");
            for (String bad : new String[]{"45134=2084,45134=39238", "45134=0", "45134=45134",
                    "45134=2084,!", "45134=2084,", "!45134=2084,39238=2084", "@49600=58231",
                    "!@58231=61936,45134=39238", "@40759=61936", "@1=2"}) {
                try {
                    s.restore(bad);
                    throw new AssertionError("Invalid saved pair accepted");
                } catch (IllegalArgumentException expected) {
                    if (s.count() != 0 || s.enabledCount() != 0) throw new AssertionError();
                }
            }
        }
    }
}
