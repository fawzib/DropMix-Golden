package com.hasbro.dropmix.preservation;

import java.io.*;
import java.util.zip.CRC32;

/** Install or repair the exact entries in the uncompressed, seekable APK pack. */
final class Library {
    static final String MAIN="main.21.com.hasbro.dropmix.obb";
    static final long PACK=683099705L;
    static final int FILES=9938;

    interface Listener {
        boolean cancelled();
        void progress(long bytes, int index, boolean writing);
    }

    private final byte[] buf=new byte[131072];
    private final CRC32 crc=new CRC32();

    // A fresh marker requires a CRC pass, including upgrades from the old
    // three-file check. Recheck later changes even if the length is unchanged.
    private boolean intact(File dest, int size, int expected, long verified) {
        if(dest.length()!=size)return false;
        long modified=dest.lastModified();
        if(modified>0 && modified<verified)return true;
        crc.reset();
        try(InputStream file=new FileInputStream(dest)){
            for(int n;(n=file.read(buf))!=-1;) crc.update(buf,0,n);
            return (int)crc.getValue()==expected;
        } catch(IOException e){return false;}
    }

    // Return the number of entries restored, or -1 if the Activity was destroyed.
    int install(InputStream pack, File obb, File root, File privateDir, Listener listener) throws IOException {
        File mark=new File(privateDir,"content-21-r2");
        long verified=mark.lastModified();
        int restored=0;
        long pos=4;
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
            if(size<=0 || pos+size>PACK || name.contains("..") ||
                (n==0 ? !name.equals(MAIN) : !(name.startsWith("card_art/") || name.startsWith("card_audio/"))))
                throw new IOException("Invalid content entry.");
            File dest=new File(n==0?obb:root,name);
            if(intact(dest,size,expected,verified)){
                if(in.skipBytes(size)!=size)throw new EOFException("Incomplete pack at "+name);
                pos+=size;
                listener.progress(pos,n,false);
                continue;
            }
            File parent=dest.getParentFile();
            if(!parent.isDirectory() && !parent.mkdirs() && !parent.isDirectory())
                throw new IOException("Cannot create "+parent.getName());
            File tmp=new File(parent,".dropmix-installing");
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
                if((int)crc.getValue()!=expected || tmp.length()!=size)throw new IOException("Incomplete file "+name);
                // Android's rename replaces a bad file atomically. On filesystems
                // that refuse replacement, only remove a known bad pack entry.
                if(!tmp.renameTo(dest) && (!dest.isFile() || !dest.delete() || !tmp.renameTo(dest)))
                    throw new IOException("Could not save "+name);
                saved=true;
                restored++;
            } finally {if(!saved)tmp.delete();}
        }
        if(pos!=PACK || in.read()!=-1)throw new IOException("Unexpected data length.");
        if(!mark.exists() && !mark.createNewFile())throw new IOException("Cannot record completed install.");
        if(verified!=0 && restored>0)mark.setLastModified(System.currentTimeMillis());
        return restored;
    }
}
