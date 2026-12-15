"""Use the same marked iOS gestures in the packer and the offline analyzer."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


@dataclass(frozen=True)
class Gesture:
    name: str
    command: str
    settle: int

    @property
    def touch_position(self):
        _, x, y, *_ = self.command.split()
        return tuple(int((Decimal(value) * 65535).to_integral_value(rounding=ROUND_HALF_UP))
                     for value in (x, y))


HOME = "swipe 0.5 0.985 0.5 0.3 250"
SEARCH_OPEN = "swipe 0.5 0.30 0.5 0.75 300"
CONTROL_OPEN = "swipe 0.94 0.01 0.94 0.48 300"
# Settings and MeshPresent occupy these columns on the recorded DSU Home Screen.
SETTINGS_OPEN = "tap 0.847 0.150"
MESH_OPEN = "tap 0.616 0.261"

GESTURES = (
    Gesture("UNLOCK", HOME, 4),
    Gesture("HOME_LEFT", "swipe 0.85 0.5 0.15 0.5 300", 3),
    Gesture("HOME_RIGHT", "swipe 0.15 0.5 0.85 0.5 300", 3),
    Gesture("CONTROL_1", CONTROL_OPEN, 4),
    Gesture("CONTROL_CLOSE_1", HOME, 3),
    Gesture("CONTROL_2", CONTROL_OPEN, 4),
    Gesture("CONTROL_CLOSE_2", HOME, 3),
    Gesture("SEARCH_1", SEARCH_OPEN, 4),
    Gesture("SEARCH_CLOSE_1", HOME, 3),
    Gesture("SEARCH_2", SEARCH_OPEN, 4),
    Gesture("SEARCH_CLOSE_2", HOME, 3),
    Gesture("SETTINGS_1", SETTINGS_OPEN, 5),
    Gesture("SETTINGS_HOME_1", HOME, 4),
    Gesture("SETTINGS_2", SETTINGS_OPEN, 5),
    Gesture("SETTINGS_HOME_2", HOME, 4),
    Gesture("MESH", MESH_OPEN, 6),
)

SEARCH_REPEATS = tuple(gesture for index in range(3, 7) for gesture in (
    Gesture(f"SEARCH_{index}", SEARCH_OPEN, 4),
    Gesture(f"SEARCH_CLOSE_{index}", HOME, 3),
))


def interaction_script(*, marked_touch=False, shaders_after_app=False, home_first=False, repeat_search=False):
    lines = []
    order = GESTURES
    if home_first:
        # Spotlight can keep the Home gesture when a result was launched from it.
        # Exercise Settings before any Spotlight gesture. Its first launch is then
        # always requested from the unlocked Home Screen.
        settings = tuple(gesture for gesture in GESTURES if gesture.name.startswith("SETTINGS"))
        order = (GESTURES[0], *settings, *(gesture for gesture in GESTURES[1:] if gesture not in settings))
    if repeat_search:
        last_search = next(i for i, gesture in enumerate(order) if gesture.name == "SEARCH_CLOSE_2") + 1
        order = (*order[:last_search], *SEARCH_REPEATS, *order[last_search:])
    for gesture in order:
        if home_first and gesture.name == "MESH":
            # End Spotlight editing and return home without using the app
            # switcher's swipe gesture before tapping the benchmark icon.
            lines.extend(("/redwood/bin/rwtouch button home 65", "sleep 2",
                          "/redwood/bin/rwtouch button home 65", "sleep 3"))
        lines.extend((
            f"/redwood/bin/hello_dyn UI_{gesture.name}_BEGIN",
            f"/redwood/bin/rwtouch-mark mark {gesture.name} {gesture.command}" if marked_touch
            else f"/redwood/bin/rwtouch {gesture.command}",
            f"sleep {gesture.settle}",
            f"/redwood/bin/hello_dyn UI_{gesture.name}_END",
        ))
    lines.append("/redwood/bin/hello_dyn UI_REPLAY_COMPLETE")
    if shaders_after_app:
        # Compilation can continue after the app's first present. Give the
        # sustained foreground workload time to finish before taking a snapshot.
        lines.append("sleep 105")
    return ("\n".join(lines) + "\n").encode("ascii")

