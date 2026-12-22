from ebus2mqtt.__main__ import anteil


def test_haengend_anteil_extremwerte():
    assert anteil("0.3") == 0.3
    assert anteil("0") == 0.0 and anteil("1") == 1.0
    for kaputt in ("", None, "abc", "-0.1", "1.5", "nan", "inf", " "):
        assert anteil(kaputt) == 0.2, kaputt
