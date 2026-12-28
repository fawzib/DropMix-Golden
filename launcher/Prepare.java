package com.hasbro.dropmix.preservation;

import android.app.Activity;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Log;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;
import java.util.zip.CRC32;

public final class Prepare extends Activity {
    private static final String TAG="DropMixSetup", MARK="content-21-r1";
    private static final String MAIN="main.21.com.hasbro.dropmix.obb";
    private static final long PACK=683099705L;
    private static final ExecutorService QUEUE=Executors.newSingleThreadExecutor();
    private TextView title, subtitle;
    private Button retry;
    private ProgressBar bar;
    private boolean resumed, done;
    private volatile boolean cancelled;
    private long tick, screenStarted;
    private int dp(int n) { return Math.round(n*getResources().getDisplayMetrics().density); }
    private TextView text(LinearLayout box, int sz, int color, int gap) {
        TextView t=new TextView(this);
        t.setGravity(Gravity.CENTER); t.setTextSize(sz); t.setTextColor(color);
        t.setPadding(0,dp(gap),0,0); box.addView(t,-1,-2); return t;
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout box=new LinearLayout(this);
        box.setGravity(Gravity.CENTER); box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(0xff111027);
        box.setPadding(dp(28),dp(8),dp(28),dp(8));
        ImageView icon=new ImageView(this); icon.setImageDrawable(getApplicationInfo().loadIcon(getPackageManager()));
        box.addView(icon,dp(64),dp(64));
        title=text(box,23,0xffffffff,12);
        title.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        bar=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        bar.setProgressTintList(ColorStateList.valueOf(0xff26eadb));
        bar.setProgressBackgroundTintList(ColorStateList.valueOf(0xff39385e));
        bar.setMax(1000);
        LinearLayout.LayoutParams dim=new LinearLayout.LayoutParams(Math.min(dp(340),getResources().getDisplayMetrics().widthPixels-dp(60)),dp(12));
        dim.topMargin=dp(16); box.addView(bar,dim);
        subtitle=text(box,15,0xffe1e0fd,8);
        retry=new Button(this); retry.setText("Try again");
        retry.setOnClickListener(v -> begin()); box.addView(retry,-2,-2);
        TextView credit=text(box,14,0xff9feae7,16);
        credit.setText("Packaged by Fawzi");
        credit.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        setContentView(box);
        screenStarted=SystemClock.uptimeMillis();
        begin();
    }
    private void begin(){
        retry.setVisibility(View.GONE); bar.setVisibility(View.VISIBLE); bar.setProgress(0);
        title.setText("Preparing DropMix"); subtitle.setText("Checking game files…");
        QUEUE.execute(() -> {
            try {
                install();
                runOnUiThread(this::ready);
            } catch(Exception e){
                Log.e(TAG,"Setup did not finish",e);
                runOnUiThread(() -> {
                    if(cancelled)return;
                    title.setText("Setup paused"); bar.setVisibility(View.GONE);
                    subtitle.setText("Check that at least 800 MB is free on this device, then try again.\n"+e.getMessage());
                    retry.setVisibility(View.VISIBLE);
                });
            }
        });
    }
    private void ready(){
        if(cancelled || isFinishing())return;
        // A previous Golden install can pass the file checks before the first frame.
        android.content.SharedPreferences prefs=getSharedPreferences("dropmix_setup",MODE_PRIVATE);
        boolean seen=prefs.getBoolean("creditShown",false);
        if(!seen){
            title.setText("DropMix is ready");
            subtitle.setText("Starting the game…");
            bar.setProgress(1000);
        }
        long delay=seen?0L:Math.max(0L,2300L-(SystemClock.uptimeMillis()-screenStarted));
        if(delay==0L) { done=true; proceed(); }
        else bar.postDelayed(() -> { done=true; proceed(); },delay);
    }
    @Override public void onResume() {super.onResume(); resumed=true; proceed();}
    @Override public void onPause() {resumed=false; super.onPause();}
    @Override public void onDestroy(){cancelled=true; super.onDestroy();}
    private void proceed(){
        if(!cancelled && resumed && done && !isFinishing()){
            done=false;
            Intent i=new Intent().setClassName(this,"com.harmonixmusic.dropmix.DropmixActivity");
            i.setAction(Intent.ACTION_MAIN);
            i.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startActivity(i);
            getSharedPreferences("dropmix_setup",MODE_PRIVATE).edit().putBoolean("creditShown",true).apply();
            finish();
        }
    }
    private void progress(final long pos, final int n){
        long now=SystemClock.uptimeMillis();
        if(now-tick<150 && pos<PACK)return;
        tick=now;
        runOnUiThread(() -> {
            if(cancelled)return;
            bar.setProgress((int)(pos*1000/PACK));
            subtitle.setText((n==0?"Unpacking game data":"Unpacking card art and audio")+"  ·  "+(pos*100/PACK)+"%");
        });
    }
    private void install() throws IOException {
        File ext=getExternalFilesDir(null), obb=getObbDir();
        if (ext==null || obb==null)throw new IOException("Device storage is unavailable.");
        File root=new File(ext,"CardAssets");
        File mark=new File(getNoBackupFilesDir(),MARK);
        if(mark.exists() && new File(obb,MAIN).length()==132034776L &&
            new File(root,"card_art/24kmagic_wild").length()==151400L &&
            new File(root,"card_audio/1977_DMS.arktoc").length()==943L) {
            Log.i(TAG,"Using installed data"); return;
        }
        if(mark.exists() && !mark.delete())throw new IOException("Cannot reset the installation record.");
        byte[] buf=new byte[131072];
        CRC32 crc=new CRC32();
        long pos=4;
        try(DataInputStream in=new DataInputStream(new BufferedInputStream(
            getAssets().open("dropmix.pack",android.content.res.AssetManager.ACCESS_STREAMING),262144))){
            int count=in.readInt();
            if(count!=9938)throw new IOException("Unexpected number of files.");
            File previous=null;
            for(int n=0;n<count;n++){
                if(cancelled)return;
                String name=in.readUTF();
                int size=in.readInt(); int expected=in.readInt();
                if(name.startsWith("/") || name.contains("..") || size<=0 || (n==0 && !name.equals(MAIN)))
                    throw new IOException("Invalid content entry.");
                pos+=10+name.length();
                File dest=new File(n==0?obb:root,name);
                File parent=dest.getParentFile();
                if(!parent.equals(previous) && !parent.isDirectory() && !parent.mkdirs() && !parent.isDirectory())
                    throw new IOException("Cannot create "+parent.getName());
                previous=parent;
                File tmp=new File(parent,".dropmix-installing");
                crc.reset();
                try {
                    try(FileOutputStream out=new FileOutputStream(tmp)){
                        for(int left=size;left>0;){
                            int k=Math.min(buf.length,left);
                            in.readFully(buf,0,k);
                            crc.update(buf,0,k); out.write(buf,0,k);
                            left-=k; pos+=k; progress(pos,n);
                        }
                    }
                    if((int)crc.getValue()!=expected || tmp.length()!=size)throw new IOException("Incomplete file "+name);
                    if(!tmp.renameTo(dest))throw new IOException("Could not save "+name);
                } catch(IOException error){tmp.delete();throw error;}
            }
            if(pos!=PACK || in.read()!=-1)throw new IOException("Unexpected data length.");
            if(!mark.createNewFile())throw new IOException("Cannot record completed install.");
            Log.i(TAG,"Verified "+count+" files and "+pos+" input bytes");
        }
    }
}
