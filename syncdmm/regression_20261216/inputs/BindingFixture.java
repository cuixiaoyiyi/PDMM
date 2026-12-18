package rev8;

import java.io.*;
import java.util.*;
import soot.*;
import soot.jimple.*;

/** Exercise synthetic Jimple only. No Android code is executed. */
public final class BindingFixture {
    static void check(boolean ok, String reason) {
        if (!ok) throw new AssertionError(reason);
    }
    static SootClass cls(String name, SootClass parent) {
        SootClass c = new SootClass(name, Modifier.PUBLIC);
        Scene.v().addClass(c);
        if (parent != null) c.setSuperclass(parent);
        if (name.startsWith("test.")) c.setApplicationClass();
        return c;
    }
    static void method(SootClass c, String name, String... args) {
        List<Type> types = new ArrayList<Type>();
        for (String s : args) types.add(RefType.v(s));
        Type result = name.equals("onCreateView") ? RefType.v("android.view.View") : VoidType.v();
        c.addMethod(new SootMethod(name, types, result, Modifier.PUBLIC));
    }
    static SootClass activity, fragment, noProducer, androidx;
    static String B = "android.os.Bundle", V = "android.view.View";
    static SootClass frag(String name,SootClass base,boolean producer) {
        SootClass f = cls("test."+name,base);
        for (String n : new String[]{"<init>","onStart","onResume","onPause","onStop","onDestroyView","onDestroy","onDetach"})
            method(f,n);
        for (String n : new String[]{"onCreate","onActivityCreated","onViewStateRestored","onSaveInstanceState"})
            method(f,n,B);
        method(f,"onAttach","android.app.Activity");
        method(f,"onAttach","android.content.Context");
        if (producer) method(f,"onCreateView","android.view.LayoutInflater","android.view.ViewGroup",B);
        method(f,"onViewCreated",V,B);
        return f;
    }
    static void setup() {
        SootClass object = cls("java.lang.Object",null);
        SootClass ctx = cls("android.content.Context",object);
        method(cls(B,object),"<init>");
        cls("android.view.LayoutInflater",object);
        cls("android.view.ViewGroup",cls(V,object));
        activity = cls("test.A",cls("android.app.Activity",ctx));
        for (String n : new String[]{"<init>","onStart","onResume","onRestart","onPause","onStop","onDestroy"})
            method(activity,n);
        for (String n : new String[]{"onCreate","onRestoreInstanceState","onPostCreate","onSaveInstanceState"})
            method(activity,n,B);
        method(activity,"onAttachFragment","android.app.Fragment");
        SootClass base = cls("android.app.Fragment",object);
        fragment = frag("F",base,true);
        noProducer = frag("UnknownView",base,false);
        androidx = frag("X",cls("androidx.fragment.app.Fragment",object),true);
        System.setProperty("pdmm.runtimeApi","29");
        System.setProperty("pdmm.targetSdk","29");
    }

