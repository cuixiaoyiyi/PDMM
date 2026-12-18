package rev8;

import java.io.*;
import java.util.*;
import soot.*;
import soot.jimple.*;

/** Export only synthetic callback graphs, with no Android application input. */
public final class ScheduleFixture {
    static SootClass cls(String name, SootClass parent) {
        SootClass c = new SootClass(name, Modifier.PUBLIC);
        Scene.v().addClass(c);
        if (parent != null) c.setSuperclass(parent);
        return c;
    }

    static SootClass component(String name, SootClass base, String... names) {
        SootClass c = cls("fixture." + name, base);
        c.setApplicationClass();
        c.addMethod(new SootMethod("<init>", Collections.<Type>emptyList(), VoidType.v(), Modifier.PUBLIC));
        for (String n : names) {
            boolean withBundle = n.equals("onCreate") || n.equals("onPostCreate") ||
                    n.equals("onRestoreInstanceState") || n.equals("onSaveInstanceState");
            List<Type> args = withBundle ? Collections.<Type>singletonList(RefType.v("android.os.Bundle"))
                                          : Collections.<Type>emptyList();
            c.addMethod(new SootMethod(n, args, VoidType.v(), Modifier.PUBLIC));
        }
        return c;
    }

    static void export(File out, String name, Gen8.Result result, boolean check) throws Exception {
        Body body = result.dmm.getActiveBody();
        if (check) body.validate();
        List<Unit> nodes = new ArrayList<Unit>(body.getUnits());
        try (PrintWriter w = new PrintWriter(new File(out, name + ".tsv"), "UTF-8")) {
            w.println("pc\ttarget\tcallback\tjimple");
            for (int i = 0; i < nodes.size(); i++) {
                Stmt s = (Stmt)nodes.get(i);
                String event = "-";
                if (s.containsInvokeExpr()) {
                    SootMethodRef m = s.getInvokeExpr().getMethodRef();
                    String owner = m.declaringClass().getName();
                    if (owner.startsWith("fixture."))
                        event = owner.substring("fixture.".length()) + "." + m.name();
                }
                int target = s instanceof IfStmt ? nodes.indexOf(((IfStmt)s).getTarget()) :
                        s instanceof GotoStmt ? nodes.indexOf(((GotoStmt)s).getTarget()) : -1;
                w.println(i + "\t" + target + "\t" + event + "\t" + s);
            }
        }
    }

    static void setLevels(int runtime, int target) {
        System.setProperty("pdmm.runtimeApi", Integer.toString(runtime));
        System.setProperty("pdmm.targetSdk", Integer.toString(target));
    }

    public static void main(String[] args) throws Exception {
        File out = new File(args[0]);
        out.mkdirs();
        boolean check = !args[1].equals("original");
        SootClass object = cls("java.lang.Object", null);
        SootClass ctx = cls("android.content.Context", object);
        cls("android.os.Bundle", object);
        SootClass a = component("A", cls("android.app.Activity", ctx), "onCreate", "onStart",
                "onRestoreInstanceState", "onPostCreate", "onResume", "onPostResume", "onPause",
                "onSaveInstanceState", "onStop", "onRestart", "onDestroy");
        SootClass f = component("F", cls("android.app.Fragment", object), "onCreate", "onStart",
                "onResume", "onPause", "onSaveInstanceState", "onStop", "onDestroyView", "onDestroy", "onDetach");
        SootClass s = component("S", cls("android.app.Service", ctx), "onCreate", "onDestroy");
        FragmentHosts.Info empty = new FragmentHosts.Info();
        FragmentHosts.Info one = new FragmentHosts.Info();
        one.fragments.add(f);
        one.onCreateOnly.add(f);
        Gen8.Params mode = Gen8.Params.PERARG;
        if (!check) {
            export(out, "original", Gen8.activity(a, empty, Gen8.Lifecycle.HSM, mode), false);
            return;
        }
        for (int[] pair : new int[][] {{29,29}, {29,28}, {29,27}, {29,11}, {29,10}, {27,29}, {28,28},
                                       {29,0}, {0,27}, {0,29}, {27,0}, {0,0}, {10,29}}) {
            setLevels(pair[0], pair[1]);
            String name = "api" + pair[0] + "_t" + pair[1];
            export(out, name, Gen8.activity(a, empty, Gen8.Lifecycle.HSM, mode), true);
            if (pair[0] == 29 && (pair[1] == 29 || pair[1] == 27))
                export(out, name + "_host", Gen8.activity(a, one, Gen8.Lifecycle.HSM, mode), true);
        }
        setLevels(29,29);
        export(out, "service", Gen8.service(s, mode), true);
        export(out, "fragment", Gen8.fragment(f, mode), true);
        for (String prop : new String[] {"pdmm.runtimeApi", "pdmm.targetSdk"}) {
            for (String invalid : new String[] {"-1", "29x", ""}) {
                setLevels(29,29);
                System.setProperty(prop, invalid);
                try {
                    Gen8.activity(a, empty, Gen8.Lifecycle.HSM, mode);
                    throw new AssertionError("accepted " + prop + "=" + invalid);
                } catch (IllegalArgumentException expected) {
                    if (!expected.getMessage().contains(prop)) throw expected;
                }
            }
        }
        System.clearProperty("pdmm.runtimeApi");
        System.clearProperty("pdmm.targetSdk");
        export(out, "missing", Gen8.activity(a, empty, Gen8.Lifecycle.HSM, mode), true);
    }
}
