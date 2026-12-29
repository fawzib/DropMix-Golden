package com.hasbro.dropmix.preservation;

import android.content.SharedPreferences;
import java.io.*;
import java.lang.reflect.Proxy;
import java.nio.file.*;
import java.nio.file.attribute.FileTime;
import java.util.*;
import java.util.zip.ZipFile;

/** Real setup and APK, two scratch volumes and restartable preference stores. */
final class TestStorage implements CardStorage.Volumes, Library.Listener {
    private static final String SD = "use_external_storage_for_card_cache";
    private final ZipFile apk;
    private final Path phone, card, obb;
    private final Prefs setup = new Prefs(), unity = new Prefs();
    private File mounted;
    private boolean cancelWrite, cancelled, eject, reused;
    private int removed, cancelCleanupAt=-1;

    private static final class Prefs {
        final Map<String,Object> values = new HashMap<>(), pending = new HashMap<>();
        boolean fail;
        final SharedPreferences prefs = (SharedPreferences)Proxy.newProxyInstance(
            SharedPreferences.class.getClassLoader(),
            new Class<?>[]{SharedPreferences.class, SharedPreferences.Editor.class}, (p,m,a) -> {
                switch(m.getName()){
                    case "getInt": case "getString": return values.getOrDefault(a[0],a[1]);
                    case "contains": return values.containsKey(a[0]);
                    case "edit": pending.clear(); return p;
                    case "putString": case "putInt": pending.put((String)a[0],a[1]); return p;
                    case "remove": pending.put((String)a[0],null); return p;
                    case "apply": case "commit":
                        if(!fail)pending.forEach((k,v) -> {if(v==null)values.remove(k);else values.put(k,v);});
                        return !fail;
                    default: throw new AssertionError(m);
                }
            });
    }

    TestStorage(ZipFile apk, Path tmp) throws IOException {
        this.apk=apk;
        phone=tmp;
        obb=tmp.resolve("obb");
        card=Files.createDirectory(tmp.resolve("SD"));
        mounted=card.toFile();
    }
    public File primary(){return phone.toFile();}
    public File sd(){return mounted;}
    public boolean cancelled(){return cancelled;}
    public void reused(){reused=true;}
    public void progress(long pos, int n, boolean writing){
        if(cancelWrite && writing)cancelled=true;
        if(eject && pos==Library.PACK)mounted=null;
    }
    public void cleaning(int n){if(n==cancelCleanupAt)cancelled=true;}
    public void cleaned(int n){removed=n;}
    public void cleanupFailed(Exception failure){throw new AssertionError(failure);}

    private static void check(boolean value,String message){
        if(!value)throw new AssertionError(message);
    }
    interface Attempt {void run() throws IOException;}
    private static void blocked(Attempt action) throws IOException {
        try {action.run();} catch(IOException expected){return;}
        throw new AssertionError("Unsafe operation succeeded");
    }
    private CardStorage restart(){return new CardStorage(setup.prefs,unity.prefs,TestLibrary::modified);}
    private int launch() throws IOException {
        cancelled=false;
        reused=false;
        removed=-1;
        CardStorage storage=restart();
        CardStorage.Plan plan=storage.plan(primary(),sd());
        try(InputStream pack=apk.getInputStream(apk.getEntry("assets/dropmix.pack"))){
            return storage.install(plan,this,pack,obb.toFile(),primary(),this);
        }
    }

