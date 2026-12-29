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
    public boolean cancelled(){return false;}
    public void progress(long pos, int n, boolean writing){
        if(pos<progress || pos>Library.PACK)throw new AssertionError("Progress "+pos);
        progress=pos;
    }

    private void install(ZipFile apk, Path tmp, int expected) throws IOException {
        progress=0;
        try(InputStream pack=apk.getInputStream(apk.getEntry("assets/dropmix.pack"))){
            int restored=new Library(TestLibrary::modified).install(pack,tmp.resolve("obb").toFile(),
                tmp.resolve("CardAssets").toFile(),tmp.toFile(),"pack-1",false,this);
            if(restored!=expected || progress!=Library.PACK)
                throw new AssertionError("Restored "+restored+" instead of "+expected+" files");
        }
    }

    public static void main(String[] args) throws Exception {
        Path tmp=Files.createTempDirectory(Paths.get(args[1]),"install-");
        TestLibrary test=new TestLibrary();
        try(ZipFile apk=new ZipFile(args[0])){
            test.install(apk,tmp,Library.FILES);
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
            Files.delete(tmp.resolve("content-21-r3"));
            Files.createFile(tmp.resolve("content-21-r2"));
            Files.delete(toc);
            Files.write(sample,new byte[]{1});
            Files.write(song,new byte[data.length]);
            Path user=tmp.resolve("player-data");
            Files.writeString(user,"preserve");
            test.install(apk,tmp,3);
            test.install(apk,tmp,0);
            Files.delete(sample);
            Files.write(song,new byte[data.length]);
            test.install(apk,tmp,2);
            if(!Arrays.equals(index,Files.readAllBytes(toc)) || !Arrays.equals(data,Files.readAllBytes(song)) ||
                !Arrays.equals(original,Files.readAllBytes(sample)) || !"preserve".equals(Files.readString(user)))
                throw new AssertionError("Library repair did not preserve data");
            System.out.println("Verified offline installation, upgrade, repeat launch and targeted audio repairs.");
            new TestStorage(apk,tmp).run();
        }
    }
}
