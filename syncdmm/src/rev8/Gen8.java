package rev8;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import cn.ac.ios.dmmpp.gen.IInstrumentation;
import rev.common.ActivityOrder;
import rev.common.Kinds;
import soot.IntType;
import soot.ArrayType;
import soot.BooleanType;
import soot.Local;
import soot.Modifier;
import soot.RefType;
import soot.Scene;
import soot.SootClass;
import soot.SootMethod;
import soot.Type;
import soot.Value;
import soot.VoidType;
import soot.jimple.AssignStmt;
import soot.jimple.IntConstant;
import soot.jimple.InvokeExpr;
import soot.jimple.Jimple;
import soot.jimple.JimpleBody;
import soot.jimple.NopStmt;
import soot.jimple.NullConstant;
import soot.jimple.Stmt;
import soot.jimple.infoflow.android.entryPointCreators.AndroidEntryPointConstants;

/**
 * Dummy-main generator in DMMPP's style (a static method DMMPP(formals..., boolean[])
 * in the component class; every branch reads a symbolic boolean from the array),
 * with the two dimensions of the revision as switches:
 *
 *   lifecycle  DMMPP_FIXED  DMMPP's lifecycle graphs, with two repairs: nop
 *                           placeholders for lifecycle methods the app does not
 *                           override and for join nodes (DMMPP's own generator
 *                           throws there), and the fragment graph's onResume self
 *                           loop replaced by the edge the code intended
 *              HSM          the host activity's dummy main runs the fragment
 *                           lifecycle at the synchronisation points observed on
 *                           the device; one symbolic boolean per fragment decides
 *                           whether it is attached, all its phases obey that boolean
 *
 *   params     PERARG       one formal parameter per argument occurrence (DMMPP)
 *              PERTYPE      one formal per declared type (the submitted paper)
 *              RULES        host and reciprocal notification, epoch-specific
 *                           input state, independent saves, and returned view.
 *                           A null result also represents insufficient input.
 */
public final class Gen8 {

    public enum Lifecycle { DMMPP_FIXED, HSM }
    public enum Params { PERARG, PERTYPE, RULES }

    public static final class Result {
        public SootMethod dmm;
        public int formals;
        public int eventCalls;
        public final List<String> mergeLog = new ArrayList<String>();
    }

    private static final String METHOD = "DMMPP";
    private static final String F_ONATTACH_CTX = "void onAttach(android.content.Context)";
    private static final String F_ONVIEWSTATERESTORED = "void onViewStateRestored(android.os.Bundle)";

    // Experimental. No changes to the schedule when this switch is off.
    private final boolean dynamicPlacement = Boolean.getBoolean("pdmm.dynamicPlacement");
    private final SootClass comp;
    private final Lifecycle lifecycle;
    private final Params params;
    private final Result res = new Result();

    private final List<Stmt> units = new ArrayList<Stmt>();
    private final List<Local> locals = new ArrayList<Local>();
    private final List<Local> formals = new ArrayList<Local>();
    private final Map<String, Local> formalByType = new HashMap<String, Local>();
    private Local preds;
    private int predIndex = 0;
    // Activity choices form a bounded input stream. Attachment guards are
    // sampled once per creation, and SDK guards once per method invocation.
    private Local cursor, capacity;
    private NopStmt incomplete;
    private int localCounter = 0;
    private Local thisLocal;
    // A receiver is an emitted Local, not its class. Dynamic revisits of
    // the same allocation site consume new, independently supplied entries.
    private static final class FragmentEpoch {
        Local values, index, input, view;
    }
    private final Map<Local, FragmentEpoch> epochs = new IdentityHashMap<Local, FragmentEpoch>();
    private final List<Stmt> prologue = new ArrayList<Stmt>();
    private Local activityInput;
    private Local nextActivityInput;
    private Local attachingFragment;
    private NopStmt missingEpoch;
    private final Map<SootClass, Local> fragInst = new HashMap<SootClass, Local>();
    private final Map<SootClass, Local> fragAttached = new HashMap<SootClass, Local>();

    private Gen8(SootClass comp, Lifecycle lifecycle, Params params) {
        this.comp = comp;
        this.lifecycle = lifecycle;
        this.params = params;
    }

    // ------------------------------------------------------------------ API

