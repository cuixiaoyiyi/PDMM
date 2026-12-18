package study.dec16;
import android.app.*;
import android.content.Context;
import android.os.*;
import android.util.Log;
import java.util.IdentityHashMap;

public final class Probe extends Activity {
    static final String TAG="DmmFresh16";
    static final IdentityHashMap<Object,Integer> ids = new IdentityHashMap<>();
    String id;
    static String current;
    static void event(String role, Object self, String method) {
        if (!ids.containsKey(self)) ids.put(self,ids.size()+1);
        Log.i(TAG,current+" "+role+" "+ids.get(self)+" "+method);
    }
    public static class Part extends Fragment {
        String role(){return this instanceof X?"X":"Y";}
        public void onActivityCreated(Bundle state){event(role(),this,"onActivityCreated");super.onActivityCreated(state);}
        public void onStart(){event(role(),this,"onStart");super.onStart();}
        public void onResume(){event(role(),this,"onResume");super.onResume();}
        public void onPause(){event(role(),this,"onPause");super.onPause();}
        public void onStop(){event(role(),this,"onStop");super.onStop();}
        public void onDestroy(){event(role(),this,"onDestroy");super.onDestroy();}
    }
    public static final class X extends Part {}
    public static final class Y extends Part {}
    boolean scheduled;
    void dispatch(boolean initial) {
        for(int i=2;i<4;i++){
            String role=id.substring(i,i+1);
            boolean x=role.equals("X");
            char action=id.charAt(x?0:1);
            FragmentManager fm=getFragmentManager();
            if(initial?(action=='1'||action=='3'):(action=='2'||action=='4')){
                Fragment child=x?new X():new Y();
                fm.beginTransaction().add(child,role).commitNow();
            }
            if(!initial&&(action=='3'||action=='4')){
                Fragment old=fm.findFragmentByTag(role);
                if(old==null)throw new IllegalStateException(role);
                fm.beginTransaction().remove(old).commitNow();
            }
        }
    }
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        id=getIntent().getStringExtra("case");
        if(id==null || !id.matches("[0-4][0-4](XY|YX)")){finish();return;}
        current=id;
        ids.clear();
        event("A",this,"begin");
        dispatch(true);
    }
    protected void onPostResume(){
        event("A",this,"onPostResume");super.onPostResume();
        event("A",this,"afterResume");
        if(!scheduled) {
            scheduled=true;
            new Handler(Looper.getMainLooper()).postDelayed(new Runnable(){
                public void run(){dispatch(false);event("A",Probe.this,"applied"); finish();}
            },200);
        }
    }
    protected void onPause(){event("A",this,"onPause");super.onPause();event("A",this,"afterPause");}
    protected void onDestroy(){super.onDestroy();event("A",this,"end");}
}
