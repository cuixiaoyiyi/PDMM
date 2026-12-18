import java.io.*;
import java.util.*;

/** Standalone program corpus. Build on the plain JVM without any project classpath. */
public final class Programs {
    static final String[] INITIAL = {"", "X", "Y", "XY", "YX", "XX"};
    static final String[] COMMAND = {"+X", "+Y", "-X", "-Y", "*X", "*Y"};

    static class Host {
        final List<Child> children = new ArrayList<>();
        final List<String> log = new ArrayList<>();
        int count;
        void event(String role, String object, String method) {
            log.add("[\"" + role + "\",\"" + object + "\",\"" + method + "\"]");
        }
        class Child {
            final String role;
            final String id = "object" + (++count);
            Child(String role) { this.role=role; }
            void call(String method) { event(role,id,method); }
            void created(){ call("onActivityCreated"); }
            void started(){ call("onStart"); }
            void resumed(){ call("onResume"); }
            void paused(){ call("onPause"); }
            void stopped(){ call("onStop"); }
            void destroyed(){ call("onDestroy"); }
        }
        void start(String initial) {
            for (int i=0;i<initial.length();i++) children.add(new Child(initial.substring(i,i+1)));
            for (Child c:children) c.created();
            for (Child c:children) c.started();
            for (Child c:children) c.resumed();
            event("A","host","onPostResume");
        }
        Child add(String role) {
            Child c = new Child(role);
            children.add(c);
            c.created(); c.started(); c.resumed();
            return c;
        }
        void remove(Child c) {
            if (!children.remove(c)) throw new IllegalStateException();
            c.paused(); c.stopped(); c.destroyed();
        }
        boolean issue(String command) {
            String role=command.substring(1);
            switch (command.charAt(0)) {
                case '+': add(role); return true;
                case '*': remove(add(role)); return true;
                case '-':
                    for (int i=0;i<children.size();i++) {
                        Child c = children.get(i);
                        if (c.role.equals(role)) {remove(c); return true;}
                    }
                    return false;
                default: throw new IllegalArgumentException();
            }
        }
        void finish(boolean reverse) {
            if (reverse) Collections.reverse(children);
            for (Child c:children) c.paused();
            event("A","host","onPause");
            for (Child c:children) c.stopped();
            for (Child c:children) c.destroyed();
        }
    }

    static void walk(PrintWriter w, boolean reverse, String initial, String word) {
        Host h = new Host();
        h.start(initial);
        for (int i=0;i<word.length();i+=2) if (!h.issue(word.substring(i,i+2))) return;
        h.finish(reverse);
        w.println("{\"case\":\"" + (initial.isEmpty()?"empty":initial) + "/" + word
                + "\",\"initial\":\""+initial+"\",\"commands\":\""+word
                + "\",\"events\":[" + String.join(",",h.log) + "]}");
        if (word.length()<6) for (String cmd:COMMAND) walk(w,reverse,initial,word+cmd);
    }
    public static void main(String[] args) throws Exception {
        for (String mode : new String[]{"fifo","reverse"}) {
            try (PrintWriter out=new PrintWriter(new File(args[0],mode+".jsonl"),"UTF-8")) {
                for (String init:INITIAL) walk(out,mode.equals("reverse"),init,"");
            }
        }
    }
}
