# Changelog

## 0.1.1 (2026-12-22)

- **gesund erkennt hängende Werte**: `gesund` ist `false`, sobald mehr als `HAENGEND_ANTEIL` (Vorgabe 20 %) der seit
  dem Start gelesenen Werte älter als 3 × `iv` ist; `ungesund_s` zählt dann, `ungesund_grund` nennt den Grund.
  Werte, die eine Therme nie liefert, zählen nicht. Bisher stand `gesund: true` auch bei 29 von 81 hängenden Werten.
- **Fehlgeschlagene Lesungen kommen bald wieder**: nach 15 s, dann doppelt so spät, höchstens nach einem Takt (bisher
  erst im nächsten Takt: bei häufigen Busfehlern hing jeder Wert, der dreimal in Folge Pech hatte). Ein hängender
  Wert wird sofort neu eingereiht. Die Warteschlange ordnet nach Frist statt nach Intervall (kein Verhungern langer
  Takte auf überlastetem Bus).
- **ebusd `continue`** ist kein ungültiger Wert mehr: kein Wert, kein Fehlereintrag, später erneut (`erneut_lesen`).
- Neue Variable `HAENGEND_ANTEIL`.

Rückweg: Image `sha-d377209` (0.1.0).

## 0.1.0

Erste Version.