    public static Result activity(SootClass act, FragmentHosts.Info hosts, Lifecycle lc, Params pm) {
        Gen8 g = new Gen8(act, lc, pm);
        g.begin();
        g.activityBody(hosts, lc == Lifecycle.HSM ? hosts.fragments : new HashSet<SootClass>(), hosts.onCreateOnly);
        return g.finish();
    }

    public static Result fragment(SootClass frag, Params pm) {
        Gen8 g = new Gen8(frag, Lifecycle.DMMPP_FIXED, pm);
        g.begin();
        g.fragmentStandaloneBody();
        return g.finish();
    }

    public static Result service(SootClass c, Params pm) {
        Gen8 g = new Gen8(c, Lifecycle.DMMPP_FIXED, pm);
        g.begin();
        g.serviceBody();
        return g.finish();
    }

    public static Result receiver(SootClass c, Params pm) {
        Gen8 g = new Gen8(c, Lifecycle.DMMPP_FIXED, pm);
        g.begin();
        g.construct();
        g.call(comp(g), "void onReceive(android.content.Context,android.content.Intent)");
        g.ret();
        return g.finish();
    }

    public static Result provider(SootClass c, Params pm) {
        Gen8 g = new Gen8(c, Lifecycle.DMMPP_FIXED, pm);
        g.begin();
        g.construct();
        g.call(comp(g), "boolean onCreate()");
        NopStmt loop = g.nop();
        for (String s : new String[] { "android.database.Cursor query(android.net.Uri,java.lang.String[],java.lang.String,java.lang.String[],java.lang.String)",
                "android.net.Uri insert(android.net.Uri,android.content.ContentValues)",
                "int update(android.net.Uri,android.content.ContentValues,java.lang.String,java.lang.String[])",
                "int delete(android.net.Uri,java.lang.String,java.lang.String[])",
                "java.lang.String getType(android.net.Uri)" })
            g.call(comp(g), s);
        g.branchTo(loop);
        g.ret();
        return g.finish();
    }

    private static Local comp(Gen8 g) { return g.thisLocal; }

    // ------------------------------------------------------------------ emission helpers

    private void begin() {
        SootMethod old = comp.getMethodByNameUnsafe(METHOD);
        if (old != null)
            comp.removeMethod(old);
        preds = newLocal(ArrayType.v(BooleanType.v(), 1), "preds");
        thisLocal = newLocal(comp.getType(), "self");
        // Activity, standalone fragment and service permit a zero-instance path.
        units.add(Jimple.v().newAssignStmt(thisLocal, NullConstant.v()));
    }

    private Local newLocal(Type t, String name) {
        Local l = Jimple.v().newLocal(name + "_" + (localCounter++), t);
        locals.add(l);
        return l;
    }

    private Local formal(Type t, String why) {
        Local l = newLocal(t, "p");
        formals.add(l);
        res.mergeLog.add(comp.getName() + "," + why + "," + t + ",formal#" + (formals.size() - 1));
        return l;
    }

    private NopStmt nop() {
        NopStmt n = Jimple.v().newNopStmt();
        units.add(n);
        return n;
    }

    /** symbolic branch: if preds[k] == 0 goto target */
    private void branchTo(Stmt target) {
        ifFalseGoto(symbolicBoolean("z"), target);
    }

    /** a symbolic boolean read once, reusable in several guards */
    private Local symbolicBoolean(String name) {
        Local z = newLocal(BooleanType.v(), name);
        Jimple j = Jimple.v();
        if (cursor == null) {
            units.add(j.newAssignStmt(z, j.newArrayRef(preds, IntConstant.v(predIndex++))));
        } else {
            units.add(j.newIfStmt(j.newGeExpr(cursor, capacity), incomplete));
            units.add(j.newAssignStmt(z, j.newArrayRef(preds, cursor)));
            units.add(j.newAssignStmt(cursor, j.newAddExpr(cursor, IntConstant.v(1))));
        }
        return z;
    }

    private void ifFalseGoto(Local z, Stmt target) {
        units.add(Jimple.v().newIfStmt(Jimple.v().newEqExpr(z, IntConstant.v(0)), target));
    }

    private void ret() {
        units.add(Jimple.v().newReturnStmt(thisLocal));
    }

