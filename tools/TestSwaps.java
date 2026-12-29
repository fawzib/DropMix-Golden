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

    static void checkPreview(Swaps.Plan plan, List<Swaps.Card> left, List<Swaps.Card> right) {
        int pairs = Math.min(left.size(), right.size());
        for (boolean filtered : new boolean[]{false, true}) {
            List<Swaps.PreviewRow> rows = plan.preview(filtered);
            int pos = 0;
            for (int i = 0; i < pairs; i++) {
                boolean changed = !plan.left.get(i).warning(plan.right.get(i)).isEmpty();
                if (filtered && !changed) continue;
                Swaps.PreviewRow row = rows.get(pos++);
                if (row.left != plan.left.get(i) || row.right != plan.right.get(i) || row.changed != changed)
                    throw new AssertionError("Preview differs from the swap");
            }
            for (int i = pairs; i < Math.max(left.size(), right.size()); i++) {
                Swaps.PreviewRow row = rows.get(pos++);
                if (row.left != (i < left.size() ? left.get(i) : null)
                        || row.right != (i < right.size() ? right.get(i) : null) || row.changed)
                    throw new AssertionError("Wrong unpaired card, column or warning at row " + i);
            }
            if (pos != rows.size()) throw new AssertionError("Unexpected preview rows");
        }
    }

    static void setTests(Swaps s) throws IOException {
        int combinations = 0;
        int[] differences = new int[3];
        for (var left : s.sets.entrySet()) for (var right : s.sets.entrySet()) {
            boolean allowed = !left.getKey().equals(right.getKey());
            Swaps.Plan plan;
            try {
                plan = s.match(left.getKey(), right.getKey());
                if (!allowed) throw new AssertionError("Invalid set accepted");
            } catch (IllegalArgumentException invalid) {
                if (allowed) throw invalid;
                continue;
            }
            combinations++;
            int n = Math.min(left.getValue().size(), right.getValue().size());
            var from = left.getValue().subList(0, n);
            var to = right.getValue().subList(0, n);
            var longer = left.getValue().size() > n ? left.getValue() : right.getValue();
            if (!plan.isSet() || !plan.left.equals(from) || plan.right.size() != n ||
                    !new HashSet<>(plan.right).equals(new HashSet<>(to)) ||
                    !plan.skipped.equals(longer.subList(n, longer.size())))
                throw new AssertionError("Lost or mispaired cards");
            checkPreview(plan, left.getValue(), right.getValue());
            // Independent upper bound on equal powers, regardless of part or order.
            int equal = 0;
            for (String power : List.of("1", "2", "3")) {
                long a = from.stream().filter(c -> c.power.equals(power)).count();
                long b = to.stream().filter(c -> c.power.equals(power)).count();
                long matched = 0;
                for (int i = 0; i < n; i++)
                    if (plan.left.get(i).power.equals(power) && plan.right.get(i).power.equals(power)) matched++;
                if (matched != Math.min(a, b))
                    throw new AssertionError(left.getKey() + " / " + right.getKey() + " missed power " + power);
                equal += (int) matched;
            }
            if (plan.powerChanges + plan.fxPowerChanges != n - equal)
                throw new AssertionError("Power summary differs");
            if (plan.skipped.isEmpty()) {
                int colors = from.get(0).category.equals("Discovery") == to.get(0).category.equals("Discovery") ? 0 : 2;
                if (plan.colorChanges != colors || plan.powerChanges != 0)
                    throw new AssertionError("Standard set pairing changed");
                differences[plan.fxPowerChanges]++;
            }
            s.add(plan);
            s.restore(s.save());
            checkPreview(s.plan(plan.id()), left.getValue(), right.getValue());
            Swaps.Plan reverse = s.match(right.getKey(), left.getKey());
            for (int i = 0; i < n; i++)
                if (s.partner(reverse.left.get(i).cti) != reverse.right.get(i))
                    throw new AssertionError("Picking sets in reverse changed partners");
            if (reverse.id() != plan.id()) throw new AssertionError("Set identity changed in reverse");
            if (s.activeCards(left.getKey()) != n || s.activeCards(right.getKey()) != n)
                throw new AssertionError("Wrong reserved count");
            for (Swaps.Card extra : plan.skipped)
                if (s.used(extra.cti)) throw new AssertionError("Reserved skipped card " + extra.id);
            for (int i = 0; i < n; i++) {
                Swaps.Card a = plan.left.get(i), b = plan.right.get(i);
                if (s.partner(a.cti) != b || s.partner(b.cti) != a)
                    throw new AssertionError("Non-reversible set");
                if (plan.skipped.isEmpty() && a.fx() != b.fx())
                    throw new AssertionError("Separated FX cards");
                if (a.fx() && b.fx() && (plan.changed(i) || !a.warning(b).isEmpty()))
                    throw new AssertionError("FX flagged as a mismatch");
                if (a.warning(b).isEmpty() == plan.changed(i))
                    throw new AssertionError("Pair warning disagrees with preview");
            }
            s.remove(plan.id());
        }
        if (combinations != 30 * 29) throw new AssertionError("Incomplete set coverage");
        if (!Arrays.equals(differences, new int[]{266, 438, 52}))
            throw new AssertionError("FX distribution changed " + Arrays.toString(differences));
        Swaps.Plan one = s.match("Sweets", "Energy"), two = s.match("Controller", "Dapper");
        if (one.fxPowerChanges != 2 || two.fxPowerChanges != 0) throw new AssertionError("FX power");
        Swaps.Plan last = s.add(39314, 49600); // Conflict on the final card
        s.add(one);
        if (s.enabled(one.id()) || s.setEnabled(one.id(), true) || s.activeCards("Sweets") != 1
                || s.activeCards("Energy") != 0 || s.partner(39314).cti != 49600)
            throw new AssertionError("Partially enabled a set");
        s.setEnabled(last.id(), false);
        if (s.enabled(one.id()) || !s.setEnabled(one.id(), true) || s.setEnabled(last.id(), true))
            throw new AssertionError("Single vs set conflict");
        s.restore(s.save());
        s.remove(last.id());
        if (s.activeCards("Sweets") != 15 || s.partner(39314) == null)
            throw new AssertionError("Removing a disabled swap changed an enabled set");
        Swaps.Plan other = s.match("Sweets", "Baffler");
        s.add(other);
        if (s.conflicts(other).size() != 1 || s.enabled(other.id()) || s.setEnabled(other.id(), true))
            throw new AssertionError("Count each conflicting set once");
        s.restore(s.save());
        if (s.count() != 2 || !s.enabled(one.id()) || s.enabled(other.id()))
            throw new AssertionError("Set alternatives lost");
        s.clear();
        s.add(one);
        snapshot(s, "set");
        s.add(two);
        s.add(49600, 17592);
        s.restore(s.save());
        snapshot(s, "two_sets");
        s.setEnabled(one.id(), false);
        s.restore(s.save());
        if (s.count() != 3 || s.enabledCount() != 2 || s.activeCards("Energy") != 0)
            throw new AssertionError("Set switch not saved");
        snapshot(s, "set_off");
        s.setEnabled(one.id(), true);
        s.remove(two.id());
        snapshot(s, "set_undo");
        s.clear();
        snapshot(s, "set_reset");

        Swaps.Plan partial = s.match("Baffler", "Sweets");
        if (partial.skipped.size() != 1 || partial.skipped.get(0).number != 20)
            throw new AssertionError("Wrong Baffler card skipped");
        s.add(45835, 49600); // Baffler #20 can have its own swap.
        if (!s.conflicts(partial).isEmpty() || s.conflicts(s.match("Baffler", "Promo")).size() != 1)
            throw new AssertionError("Picker conflicts differ from paired cards");
        s.add(partial);
        s.setEnabled(partial.id(), false);
        s.restore(s.save());
        if (s.enabled(partial.id()) || s.partner(45835).cti != 49600)
            throw new AssertionError("Skipped card or set switch lost");
        s.remove(partial.id());
        if (s.activeCards("Baffler") != 1 || s.partner(45835).cti != 49600)
            throw new AssertionError("Set removal changed skipped cards");
        s.clear();
        s.add(s.match("Promo", "Sweets"));
        if (!s.save().equals("@49600=58231")) throw new AssertionError("Unexpected Promo match");
        snapshot(s, "promo_set");
        s.clear();
    }

    static void alternatives(Swaps s) throws IOException {
        Swaps.Plan a = s.add(45134, 2084), b = s.add(39238, 879);
        Swaps.Plan both = s.add(45134, 39238);
        String saved = s.save();
        if (!saved.equals("45134=2084,39238=879,!45134=39238")
                || !s.conflicts(both).equals(Set.of(a, b)) || s.enabled(both.id())
                || s.setEnabled(both.id(), true) || !s.save().equals(saved))
            throw new AssertionError("Conflicting pair altered the active swaps");
        snapshot(s, "blocked");
        s.restore(saved);
        s.setEnabled(a.id(), false);
        if (s.conflicts(both).size() != 1 || s.setEnabled(both.id(), true))
            throw new AssertionError("Second card still in use");
        s.setEnabled(b.id(), false);
        if (s.enabledCount() != 0 || !s.conflicts(both).isEmpty() || !s.setEnabled(both.id(), true))
            throw new AssertionError("Newly available pair should require a manual switch");
        s.restore(s.save()); // Both disabled entries come before the enabled one.
        snapshot(s, "alternative");
        s.remove(a.id());
        s.remove(b.id());
        if (s.partner(45134).cti != 39238 || s.partner(39238).cti != 45134 || s.used(2084))
            throw new AssertionError("Deleting disabled entries broke the active pair");
        s.clear();

        Swaps.Plan group = s.match("Promo", "Sweets");
        Swaps.Plan pair = s.add(49600, 58231);
        s.setEnabled(pair.id(), false);
        s.add(group);
        if (pair.id() == group.id() || !s.enabled(group.id()) || s.conflicts(pair).size() != 1)
            throw new AssertionError("Single pair cannot share IDs with its set");
        s.restore(s.save());
        if (!s.save().equals("!49600=58231,@49600=58231"))
            throw new AssertionError("Card and set did not round trip");
        for (Swaps.Plan duplicate : List.of(pair, s.pair(58231, 49600), group, s.match("Sweets", "Promo"))) {
            try {
                s.add(duplicate);
                throw new AssertionError("Accepted duplicate swap");
            } catch (IllegalArgumentException expected) {}
        }
        s.remove(group.id());
        if (s.enabledCount() != 0 || !s.setEnabled(pair.id(), true))
            throw new AssertionError("Deleting enabled set did not release cards");
        s.clear();
    }

    static void filterTests(Swaps s) {
        String[] all = Swaps.Card.terms("");
        for (Swaps.Card first : s.cards.values()) for (Swaps.Card other : s.cards.values()) {
            boolean match = first != other && first.type.equals(other.type)
                    && (first.fx() || first.power.equals(other.power));
            if (other.matches(all, first) != match || other.compatible(first) != first.warning(other).isEmpty())
                throw new AssertionError("Filter differs from comparison for " + first.id + " / " + other.id);
        }
        Swaps.Card pick = s.cards.get(45134);
        String[] search = Swaps.Card.terms("Crystal Power 1");
        var matches = s.sets.get("Sweets").stream().filter(c -> c.matches(search, pick)).toList();
        if (matches.size() != 1 || matches.get(0).number != 5 || !pick.matches(all, null))
            throw new AssertionError("Compatibility, set and search filters disagree");
    }

    public static void main(String[] args) throws Exception {
        String prefix = "assets/bin/Data/sharedassets0.assets.split";
        try (ZipFile zip = new ZipFile(args[0])) {
            Swaps s = new Swaps(zip.getInputStream(zip.getEntry(prefix + 243)),
                    zip.getInputStream(zip.getEntry(prefix + 244)),
                    zip.getInputStream(zip.getEntry("assets/bin/Data/level0.split4")));
            if (s.sets.size() != 30) throw new AssertionError("Incomplete sets");
            previewTests(s);
            filterTests(s);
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
            alternatives(s);
            long first = s.add(45134, 2084).id();
            long second = s.add(39238, 879).id();
            snapshot(s, "paired");
            String saved = s.save();
            for (int id : new int[]{0, 40759}) {
                try {
                    s.add(id, 40759);
                    throw new AssertionError("Invalid pair accepted");
                } catch (IllegalArgumentException expected) {}
            }
            s.clear();
            s.restore(saved);
            if (!s.save().equals(saved) || s.partner(45134).cti != 2084) throw new AssertionError();
            snapshot(s, "reopened");
            s.setEnabled(first, false);
            if (s.used(2084) || s.count() != 2 || s.enabledCount() != 1) throw new AssertionError();
            snapshot(s, "off");
            s.restore(s.save());
            if (s.enabled(first) || !s.enabled(second)) throw new AssertionError();
            snapshot(s, "off_reopened");
            s.setEnabled(second, false);
            snapshot(s, "both_off");
            s.setEnabled(first, true);
            snapshot(s, "on");
            s.setEnabled(second, true);
            s.setEnabled(first, false);
            s.remove(first);
            if (s.used(2084) || s.enabledCount() != 1) throw new AssertionError();
            snapshot(s, "undo");
            s.setEnabled(second, false);
            s.clear();
            if (s.enabledCount() != 0 || !s.save().isEmpty()) throw new AssertionError();
            snapshot(s, "reset");
            Integer[] ids = s.cards.keySet().toArray(new Integer[0]);
            for (int i = 0; i < 440; i += 2) s.add(ids[i], ids[i + 1]);
            s.restore(s.save());
            snapshot(s, "full");
            for (String bad : new String[]{"45134=2084,45134=39238", "45134=0", "45134=45134",
                    "45134=2084,!", "45134=2084,", "45134=2084,39238=2084", "@49600=40759",
                    "!45134=2084,!2084=45134", "@58231=61936,45134=39238", "@40759=61936", "@1=2"}) {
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
