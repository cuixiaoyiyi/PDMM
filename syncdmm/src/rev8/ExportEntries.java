package rev8;

import java.io.*;
import java.util.*;
import rev.common.ActivityOrder;
import rev.common.Kinds;
import soot.*;
import soot.jimple.*;

/** Export generated statements only. Never invoke the generated method or an APK method. */
public final class ExportEntries {
    public static void main(String[] args) throws Exception {
        if (!Boolean.getBoolean("pdmm.dynamicPlacement") || ActivityOrder.configured().length != 1)
            throw new IllegalArgumentException("expected dynamicPlacement and a single configured order");
        SootSetup.load(args[0], args[1]);
        List<SootClass> classes = new ArrayList<SootClass>(Scene.v().getApplicationClasses());
        classes.sort(Comparator.comparing(SootClass::getName));
        Map<SootClass,FragmentHosts.Info> hosts = new LinkedHashMap<>();
        Set<SootClass> hosted = new LinkedHashSet<>();
        for (SootClass c : classes) {
            if (c.isPhantom() || c.isAbstract() || !Kinds.isActivity(c)) continue;
            FragmentHosts.Info h = FragmentHosts.scan(c);
            hosts.put(c,h);
            hosted.addAll(h.fragments);
        }
        int total = 0, failed = 0;
        try (PrintWriter out = new PrintWriter("units.tsv", "UTF-8")) {
            out.println("ORDER\t" + ActivityOrder.configured()[0]);
            for (SootClass c : classes) {
                String kind = Kinds.kindOf(c);
                if ("CB".equals(kind) || "APP".equals(kind) || c.isPhantom() || c.isAbstract()) continue;
                if ("FRAG".equals(kind) && hosted.contains(c)) {
                    out.println("SPLICED\t" + c.getName());
                    continue;
                }
                Gen8.Result entry;
                Gen8.Params p = Gen8.Params.RULES;
                switch(kind) {
                    case "ACT": entry = Gen8.activity(c,hosts.get(c),Gen8.Lifecycle.HSM,p); break;
                    case "FRAG": entry = Gen8.fragment(c,p); break;
                    case "SRV": entry = Gen8.service(c,p); break;
                    case "RCV": entry = Gen8.receiver(c,p); break;
                    case "PRV": entry = Gen8.provider(c,p); break;
                    default: throw new IllegalArgumentException(kind);
                }
                Body body = entry.dmm.getActiveBody();
                String validation = "OK";
                try { body.validate(); }
                catch(RuntimeException ex) {
                    validation = ex.getClass().getName();
                    System.err.println("VALIDATION " + c.getName() + ": " + ex.toString());
                    failed++;
                }
                out.println("ENTRY\t" + c.getName() + "\t" + kind + "\t" + validation + "\t" + entry.formals);
                Map<Unit,Integer> positions = new IdentityHashMap<>();
                for (Unit u : body.getUnits()) positions.put(u, positions.size());
                for (Unit u : body.getUnits()) {
                    String text;
                    int target = -1;
                    if (u instanceof IfStmt) {
                        IfStmt branch = (IfStmt) u;
                        text = "if " + branch.getCondition();
                        target = positions.get(branch.getTarget());
                    } else if (u instanceof GotoStmt) {
                        text = "goto";
                        target = positions.get(((GotoStmt) u).getTarget());
                    } else {
                        if (u.branches()) throw new IllegalArgumentException(u.toString());
                        text = u.toString();
                    }
                    if(text.contains("\t") || text.contains("\n")) throw new IllegalArgumentException("multiline");
                    out.println(positions.get(u) + "\t" + target + "\t" + text);
                }
                total++;
            }
            out.println("DONE\t" + total + "\t" + failed);
            if (out.checkError()) throw new IOException("write failed");
        }
        System.out.println("generated=" + total + " validationFailed=" + failed);
    }
}
