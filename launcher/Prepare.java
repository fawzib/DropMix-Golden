package com.hasbro.dropmix.preservation;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Log;
import android.util.TypedValue;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;
import static com.hasbro.dropmix.preservation.Library.PACK;

public final class Prepare extends Activity implements Library.Listener, CardStorage.Volumes {
    private static final String TAG="DropMixSetup";
    private static final ExecutorService QUEUE=Executors.newSingleThreadExecutor();
    private TextView title, subtitle;
    private Button retry, alternative;
    private CardStorage storage;
    private CardStorage.Plan plan;
    private ProgressBar bar;
    private boolean resumed, done, reused;
    private volatile boolean cancelled;
    private long tick, screenStarted;
    private int dp(int n) { return Math.round(n*getResources().getDisplayMetrics().density); }
    private TextView text(LinearLayout box, int sz, int color, int gap) {
        TextView t=new TextView(this);
        t.setGravity(Gravity.CENTER); t.setTextSize(TypedValue.COMPLEX_UNIT_DIP,sz); t.setTextColor(color);
        t.setPadding(0,dp(gap),0,0); box.addView(t,-1,-2); return t;
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        Golden game=(Golden)getApplication();
        // A launcher tap can reach Prepare while Unity is still alive. Never
        // change its volume, clean up files or restore player data under it.
        if(game.running()){
            finish();
            return;
        }
        storage=new CardStorage(this);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout box=new LinearLayout(this);
        box.setGravity(Gravity.CENTER); box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(0xff111027);
        box.setPadding(dp(20),dp(8),dp(20),dp(8));
        ImageView icon=new ImageView(this); icon.setImageDrawable(getApplicationInfo().loadIcon(getPackageManager()));
        box.addView(icon,dp(64),dp(64));
        title=text(box,23,0xffffffff,12);
        title.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        bar=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal){
            @Override protected void onMeasure(int w,int h){
                int width=Math.min(dp(340),MeasureSpec.getSize(w));
                super.onMeasure(MeasureSpec.makeMeasureSpec(width,MeasureSpec.EXACTLY),h);
            }
        };
        bar.setProgressTintList(ColorStateList.valueOf(0xff26eadb));
        bar.setProgressBackgroundTintList(ColorStateList.valueOf(0xff39385e));
        bar.setMax(1000);
        LinearLayout.LayoutParams dim=new LinearLayout.LayoutParams(-1,dp(12));
        dim.topMargin=dp(16); box.addView(bar,dim);
        subtitle=text(box,15,0xffe1e0fd,8);
        LinearLayout actions=new LinearLayout(this){
            @Override protected void onMeasure(int w,int h){
                setOrientation(MeasureSpec.getSize(w)<dp(330)?VERTICAL:HORIZONTAL);
                super.onMeasure(w,h);
            }
        };
        actions.setGravity(Gravity.CENTER); box.addView(actions,-1,-2);
        retry=new Button(this); retry.setText("Try again");
        retry.setTextSize(TypedValue.COMPLEX_UNIT_DIP,14);
        retry.setOnClickListener(v -> begin()); actions.addView(retry,-2,-2);
        alternative=new Button(this);
        alternative.setTextSize(TypedValue.COMPLEX_UNIT_DIP,14);
        actions.addView(alternative,-2,-2);
        TextView credit=text(box,14,0xff9feae7,16);
        credit.setText("Packaged by Fawzi");
        credit.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        ScrollView panel=new ScrollView(this);
        panel.setFillViewport(true);
        panel.addView(box,-1,-2);
        FrameLayout page=new FrameLayout(this);
        page.setBackgroundColor(0xff111027);
        FrameLayout.LayoutParams center=new FrameLayout.LayoutParams(-1,-1);
        center.bottomMargin=dp(30);
        page.addView(panel,center);
        TextView version=new TextView(this);
        version.setText(BuildConfig.RELEASE_TAG);
        version.setContentDescription("DropMix Golden "+BuildConfig.RELEASE_TAG);
        version.setTextSize(TypedValue.COMPLEX_UNIT_DIP,12);
        version.setTextColor(0xffb2bad3);
        FrameLayout.LayoutParams corner=new FrameLayout.LayoutParams(-2,-2,Gravity.BOTTOM|Gravity.RIGHT);
        corner.rightMargin=dp(16);
        corner.bottomMargin=dp(12);
        page.addView(version,corner);
        setContentView(new Golden.Viewport(page));
        screenStarted=SystemClock.uptimeMillis();
        begin();
    }
    private void begin(){
        alternative.setVisibility(View.GONE);
        plan=null;
        reused=false;
        retry.setVisibility(View.GONE); bar.setVisibility(View.VISIBLE); bar.setIndeterminate(false); bar.setProgress(0);
        title.setText("Preparing DropMix"); subtitle.setText("Checking game files…");
        QUEUE.execute(() -> {
            try {
                if(install())runOnUiThread(this::ready);
            } catch(Exception e){
                Log.e(TAG,"Setup did not finish",e);
                runOnUiThread(() -> paused(e));
            }
        });
    }
    private void paused(Exception error){
        if(cancelled)return;
        title.setText("Setup paused");
        bar.setVisibility(View.GONE);
        boolean sd=storage.wantsSD();
        subtitle.setText(error.getMessage()+"\nAllow about 600 MB for a new card library.");
        retry.setVisibility(View.VISIBLE);
        File card=sd();
        if(sd || card!=null){
            alternative.setText("Change storage");
            alternative.setOnClickListener(v -> {
                AlertDialog.Builder choice=new AlertDialog.Builder(this,android.R.style.Theme_Material_Dialog_Alert)
                    .setTitle("Where should DropMix store card content?")
                    .setMessage("Your saves stay on the device. DropMix will verify the library before removing identical copies.")
                    .setNegativeButton("Cancel",null);
                if(sd)choice.setPositiveButton("Use device storage",(d,i) -> choose(null));
                if(card!=null && (!sd || storage.differentCard(card)))
                    choice.setNeutralButton("Use this SD card",(d,i) -> choose(card));
                choice.show();
            });
            alternative.setVisibility(View.VISIBLE);
        }
    }
    private void choose(File card){
        try {
            storage.request(card);
            begin();
        } catch(IOException failure){paused(failure);}
    }
    private void ready(){
        if(cancelled || isFinishing())return;
        bar.setIndeterminate(false);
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
            try {plan.check(primary(),sd());}
            catch(IOException changed){paused(changed);return;}
            ((Golden)getApplication()).useCards(plan,reused);
            Intent i=new Intent().setClassName(this,"com.harmonixmusic.dropmix.DropmixActivity");
            i.setAction(Intent.ACTION_MAIN);
            i.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startActivity(i);
            getSharedPreferences("dropmix_setup",MODE_PRIVATE).edit().putBoolean("creditShown",true).apply();
            finish();
        }
    }
    @Override public boolean cancelled(){return cancelled;}
    @Override public void reused(){reused=true;}
    @Override public File primary(){return CardStorage.primary(this);}
    @Override public File sd(){return CardStorage.removable(this);}
    @Override public void cleaning(int checked){
        runOnUiThread(() -> {
            if(cancelled)return;
            int progress=checked*1000/(Library.FILES-1);
            subtitle.setText("Checking duplicate card files  ·  "+(progress/10)+"%");
            bar.setProgress(progress);
        });
    }
    @Override public void cleaned(int count){Log.i(TAG,"Removed "+count+" verified duplicates");}
    @Override public void cleanupFailed(Exception error){Log.w(TAG,"Deferred duplicate cleanup",error);}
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
    private boolean install() throws IOException {
        long start=SystemClock.elapsedRealtime();
        plan=storage.plan(primary(),sd());
        File obb=getObbDir();
        if(obb==null)throw new IOException("Device storage is unavailable.");
        try(InputStream pack=getAssets().open("dropmix.pack",android.content.res.AssetManager.ACCESS_RANDOM)){
            int restored=storage.install(plan,this,pack,obb,getNoBackupFilesDir(),this);
            if(restored<0)return false;
            ((Golden) getApplication()).restorePending();
            String result=reused?"Reused verified library":"Checked "+Library.FILES+" files, restored "+restored+" from the APK";
            Log.i(TAG,result+" in "+(SystemClock.elapsedRealtime()-start)+" ms");
            return true;
        }
    }

    // Serialize with setup so an old check cannot invalidate a later install.
    static void audit(Golden game, CardStorage.Plan plan){
        QUEUE.execute(() -> {
            if(!game.usingCards(plan))return;
            android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_BACKGROUND);
            try(InputStream pack=game.getAssets().open("dropmix.pack",android.content.res.AssetManager.ACCESS_RANDOM)){
                File obb=game.getObbDir();
                if(obb==null)return;
                plan.check(CardStorage.primary(game),CardStorage.removable(game));
                new Library(CardStorage::modified).install(pack,obb,plan.root,game.getNoBackupFilesDir(),
                        BuildConfig.PACK_HASH,Library.Mode.AUDIT,new Library.Listener(){
                    public boolean cancelled(){return !game.usingCards(plan);}
                    public void progress(long pos,int index,boolean writing){}
                });
            } catch(IOException | SecurityException failure){
                Log.w(TAG,"Deferred background library check",failure);
            } finally {
                android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_DEFAULT);
            }
        });
    }
}
