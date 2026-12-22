"""Haengende Lesegruppen (Fremdnutzer 22.12.2026, WTC-15-A, eBUS-Adapter per WLAN): bei ~70 % Busfehlern meldete die
Bruecke gesund: true mit 29 von 81 Werten haengend. Ursache: eine fehlgeschlagene Lesung kam erst im naechsten Takt
wieder; wer FAKTOR Takte in Folge Pech hatte, hing. Dazu ebusd "continue" als ungueltiger Wert und die doppelte Skala
der Brennerzaehler. Rot = Muster des Fremdnutzers, gruen = Normalbetrieb."""
import json
import os
import random

import pytest

from ebus2mqtt import bruecke as B
from ebus2mqtt import katalog as K
from ebus2mqtt import quellen as Q
from ebus2mqtt.ebusd import EbusdFehler

from test_bruecke import FalschesEbusd, FalschesMqtt, Uhr
from test_wandlung import ROH


def bruecke(befehl=None, **kw):
    uhr = Uhr()
    e = befehl or FalschesEbusd(ROH)
    b = B.Bruecke(e, FalschesMqtt(), prefix="wcm", uhr=uhr, herzdatei=os.devnull, **kw)
    b.uhr_obj = uhr
    return b


def alle_frisch(b):
    for r in b.aktiv:
        b.frisch[r["name"]] = b.uhr()
        b.verfuegbar[r["name"]] = True
    b.letztes_ok = b.uhr()


# ---------------------------------------------------------------- 1. gesund
def test_muster_fremdnutzer_ist_ungesund():
    # 22.12.2026 22:21:44: frisch 52 / gesamt 81, 29 haengend, gesund true, ungesund_s 0 -> jetzt false und zaehlt
    b = bruecke()
    b.info = {"signal": "acquired"}
    alle_frisch(b)
    haengen = [r["name"] for r in b.aktiv][:29]
    b.uhr_obj.t += 30
    for n in haengen:
        b.frisch[n] = b.uhr() - 3 * b.iv(K.READINGS[n]) - 60
    b.befehl.info = lambda: {"signal": "acquired"}
    b.faellig = {k: b.uhr() + 10_000 for k in list(K.TAKT) + ["bc"]}
    st = b.herzschlag()
    assert st["frisch"] == 52 and st["gesamt"] == 81 and len(st["haengend"]) == 29
    assert st["gesund"] is False and "29 von 81" in st["ungesund_grund"]
    assert b.mqtt.letzter("wcm/status") == "offline"
    b.uhr_obj.t += 600
    st = b.herzschlag()
    assert st["ungesund_s"] >= 600 and b.aufgeben() is True


def test_normalbetrieb_ist_gesund():
    b = bruecke()
    b.runde()
    st = b.herzschlag()
    assert st["gesund"] is True and st["ungesund_grund"] == "" and st["haengend"] == []


def test_einzelner_haengender_wert_bleibt_gesund():
    # ein Einstellwert, der einmal ~50 min nicht nachkommt, ist kein Ausfall (Anteil statt Einzelwert)
    b = bruecke()
    b.info = {"signal": "acquired"}
    alle_frisch(b)
    b.frisch["P30-Min-VL-Soll"] = b.uhr() - 3000
    b.verfuegbarkeit()
    assert "P30-Min-VL-Soll" in b.status()["haengend"]
    assert b.gesund() is True


def test_schwelle_genau_zwanzig_prozent():
    b = bruecke()
    b.info = {"signal": "acquired"}
    alle_frisch(b)
    namen = [r["name"] for r in b.aktiv]
    grenze = int(0.2 * len(namen))
    for n in namen[:grenze]:
        b.frisch[n] = b.uhr() - 100_000
    b.verfuegbarkeit()
    assert b.gesund() is True
    b.frisch[namen[grenze]] = b.uhr() - 100_000
    b.verfuegbarkeit()
    assert b.gesund() is False


def test_nie_gelesene_werte_machen_nicht_krank():
    # Werte, die eine andere Therme nie liefert: haengend gemeldet, aber keine Neustart-Schleife
    b = bruecke()
    b.info = {"signal": "acquired"}
    b.letztes_ok = b.uhr()
    b.frisch["Vorlauftemperatur"] = b.uhr()
    b.uhr_obj.t += 100_000
    b.frisch["Vorlauftemperatur"] = b.uhr()
    b.letztes_ok = b.uhr()
    b.verfuegbarkeit()
    st = b.status()
    assert len(st["haengend"]) == 80 and st["gesund"] is True


def test_ohne_werte_und_ohne_signal():
    b = bruecke()
    assert b.ungesund_grund().startswith("ebusd signal")    # info leer: nie gesund, kein Absturz
    b.info = {"signal": "acquired"}
    b.letztes_ok = b.uhr()
    assert b.gesund() is True                                 # noch nichts gelesen: Anteil nicht teilbar, kein Fehler
    b.uhr_obj.t += 121
    assert b.ungesund_grund() == "seit 120 s keine Lesung"


