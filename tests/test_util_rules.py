"""Rules / forced members / schedule parsing / import normalisation (pure Python)."""
import importlib.util, pathlib, sys
base = pathlib.Path(__file__).parents[1] / "custom_components/wyze_scale"
def load(name):
    spec = importlib.util.spec_from_file_location(name, base / f"{name}.py")
    mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod); return mod
P, U = load("profiles"), load("util")
DAY = 86400


def recs():
    t0 = 1_780_000_000
    a = [P.Record(t0 + i * DAY, 74 + i * 0.01) for i in range(10)]          # member A
    g = [P.Record(t0 - 10 * DAY + i * 3600, 80.0 + i * 0.3) for i in range(6)]  # A in a heavy week -> guest track
    return a + g, t0


def test_rule_moves_guest_weighins_to_member():
    rs, t0 = recs()
    tracks = P.build_tracks(rs, 3.0)
    a = [t for t in tracks if P.is_stable(t)][0]
    owner = {a.id: "A"}
    before = P.record_owners(rs, tracks, owner)
    assert sum(1 for v in before.values() if v == "guest") == 6
    rule = {"member": "A", "start_ts": t0 - 11 * DAY, "end_ts": t0 - 9 * DAY, "min_kg": 79, "max_kg": 82}
    after = P.record_owners(rs, tracks, owner, [rule])
    assert all(v == "A" for v in after.values())
    grouped = P.group_by_owner(rs, after)
    assert len(grouped["A"]) == 16 and grouped["A"] == sorted(grouped["A"], key=lambda r: r.ts)


def test_forced_member_and_later_rule_wins():
    rs, t0 = recs()
    rs.append(P.Record(t0 - 400 * DAY, 70.0, {"member": "A"}))              # imported from the cloud
    tracks = P.build_tracks(rs, 3.0)
    owners = P.record_owners(rs, tracks, {})
    assert owners[rs[-1].key] == "A"
    owners = P.record_owners(rs, tracks, {}, [{"member": "guest", "min_kg": 69, "max_kg": 71}])
    assert owners[rs[-1].key] == "guest"


def test_parse_times():
    assert U.parse_times("03:00") == [(3, 0)]
    assert U.parse_times("21:30, 7:05，07:05") == [(7, 5), (21, 30)]
    assert U.parse_times("") == [(3, 0)]


def test_normalise_wyze_sdk_rows_in_pounds():
    rows = [{"measure_ts": 1_700_000_000_000 + i, "weight": 168.0 + i, "body_fat": "21.5", "muscle": 120} for i in range(3)]
    out = U.normalise_rows(rows, "auto")
    assert out[0]["ts"] == 1_700_000_000 and abs(out[0]["weight_kg"] - 76.2) < 0.1
    assert out[0]["body_fat_pct"] == 21.5 and abs(out[0]["muscle_kg"] - 54.43) < 0.1


def test_normalise_kg_and_skips_incomplete():
    out = U.normalise_rows([{"ts": 1_700_000_000, "weight_kg": 55.1}, {"ts": "", "weight": 50}], "auto")
    assert out == [{"ts": 1_700_000_000, "body_fat_pct": None, "bone": None, "source": "cloud", "weight_kg": 55.1}]