    private void construct() {
        units.add(Jimple.v().newAssignStmt(thisLocal, Jimple.v().newNewExpr(comp.getType())));
        SootMethod ctor = constructorOf(comp);
        if (ctor != null)
            invoke(ctor, thisLocal, "ctor");
    }

    private static SootMethod constructorOf(SootClass c) {
        for (SootMethod m : c.getMethods())
            if (m.isConstructor())
                return m;
        return null;
    }

    private SootMethod appOverride(Local recv, String subsig) {
        SootClass rc = ((RefType) recv.getType()).getSootClass();
        SootMethod m = IInstrumentation.findMethod(rc, subsig);
        if (m == null || AndroidEntryPointConstants.isLifecycleClass(m.getDeclaringClass().getName())
                || m.getDeclaringClass().getName().startsWith("android.") || m.getDeclaringClass().getName().startsWith("androidx.")
                || m.isAbstract() || !m.isConcrete())
            return null;
        return m;
    }

    private Stmt call(Local recv, String subsig) {
        SootMethod m = appOverride(recv, subsig);
        if (params == Params.RULES && recv == thisLocal && nextActivityInput != null
                && AndroidEntryPointConstants.ACTIVITY_ONSAVEINSTANCESTATE.equals(subsig)
                && (activityInput != null || m != null)) {
            // A fresh runtime allocation on each executed save, including a
            // framework-only save when an app reads restored state.
            allocateBundle(nextActivityInput);
        }
        return m == null ? nop() : invoke(m, recv, subsig);
    }

    private void allocateBundle(Local target) {
        RefType bundle = RefType.v("android.os.Bundle");
        units.add(Jimple.v().newAssignStmt(target, Jimple.v().newNewExpr(bundle)));
        units.add(Jimple.v().newInvokeStmt(Jimple.v().newSpecialInvokeExpr(target,
                Scene.v().makeMethodRef(bundle.getSootClass(), "<init>",
                        java.util.Collections.<Type>emptyList(), VoidType.v(), false))));
    }

    private Local incomingActivityState() {
        if (activityInput == null) {
            Type t = RefType.v("android.os.Bundle");
            activityInput = newLocal(t, "activityInput");
            prologue.add(Jimple.v().newAssignStmt(activityInput, formal(t, "R-state:A-initial")));
        }
        return activityInput;
    }

    private void openFragmentEpoch(Local recv) {
        if (params != Params.RULES) return;
        // Initial and late creation write the same outer slot. Use one
        // receiver-local stream and advance it on each actual allocation.
        if (dynamicPlacement && epochs.containsKey(recv)) {
            loadFragmentState(epochs.get(recv));
            return;
        }
        FragmentEpoch epoch = new FragmentEpoch();
        epochs.put(recv, epoch);
        String[] consumers = {AndroidEntryPointConstants.FRAGMENT_ONCREATE,
                AndroidEntryPointConstants.FRAGMENT_ONCREATEVIEW, AndroidEntryPointConstants.FRAGMENT_ONVIEWCREATED,
                AndroidEntryPointConstants.FRAGMENT_ONACTIVITYCREATED, F_ONVIEWSTATERESTORED};
        for (String sig : consumers) {
            if (appOverride(recv, sig) == null) continue;
            Type t = RefType.v("android.os.Bundle");
            epoch.values = formal(ArrayType.v(t, 1), "R-state:F-epochs:" + recv.getName());
            epoch.index = newLocal(IntType.v(), "epochIndex");
            epoch.input = newLocal(t, "fragmentInput");
            prologue.add(Jimple.v().newAssignStmt(epoch.index, IntConstant.v(0)));
            loadFragmentState(epoch);
            break;
        }
    }

    private void loadFragmentState(FragmentEpoch epoch) {
        if (epoch == null || epoch.input == null) return;
        if (missingEpoch == null) missingEpoch = Jimple.v().newNopStmt();
        Local n = newLocal(IntType.v(), "numEpochs");
        Jimple j = Jimple.v();
        units.add(j.newIfStmt(j.newEqExpr(epoch.values, NullConstant.v()), missingEpoch));
        units.add(j.newAssignStmt(n, j.newLengthExpr(epoch.values)));
        units.add(j.newIfStmt(j.newGeExpr(epoch.index, n), missingEpoch));
        units.add(j.newAssignStmt(epoch.input, j.newArrayRef(epoch.values, epoch.index)));
        units.add(j.newAssignStmt(epoch.index, j.newAddExpr(epoch.index, IntConstant.v(1))));
    }

