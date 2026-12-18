package rev8;

import java.io.*;
import java.util.*;
import soot.*;
import soot.jimple.*;

/** New platform callback-only classes. Two explicit registration orders are X and XY. */
public final class Fixture {
    static SootClass cls(String name,SootClass parent){
        SootClass c = new SootClass(name,Modifier.PUBLIC);
        Scene.v().addClass(c);
        if (parent!=null) c.setSuperclass(parent);
        return c;
    }
    static SootClass component(String role,SootClass parent,String... methods){
        SootClass c=cls("newholdout."+role,parent);
        c.setApplicationClass();
        c.addMethod(new SootMethod("<init>",Collections.<Type>emptyList(),VoidType.v(),Modifier.PUBLIC));
        for (String name:methods) {
            List<Type> args = new ArrayList<>();
            if (name.equals("onActivityCreated")) args.add(RefType.v("android.os.Bundle"));
            c.addMethod(new SootMethod(name,args,VoidType.v(),Modifier.PUBLIC));
        }
        return c;
    }
    static void export(File path,Gen8.Result result) throws Exception {
        Body body=result.dmm.getActiveBody();
        body.validate();
        List<Unit> units=new ArrayList<>(body.getUnits());
        try (PrintWriter w=new PrintWriter(path,"UTF-8")){
            w.println("pc\ttarget\tcallback\tjimple");
            for(int i=0;i<units.size();i++){
                Stmt s=(Stmt)units.get(i);
                String e="-";
                if(s.containsInvokeExpr()){
                    SootMethodRef m=s.getInvokeExpr().getMethodRef();
                    e=m.declaringClass().getShortName()+"."+m.name();
                }
                int target=s instanceof IfStmt ? units.indexOf(((IfStmt)s).getTarget()):
                           s instanceof GotoStmt ? units.indexOf(((GotoStmt)s).getTarget()):-1;
                w.println(i+"\t"+target+"\t"+e+"\t"+s);
            }
        }
    }
    public static void main(String[] args) throws Exception {
        System.setProperty("pdmm.runtimeApi","30");
        System.setProperty("pdmm.targetSdk","29");
        SootClass obj=cls("java.lang.Object",null);
        SootClass ctx=cls("android.content.Context",obj);
        SootClass hostBase=cls("android.app.Activity",ctx);
        SootClass fragBase=cls("android.app.Fragment",obj);
        cls("android.os.Bundle",obj);
        SootClass host=component("A",hostBase,"onPostResume","onPause");
        String[] methods={"onActivityCreated","onStart","onResume","onPause","onStop","onDestroy"};
        SootClass x=component("X",fragBase,methods);
        SootClass y=component("Y",fragBase,methods);
        for (String roles : new String[]{"X","XY"}) {
            FragmentHosts.Info info = new FragmentHosts.Info();
            info.fragments.add(x);
            if (roles.equals("XY")) info.fragments.add(y);
            for (String mode : new String[]{"off","on"}) {
                System.setProperty("pdmm.dynamicPlacement",Boolean.toString(mode.equals("on")));
                Gen8.Result result=Gen8.activity(host,info,Gen8.Lifecycle.HSM,Gen8.Params.RULES);
                export(new File(args[0],roles+"_"+mode+".tsv"),result);
            }
        }
    }
}
