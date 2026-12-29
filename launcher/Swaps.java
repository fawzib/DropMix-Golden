package com.hasbro.dropmix.preservation;

import java.io.*;
import java.nio.*;
import java.util.*;
import static java.nio.charset.StandardCharsets.UTF_8;

/** The catalog is immutable. A pair maps two physical scans in both directions. */
public final class Swaps {
    // Unity publishes home bar visibility just past the two scan tables.
    public static final int BANK = 2 * 65536, HOME_BAR = 4 + BANK * 2, OWNED = HOME_BAR + 4, SIZE = OWNED + 65536;
    static final int STORAGE_REQUEST = HOME_BAR + 3;
    public static final class Card {
        public final int cti, number;
        public final String title, artist, type, power, id, playlist, category, season, search, art, icon;
        public final String performer, illustrator, instruments, key, tempo, bars, genre, year;

        Card(List<String> row, List<String> source) {
            cti = Integer.parseInt(row.get(2));
            art = source.get(5);
            performer = source.get(1);
            illustrator = source.get(4);
            bars = source.get(7);
            // Wild cards have four parts, sometimes using the same instrument.
            instruments = names(source.subList(9, 13));
            genre = names(Arrays.asList(source.get(13).split(" ")));
            year = source.get(14);
            tempo = source.get(19);
            key = (source.get(20).replace('b', '♭') + " " + source.get(21)).trim();
            type = row.get(13);
            title = row.get("FX".equals(type) ? 11 : 12);
            artist = "FX".equals(type) ? "FX" : row.get(11);
            id = row.get(15);
            power = row.get(5);
            icon = row.get(7);
            playlist = "theblade".equals(icon) ? "The Blade" :
                    Character.toUpperCase(icon.charAt(0)) + icon.substring(1);
            number = Integer.parseInt(row.get(8));
            category = "baffler".equals(icon) ? "Special" : row.get(4);
            season = row.get(10);
            search = (title + " " + artist + " " + type + " " + id + " " + id.replace(" ", "")
                    + " " + icon + " " + playlist + " " + category).toLowerCase(Locale.ROOT);
        }

        private static String names(List<String> values) {
            StringBuilder result = new StringBuilder();
            for (String value : new LinkedHashSet<>(values)) {
                if (value.isEmpty()) continue;
                if (result.length() > 0) result.append(", ");
                switch (value) {
                    case "Vocal": value = "Vocals"; break;
                    case "genre_danceelec": value = "Dance / Electronic"; break;
                    case "genre_hiphop": value = "Hip-hop"; break;
                    case "genre_rnb": value = "R&B"; break;
                    case "genre_fx": value = "FX"; break;
                    default:
                        if (value.startsWith("genre_") && value.length() > 6)
                            value = Character.toUpperCase(value.charAt(6)) + value.substring(7);
                }
                result.append(value);
            }
            return result.toString();
        }

        public String series() {
            return category + (season.isEmpty() || "0".equals(season) ? "" : "  ·  Season " + season);
        }

        public String position(int setSize) {
            // Baffler's printed numbering is sparse and goes up to #20 across 16 cards.
            return "#" + number + ("baffler".equals(icon) ? "" : " of " + setSize);
        }

        // Keep numeric filters separate from free text so "Power 1" cannot
        // accidentally match the 1 in every S01 ID.
        public static String[] terms(String query) {
            return query.trim().toLowerCase(Locale.ROOT)
                    .replaceAll("\\bpower\\s*(\\d+)\\b", "power=$1").split("\\s+");
        }
        public boolean matches(String[] terms) {
            for (String term : terms) {
                if (term.startsWith("power=")) {
                    if (!power.equals(term.substring(6))) return false;
                } else if (term.startsWith("#")) {
                    if (!term.equals("#" + number)) return false;
                } else if (!search.contains(term)) return false;
            }
            return true;
        }
        public boolean fx() { return "FX".equals(type); }
        public String color() {
            switch (type) {
                case "Lead": return "Yellow";
                case "Loop": return "Red";
                case "Beat": return "Blue";
                case "Bass": return "Green";
                default: return type;
            }
        }
        public boolean powerWarning(Card other) {
            return !(fx() && other.fx()) && !power.equals(other.power);
        }
        public boolean compatible(Card other) {
            return type.equals(other.type) && !powerWarning(other);
        }
        public boolean matches(String[] terms, Card partner) {
            return (partner == null || (this != partner && compatible(partner))) && matches(terms);
        }
        public String warning(Card other) {
            String change = type.equals(other.type) ? "" : color() + " → " + other.color();
            if (powerWarning(other))
                change += (change.isEmpty() ? "" : "   ·   ") + "Power " + power + " → " + other.power;
            return change;
        }
    }