    private void viewPhase(Local recv, boolean restore) {
        FragmentEpoch epoch = epochs.get(recv);
        Stmt producer = call(recv, AndroidEntryPointConstants.FRAGMENT_ONCREATEVIEW);
        // Publish only after emission, and clear the slot if no producer was emitted.
        if (epoch != null) {
            Local made = producer instanceof AssignStmt ? (Local) ((AssignStmt) producer).getLeftOp() : null;
            if (dynamicPlacement && epoch.view != null && made != null) {
                // Late and initial sites must both feed the final destroy-view guard.
                units.add(Jimple.v().newAssignStmt(epoch.view, made));
            } else {
                epoch.view = made;
                if (epoch.view != null)
                    prologue.add(Jimple.v().newAssignStmt(epoch.view, NullConstant.v()));
            }
        }
        viewCallback(recv, AndroidEntryPointConstants.FRAGMENT_ONVIEWCREATED);
        call(recv, AndroidEntryPointConstants.FRAGMENT_ONACTIVITYCREATED);
        if (restore) viewCallback(recv, F_ONVIEWSTATERESTORED);
    }

    private void viewCallback(Local recv, String sig) {
        FragmentEpoch epoch = epochs.get(recv);
        if (epoch == null || epoch.view == null) {
            call(recv, sig);  // Unknown framework result. No previous view is shared.
            return;
        }
        NopStmt skip = Jimple.v().newNopStmt();
        units.add(Jimple.v().newIfStmt(Jimple.v().newEqExpr(epoch.view, NullConstant.v()), skip));
        call(recv, sig);
        units.add(skip);
        if (AndroidEntryPointConstants.FRAGMENT_ONDESTROYVIEW.equals(sig))
            units.add(Jimple.v().newAssignStmt(epoch.view, NullConstant.v()));
    }

    private Stmt invoke(SootMethod m, Local recv, String why) {
        List<Value> args = new ArrayList<Value>();
        for (int i = 0; i < m.getParameterCount(); i++)
            args.add(argument(m, i, recv, why));
        InvokeExpr ie;
        if (m.isStatic())
            ie = Jimple.v().newStaticInvokeExpr(m.makeRef(), args);
        else if (m.isConstructor())
            ie = Jimple.v().newSpecialInvokeExpr(recv, m.makeRef(), args);
        else if (m.getDeclaringClass().isInterface())
            ie = Jimple.v().newInterfaceInvokeExpr(recv, m.makeRef(), args);
        else
            ie = Jimple.v().newVirtualInvokeExpr(recv, m.makeRef(), args);
        Stmt s;
        if (m.getReturnType() instanceof VoidType) {
            s = Jimple.v().newInvokeStmt(ie);
        } else {
            Local r = newLocal(m.getReturnType(), "r");
            s = Jimple.v().newAssignStmt(r, ie);
        }
        units.add(s);
        res.eventCalls++;
        return s;
    }

