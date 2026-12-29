package com.hasbro.dropmix.preservation;

import java.io.*;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.zip.CRC32;

/** Install or repair the exact entries in the uncompressed, seekable APK pack. */
final class Library {
    static final String MAIN="main.21.com.hasbro.dropmix.obb";
    static final long PACK=683099705L;
    static final int FILES=9938;
    // The device-only r2 marker predates volume and pack identities.
    private static final String R2_PACK="c285d280456f9f45835bf2cdeee09916f4b7c60940eb7b1713720ee12d0568ac";

    enum Mode { LAUNCH, UPGRADE, MIGRATE, AUDIT }

    interface Listener {
        boolean cancelled();
        void progress(long bytes, int index, boolean writing);
        default void reused() {}
        default void cleaning(int checked) {}
        default void cleaned(int count) {}
        default void cleanupFailed(Exception error) {}
    }

    // A single lstat on Android replaces repeated filesystem round trips over
    // removable storage. Return -1 for a missing file or a size mismatch.
    interface Stat {
        long modified(File file, int size) throws IOException;
    }
    private final Stat stat;
    Library(Stat stat){this.stat=stat;}

    private static final class Entry {
        final String name;
        final int size, crc;
        Entry(String name, int size, int crc) {
            this.name=name;
            this.size=size;
            this.crc=crc;
        }
    }

    private final byte[] buf=new byte[131072];
    private final CRC32 crc=new CRC32();
    private final ArrayList<Entry> cards=new ArrayList<>();
    private File complete;

    // Never follow an alias into the other volume, player storage or an unrelated directory.
    private static File direct(File file) throws IOException {
        if(!file.getAbsoluteFile().equals(file.getCanonicalFile()))
            throw new IOException("Unexpected storage link at "+file.getName());
        return file;
    }

    private boolean intact(File dest, int size, int expected, long verified) throws IOException {
        long modified=stat.modified(dest,size);
        if(modified<0)return false;
        if(modified>0 && modified<verified)return true;
        crc.reset();
        try(InputStream file=new FileInputStream(dest)){
            for(int n;(n=file.read(buf))!=-1;) crc.update(buf,0,n);
            return (int)crc.getValue()==expected;
        }
    }

    // A verification applies to one pack on one volume. In particular, an old
    // primary marker says nothing about pre-existing files on an SD card.
    private long verified(File mark, String packId, String paths) {
        try(DataInputStream in=new DataInputStream(new FileInputStream(mark))){
            String saved=in.readUTF();
            // 1.2.7 included the launcher version even for identical content.
            if(in.read()==-1 && (saved.equals(packId+paths) || saved.equals(packId+"\n1.2.7"+paths)))
                return mark.lastModified();
        } catch(IOException ignored) { /* first launch or interrupted verification */ }
        return 0;
    }

    private static boolean listed(File root) throws IOException {
        String[] art=direct(new File(root,"card_art")).list();
        String[] audio=direct(new File(root,"card_audio")).list();
        if(art==null || audio==null)return false;
        HashSet<String> present=new HashSet<>();
        for(String name:art)present.add("card_art/"+name);
        for(String name:audio)present.add("card_audio/"+name);
        return present.containsAll(Arrays.asList(BuildConfig.CARD_ENTRIES.split("\n")));
    }