    static Gen8.Result host(boolean dynamic, SootClass... fs) {
        FragmentHosts.Info info = new FragmentHosts.Info();
        info.fragments.addAll(Arrays.asList(fs));
        if (!dynamic) info.onCreateOnly.addAll(info.fragments);
        return Gen8.activity(activity,info,Gen8.Lifecycle.HSM,Gen8.Params.RULES);
    }
    static Body body(Gen8.Result result, File out, String name, boolean revised) throws Exception {
        Body b = result.dmm.getActiveBody();
        if (revised) b.validate();
        try (PrintWriter w = new PrintWriter(new File(out,name+".jimple"),"UTF-8")) {
            w.print(b.toString().replace("\r\n","\n"));
        }
        return b;
    }
    static final class Call {
        String owner, name;
        Object receiver, result;
        List<Object> args = new ArrayList<Object>();
        Object arg(int i) { return args.get(i); }
    }
    // A small evaluator for the assignment and branch subset emitted here.
    // Reference identities are distinct synthetic tokens. Data in callbacks
    // is opaque, with the sole modeled return value of onCreateView.
    static final class Run {
        final Body body;
        final Map<Value,Object> env = new IdentityHashMap<Value,Object>();
        final List<Call> calls = new ArrayList<Call>();
        final Object[] controls;
        boolean nullView, nullInput;
        int entries = 5;
        Object result;
        Run(Body body, String script) {
            this.body = body;
            controls = new Object[script.length()];
            for (int i=0;i<controls.length;i++)
                controls[i] = Integer.valueOf(script.charAt(i)-'0');
        }
        List<Call> all(String name) {
            List<Call> values = new ArrayList<Call>();
            for (Call c : calls) if ((c.owner+"."+c.name).equals(name)) values.add(c);
            return values;
        }
        Call event(String name, int index) { return all(name).get(index); }
        Object value(Value v) {
            if (v instanceof Local) {
                check(env.containsKey(v),"uninitialized local "+v);
                return env.get(v);
            }
            if (v instanceof NullConstant) return null;
            if (v instanceof IntConstant) return ((IntConstant)v).value;
            if (v instanceof ParameterRef) {
                String t = v.getType().toString();
                if (t.equals("boolean[]")) return controls;
                if (t.equals(B+"[]")) {
                    Object[] array = new Object[entries];
                    for (int i=0; i<entries; i++) array[i] = i == 1 ? null : new Object();
                    return array;
                }
                if (t.equals(B) && nullInput) return null;
                return new Object();
            }
            if (v instanceof NewExpr) return new Object();
            if (v instanceof ArrayRef) {
                ArrayRef ref = (ArrayRef)v;
                return ((Object[]) value(ref.getBase()))[(Integer)value(ref.getIndex())];
            }
            if (v instanceof LengthExpr) return ((Object[])value(((LengthExpr)v).getOp())).length;
            if (v instanceof BinopExpr) {
                BinopExpr b = (BinopExpr)v;
                Object x=value(b.getOp1()), y=value(b.getOp2());
                if (v instanceof AddExpr) return (Integer)x + (Integer)y;
                if (v instanceof EqExpr) return Objects.equals(x,y);
                if (v instanceof GeExpr) return (Integer)x >= (Integer)y;
            }
            if (v instanceof InstanceInvokeExpr) {
                InstanceInvokeExpr i = (InstanceInvokeExpr)v;
                Call c = new Call();
                c.owner = i.getMethodRef().declaringClass().getShortName();
                c.name = i.getMethodRef().name();
                c.receiver = value(i.getBase());
                check(c.receiver != null,"null dispatch "+i);
                for (Value a:i.getArgs()) c.args.add(value(a));
                if (c.name.equals("onCreateView") && !nullView) c.result = new Object();
                calls.add(c);
                return c.result;
            }
            throw new IllegalStateException("unhandled expression "+v);
        }
        Run execute() {
            Unit u = body.getUnits().getFirst();
            for (int n=0;n<2000;n++) {
                if (u instanceof DefinitionStmt) {
                    DefinitionStmt d = (DefinitionStmt)u;
                    env.put(d.getLeftOp(), value(d.getRightOp()));
                } else if (u instanceof IfStmt) {
                    IfStmt i = (IfStmt)u;
                    if ((Boolean)value(i.getCondition())) { u = i.getTarget(); continue; }
                } else if (u instanceof GotoStmt) {
                    u = ((GotoStmt)u).getTarget(); continue;
                } else if (u instanceof InvokeStmt) {
                    value(((InvokeStmt)u).getInvokeExpr());
                } else if (u instanceof ReturnStmt) {
                    result = value(((ReturnStmt)u).getOp());
                    return this;
                } else check(u instanceof NopStmt,"unsupported statement "+u);
                u = body.getUnits().getSuccOf(u);
            }
            throw new AssertionError("script did not terminate");
        }
    }
    static void legacy(File out) throws Exception {
        Body b=body(host(true,fragment),out,"historical",false);
        Value incoming=null, saved=null;
        List<Value> fReceivers=new ArrayList<Value>(), fStates=new ArrayList<Value>();
        for (Unit u:b.getUnits()) {
            Stmt s = (Stmt)u;
            if (!s.containsInvokeExpr()) continue;
            InstanceInvokeExpr expr=(InstanceInvokeExpr)s.getInvokeExpr();
            String key=expr.getMethodRef().declaringClass().getShortName()+"."+expr.getMethodRef().name();
            if (key.equals("A.onCreate")) incoming=expr.getArg(0);
            if (key.equals("A.onSaveInstanceState")) saved=expr.getArg(0);
            if (key.equals("F.onCreate")) {fReceivers.add(expr.getBase()); fStates.add(expr.getArg(0));}
        }
        check(incoming!=null && incoming==saved,"expected historical A alias");
        check(fStates.size()==2 && fStates.get(0)==fStates.get(1),"expected historical F alias");
        check(fReceivers.get(0)==fReceivers.get(1),"expected historical overwritten F local");
        System.out.println("REPRODUCED historical input/save alias, class-state alias and receiver overwrite");
    }
    static void runtime(Body a, Body dynamic, File out) throws Exception {
        Run r = new Run(a,"1101100"+"1101101").execute();
        check(r.result!=null && r.all("A.onCreate").size()==2,"recreation");
        for (int i=0;i<2;i++) {
            Object input=r.event("A.onCreate",i).arg(0);
            check(input==r.event("A.onPostCreate",i).arg(0) &&
                  input==r.event("A.onRestoreInstanceState",i).arg(0),"A epoch state");
            check(input!=r.event("A.onSaveInstanceState",i).arg(0),"A separate save");
        }
        check(r.event("A.onCreate",0).receiver != r.event("A.onCreate",1).receiver,"new A");
        check(r.event("A.onSaveInstanceState",0).arg(0)==r.event("A.onCreate",1).arg(0),"A handoff");
        System.out.println("PASS two A epochs, restore/post inputs, fresh save and recreation handoff");
        for (int save=0; save<=1; save++) {
            r=new Run(a,"110111"+"01"+save+"00"+"1101101").execute();
            check(r.result!=null && r.all("A.onRestart").size()==1 && r.all("A.onCreate").size()==2,"restart");
            Object second=r.event("A.onCreate",1).arg(0);
            check(second!=r.event("A.onSaveInstanceState",0).arg(0),"stale A output");
            check(save==0 ? second==null : second==r.event("A.onSaveInstanceState",1).arg(0),"restart save choice");
            check(r.all("A.onRestoreInstanceState").size()==1+save,"restore null");
        }
        System.out.println("PASS restart followed by skipped save or second fresh save");
        r=new Run(dynamic,"11110111101").execute();
        check(r.result!=null && r.all("F.onCreate").size()==2,"two F receivers");
        Object outer=r.event("F.onCreate",0).receiver, nested=r.event("F.onCreate",1).receiver;
        check(outer!=nested && r.event("F.onDestroy",0).receiver==nested &&
              r.event("F.onDestroy",1).receiver==outer && r.event("F.onPause",1).receiver==outer,
              "receiver overwritten or re-used after destruction");
        check(r.event("F.onCreate",0).arg(0)!=r.event("F.onCreate",1).arg(0),"F scoped inputs");
        for (int i=0;i<2;i++) {
            Call c=r.event("F.onCreate",i), produced=r.event("F.onCreateView",i), view=r.event("F.onViewCreated",i);
            check(r.event("A.onAttachFragment",i).arg(0)==c.receiver,"attachment notification");
            for (int j=0;j<2;j++) check(r.event("F.onAttach",2*i+j).arg(0)==r.result,"host");
            check(c.receiver==produced.receiver && c.receiver==view.receiver &&
                    c.arg(0)==produced.arg(2) && c.arg(0)==view.arg(1) &&
                    c.arg(0)==r.event("F.onActivityCreated",i).arg(0) &&
                    c.arg(0)==r.event("F.onViewStateRestored",i).arg(0),"F epoch state");
            check(produced.result==view.arg(0),"wrong returned view");
        }
        check(r.event("F.onSaveInstanceState",0).arg(0)!=r.event("F.onCreate",0).arg(0),"F separate save");
        System.out.println("PASS nested same-class F, reciprocal host, view return and F state/save");
        r=new Run(dynamic,"10110111101").execute();
        check(r.result!=null && r.all("F.onCreate").size()==1 && r.all("F.onDestroy").size()==1,"nested-only");
        r=new Run(dynamic,"11101101"); r.nullView=true; r.execute();
        check(r.result!=null && r.all("F.onCreateView").size()==1 && r.all("F.onViewCreated").isEmpty() &&
                r.all("F.onViewStateRestored").isEmpty() && r.all("F.onDestroyView").isEmpty(),"null view");
        System.out.println("PASS independent nested guard and null-view exclusion");
        Body other=body(host(false,fragment,noProducer,androidx),out,"mixed",true);
        r=new Run(other,"1111101101").execute();
        check(r.result!=null && r.all("A.onAttachFragment").size()==2,"platform notification for incompatible receiver");
        check(r.event("UnknownView.onViewCreated",0).arg(0)!=r.event("F.onCreateView",0).result,
              "stale returned view on missing producer");
        System.out.println("PASS missing producer fallback, incompatible notification excluded");
        r=new Run(dynamic,"11110111101"); r.entries=0; r.execute();
        check(r.result==null && r.all("F.onCreate").size()==0,"exhausted data input");
        System.out.println("PASS exhausted state array terminates before dispatch");
        // Start absent. Add an outer receiver without creating a nested receiver.
        r=new Run(dynamic,"1011"+"101"+"1101").execute();
        check(r.result!=null && r.all("F.onCreate").size()==1 && r.all("F.onDestroyView").size()==1,
              "late membership placement");
        Call late=r.event("F.onCreate",0);
        check(late.receiver==r.event("F.onSaveInstanceState",0).receiver &&
              late.receiver==r.event("F.onDestroy",0).receiver &&
              r.event("F.onCreateView",0).result==r.event("F.onViewCreated",0).arg(0),"late identity");
        System.out.println("PASS late add keeps the same receiver and returned view at dispatch");
        // Start present. Remove the first receiver. Re-add on the next event visit.
        r=new Run(dynamic,"1111"+"100"+"1101"+"1101").execute();
        check(r.result!=null && r.all("F.onCreate").size()==2 && r.all("F.onDestroyView").size()==2 &&
              r.all("F.onDestroy").size()==2 && r.all("F.onSaveInstanceState").size()==1,
              "remove and add sequence");
        Call first=r.event("F.onCreate",0), second=r.event("F.onCreate",1);
        check(first.receiver!=second.receiver && first.arg(0)!=null && second.arg(0)==null &&
              r.event("F.onSaveInstanceState",0).receiver==second.receiver,"replace receiver and advance input");
        for (int i=0;i<2;i++) {
            Call created=r.event("F.onCreate",i);
            check(created.receiver==r.event("F.onDestroyView",i).receiver &&
                  created.receiver==r.event("F.onDestroy",i).receiver &&
                  created.receiver==r.event("F.onViewCreated",i).receiver &&
                  created.arg(0)==r.event("F.onViewCreated",i).arg(1) &&
                  r.event("F.onCreateView",i).result==r.event("F.onViewCreated",i).arg(0),"epoch mismatch");
        }
        check(r.event("F.onCreateView",0).result!=r.event("F.onCreateView",1).result,"stale returned view");
        System.out.println("PASS remove and re-add refreshes receiver, state input and view");
    }
    public static void main(String[] args) throws Exception {
        check(Boolean.getBoolean("pdmm.dynamicPlacement"),"dynamic switch required");
        setup();
        File out = new File(args[0]);
        out.mkdirs();
        if (args[1].equals("original")) { legacy(out); return; }
        Body a=body(host(false),out,"activity",true);
        Body dynamic=body(host(true,fragment),out,"nested",true);
        Body single=body(Gen8.fragment(fragment,Gen8.Params.RULES),out,"standalone",true);
        Run r=new Run(single,"1001");
        r.entries=2;
        r.execute();
        check(r.result==null && r.all("F.onCreate").size()==1 && r.all("F.onCreateView").size()==2,"view loop");
        check(r.event("F.onCreate",0).arg(0)!=null && r.event("F.onCreateView",1).arg(2)==null &&
                r.event("F.onViewCreated",1).arg(1)==null,"later view state");
        check(r.event("F.onCreateView",0).result != r.event("F.onCreateView",1).result &&
                r.event("F.onCreateView",1).result==r.event("F.onViewCreated",1).arg(0),"later view identity");
        check(r.event("F.onSaveInstanceState",0).arg(0)!=r.event("F.onSaveInstanceState",1).arg(0),
                "F save allocation per visit");
        System.out.println("PASS standalone repeat view consumes separate nullable input, view and save");
        if (args[1].equals("combined")) runtime(a,dynamic,out);
    }
}
