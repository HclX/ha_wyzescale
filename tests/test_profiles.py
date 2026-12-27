"""Member discovery tests (pure Python)."""
import importlib.util, pathlib, random, sys
spec = importlib.util.spec_from_file_location("profiles", pathlib.Path(__file__).parents[1] / "custom_components/wyze_scale/profiles.py")
P = importlib.util.module_from_spec(spec); sys.modules["profiles"] = P; spec.loader.exec_module(P)
DAY = 86400


def household(seed=1):
    rnd, recs, t0 = random.Random(seed), [], 1_700_000_000
    for day in range(400):
        ts = t0 + day * DAY
        recs.append(P.Record(ts + 7 * 3600, round(73 + day * 0.02 + rnd.uniform(-0.8, 0.8), 2)))   # adult A, drifting up 8 kg
        if day % 2 == 0:
            recs.append(P.Record(ts + 8 * 3600, round(55 + rnd.uniform(-1, 1), 2)))                # adult B
        if day % 7 == 0:
            recs.append(P.Record(ts + 9 * 3600, round(25 + day * 0.025 + rnd.uniform(-0.5, 0.5), 2)))  # growing kid
    recs += [P.Record(t0 + 50 * DAY, 8.1), P.Record(t0 + 90 * DAY, 120.0), P.Record(t0 + 91 * DAY, 0.0)]  # one-offs + zero
    return recs


def test_discovers_three_members_and_keeps_one_offs_as_guest():
    tracks = P.build_tracks(household(), 3.0)
    stable = [t for t in tracks if P.is_stable(t)]
    assert len(stable) == 3
    firsts = sorted(t.records[0].weight_kg for t in stable)
    assert all(abs(a - b) < 1.5 for a, b in zip(firsts, (25, 55, 73)))
    assert sum(t.count for t in stable) == len([r for r in household() if r.weight_kg > 9 and r.weight_kg < 100])


def test_drift_stays_on_one_track():
    adult = [t for t in P.build_tracks(household(), 3.0) if t.records[0].weight_kg > 65][0]
    assert adult.count == 400 and adult.ref_kg > 79


def test_assignment_new_known_ignored_and_merged():
    tracks = P.build_tracks(household(), 3.0)
    a = P.assign(tracks, [])
    assert len(a.new_member_tracks) == 3 and not a.member_of_track
    ids = a.new_member_tracks
    members = [{"id": ids[0], "tracks": [ids[0]]}, {"id": ids[1], "tracks": [ids[1]], "ignored": True}]
    b = P.assign(tracks, members)
    assert b.new_member_tracks == [ids[2]]                 # ignored one is not proposed again
    assert b.member_of_track == {ids[0]: ids[0]}
    merged = [{"id": ids[0], "tracks": [ids[0], ids[2]]}]
    c = P.assign(tracks, merged)
    assert c.member_of_track == {ids[0]: ids[0], ids[2]: ids[0]}
    recs = household()
    grouped = P.group_by_owner(recs, P.record_owners(recs, tracks, c.member_of_track))
    assert set(grouped) == {ids[0], "guest"}


def test_track_ids_stable_when_records_are_appended():
    recs = household()
    before = {t.id for t in P.build_tracks(recs[:500], 3.0) if P.is_stable(t)}
    after = {t.id for t in P.build_tracks(recs, 3.0) if P.is_stable(t)}
    assert before <= after


def test_records_with_unset_clock_are_ignored():
    recs = household() + [P.Record(1546339265 + i * 3600, 55.2) for i in range(9)]   # 2019-01-01: clock lost
    stable = [t for t in P.build_tracks(recs, 3.0) if P.is_stable(t)]
    assert len(stable) == 3 and all(t.first_ts > P.MIN_VALID_TS for t in stable)


def test_outlier_keys_flags_isolated_spikes_only():
    base = 1_700_000_000
    # one owner "a": steady ~78 with a single step-off-early dip to 73 in the middle
    a = [P.Record(base + i * DAY, w) for i, w in enumerate([78.1, 77.6, 73.0, 77.9, 78.2])]
    # owner "b": steady, normal daily noise -> nothing flagged
    b = [P.Record(base + i * DAY, w) for i, w in enumerate([55.0, 55.6, 54.8, 55.3, 55.1])]
    per = {"a": a, "b": b}
    bad = P.outlier_keys(per, 3.0)
    assert bad == {P.Record(base + 2 * DAY, 73.0).key}        # only the dip
    # a sustained step (not there-and-back) is NOT a spike
    step = {"c": [P.Record(base + i * DAY, w) for i, w in enumerate([78.0, 78.1, 72.0, 72.1, 72.2])]}
    assert P.outlier_keys(step, 3.0) == set()
    # disabled
    assert P.outlier_keys(per, 0) == set()
    # endpoints are never judged (need both neighbours)
    edge = {"d": [P.Record(base, 70.0), P.Record(base + DAY, 78.0), P.Record(base + 2 * DAY, 78.1)]}
    assert P.outlier_keys(edge, 3.0) == set()
