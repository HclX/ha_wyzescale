"""XXTEA round trip (pure Python)."""
import importlib.util, pathlib, random, sys
spec = importlib.util.spec_from_file_location("xxtea", pathlib.Path(__file__).parents[1] / "custom_components/wyze_scale/xxtea.py")
xxtea = importlib.util.module_from_spec(spec); sys.modules["xxtea"] = xxtea; spec.loader.exec_module(xxtea)


def test_round_trip():
    rnd = random.Random(1)
    for _ in range(200):
        key = rnd.randbytes(16)
        clear = rnd.randbytes(16)
        assert xxtea.decrypt(xxtea.encrypt(clear, key), key) == clear
