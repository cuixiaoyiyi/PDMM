package rev.common;

import java.util.ArrayList;
import java.util.List;

/**
 * Ordinary pause/stop paths. Values are the device API and the effective
 * application targetSdkVersion, never compileSdk or the SDK used for stubs.
 * Zero means unavailable. A missing value expands only compatible orders.
 * Source: AOSP android-10.0.0_r47 ActivityThread.java 610-618, 4448-4454,
 * 4606-4631. Other device releases are modelled by the API 11 and 28 cuts.
 */
public enum ActivityOrder {
    BEFORE_PAUSE, BEFORE_STOP, AFTER_STOP;

    public static ActivityOrder[] configured() {
        return orders(property("pdmm.runtimeApi"), property("pdmm.targetSdk"));
    }

    private static int property(String name) {
        String value = System.getProperty(name);
        if (value == null) return 0;
        try {
            int level = Integer.parseInt(value);
            if (level >= 0) return level;
        } catch (NumberFormatException ignored) { }
        throw new IllegalArgumentException(name + " must be a nonnegative integer");
    }

    public static ActivityOrder[] orders(int runtimeApi, int targetSdk) {
        if (runtimeApi < 0 || targetSdk < 0)
            throw new IllegalArgumentException("negative SDK level");
        List<ActivityOrder> possible = new ArrayList<ActivityOrder>();
        if (runtimeApi < 11 || targetSdk < 11)
            possible.add(BEFORE_PAUSE);
        if ((runtimeApi == 0 || runtimeApi >= 11) && (targetSdk == 0 || targetSdk >= 11)
                && (runtimeApi < 28 || targetSdk < 28))
            possible.add(BEFORE_STOP);
        if ((runtimeApi == 0 || runtimeApi >= 28) && (targetSdk == 0 || targetSdk >= 28))
            possible.add(AFTER_STOP);
        return possible.toArray(new ActivityOrder[possible.size()]);
    }
}