# ---------------------------------------------------------------- 1. neu anlaufen
class Wackelig(FalschesEbusd):
    """Jede Lesung scheitert mit Wahrscheinlichkeit p (fester Seed) und kostet dann dauer_s am Bus."""

    def __init__(self, p, uhr, dauer_s=2.0):
        super().__init__(ROH)
        self.rng, self.p, self.uhr, self.dauer_s = random.Random(7), p, uhr, dauer_s

    def lesen(self, circ, name, feld=None, frisch=True):
        if not name.startswith("Fachmann") and self.rng.random() < self.p:
            self.uhr.t += self.dauer_s
            raise EbusdFehler(self.rng.choice(["ERR: SYN received", "ERR: read timeout", "ERR: no signal"]))
        self.uhr.t += 0.2
        return super().lesen(circ, name, feld, frisch)


def lauf(p, sekunden=7200):
    uhr = Uhr()
    e = Wackelig(p, uhr)
    b = B.Bruecke(e, FalschesMqtt(), uhr=uhr, herzdatei=os.devnull, lesen_pro_runde=2)
    ende, herz = uhr.t + sekunden, 0
    while uhr.t < ende:
        b.runde()
        if uhr.t >= herz:
            st, herz = b.herzschlag(), uhr.t + 30
        uhr.t += 1
    return b, st


def lesbar():
    """Readings, die das falsche ebusd ueberhaupt liefern kann (ohne Busfehler)."""
    b, _ = lauf(0.0)
    return {n for n in b.frisch if not b.status()["haengend"].count(n)}


def test_bei_haeufigen_busfehlern_laeuft_die_gruppe_wieder_an():
    # Fremdnutzer: ~50-70 % der Lesungen scheitern. Vorher hing bei 50 % ein Viertel der Werte (Sim: 42 von 57).
    ziel = lesbar()
    b, st = lauf(0.5)
    haengt = ziel & set(st["haengend"])
    assert len(haengt) <= 0.1 * len(ziel), sorted(haengt)
    assert st["gesund"] is True


def test_bus_fast_tot_ist_ungesund():
    _, st = lauf(0.9)
    assert st["gesund"] is False and "haengen" in st["ungesund_grund"]


def test_fehlschlag_wird_bald_wiederholt_mit_wachsender_pause():
    b = bruecke()
    sch = ("slot", 0x1e)                                      # P30, Takt param 180 s
    b.befehl.fehler = {sch}
    assert b.lese(sch) is False
    assert b._wieder[sch][1] == B.WIEDER_S
    pausen = []
    for _ in range(6):
        b.uhr_obj.t = b._wieder[sch][0]
        b.lese(sch)
        pausen.append(b._wieder[sch][1])
    assert pausen == [30, 60, 120, 180, 180, 180]              # verdoppelt, hoechstens ein Takt
    b.befehl.fehler = set()
    assert b.lese(sch) is True and sch not in b._wieder


def test_wiederholung_kommt_ueber_die_runde():
    b = bruecke()
    sch = ("slot", 0x1e)
    b.runde()
    b.befehl.fehler = {sch}
    b.lese(sch)
    b.befehl.fehler = set()
    b.befehl.anfragen.clear()
    b.uhr_obj.t += B.WIEDER_S - 1
    b.runde()
    assert Q.ebusd_adresse(sch)[:2] not in b.befehl.anfragen  # noch nicht
    b.uhr_obj.t += 1
    b.runde()
    assert Q.ebusd_adresse(sch)[:2] in b.befehl.anfragen      # 15 s spaeter, nicht erst nach 180 s
    assert sch not in b._wieder


def test_haengender_wert_wird_sofort_neu_eingereiht():
    b = bruecke()
    b.runde()
    b.faellig = {k: b.uhr() + 10_000 for k in list(K.TAKT) + ["bc"]}
    b.uhr_obj.t += 3 * 180 + 1
    b.verfuegbarkeit()
    assert ("slot", 0x1e) in b._in_schlange


def test_langer_takt_verhungert_nicht():
    # ueberlasteter Bus (jede Lesung 5 s): schon die kurzen Takte brauchen mehr, als der Bus schafft. Mit Rang =
    # Intervall (bis 0.1.0) kamen 600-s-Werte dann nie mehr dran; nach Frist kommt jeder Wert reihum.
    uhr = Uhr()
    e = FalschesEbusd(ROH)
    orig = e.lesen

    def langsam(c, n, f=None, frisch=True):
        uhr.t += 5
        return orig(c, n, f, frisch)

    e.lesen = langsam
    b = B.Bruecke(e, FalschesMqtt(), uhr=uhr, herzdatei=os.devnull, lesen_pro_runde=1)
    start = uhr.t
    while uhr.t < start + 7200:
        b.runde()
        uhr.t += 1
    alter = {r["name"]: uhr.t - b.frisch.get(r["name"], start) for r in b.aktiv if r["takt"] in ("zeit", "hk")}
    assert max(alter.values()) <= 3600, sorted(alter.items(), key=lambda x: -x[1])[:3]


