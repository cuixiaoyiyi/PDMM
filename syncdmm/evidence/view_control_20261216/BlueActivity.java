package local.viewcheck.dec16;

import android.app.Activity;
import android.app.Fragment;
import android.os.Bundle;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;

/** One platform Fragment callback handoff and explicit reference controls. */
public final class BlueActivity extends Activity {
    private static final String CHANNEL = "BlueViewDec16";
    private static final String MARK = "blue";
    private static final int CONTAINER = 0x10026;
    private boolean pending;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout container = new FrameLayout(this);
        container.setId(CONTAINER);
        setContentView(container);
        pending = state == null;
    }

    @Override protected void onPostResume() {
        super.onPostResume();
        if (!pending) return;
        pending = false;
        getWindow().getDecorView().post(new Runnable() {
            @Override public void run() {
                if (isDestroyed() || isFinishing()) return;
                Carrier carrier = new Carrier();
                Empty empty = new Empty();
                getFragmentManager().beginTransaction().add(CONTAINER, carrier).commitNow();
                getFragmentManager().beginTransaction().add(CONTAINER, empty).commitNow();
                Log.i(CHANNEL, "null_return created=" + empty.created + " consumed=" + empty.consumed);
            }
        });
    }

    public static final class Carrier extends Fragment {
        private View original;

        @Override public View onCreateView(LayoutInflater inflater, ViewGroup parent, Bundle state) {
            original = new View(getActivity());
            original.setTag(MARK);
            return original;
        }

        private void compare(String name, View candidate) {
            boolean same = original != null && original == candidate;
            boolean blue = candidate != null && MARK.equals(candidate.getTag());
            Log.i(CHANNEL, name + " same=" + same + " blue=" + blue);
        }

        @Override public void onViewCreated(View supplied, Bundle state) {
            super.onViewCreated(supplied, state);
            compare("handoff", supplied);
            compare("same_reference", original);
            View copy = new View(getActivity());
            copy.setTag(supplied.getTag());
            supplied.setTag(null);
            compare("cleared", supplied);
            compare("copied", copy);
            compare("null_argument", null);
        }

        @Override public void onDestroyView() {
            original = null;
            super.onDestroyView();
        }
    }

    public static final class Empty extends Fragment {
        boolean created, consumed;

        @Override public View onCreateView(LayoutInflater inflater, ViewGroup parent, Bundle state) {
            created = true;
            return null;
        }

        @Override public void onViewCreated(View view, Bundle state) {
            super.onViewCreated(view, state);
            consumed = true;
        }
    }
}
