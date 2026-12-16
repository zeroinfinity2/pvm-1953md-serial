# Picture and audio controls

## Inquiry registers

`62 01` returns reply `72` with 13 data bytes. The first byte is `01` in the verified block. The following six big-endian words have per-register neutral offsets.

```text
01 08 00 08 00 08 00 00 00 08 00 00 00
```

| Parameter | `47` selector | Zero-based offsets | Neutral word | 0.1.0 setter bounds |
| --- | --- | --- | --- | --- |
| Chroma | `01` | 1–2 | `0800` | 0…1 |
| Phase | `02` | 3–4 | `0800` | 0…1 |
| Brightness | `04` | 5–6 | `0800` | −20…+1 |
| Aperture | `08` | 7–8 | `0000` | 0…1 |
| Contrast | `10` | 9–10 | `0800` | 0…1 |
| Volume | `80` | 11–12 | `0000` | 0…1 |

The tested changes move the selected register by `0010` per integer step. The driver returns the raw word and, when the difference from neutral is a multiple of 16, a signed integer step count. An unaligned word produces `steps=None`. Negative aperture and volume targets remain untested. The bounds are conservative software policy. Hardware saturation limits and behavior throughout the permitted intervals remain incompletely mapped.

## Relative writes and absolute targets

`47 SELECTOR HIGH LOW` uses the observed encoding `(delta * 16) & 0x0FFF`. The word is sent most significant byte first.

| Integer delta | Encoded bytes | Physical coverage |
| --- | --- | --- |
| +1 | `00 10` | All six parameters |
| −1 | `0F F0` | All six parameters |
| +20 | `01 40` | Brightness, restoring −20 to 0 |
| −20 | `0E C0` | Brightness, taking 0 to −20 |

The driver reads the starting word before writing, checks both endpoints against the write policy, and verifies every relative step by querying the selected register. For brightness it limits each delta to ±20 and routes sign changes through neutral. Other controls use ±1. A target already reported by the monitor requires no write. ACK loss is followed by readback, with no automatic repeat of the write.

The relative research recorded an ambiguous early fractional-looking attempt. Fractional precision is **Unresolved**. Brightness also had a serial value well outside the release's write envelope after that experiment. The API keeps such readings and refuses automated moves from them. Use the [research notes](research-notes.md) and [evidence index](../research/evidence-index.md) for the capture sequence.

## Direct absolute hardware command

The PVM-14M2MDU reference describes `41` as preset data setting. The PVM-1953MD behavior is **Unresolved**. [Sony related-model interface manual, printed page 9](https://consolemods.org/wiki/images/2/20/PVM-14M2MDU.11E.pdf#page=9)

| Payload tried | Result |
| --- | --- |
| `41 01 04 07 80` | NAK with `01` |
| `41 04 07 F0` | ACK, no observed change |
| `41 04 08 00` | ACK, serial and on-screen brightness remained at +1 |

The two ACKs show apparent recognition. In the last run a verified relative −1 restored zero. The production driver uses the read–adjust–verify path. [First absolute attempt](../research/captures/pvm_brightness_test_20261216_143118.json) · [ACK at neutral](../research/captures/pvm_absolute_brightness_test_20261216_151514.json) · [ACK at +1](../research/captures/pvm_absolute_zero_test_20261216_151709.json)
