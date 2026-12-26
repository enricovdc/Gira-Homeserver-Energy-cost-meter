# LBS 20503 — Energy and cost meter (Gira HomeServer, HSL3)

An HSL3 logic module for the Gira HomeServer / FacilityServer (firmware ≥ 4.13)
that answers one question: **does price-based steering of a load actually save
money?**

It integrates the power of one load against the price of the running block and
publishes:

```
WeightedPrice = CostEur / EnergyKwh     what this load actually paid per kWh
FlatAvgPrice                            time average of the reference price
Ratio         = WeightedPrice / FlatAvgPrice
```

A Ratio below 1.00 means consumption moved into cheaper blocks. The ratio is
insensitive to weather, season and volume — which is exactly what comparing
monthly bills is not. Unsteered consumption usually lands between 1.00 and
1.02; take a baseline before enabling any steering.

How this module fits with the others, with worksheets for the logic editor:
[Energy management on the Gira HomeServer](https://github.com/enricovdc/Gira-Homeserver-Energy-Management).

## How it measures

- Energy is integrated on a fixed **60 second tick**, not on incoming
  telegrams, so the result does not depend on how often the meter reports.
  Power is treated as the average over the tick.
- **Import only**: negative power is export, not a purchase, and is excluded
  from both energy and cost.
- The flat reference is sampled **every tick regardless of consumption**, so
  both sides of the ratio cover exactly the same window.
- Power readings beyond 10 MW are rejected as implausible; the previous
  value is kept.
- **No price, no counting**: 20501 sets every price to 0 when it has no valid
  data. While Price and FlatPrice are both exactly 0, neither energy nor cost
  is counted and Status says so. Negative prices do count.
- **A stopped meter is not detected**: the last power keeps being counted.
  Multiply Power by the output of the watchdog on that meter.
- All accumulators are persisted every tick — a restart does not lose a month
  of measurement.
- Ratio and WeightedPrice are 0 while there is not enough data. Consuming
  logic must treat 0 as "no verdict yet", not as a perfect score.

## I/O summary

| Inputs | Outputs |
|---|---|
| Power (W, instantaneous) | EnergyKwh, CostEur |
| Price (all-in price of the running block) | WeightedPrice, FlatAvgPrice, Ratio |
| FlatPrice (PriceNow again, see below) | SavingEur, Days |
| Reset (any change clears the accumulators) | Heartbeat, Status |

Feed Price and FlatPrice from the **same price module instance** that steers
the load, and connect **PriceNow to both**. Its time average is exactly what a
flat load would have paid. AvgPrice looks 24 hours ahead, which gives a flat
load a ratio other than 1.00 when prices rise or fall. Full documentation: [log20503.html](log20503.html).

## Files

| File | Purpose |
|---|---|
| `hsl3_20503_cost_meter.py` | Module source (`LogicModule`) |
| `config_20503.json` | Generator configuration |
| `log20503.html`, `style.css` | Experte help page |
| `build.sh` | Generate, verify and package |
| `tests/` | pytest suite with a fake HSL3 framework |
| `release/20503_cost_meter.hsl` | Deployable logic node |
| `release/20503_cost_meter.hslz` | Importable archive (node + help) |

## Build

The generator is part of Gira's HSL3 SDK. It is proprietary and not included
here; get the SDK from Gira and point `GIRA_HSL3_GEN` at it. It is CPython 3.9
bytecode, so `build.sh` provisions that version with
[uv](https://docs.astral.sh/uv/):

```bash
GIRA_HSL3_GEN=/path/to/generator3.cpython-39.pyc ./build.sh
```

or manually (with a Python 3.9 on PATH):

```bash
python /path/to/generator3.cpython-39.pyc -s config_20503.json -d
```

`build.sh` verifies the generated `.hsl`: the record-5000 field count must be
21 (19 content fields plus 2 trailing flag fields written by generator
0.1.251111 — any other count means a label was corrupted by `|` or `"`), and
all five store slots plus the `Tick` timer must be wired in.

## Test

```bash
uv run --python 3.9 --no-project --with pytest -- pytest tests/ -v
```

The suite runs under Python 3.9 (the interpreter family of the HomeServer)
against a strict fake of the HSL3 framework that, like the real firmware,
rejects `str`/`None` output values. It covers the eight acceptance tests
(constant-load integration, ratio below/above/at 1, export exclusion, reset,
restart persistence, zero-energy division safety) plus edge cases.

## Install

Import `release/20503_cost_meter.hslz` in Experte under
*Logikbausteine → Importieren*. The module appears under
*Custom modules → Energy → Energy and cost meter*.

LBS 20503 is in the third-party number range (20000–99999). Register the
number at hs-help.net ("LBS-Nummern Vergabe") before publishing outside your
own installations.