    void run() throws IOException {
        File other=phone.resolve("different").toFile();
        CardStorage.Plan fresh=restart().plan(primary(),sd());
        check(!fresh.external && !fresh.migrate,"Fresh device installation triggered SD migration");
        blocked(() -> restart().plan(null,sd()));
        unity.values.put(SD,1);
        unity.values.put("other","unchanged");
        blocked(() -> restart().plan(primary(),null));
        CardStorage.Plan legacy=restart().plan(primary(),sd());
        check(legacy.external && legacy.migrate && legacy.other!=null,"Missed legacy SD selection");
        check(!restart().readyForResume(legacy),"Allowed a pending migration during play");
        blocked(() -> legacy.check(primary(),null));
        blocked(() -> legacy.check(other,sd()));
        blocked(() -> restart().plan(primary(),other));

        // Simulate an interrupted legacy move, with an old phone marker and
        // both exact and edited duplicates. Leave the OBB and saves in place.
        Path cache=phone.resolve("CardAssets"), target=card.resolve("CardAssets");
        Path first=Path.of("card_art/24kmagic_wild"), second=Path.of("card_art/5thsymphony_lead");
        Path toc=Path.of("card_audio/ScreamAndShout_LEAD.arktoc");
        Path mix=phone.resolve("snapshots.dat"), backup=target.resolve("saved.dmgb");
        Files.writeString(mix,"mix");
        long obbTime=Files.getLastModifiedTime(obb.resolve(Library.MAIN)).toMillis();
        Files.move(cache,target);
        Files.createDirectories(cache.resolve("card_art"));
        Files.createDirectories(cache.resolve("card_audio"));
        Files.copy(target.resolve(first),cache.resolve(first));
        Files.copy(target.resolve(toc),cache.resolve(toc));
        byte[] art=Files.readAllBytes(target.resolve(second));
        byte[] edit=art.clone(); edit[0]^=1;
        Files.write(cache.resolve(second),edit);
        Files.writeString(cache.resolve("card_art/extra"),"unknown");
        Files.writeString(backup,"backup");
        Files.delete(target.resolve(first));
        Files.write(target.resolve(second),edit);
        Files.setLastModifiedTime(target.resolve(second),FileTime.fromMillis(1000));

        cancelWrite=true;
        check(launch()==-1 && Files.exists(cache.resolve(first)),"Lost source on cancellation");
        cancelWrite=false;
        // A full or inaccessible destination must never trigger cleanup.
        Files.createDirectory(target.resolve(first));
        blocked(this::launch);
        Files.delete(target.resolve(first));
        check(Files.exists(cache.resolve(first)) && restart().wantsSD(),"Lost source on write failure");
        eject=true;
        blocked(this::launch);
        eject=false;
        blocked(this::launch);
        mounted=card.toFile();
        check(Files.exists(cache.resolve(first)) && !setup.values.containsKey("cardVolume"),"Committed on eject");
        setup.fail=true;
        blocked(this::launch);
        setup.fail=false;
        check(Files.exists(cache.resolve(first)),"Deleted before selection committed");
        cancelCleanupAt=0;
        check(launch()==-1 && Files.exists(cache.resolve(first)),"Cancelled cleanup removed source");
        cancelCleanupAt=-1;
        check(launch()==0 && !reused && removed==2,"Failed to resume exact duplicate cleanup");
        check(!Files.exists(cache.resolve(first)) && !Files.exists(cache.resolve(toc)),"Duplicate survived");
        check(Arrays.equals(edit,Files.readAllBytes(cache.resolve(second))),"Changed inactive file lost");
        check(Arrays.equals(edit,Files.readAllBytes(card.resolve("CardAssets.recovered").resolve(second))),
                "Conflicting destination not retained");
        check(Arrays.equals(art,Files.readAllBytes(target.resolve(second))),"Stale phone marker trusted on SD");

        unity.values.put(SD,0); // Unity fell back when the card was ejected.
        check(!restart().readyForResume(legacy),"Used Unity's unexpected device fallback");
        check(restart().wantsSD() && launch()==0 && reused && removed==-1 && unity.values.get(SD).equals(1),
                "Did not restore pinned selection on restart");
        check(restart().readyForResume(restart().plan(primary(),sd())),"Healthy resume blocked");
        check(!Files.exists(cache.resolve(first)),"Recreated phone copy");
        // Simulate a new content hash on the same volume with old timestamps.
        Files.write(target.resolve(second),edit);
        Files.setLastModifiedTime(target.resolve(second),FileTime.fromMillis(1000));
        try(InputStream pack=apk.getInputStream(apk.getEntry("assets/dropmix.pack"))){
            check(new Library(TestLibrary::modified).install(pack,obb.toFile(),target.toFile(),primary(),"pack-2",Library.Mode.LAUNCH,this)==1,
                    "New pack did not invalidate the marker");
        }
        check(Arrays.equals(art,Files.readAllBytes(target.resolve(second))),"Update failed to restore SD");
        restart().request(null);
        check(restart().plan(primary(),other).other==null,"Touched a replacement card");
        check(!restart().plan(primary(),null).external,"Explicit device fallback required SD");
        // Fully rebuild the device library. Fail the preference commit after
        // writing the last file, then retry without losing either library.
        unity.fail=true;
        blocked(this::launch);
        unity.fail=false;
        check(Files.exists(target.resolve(first)) && Files.exists(cache.resolve(first))
                && !restart().wantsSD(),"Lost retry on preference failure");
        check(launch()==0 && removed==Library.FILES-1 && unity.values.get(SD).equals(0),"Return to device failed");
        check(Arrays.equals(edit,Files.readAllBytes(phone.resolve("CardAssets.recovered").resolve(second))),
                "Switch back lost edited copy");
        restart().request(sd());
        Files.copy(cache.resolve(first),target.resolve(first));
        restart().request(null);
        check(launch()==0 && removed==1,"Abandoned move left duplicate");
        check(!restart().plan(primary(),primary()).external,"Primary mistaken for secondary");
        // Move all cards to empty SD storage. Interrupt after exactly 100
        // duplicate removals and resume without repopulating the phone.
        restart().request(sd());
        cancelCleanupAt=100;
        check(launch()==-1 && !Files.exists(cache.resolve(first)) && Files.exists(cache.resolve(toc))
                && Files.exists(target.resolve(first)),"Partial cleanup damaged the destination");
        cancelCleanupAt=-1;
        check(launch()==0 && removed==Library.FILES-101 && !Files.exists(cache.resolve(toc)),
                "Cleanup did not resume from the remaining files");
        check(launch()==0 && reused && removed==-1 && !Files.exists(cache.resolve(first)),"Repeat recreated device copy");
        check("mix".equals(Files.readString(mix)) && "backup".equals(Files.readString(backup))
            && "unknown".equals(Files.readString(cache.resolve("card_art/extra")))
            && "unchanged".equals(unity.values.get("other"))
            && obbTime==Files.getLastModifiedTime(obb.resolve(Library.MAIN)).toMillis(),
            "Player data, unrelated settings or expansion changed");
        System.out.println("Verified SD migration, interruption, retries, updates and exact duplicate cleanup.");
    }
}