    // Return the number of entries restored, or -1 if the Activity was destroyed.
    // AUDIT only reads game files. A mismatch schedules repair on the next launch.
    int install(InputStream pack, File obb, File root, File privateDir, String packId,
                Mode mode, Listener listener) throws IOException {
        complete=null;
        cards.clear();
        root=direct(root);
        obb=direct(obb);
        File mark=new File(privateDir,"content-21-r3");
        String paths="\n"+root.getAbsolutePath()+"\n"+obb.getAbsolutePath();
        boolean migrating=mode==Mode.MIGRATE;
        long verified=migrating?0:verified(mark,packId,paths);
        if(mode==Mode.UPGRADE && !mark.exists() && R2_PACK.equals(packId))
            verified=new File(privateDir,"content-21-r2").lastModified();
        if(mode==Mode.AUDIT && verified==0)return -1;
        int restored=0;
        long pos=4;
        File lastParent=null;
        // Only buffer the headers. On repeat launches skip() can seek over
        // intact files in the stored asset without streaming the entire pack.
        DataInputStream in=new DataInputStream(new BufferedInputStream(pack,512));
        int count=in.readInt();
        if(count!=FILES)throw new IOException("Unexpected number of files.");
        for(int n=0;n<count;n++){
            if(listener.cancelled())return -1;
            String name=in.readUTF();
            int size=in.readInt(), expected=in.readInt();
            pos+=10+name.length();
            if(size<=0 || pos+size>PACK || name.contains("..") || name.contains("\\") ||
                (n==0 ? !name.equals(MAIN) : !(name.startsWith("card_art/") || name.startsWith("card_audio/"))))
                throw new IOException("Invalid content entry.");
            File dest=new File(n==0?obb:root,name);
            File parent=dest.getParentFile();
            boolean valid;
            try {
                if(!parent.equals(lastParent))lastParent=direct(parent);
                valid=intact(dest,size,expected,verified);
            } catch(IOException problem){
                if(mode!=Mode.AUDIT)throw problem;
                // Let setup report unreadable files or unsafe paths before the next game.
                valid=false;
            }
            if(n!=0 && migrating)cards.add(new Entry(name,size,expected));
            if(valid){
                if(n==0 && mode==Mode.LAUNCH && verified>0 && listed(root)){
                    listener.reused();
                    listener.progress(PACK,n,false);
                    return 0;
                }
                if(in.skipBytes(size)!=size)throw new EOFException("Incomplete pack at "+name);
                pos+=size;
                listener.progress(pos,n,false);
                continue;
            }
            if(mode==Mode.AUDIT){
                if(listener.cancelled())return -1;
                if(!mark.delete() && mark.exists())throw new IOException("Cannot schedule library repair.");
                return 0;
            }
            direct(dest);
            if(!parent.isDirectory() && !parent.mkdirs() && !parent.isDirectory())
                throw new IOException("Cannot create "+parent.getName());
            File tmp=File.createTempFile(".dropmix-", ".part",parent);
            boolean saved=false;
            crc.reset();
            try {
                try(FileOutputStream out=new FileOutputStream(tmp)){
                    for(int left=size;left>0;){
                        if(listener.cancelled())return -1;
                        int k=Math.min(buf.length,left);
                        in.readFully(buf,0,k);
                        crc.update(buf,0,k); out.write(buf,0,k);
                        left-=k; pos+=k; listener.progress(pos,n,true);
                    }
                }
                if((int)crc.getValue()!=expected ||
                        (migrating ? !intact(tmp,size,expected,0) : tmp.length()!=size))
                    throw new IOException("Incomplete file "+name);
                replace(tmp,dest,n==0?null:new File(root.getParentFile(),"CardAssets.recovered/"+name));
                saved=true;
                restored++;
            } finally {if(!saved)tmp.delete();}
        }
        if(pos!=PACK || in.read()!=-1)throw new IOException("Unexpected data length.");
        if(listener.cancelled())return -1;
        if(mode==Mode.AUDIT)return 0;
        if(verified==0 || restored>0 || mode==Mode.UPGRADE){
            try(DataOutputStream out=new DataOutputStream(new FileOutputStream(mark))){
                out.writeUTF(packId+paths);
            }
        }
        complete=root;
        return restored;
    }

    private static void replace(File tmp, File dest, File recovery) throws IOException {
        // A card path can contain a local change or a file from a newer pack.
        // Keep the original outside Unity's cache, even on a switch back.
        if(recovery!=null && dest.isFile()){
            File parent=direct(recovery.getParentFile());
            if(!parent.isDirectory() && !parent.mkdirs() && !parent.isDirectory())
                throw new IOException("Cannot preserve "+dest.getName());
            int suffix=0;
            File old=recovery;
            while(direct(old).exists())old=new File(recovery.getPath()+"."+(++suffix));
            if(!dest.renameTo(old))throw new IOException("Cannot preserve "+dest.getName());
            if(tmp.renameTo(dest))return;
            if(!old.renameTo(dest))throw new IOException("Previous file retained at "+old);
            throw new IOException("Could not replace "+dest.getName());
        }
        if(tmp.renameTo(dest))return; // atomic OBB replacement on Android
        // Some host filesystems refuse to rename over an existing expansion.
        File old=new File(tmp.getPath()+".previous");
        if(recovery!=null || !dest.isFile() || old.exists() || !dest.renameTo(old))
            throw new IOException("Could not save "+dest.getName());
        if(!tmp.renameTo(dest)){
            if(!old.renameTo(dest))throw new IOException("Previous file retained at "+old);
            throw new IOException("Could not replace "+dest.getName());
        }
        old.delete();
    }

    // Only called AFTER the entire destination and the storage preference have
    // committed. A later launch can safely resume an interrupted cleanup.
    int removeDuplicates(File previous, Listener listener) throws IOException {
        if(complete==null)throw new IOException("Library verification incomplete.");
        if(direct(previous).equals(complete) || !previous.isDirectory())return 0;
        int removed=0, checked=0;
        byte[] other=new byte[buf.length];
        for(Entry e:cards){
            if(checked%100==0)listener.cleaning(checked);
            checked++;
            if(listener.cancelled())return -1;
            File old=new File(previous,e.name);
            if(stat.modified(old,e.size)<0)continue;
            direct(old);
            File installed=direct(new File(complete,e.name));
            if(stat.modified(installed,e.size)<0)
                throw new IOException("Card storage changed during cleanup.");
            // Preserve anything which differs, even a user file of the right size.
            if(identical(old,installed,e,other) && !listener.cancelled()){
                if(!old.delete())throw new IOException("Could not remove duplicate "+e.name);
                removed++;
            }
        }
        return removed;
    }

    private boolean identical(File old, File installed, Entry e, byte[] other) throws IOException {
        crc.reset();
        try(DataInputStream a=new DataInputStream(new FileInputStream(old));
            DataInputStream b=new DataInputStream(new FileInputStream(installed))){
            for(int left=e.size;left>0;){
                int n=Math.min(left,buf.length);
                a.readFully(buf,0,n);
                b.readFully(other,0,n);
                for(int i=0;i<n;i++)if(buf[i]!=other[i])return false;
                crc.update(buf,0,n);
                left-=n;
            }
            return a.read()==-1 && b.read()==-1 && (int)crc.getValue()==e.crc;
        }
    }
}
