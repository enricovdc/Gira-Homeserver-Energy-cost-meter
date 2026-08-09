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

## How it measures

- Energy is integrated on a fixed **60 second tick**, not on incoming
  telegrams, so the result does not depend on how often the meter reports.
  Power is treated as the average over the tick.
- **Import only**: negative power is export, not a purchase, and is excluded
  from both energy and cost.
- The flat reference is sampled **every tick regardless of consumption**, so
  both sides of the ratio cover exactly the same window.
- Power readings beyond 100000 W are rejected as implausible; the previous
  value is kept.
- All accumulators are persisted every tick — a restart does not lose a month
  of measurement.
- Ratio and WeightedPrice are 0 while there is not enough data. Consuming
  logic must treat 0 as "no verdict yet", not as a perfect score.

## I/O summary

| Inputs | Outputs |
|---|---|
| Power (W, instantaneous) | EnergyKwh, CostEur |
| Price (all-in price of the running block) | WeightedPrice, FlatAvgPrice, Ratio |
| FlatPrice (AvgPrice of the same price module) | SavingEur, Days |
| Reset (any change clears the accumulators) | Heartbeat, Status |

Feed Price and FlatPrice from the **same price module instance** that steers
the load. Full documentation: [log20503.html](log20503.html).

## Files

| File | Purpose |
|---|---|
| `hsl3_20503_cost_meter.py` | Module source (`LogicModule`) |
| `config_20503.json` | Generator configuration |
| `log20503.html`, `style.css` | Experte help page |
| `generator3.cpython-39.pyc` | Gira HSL3 generator (from the official SDK) |
| `build.sh` | Generate, verify and package |
| `tests/` | pytest suite with a fake HSL3 framework |
| `release/20503_cost_meter.hsl` | Deployable logic node |
| `release/20503_cost_meter.hslz` | Importable archive (node + help) |

## Build

The generator is CPython 3.9 bytecode and needs a Python 3.9 interpreter;
`build.sh` provisions one with [uv](https://docs.astral.sh/uv/):

```bash
./build.sh
```

or manually (with a Python 3.9 on PATH):

```bash
python generator3.cpython-39.pyc -s config_20503.json -d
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