    /** the value for argument i of a call to m on receiver recv, according to the parameter policy */
    private Value argument(SootMethod m, int i, Local recv, String why) {
        Type t = m.getParameterType(i);
        String key = t.toString();
        if (params == Params.RULES) {
            // Constructors and generic listeners, including signatures that
            // resemble lifecycle methods, are never bound to lifecycle slots.
            if (!why.equals(m.getSubSignature()))
                return formal(t, m.getSignature() + "#" + i);
            FragmentEpoch epoch = epochs.get(recv);
            if (epoch != null && hostForFragment != null && i == 0
                    && (why.equals(AndroidEntryPointConstants.FRAGMENT_ONATTACH) || why.equals(F_ONATTACH_CTX)))
                return bound(m, i, recv, hostForFragment, "R-host");
            if (recv == thisLocal && attachingFragment != null && i == 0
                    && why.equals(AndroidEntryPointConstants.ACTIVITY_ONATTACHFRAGMENT)
                    && Kinds.isSub(((RefType) attachingFragment.getType()).getSootClass(), key))
                return bound(m, i, recv, attachingFragment, "R-notify");
            if (key.equals("android.os.Bundle")) {
                if (epoch != null) {
                    if (why.equals(AndroidEntryPointConstants.FRAGMENT_ONSAVEINSTANCESTATE)) {
                        Local output = newLocal(t, "fragmentOutput");
                        allocateBundle(output);
                        return bound(m, i, recv, output, "R-save-F");
                    }
                    if (why.equals(AndroidEntryPointConstants.FRAGMENT_ONCREATE)
                            || why.equals(AndroidEntryPointConstants.FRAGMENT_ONCREATEVIEW)
                            || why.equals(AndroidEntryPointConstants.FRAGMENT_ONVIEWCREATED)
                            || why.equals(AndroidEntryPointConstants.FRAGMENT_ONACTIVITYCREATED)
                            || why.equals(F_ONVIEWSTATERESTORED))
                        return bound(m, i, recv, epoch.input, "R-state-F");
                }
                if (recv == thisLocal && nextActivityInput != null) {
                    if (why.equals(AndroidEntryPointConstants.ACTIVITY_ONSAVEINSTANCESTATE))
                        return bound(m, i, recv, nextActivityInput, "R-save-A");
                    if (why.equals(AndroidEntryPointConstants.ACTIVITY_ONCREATE)
                            || why.equals(AndroidEntryPointConstants.ACTIVITY_ONRESTOREINSTANCESTATE)
                            || why.equals(AndroidEntryPointConstants.ACTIVITY_ONPOSTCREATE))
                        return bound(m, i, recv, incomingActivityState(), "R-state-A");
                }
            }
            if (epoch != null && i == 0 && epoch.view != null
                    && why.equals(AndroidEntryPointConstants.FRAGMENT_ONVIEWCREATED))
                return bound(m, i, recv, epoch.view, "R-view");
            return formal(t, m.getSignature() + "#" + i);
        }
        if (params == Params.PERTYPE) {
            Local l = formalByType.get(key);
            if (l == null) { l = formal(t, "type:" + key); formalByType.put(key, l); }
            else res.mergeLog.add(comp.getName() + "," + m.getSignature() + "#" + i + "," + t + ",type-merge");
            return l;
        }
        return formal(t, m.getSignature() + "#" + i);
    }

    private Value bound(SootMethod m, int i, Local recv, Local source, String rule) {
        if (source == null) throw new IllegalStateException("Unbound " + rule + " for " + m);
        res.mergeLog.add(comp.getName() + "," + m.getSignature() + "#" + i + "@"
                + recv.getName() + "<-" + source.getName() + "," + m.getParameterType(i) + "," + rule);
        return source;
    }

    private Local hostForFragment = null;

    private Result finish() {
        List<Type> ptypes = new ArrayList<Type>();
        for (Local f : formals) ptypes.add(f.getType());
        ptypes.add(ArrayType.v(BooleanType.v(), 1));
        SootMethod m = Scene.v().makeSootMethod(METHOD, ptypes, comp.getType(), Modifier.PUBLIC | Modifier.STATIC);
        comp.addMethod(m);
        JimpleBody b = Jimple.v().newBody(m);
        m.setActiveBody(b);
        b.getLocals().addAll(locals);
        for (int i = 0; i < formals.size(); i++)
            b.getUnits().add(Jimple.v().newIdentityStmt(formals.get(i), Jimple.v().newParameterRef(formals.get(i).getType(), i)));
        b.getUnits().add(Jimple.v().newIdentityStmt(preds, Jimple.v().newParameterRef(ptypes.get(ptypes.size() - 1), formals.size())));
        b.getUnits().addAll(prologue);
        b.getUnits().addAll(units);
        if (missingEpoch != null) {
            b.getUnits().add(missingEpoch);
            b.getUnits().add(Jimple.v().newReturnStmt(NullConstant.v()));
        }
        res.dmm = m;
        res.formals = formals.size();
        return res;
    }

    // ------------------------------------------------------------------ callbacks (as DMMPP: new listener, constructor, callback)