# ---------------------------------------------------------------- 2. continue
def test_continue_ist_kein_fehler_und_kein_wert():
    b = bruecke()
    sch = ("slot", 0xa1)
    orig = b.befehl.lesen
    b.befehl.lesen = lambda c, n, f=None, frisch=True: ("continue", 0.1) if (c, n) == Q.ebusd_adresse(sch)[:2] \
        else orig(c, n, f)
    assert b.lese(sch) is False
    assert b.fehler == {} and b.erneut == 1
    assert sch not in b.roh and sch in b._wieder
    assert b.status()["erneut_lesen"] == 1


# ---------------------------------------------------------------- 4. Extremwerte fuer 1-3
@pytest.mark.parametrize("antwort", ["", "   ", "abc", "continue", "CONTINUE ", "54;continue", "ERR: read timeout",
                                     OSError("Verbindung weg"), EbusdFehler("ERR: no signal"), ValueError("kaputt")])
def test_extremantwort_kein_wert_bruecke_laeuft_und_holt_nach(antwort):
    b = bruecke()
    sch = ("slot", 0x1e)
    adr = Q.ebusd_adresse(sch)[:2]
    orig = b.befehl.lesen

    def lesen(c, n, f=None, frisch=True):
        if (c, n) == adr:
            if isinstance(antwort, Exception):
                raise antwort
            if antwort.startswith("ERR"):
                raise EbusdFehler(antwort)
            return antwort, 0.1
        return orig(c, n, f)

    b.befehl.lesen = lesen
    b.runde()
    assert b.mqtt.letzter("wcm/P30-Min-VL-Soll/value") is None   # kein erfundener Wert
    assert sch in b._wieder                                       # spaeter erneut
    st = b.herzschlag()
    assert st["gesund"] is True and st["lesungen"] > 0             # alles andere laeuft weiter
    b.befehl.lesen = orig
    b.uhr_obj.t += B.WIEDER_S
    b.runde()
    assert b.mqtt.letzter("wcm/P30-Min-VL-Soll/value") == "41.0"


def test_ebusd_ganz_weg_ungesund_ohne_absturz():
    b = bruecke()

    def weg(*a, **k):
        raise OSError("connection refused")

    b.befehl.lesen = weg
    b.befehl.info = weg
    b.runde()
    st = b.herzschlag()
    assert st["gesund"] is False and st["ungesund_grund"].startswith("ebusd signal")
    assert json.loads(b.mqtt.letzter("ebus2mqtt/status"))["gesund"] is False


# ---------------------------------------------------------------- 3. Brennerzaehler: eine Skala
@pytest.mark.parametrize("roh,starts,stunden", [(32, "32000", "3200"), (139, "139000", "13900"), (0, "0", "0"),
                                                (486, "486000", "48600"), (65534, "65534000", "6553400")])
def test_brennerzaehler_richtige_skala(roh, starts, stunden):
    # Fremdnutzer 22.12.: I43 Roh 139 -> Brenner 139000 (Low-Byte x 1000, wcm2mqtt) und h 13900 (x 100, Anleitung S. 53)
    assert Q.wert(K.READINGS["I42-Brennerstarts"], {("slot", 0xaa): roh}) == starts
    assert Q.wert(K.READINGS["I43-Betriebsstunden-h"], {("slot", 0xab): roh}) == stunden


def test_brennerzaehler_ersatzwert_ist_kein_wert():
    for n, s in (("I42-Brennerstarts", 0xaa), ("I43-Betriebsstunden-h", 0xab), ("I43-Betriebsstunden-Brenner", 0xab)):
        assert Q.wert(K.READINGS[n], {("slot", s): Q.ersatzwert(("slot", s))}) is None
    with pytest.raises(ValueError):
        Q.roh_parsen(("slot", 0xab), "abc")
    with pytest.raises(ValueError):
        Q.roh_parsen(("slot", 0xab), "")


def test_wcm_skala_nur_noch_abgeschaltet_angeboten():
    comps = B.discovery("wcm")["components"]
    for n in ("I42-Schaltspielzahl-Brenner", "I43-Betriebsstunden-Brenner"):
        assert comps[n]["enabled_by_default"] is False
        assert comps[n]["unique_id"] == n                     # gleiche Entitaet, nichts umbenannt
    for n in ("I42-Brennerstarts", "I43-Betriebsstunden-h", "I42-Schaltspiele-roh", "I43-Betriebsstunden-roh"):
        assert "enabled_by_default" not in comps[n]
