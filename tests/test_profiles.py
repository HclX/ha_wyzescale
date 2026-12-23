"""Unit tests for weigh-in attribution (pure Python; run: python -m pytest tests)."""
import importlib.util, pathlib
spec = importlib.util.spec_from_file_location("profiles", pathlib.Path(__file__).parents[1] / "custom_components/wyze_scale/profiles.py")
import sys
profiles = importlib.util.module_from_spec(spec); sys.modules["profiles"] = profiles; spec.loader.exec_module(profiles)
P, attribute, track, GUEST = profiles.Profile, profiles.attribute, profiles.attribute_and_track, profiles.GUEST_ID


def people():
    return [P("a", "A", 55.0), P("b", "B", 72.0, tolerance_kg=4), P("kid", "Kid", 25.0, tolerance_kg=2)]


def test_closest_within_tolerance():
    assert attribute(54.4, None, people()) == "a"
    assert attribute(75.5, None, people()) == "b"
    assert attribute(26.5, None, people()) == "kid"


def test_out_of_range_is_guest():
    assert attribute(40.0, None, people()) == GUEST
    assert attribute(90.0, None, people()) == GUEST
    assert attribute(55.0, None, []) == GUEST


def test_pinned_scale_user_wins():
    ps = people(); ps[1].scale_user_ids = ["abcd"]
    assert attribute(55.0, "abcd", ps) == "b"


def test_tracking_follows_drift():
    ps = people()
    for w in (55.0, 56.5, 58.0, 59.5):      # each step within 3 kg of the previous reading
        assert track(w, None, ps) == "a"
    assert ps[0].reference_kg == 59.5
    assert attribute(62.0, None, ps) == "a"  # would have been guest against the original 55 kg


def test_overlapping_profiles_pick_closest():
    ps = [P("x", "X", 60.0, 5), P("y", "Y", 64.0, 5)]
    assert attribute(61.0, None, ps) == "x"
    assert attribute(63.5, None, ps) == "y"
