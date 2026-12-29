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
import static com.hasbro.dropmix.preservation.Library.PACK;

public final class Prepare extends Activity implements Library.Listener {
    private static final String TAG="DropMixSetup";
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
        TextView version=new TextView(this);
        version.setText(BuildConfig.RELEASE_TAG);
        version.setContentDescription("DropMix Golden "+BuildConfig.RELEASE_TAG);
        version.setTextSize(12);
        version.setTextColor(0xffb2bad3);
        FrameLayout.LayoutParams corner=new FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM|Gravity.RIGHT);
        corner.rightMargin=dp(16);
        corner.bottomMargin=dp(12);
        addContentView(version,corner);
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
    @Override public boolean cancelled(){return cancelled;}
    @Override public void progress(final long pos, final int n, final boolean writing){
        long now=SystemClock.uptimeMillis();
        if(now-tick<150 && pos<PACK)return;
        tick=now;
        runOnUiThread(() -> {
            if(cancelled)return;
            bar.setProgress((int)(pos*1000/PACK));
            subtitle.setText((!writing?"Checking game files":n==0?"Unpacking game data":"Unpacking card art and audio")+"  ·  "+(pos*100/PACK)+"%");
        });
    }
    private void install() throws IOException {
        File ext=getExternalFilesDir(null), obb=getObbDir();
        if (ext==null || obb==null)throw new IOException("Device storage is unavailable.");
        File root=new File(ext,"CardAssets");
        try(InputStream pack=getAssets().open("dropmix.pack",android.content.res.AssetManager.ACCESS_RANDOM)){
            int restored=new Library().install(pack,obb,root,getNoBackupFilesDir(),this);
            if(restored<0)return;
            ((Golden) getApplication()).restorePending();
            Log.i(TAG,"Checked "+Library.FILES+" files, restored "+restored+" from the APK");
        }
    }
}
