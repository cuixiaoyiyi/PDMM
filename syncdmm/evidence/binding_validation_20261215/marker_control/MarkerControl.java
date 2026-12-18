/** Independent plain Java controls. No Android classes or input files. */
public final class MarkerControl {
    static final String MARK = "violet";
    static final class View {
        String tag;
    }
    static final class Fragment {
        View produced;
        int calls;
        View onCreateView(boolean omitResult) {
            calls++;
            produced = new View();
            produced.tag = MARK;
            return omitResult ? null : produced;
        }
        String onViewCreated(View v) {
            String reference = calls == 0 ? "unobserved" : v == produced ? "same" : "different";
            return reference + "," + (MARK.equals(v.tag) ? "present" : "absent");
        }
    }
    static void one(String scenario) {
        Fragment f = new Fragment();
        View previous = null;
        if (scenario.equals("sibling")) {
            Fragment other = new Fragment();
            previous = other.onCreateView(false);
            if (!other.onViewCreated(previous).equals("same,present")) throw new AssertionError();
        }
        boolean missing = scenario.equals("no_producer");
        View v = missing ? new View() : f.onCreateView(scenario.equals("null_result"));
        String outcome;
        if (v == null) {
            outcome = "skipped,skipped";
        } else {
            if (scenario.equals("replace")) v = new View();
            if (scenario.equals("clear")) v.tag = null;
            if (scenario.equals("copy")) {
                View different = new View();
                different.tag = v.tag;
                v = different;
            }
            if (scenario.equals("sibling")) v = previous;
            outcome = f.onViewCreated(v);
        }
        String source = missing ? "formal" : v == null ? "null" : "view";
        System.out.println(scenario + "," + source + "," + outcome);
    }
    public static void main(String[] args) {
        System.out.println("scenario,source,reference,marker");
        for (String s : new String[]{"pass", "replace", "clear", "copy", "null_result", "no_producer", "sibling"})
            one(s);
    }
}