    public final Map<Integer, Card> cards = new LinkedHashMap<>();
    public final Map<String, List<Card>> sets = new LinkedHashMap<>();
    private final LinkedHashMap<Long, Plan> pairs = new LinkedHashMap<>();
    // Every active physical card has exactly one owner, even across set swaps.
    private final Map<Integer, Plan> active = new HashMap<>();

    /** A missing partner is an empty column in the comparison only. */
    public static final class PreviewRow {
        public final Card left, right;
        public final boolean changed;

        private PreviewRow(Card left, Card right, boolean changed) {
            this.left = left;
            this.right = right;
            this.changed = changed;
        }
    }

    /** One saved action. Skipped cards never participate in conflicts or scans. */
    public static final class Plan {
        public final List<Card> left, right, skipped;
        public final int colorChanges, powerChanges, fxPowerChanges;
        private final long id;
        public long id() { return id; }
        public boolean isSet() { return left.size() > 1; }
        public boolean changed(int i) {
            return !left.get(i).compatible(right.get(i));
        }
        public List<PreviewRow> preview(boolean differencesOnly) {
            List<PreviewRow> rows = new ArrayList<>();
            for (int i = 0; i < left.size(); i++) {
                boolean change = changed(i);
                if (!differencesOnly || change)
                    rows.add(new PreviewRow(left.get(i), right.get(i), change));
            }
            // Filtering pairs must never hide the cards outside the swap.
            for (Card card : skipped) {
                boolean onLeft = card.playlist.equals(left.get(0).playlist);
                rows.add(new PreviewRow(onLeft ? card : null, onLeft ? null : card, false));
            }
            return rows;
        }
        private Plan(List<Card> from, List<Card> to) {
            // Trim in printed order before matching, even when the larger
            // set is chosen first. Baffler's last card is #20, not #16.
            int count = Math.min(from.size(), to.size());
            // Canonicalize the two 16-bit IDs before matching reorders the right
            // set. A set and a single pair using the same cards are distinct.
            int first = from.get(0).cti, second = to.get(0).cti;
            id = (count > 1 ? 1L << 32 : 0) | ((long) Math.min(first, second) << 16) | Math.max(first, second);
            List<Card> longer = from.size() > to.size() ? from : to;
            skipped = Collections.unmodifiableList(new ArrayList<>(longer.subList(count, longer.size())));
            left = Collections.unmodifiableList(new ArrayList<>(from.subList(0, count)));
            List<Card> matches = new ArrayList<>(Collections.nCopies(count, (Card) null));
            List<Card> available = new ArrayList<>(to.subList(0, count));
            // Keep FX together where possible. Surplus FX can still pair
            // with a regular card. Ties follow the printed order.
            for (int pass = 0; pass < 5; pass++) {
                for (int i = 0; i < count; i++) {
                    if (matches.get(i) != null) continue;
                    Card a = left.get(i);
                    for (int j = 0; j < available.size(); j++) {
                        Card b = available.get(j);
                        if (priority(a, b) != pass) continue;
                        matches.set(i, available.remove(j));
                        break;
                    }
                }
            }
            right = Collections.unmodifiableList(matches);
            int colors = 0, powers = 0, fx = 0;
            for (int i = 0; i < left.size(); i++) {
                Card a = left.get(i), b = right.get(i);
                if (!a.type.equals(b.type)) colors++;
                if (a.powerWarning(b)) powers++;
                else if (!a.power.equals(b.power)) fx++;
            }
            colorChanges = colors;
            powerChanges = powers;
            fxPowerChanges = fx;
        }

        private static int priority(Card a, Card b) {
            boolean part = a.type.equals(b.type), power = a.power.equals(b.power);
            if (part && power) return 0;
            if (a.fx() && b.fx()) return 1;
            if (power) return 2;
            return part ? 3 : 4;
        }
    }