    private void callbackBlock(List<String> callbackSigs) {
        if (callbackSigs == null || callbackSigs.isEmpty())
            return;
        NopStmt start = nop();
        for (String sig : callbackSigs) {
            SootMethod cb;
            try { cb = Scene.v().getMethod(sig); } catch (RuntimeException e) { continue; }
            SootClass lc = cb.getDeclaringClass();
            SootMethod ctor = constructorOf(lc);
            if (ctor == null || !cb.isConcrete() || lc.isAbstract())
                continue;
            Local l = newLocal(lc.getType(), "cb");
            units.add(Jimple.v().newAssignStmt(l, Jimple.v().newNewExpr(lc.getType())));
            invoke(ctor, l, "ctor");
            invoke(cb, l, "callback");
        }
        branchTo(start);
    }

    // ------------------------------------------------------------------ activity

    private void activityBody(FragmentHosts.Info hosts, Set<SootClass> spliced, Set<SootClass> onCreateOnly) {
        Jimple j = Jimple.v();
        ActivityOrder[] orders = ActivityOrder.configured();
        incomplete = j.newNopStmt();
        units.add(j.newIfStmt(j.newEqExpr(preds, NullConstant.v()), incomplete));
        cursor = newLocal(IntType.v(), "cursor");
        capacity = newLocal(IntType.v(), "capacity");
        units.add(j.newAssignStmt(cursor, IntConstant.v(0)));
        units.add(j.newAssignStmt(capacity, j.newLengthExpr(preds)));
        Local[] sdkGuards = new Local[orders.length - 1];
        for (int i = 0; i < sdkGuards.length; i++)
            sdkGuards[i] = symbolicBoolean("sdk");
        NopStmt end = j.newNopStmt();
        NopStmt top = nop();
        branchTo(end);
        construct();
        hostForFragment = thisLocal;
        if (params == Params.RULES)
            nextActivityInput = newLocal(RefType.v("android.os.Bundle"), "activityOutput");
        for (SootClass f : spliced) {
            Local inst = newLocal(f.getType(), "frag");
            units.add(Jimple.v().newAssignStmt(inst, NullConstant.v()));
            fragInst.put(f, inst);
            fragAttached.put(f, symbolicBoolean("attached"));
        }

        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONCREATE);
        phases(spliced, "create", "view");
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONSTART);
        phases(spliced, "start");
        NopStmt afterRestore = Jimple.v().newNopStmt();
        branchTo(afterRestore);
        if (params == Params.RULES && appOverride(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONRESTOREINSTANCESTATE) != null)
            units.add(Jimple.v().newIfStmt(Jimple.v().newEqExpr(incomingActivityState(), NullConstant.v()), afterRestore));
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONRESTOREINSTANCESTATE);
        units.add(afterRestore);
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONPOSTCREATE);
        NopStmt onResume = nop();
        // A restart invalidates the preceding save candidate without
        // changing this receiver's creation state.
        if (nextActivityInput != null)
            units.add(Jimple.v().newAssignStmt(nextActivityInput, NullConstant.v()));
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONRESUME);
        phases(spliced, "resume");
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONPOSTRESUME);

        // running: activity callbacks, fragment callbacks, dynamic transactions
        NopStmt loopEnd = Jimple.v().newNopStmt();
        NopStmt loopStart = nop();
        branchTo(loopEnd);
        callbackBlock(hosts.callbacks);
        for (SootClass f : spliced)
            fragmentCallbacks(f);
        for (SootClass f : spliced) {
            if (onCreateOnly.contains(f))
                continue;
            if (dynamicPlacement)
                changeOuterMembership(f);
            // A nested transaction may use the same class as the outer
            // receiver. Never overwrite the latter or its attachment bit.
            Local nested = newLocal(f.getType(), "nestedFrag");
            Local nestedAttached = symbolicBoolean("nestedAttached");
            NopStmt skip = Jimple.v().newNopStmt();
            ifFalseGoto(nestedAttached, skip);
            for (String phaseName : new String[] {"create", "view", "start", "resume",
                    "pause", "stop", "destroyview", "destroy"})
                phase(f, nested, phaseName);
            units.add(skip);
        }
        branchTo(loopStart);
        units.add(loopEnd);

        // A single SDK alternative applies across restart and recreation.
        NopStmt stopped = j.newNopStmt();
        for (int i = 0; i < orders.length; i++) {
            NopStmt next = j.newNopStmt();
            if (i < sdkGuards.length) ifFalseGoto(sdkGuards[i], next);
            pauseAndStop(spliced, onResume, orders[i]);
            if (i < sdkGuards.length) {
                units.add(j.newGotoStmt(stopped));
                units.add(next);
            }
        }
        units.add(stopped);
        NopStmt toDestroy = Jimple.v().newNopStmt();
        branchTo(toDestroy);
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONRESTART);
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONSTART);
        phases(spliced, "start");
        units.add(j.newGotoStmt(onResume));
        units.add(toDestroy);
        phases(spliced, "destroyview", "destroy");
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONDESTROY);
        // Only the recreation edge can expose this assignment to another
        // Activity. A skipped save contributes null. A new process starts a
        // separate DMM invocation with its own initial input.
        if (activityInput != null)
            units.add(Jimple.v().newAssignStmt(activityInput, nextActivityInput));
        branchTo(top);
        units.add(end);
        ret();
        // An exhausted input describes a prefix, never a successful completion.
        units.add(incomplete);
        units.add(j.newReturnStmt(NullConstant.v()));
    }

    /** One optional add/remove transaction per eligible class per running visit. */
    private void changeOuterMembership(SootClass f) {
        Jimple j = Jimple.v();
        Local inst = fragInst.get(f);
        Local live = fragAttached.get(f);
        NopStmt add = j.newNopStmt();
        NopStmt done = j.newNopStmt();
        branchTo(done);
        ifFalseGoto(live, add);
        for (String name : new String[] {"pause", "stop", "destroyview", "destroy"})
            phase(f, inst, name);
        units.add(j.newAssignStmt(live, IntConstant.v(0)));
        units.add(j.newAssignStmt(inst, NullConstant.v()));
        units.add(j.newGotoStmt(done));
        units.add(add);
        for (String name : new String[] {"create", "view", "start", "resume"})
            phase(f, inst, name);
        units.add(j.newAssignStmt(live, IntConstant.v(1)));
        units.add(done);
    }

    private void pauseAndStop(Set<SootClass> spliced, NopStmt onResume, ActivityOrder order) {
        if (order == ActivityOrder.BEFORE_PAUSE) saveIfEligible(spliced);
        phases(spliced, "pause");
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONPAUSE);
        branchTo(onResume); // transient interruption, no stop
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONCREATEDESCRIPTION);
        if (order == ActivityOrder.BEFORE_STOP) saveIfEligible(spliced);
        phases(spliced, "stop");
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONSTOP);
        if (order == ActivityOrder.AFTER_STOP) saveIfEligible(spliced);
    }

    private void saveIfEligible(Set<SootClass> spliced) {
        // The decision abstracts finish, prior saved state and save request.
        // Host and fragment save checkpoints belong to one optional block.
        NopStmt afterSave = Jimple.v().newNopStmt();
        branchTo(afterSave);
        phases(spliced, "save");
        call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONSAVEINSTANCESTATE);
        units.add(afterSave);
    }

    /** the phases of every spliced fragment, each guarded by the fragment's attached boolean */
    private void phases(Set<SootClass> frags, String... names) {
        for (SootClass f : frags) {
            NopStmt skip = Jimple.v().newNopStmt();
            ifFalseGoto(fragAttached.get(f), skip);
            Local inst = fragInst.get(f);
            for (String p : names)
                phase(f, inst, p);
            units.add(skip);
        }
    }

    private void phase(SootClass f, Local inst, String p) {
        if (p.equals("create")) {
            units.add(Jimple.v().newAssignStmt(inst, Jimple.v().newNewExpr(f.getType())));
            SootMethod ctor = constructorOf(f);
            if (ctor != null) invoke(ctor, inst, "ctor");
            openFragmentEpoch(inst);
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONATTACH);
            call(inst, F_ONATTACH_CTX);
            // A platform notification cannot name an AndroidX-only receiver.
            if (Kinds.isSub(f, "android.app.Fragment")) {
                attachingFragment = inst;
                call(thisLocal, AndroidEntryPointConstants.ACTIVITY_ONATTACHFRAGMENT);
                attachingFragment = null;
            }
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONCREATE);
        } else if (p.equals("view")) {
            viewPhase(inst, true);
        } else if (p.equals("start")) {
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONSTART);
        } else if (p.equals("resume")) {
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONRESUME);
        } else if (p.equals("pause")) {
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONPAUSE);
        } else if (p.equals("save")) {
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONSAVEINSTANCESTATE);
        } else if (p.equals("stop")) {
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONSTOP);
        } else if (p.equals("destroyview")) {
            viewCallback(inst, AndroidEntryPointConstants.FRAGMENT_ONDESTROYVIEW);
        } else if (p.equals("destroy")) {
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONDESTROY);
            call(inst, AndroidEntryPointConstants.FRAGMENT_ONDETACH);
        }
    }

    private void fragmentCallbacks(SootClass f) {
        List<String> cbs = fragmentCallbackSigs(f);
        if (cbs.isEmpty())
            return;
        NopStmt skip = Jimple.v().newNopStmt();
        ifFalseGoto(fragAttached.get(f), skip);
        callbackBlock(cbs);
        units.add(skip);
    }

    private static List<String> fragmentCallbackSigs(SootClass f) {
        List<String> l = new ArrayList<String>();
        try {
            Set<SootClass> inv = cn.ac.ios.dmmpp.AndroidCallBacks.getSootClassesInvoked(f, null, null).mInvokedSootClasses;
            soot.util.MultiMap<SootClass, SootMethod> cb = cn.ac.ios.dmmpp.AndroidCallBacks.getCallBackMultiMap(inv);
            for (SootClass lc : cb.keySet()) for (SootMethod m : cb.get(lc)) l.add(m.getSignature());
        } catch (Throwable ignore) {}
        return l;
    }

    // ------------------------------------------------------------------ standalone fragment (DMMPP graph, repaired)

    private void fragmentStandaloneBody() {
        NopStmt end = Jimple.v().newNopStmt();
        NopStmt top = nop();
        branchTo(end);
        construct();
        NopStmt onAttach = nop();
        openFragmentEpoch(thisLocal);
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONATTACH);
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONCREATE);
        NopStmt onCreateView = Jimple.v().newNopStmt();
        NopStmt repeatView = onCreateView;
        if (params == Params.RULES) {
            units.add(Jimple.v().newGotoStmt(onCreateView));
            repeatView = nop();
            loadFragmentState(epochs.get(thisLocal));
        }
        units.add(onCreateView);
        viewPhase(thisLocal, false);
        NopStmt onStart = nop();
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONSTART);
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONRESUME);
        callbackBlock(fragmentCallbackSigs(comp));
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONPAUSE);
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONSAVEINSTANCESTATE);
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONSTOP);
        // onStop -> onCreateView | nopAfterOnStop -> onStart | onDestroyView   (DMMPP graph)
        NopStmt afterStop = Jimple.v().newNopStmt();
        branchTo(afterStop);
        units.add(Jimple.v().newGotoStmt(repeatView));
        units.add(afterStop);
        NopStmt toDestroyView = Jimple.v().newNopStmt();
        branchTo(toDestroyView);
        units.add(Jimple.v().newGotoStmt(onStart));
        units.add(toDestroyView);
        viewCallback(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONDESTROYVIEW);
        NopStmt toDestroy = Jimple.v().newNopStmt();
        branchTo(toDestroy);
        units.add(Jimple.v().newGotoStmt(repeatView));
        units.add(toDestroy);
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONDESTROY);
        call(thisLocal, AndroidEntryPointConstants.FRAGMENT_ONDETACH);
        branchTo(onAttach);
        branchTo(top);
        units.add(end);
        ret();
    }

    // ------------------------------------------------------------------ service (DMMPP graph)

    private void serviceBody() {
        NopStmt end = Jimple.v().newNopStmt();
        branchTo(end);
        construct();
        call(thisLocal, "void onCreate()");
        NopStmt loop = nop();
        NopStmt afterStart = Jimple.v().newNopStmt();
        branchTo(afterStart);
        call(thisLocal, "int onStartCommand(android.content.Intent,int,int)");
        units.add(afterStart);
        NopStmt afterBind = Jimple.v().newNopStmt();
        branchTo(afterBind);
        call(thisLocal, "android.os.IBinder onBind(android.content.Intent)");
        call(thisLocal, "boolean onUnbind(android.content.Intent)");
        call(thisLocal, "void onRebind(android.content.Intent)");
        units.add(afterBind);
        branchTo(loop);
        call(thisLocal, "void onDestroy()");
        units.add(end);
        ret();
    }
}
