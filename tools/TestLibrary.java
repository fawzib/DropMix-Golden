package com.hasbro.dropmix.preservation;

import java.io.*;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;
import java.util.zip.ZipFile;

/** Exercise the actual APK pack in a newly created private test directory. */
public final class TestLibrary implements Library.Listener {
    static long modified(File file, int size) throws IOException {
        try {
            var info=Files.readAttributes(file.toPath(),BasicFileAttributes.class,LinkOption.NOFOLLOW_LINKS);
            if(!info.isRegularFile())throw new IOException("Unexpected file");
            return info.size()==size?info.lastModifiedTime().toMillis():-1;
        } catch(NoSuchFileException missing){return -1;}
    }
    private long progress;
    private boolean reused;
    private int stats;
    public void reused(){reused=true;}
    public boolean cancelled(){return false;}
    public void progress(long pos, int n, boolean writing){
        if(pos<progress || pos>Library.PACK)throw new AssertionError("Progress "+pos);
        progress=pos;
    }

    private void install(ZipFile apk, Path tmp, Library.Mode mode, int expected) throws IOException {
        progress=0;
        stats=0;
        reused=false;
        try(InputStream pack=apk.getInputStream(apk.getEntry("assets/dropmix.pack"))){
            int restored=new Library((file,size)->{
                stats++;
                return modified(file,size);
            }).install(pack,tmp.resolve("obb").toFile(),tmp.resolve("CardAssets").toFile(),
                tmp.toFile(),BuildConfig.PACK_HASH,mode,this);
            if(restored!=expected || (mode!=Library.Mode.AUDIT && progress!=Library.PACK))
                throw new AssertionError("Restored "+restored+" instead of "+expected+" files");
            if(reused && stats!=1)throw new AssertionError("Quick launch visited "+stats+" files");
        }
    }

    private void quick(ZipFile apk, Path tmp) throws IOException {
        install(apk,tmp,Library.Mode.LAUNCH,0);
        if(!reused)throw new AssertionError("Repeated the full check for a verified library");
    }

    public static void main(String[] args) throws Exception {
        Path tmp=Files.createTempDirectory(Paths.get(args[1]),"install-");
        TestLibrary test=new TestLibrary();
        try(ZipFile apk=new ZipFile(args[0])){
            test.install(apk,tmp,Library.Mode.UPGRADE,Library.FILES);
            Path audio=tmp.resolve("CardAssets/card_audio");
            Path toc=audio.resolve("ScreamAndShout_LEAD.arktoc");
            Path song=audio.resolve("Scenario_BASS/Scenario_BASS_min.midisong");
            Path sample;
            try(var files=Files.list(audio.resolve("LaMordidita_LOOP/samples"))){
                sample=files.filter(p->p.toString().endsWith(".mogg")).findFirst().orElseThrow();
            }
            byte[] index=Files.readAllBytes(toc), data=Files.readAllBytes(song), original=Files.readAllBytes(sample);
            // Upgrade with a stale old marker, original sentinel files intact,
            // a missing non-starter TOC, a short sample and a same-length error.
            Path mark=tmp.resolve("content-21-r3");
            Files.delete(mark);
            Files.createFile(tmp.resolve("content-21-r2"));
            Files.delete(toc);
            Files.write(sample,new byte[]{1});
            Files.write(song,new byte[data.length]);
            Path user=tmp.resolve("player-data");
            Files.writeString(user,"preserve");
            test.install(apk,tmp,Library.Mode.UPGRADE,3);
            test.quick(apk,tmp);
            // Updating the launcher from 1.2.7 keeps the very same pack and paths.
            try(DataOutputStream out=new DataOutputStream(Files.newOutputStream(mark))){
                out.writeUTF(BuildConfig.PACK_HASH+"\n1.2.7\n"+tmp.resolve("CardAssets")+"\n"+tmp.resolve("obb"));
            }
            test.quick(apk,tmp);
            test.install(apk,tmp,Library.Mode.AUDIT,0);
            if(test.stats!=Library.FILES || !Files.exists(mark))throw new AssertionError("Incomplete background check");
            // A matching count must not conceal a missing index.
            Files.delete(toc);
            Files.writeString(audio.resolve("unknown.arktoc"),"local");
            test.install(apk,tmp,Library.Mode.LAUNCH,1);
            test.quick(apk,tmp);
            Files.delete(sample);
            Files.write(song,new byte[data.length]);
            test.install(apk,tmp,Library.Mode.AUDIT,0);
            if(Files.exists(mark) || Files.exists(sample) || !Arrays.equals(Files.readAllBytes(song),new byte[data.length]))
                throw new AssertionError("Background check failed to defer repair");
            test.install(apk,tmp,Library.Mode.LAUNCH,2);
            test.quick(apk,tmp);
            if(!Arrays.equals(index,Files.readAllBytes(toc)) || !Arrays.equals(data,Files.readAllBytes(song)) ||
                !Arrays.equals(original,Files.readAllBytes(sample)) || !"preserve".equals(Files.readString(user)))
                throw new AssertionError("Library repair did not preserve data");
            System.out.println("Verified offline installation, upgrade, repeat launch and targeted audio repairs.");
            new TestStorage(apk,tmp).run();
        }
    }
}
