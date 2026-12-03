from views.autentifikacija import atlauts


def test_domens_un_epasts():
    assert atlauts("Janis@Uznemums.lv", domeni=["uznemums.lv"])
    assert atlauts("a@b.lv", domeni=["@b.lv"])
    assert atlauts("kads@gmail.com", epasti=["Kads@gmail.com"])
    assert not atlauts("kads@gmail.com", domeni=["uznemums.lv"])
    assert not atlauts("x@uznemums.lv.evil.com", domeni=["uznemums.lv"])
    assert not atlauts(None, domeni=["uznemums.lv"])
    assert not atlauts("bez-pasta", domeni=["uznemums.lv"])


def test_paroles_zetons():
    from views.autentifikacija import paroles_zetons, zetons_derigs
    z = paroles_zetons("slepena", 2_000)
    assert zetons_derigs(z, "slepena", tagad=1_000) == 2_000
    assert zetons_derigs(z, "slepena", tagad=2_001) is None        # beidzies
    assert zetons_derigs(z, "cita", tagad=1_000) is None           # parole nomainīta
    assert zetons_derigs("3000." + z.split(".")[1], "slepena", tagad=1_000) is None  # viltots termiņš
    assert zetons_derigs("", "slepena") is None and zetons_derigs("abc", "slepena") is None