    // Validate imports in isolation without disturbing live pairs.
    Swaps(Swaps catalog) {
        cards.putAll(catalog.cards);
        sets.putAll(catalog.sets);
    }

    public Swaps(InputStream first, InputStream second, InputStream level) throws IOException {
        Map<String, List<String>> sources = sources(level);
        read(first, sources, 854704);
        read(second, sources, 221156, 283948);
        if (cards.size() != 440) throw new IOException("Incomplete card list");
        for (List<Card> set : sets.values()) Collections.sort(set, (a, b) -> a.number - b.number);
    }

    // Join by Source CID, since different parts of a song can have different
    // artwork and instruments. Only preview fields survive catalog loading.
    private static Map<String, List<String>> sources(InputStream level) throws IOException {
        byte[] bytes = new byte[221768];
        new DataInputStream(level).readFully(bytes);
        ByteBuffer buf = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN);
        Map<String, List<String>> sources = new HashMap<>();
        int count = buf.getInt(4716), pos = 4720;
        for (int i = 0; i < count; i++) {
            int length = buf.getInt(pos);
            String line = new String(bytes, pos + 4, length, UTF_8);
            List<String> fields = parse(line);
            if (fields.size() < 22 || i == 0 && (!"Image".equals(fields.get(5))
                    || !"Tempo".equals(fields.get(19)) || !"Mode".equals(fields.get(21))))
                throw new IOException("Unexpected source table");
            if (i > 0) sources.put(fields.get(0), fields);
            pos += (length + 7) & ~3;
        }
        return sources;
    }

    private static List<String> parse(String line) throws IOException {
        List<String> fields = new ArrayList<>();
        boolean quoted = false;
        StringBuilder field = new StringBuilder();
        for (int j = 0; j < line.length(); j++) {
            char c = line.charAt(j);
            if (c == '"' && quoted && j + 1 < line.length() && line.charAt(j + 1) == '"') {
                field.append(c);
                j++;
            } else if (c == '"') quoted = !quoted;
            else if (c == ',' && !quoted) {
                fields.add(field.toString());
                field.setLength(0);
            } else field.append(c);
        }
        if (quoted) throw new IOException("Invalid card row");
        fields.add(field.toString());
        return fields;
    }

    // UTF-8 TextAssets within Golden's two verified sharedassets0 segments.
    private void read(InputStream input, Map<String, List<String>> sources, int... positions) throws IOException {
        byte[] bytes = new byte[1 << 20];
        new DataInputStream(input).readFully(bytes);
        for (int pos : positions) {
            int length = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).getInt(pos - 4);
            String table = new String(bytes, pos, length, UTF_8);
            if (!table.startsWith("CID,Source CID,CTI,")) throw new IOException("Unexpected card list");
            String[] lines = table.split("\r\n");
            for (int i = 1; i < lines.length; i++) {
                List<String> fields = parse(lines[i]);
                if (fields.size() != 16) throw new IOException("Invalid card row");
                List<String> source = sources.get(fields.get(1));
                if (source == null) throw new IOException("Missing source for " + fields.get(0));
                Card card = new Card(fields, source);
                if (card.cti < 1 || card.cti > 65535 || cards.put(card.cti, card) != null)
                    throw new IOException("Invalid card ID");
                if (!sets.containsKey(card.playlist)) sets.put(card.playlist, new ArrayList<>());
                sets.get(card.playlist).add(card);
            }
        }
    }

    public boolean used(int id) { return active.containsKey(id); }
    public int activeCards(String name) {
        int count = 0;
        for (Card card : sets.get(name)) if (used(card.cti)) count++;
        return count;
    }
    public int count() { return pairs.size(); }
    public int enabledCount() { return new HashSet<>(active.values()).size(); }
    public List<Long> savedIds() { return new ArrayList<>(pairs.keySet()); }
    public Plan plan(long id) { return pairs.get(id); }
    public Card partner(int id) {
        Plan plan = active.get(id);
        if (plan == null) return null;
        Card card = cards.get(id);
        int i = plan.left.indexOf(card);
        return i >= 0 ? plan.right.get(i) : plan.left.get(plan.right.indexOf(card));
    }
    public boolean enabled(long id) {
        Plan plan = pairs.get(id);
        return plan != null && active.get(plan.left.get(0).cti) == plan;
    }
    public Set<Plan> conflicts(Plan plan) {
        Set<Plan> owners = new LinkedHashSet<>();
        for (Card card : plan.left) owners.add(active.get(card.cti));
        for (Card card : plan.right) owners.add(active.get(card.cti));
        owners.remove(null);
        owners.remove(pairs.get(plan.id()));
        return owners;
    }
    public boolean setEnabled(long id, boolean on) {
        Plan plan = pairs.get(id);
        if (plan == null) throw new IllegalArgumentException("Unknown pair");
        if (enabled(id) == on) return true;
        if (on) {
            if (!conflicts(plan).isEmpty()) return false;
            for (Card card : plan.left) active.put(card.cti, plan);
            for (Card card : plan.right) active.put(card.cti, plan);
        } else {
            for (Card card : plan.left) active.remove(card.cti);
            for (Card card : plan.right) active.remove(card.cti);
        }
        return true;
    }

    public Plan pair(int a, int b) {
        if (a == b || !cards.containsKey(a) || !cards.containsKey(b))
            throw new IllegalArgumentException("Choose two different cards");
        return new Plan(Collections.singletonList(cards.get(a)), Collections.singletonList(cards.get(b)));
    }
    public Plan add(int a, int b) {
        Plan plan = pair(a, b);
        add(plan);
        return plan;
    }
    public Plan match(String a, String b) {
        List<Card> from = sets.get(a), to = sets.get(b);
        if (from == null || to == null || from == to || from.isEmpty() || to.isEmpty())
            throw new IllegalArgumentException("Choose two different sets");
        return new Plan(from, to);
    }
    public void add(Plan plan) {
        // New alternatives start off if blocked. Restores must honor the saved state.
        insert(plan);
        setEnabled(plan.id(), true);
    }
    private void insert(Plan plan) {
        if (pairs.containsKey(plan.id())) throw new IllegalArgumentException("Duplicate swap");
        pairs.put(plan.id(), plan);
    }
    public void remove(long id) {
        if (enabled(id)) setEnabled(id, false);
        pairs.remove(id);
    }
    public void clear() { pairs.clear(); active.clear(); }

    public String save() {
        StringBuilder text = new StringBuilder();
        for (Plan plan : pairs.values()) {
            if (text.length() != 0) text.append(',');
            if (!enabled(plan.id())) text.append('!');
            if (plan.isSet()) text.append('@');
            text.append(plan.left.get(0).cti).append('=').append(plan.right.get(0).cti);
        }
        return text.toString();
    }

    public void restore(String text) {
        clear();
        if (text.isEmpty()) return;
        try {
            for (String line : text.split(",", -1)) {
                int split = line.indexOf('=');
                if (split < 1) throw new IllegalArgumentException("Invalid saved swap");
                boolean on = !line.startsWith("!");
                int start = on ? 0 : 1;
                boolean set = line.startsWith("@", start);
                if (set) start++;
                if (start >= split) throw new IllegalArgumentException("Invalid saved swap");
                int id = Integer.parseInt(line.substring(start, split));
                int other = Integer.parseInt(line.substring(split + 1));
                Plan plan;
                if (set) {
                    if (!cards.containsKey(id) || !cards.containsKey(other))
                        throw new IllegalArgumentException("Invalid saved set");
                    plan = match(cards.get(id).playlist, cards.get(other).playlist);
                    if (plan.left.get(0).cti != id || plan.right.get(0).cti != other)
                        throw new IllegalArgumentException("Invalid saved set");
                } else plan = pair(id, other);
                insert(plan);
                if (on && !setEnabled(plan.id(), true))
                    throw new IllegalArgumentException("Conflicting enabled swaps");
            }
        } catch (IllegalArgumentException ex) {
            clear();
            throw ex;
        }
    }

    // Publish a complete bank in one aligned write. Zero means pass through.
    // The game reads the selector on every physical card lookup.
    public void publish(ByteBuffer shared) {
        int next = 1 - shared.getShort(2);
        int start = 4 + BANK * next;
        short[] map = new short[65536];
        for (int id : active.keySet()) map[id] = (short) partner(id).cti;
        shared.position(start);
        shared.asShortBuffer().put(map);
        shared.putShort(2, (short) next);
    }
}
