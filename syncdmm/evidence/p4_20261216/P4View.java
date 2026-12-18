import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import rev.fd.FragmentPhaseCreator;
import soot.*;
import soot.options.Options;

/** Print just p4's two View callbacks and their generated VIEW phase. */
public class P4View {
    static final String APK = "c91cf2bc0b7fcc75c14b35b69dd74d186d669c87c05d49139d9e3c4831124b1f";
    static void emit(String name,SootMethod m) throws Exception {
        String s = m.retrieveActiveBody().toString().replace("\r\n","\n");
        Files.writeString(Path.of(name+".jimple"),s);
    }
    // Isolate the stock lifecycle block. Supply only a synthetic constructor
    // prologue and a return. The inherited code selects the callback arguments.
    static final class NativeBlock extends soot.jimple.infoflow.android.entryPointCreators.components.FragmentEntryPointCreator {
        NativeBlock(SootClass f) { super(f,null,null,null,null,null); setCallbacks(Collections.emptySet()); }
        @Override protected SootMethod createDummyMainInternal() {
            soot.jimple.Jimple j = soot.jimple.Jimple.v();
            thisLocal = generator.generateLocal(component.getType());
            localVarsForClasses.put(component, thisLocal);
            body.getUnits().add(j.newAssignStmt(thisLocal, j.newNewExpr(component.getType())));
            body.getUnits().add(j.newInvokeStmt(j.newSpecialInvokeExpr(thisLocal,
                    component.getMethod("void <init>()").makeRef())));
            generateComponentLifecycle();
            body.getUnits().add(j.newReturnStmt(thisLocal));
            return mainMethod;
        }
    }
    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        Path apk = root.resolve("fragbench/apkx/p4.apk");
        String digest = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(apk)));
        if (!digest.equals(APK)) throw new IllegalArgumentException("Only the archived synthetic p4 fixture is accepted");
        Options o=Options.v();
        o.set_src_prec(Options.src_prec_apk);
        o.set_process_dir(Collections.singletonList(apk.toString()));
        o.set_allow_phantom_refs(true);
        o.set_force_android_jar(root.resolve("platforms/android-29/android.jar").toString());
        o.set_output_format(Options.output_format_none);
        Scene.v().loadNecessaryClasses();
        SootClass f=Scene.v().getSootClass("fbx.p4.F"), a=Scene.v().getSootClass("fbx.p4.MainActivity");
        if (f.isPhantom() || a.isPhantom()) throw new IllegalStateException("missing p4 fixture");
        for(String name:new String[]{"onCreateView","onViewCreated"}) emit(name,f.getMethodByName(name));
        System.setProperty("pdmm.restore","0");
        SootMethod stock = new NativeBlock(f).createDummyMain();
        stock.getActiveBody().validate();
        emit("native_block",stock);
        for(String config:new String[]{"hsm","hsm_tx","hsm_tx_alias","hsm_tx_alias_mand"}) {
            System.setProperty("pdmm.lifecycle","hsm");
            System.setProperty("pdmm.txsite",config.contains("tx")?"1":"0");
            System.setProperty("pdmm.alias",config.contains("alias")?"1":"0");
            System.setProperty("pdmm.phases",config.endsWith("mand")?"mandatory":"optional");
            FragmentPhaseCreator generator=new FragmentPhaseCreator(f,a,null,null,null,null,null,FragmentPhaseCreator.Phase.VIEW);
            SootMethod phase=generator.createDummyMain();
            phase.getActiveBody().validate();
            emit(config,phase);
        }
    }
}
