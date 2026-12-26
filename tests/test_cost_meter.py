# -*- coding: utf-8 -*-
"""Behavioral tests for LBS 20503 Energy and cost meter.

Tests 1-8 are the acceptance tests from the specification; the remaining
tests pin down edge behavior (implausible readings, output types, timer
re-arm, per-tick persistence).
"""

import pytest

TICK_KWH_1000W = 1.0 / 60.0  # 1000 W for one 60 s tick


# ----------------------------------------------------------------------
# 1. Constant 1000 W for 60 ticks at 0.25 euro/kWh -> 1.0 kWh, 0.25 euro
# ----------------------------------------------------------------------

def test_constant_load_one_hour(make_harness):
    h = make_harness()
    h.send(Power=1000.0, Price=0.25, FlatPrice=0.25)
    h.tick(60)

    assert h.out("EnergyKwh") == pytest.approx(1.0)
    assert h.out("CostEur") == pytest.approx(0.25)
    assert h.out("WeightedPrice") == pytest.approx(0.25)
    assert h.out("FlatAvgPrice") == pytest.approx(0.25)
    assert h.out("Ratio") == pytest.approx(1.0)


# ----------------------------------------------------------------------
# 2. All consumption in blocks below the average -> Ratio below 1
# ----------------------------------------------------------------------

def test_consumption_in_cheap_blocks_gives_ratio_below_one(make_harness):
    h = make_harness()
    # Cheap block: load runs. Expensive block: load off.
    # The flat reference (AvgPrice of the price module) stays at 0.25.
    h.send(Power=1000.0, Price=0.10, FlatPrice=0.25)
    h.tick(30)
    h.send(Power=0.0, Price=0.40, FlatPrice=0.25)
    h.tick(30)

    assert h.out("WeightedPrice") == pytest.approx(0.10)
    assert h.out("FlatAvgPrice") == pytest.approx(0.25)
    assert h.out("Ratio") == pytest.approx(0.4)
    assert h.out("Ratio") < 1.0
    assert h.out("SavingEur") > 0.0


# ----------------------------------------------------------------------
# 3. All consumption in blocks above the average -> Ratio above 1
# ----------------------------------------------------------------------

def test_consumption_in_expensive_blocks_gives_ratio_above_one(make_harness):
    h = make_harness()
    h.send(Power=0.0, Price=0.10, FlatPrice=0.25)
    h.tick(30)
    h.send(Power=1000.0, Price=0.40, FlatPrice=0.25)
    h.tick(30)

    assert h.out("WeightedPrice") == pytest.approx(0.40)
    assert h.out("Ratio") == pytest.approx(1.6)
    assert h.out("Ratio") > 1.0
    assert h.out("SavingEur") < 0.0


# ----------------------------------------------------------------------
# 4. Flat consumption across a varying price -> Ratio very close to 1
# ----------------------------------------------------------------------

def test_flat_consumption_gives_ratio_one(make_harness):
    h = make_harness()
    # Constant load across alternating cheap/expensive blocks whose mean
    # equals the flat reference.
    for _ in range(30):
        h.send(Power=1000.0, Price=0.10, FlatPrice=0.25)
        h.tick(1)
        h.send(Power=1000.0, Price=0.40, FlatPrice=0.25)
        h.tick(1)

    assert h.out("WeightedPrice") == pytest.approx(0.25, abs=1e-4)
    assert h.out("Ratio") == pytest.approx(1.0, abs=1e-3)


# ----------------------------------------------------------------------
# 5. Negative power (export) is excluded from both totals
# ----------------------------------------------------------------------

def test_negative_power_excluded_from_energy_and_cost(make_harness):
    h = make_harness()
    h.send(Power=1000.0, Price=0.25, FlatPrice=0.25)
    h.tick(10)
    h.send(Power=-2000.0, Price=0.25, FlatPrice=0.25)
    h.tick(10)

    # Only the 10 importing ticks count (outputs are rounded to 3 decimals,
    # the stores hold the exact accumulators) ...
    assert h.fw.stores["EnergyKwh"] == pytest.approx(10 * TICK_KWH_1000W)
    assert h.fw.stores["CostEur"] == pytest.approx(10 * TICK_KWH_1000W * 0.25)
    assert h.out("EnergyKwh") == pytest.approx(10 * TICK_KWH_1000W, abs=5e-4)
    # ... but the flat reference covers the whole window.
    assert h.fw.stores["FlatCount"] == pytest.approx(20.0)


# ----------------------------------------------------------------------
# 6. Reset clears everything including the flat reference
# ----------------------------------------------------------------------

def test_reset_clears_everything(make_harness):
    h = make_harness()
    h.send(Power=1000.0, Price=0.30, FlatPrice=0.25)
    h.tick(20)
    assert h.out("EnergyKwh") > 0.0
    assert h.out("FlatAvgPrice") > 0.0

    h.clock.advance(3600)
    h.send(Reset=1.0)

    assert h.out("EnergyKwh") == 0.0
    assert h.out("CostEur") == 0.0
    assert h.out("WeightedPrice") == 0.0
    assert h.out("FlatAvgPrice") == 0.0
    assert h.out("Ratio") == 0.0
    assert h.out("SavingEur") == 0.0
    assert h.out("Days") == 0.0
    for key in ("EnergyKwh", "CostEur", "FlatSum", "FlatCount"):
        assert h.fw.stores[key] == 0.0
    assert h.fw.stores["Since"] == h.clock.now


def test_any_change_of_reset_value_clears(make_harness):
    h = make_harness()
    h.send(Reset=1.0)  # 0 -> 1
    h.send(Power=1000.0, Price=0.25, FlatPrice=0.25)
    h.tick(5)
    assert h.out("EnergyKwh") > 0.0

    h.send(Reset=0.0)  # 1 -> 0 is also a change and must clear
    assert h.out("EnergyKwh") == 0.0


# ----------------------------------------------------------------------
# 7. Store values survive a restart and integration continues
# ----------------------------------------------------------------------

def test_restart_resumes_from_store(make_harness):
    h1 = make_harness()
    h1.send(Power=1000.0, Price=0.25, FlatPrice=0.25)
    h1.tick(30)
    persisted = dict(h1.fw.stores)
    assert persisted["EnergyKwh"] == pytest.approx(0.5)

    # Simulated restart: a fresh instance initialized from the persisted store.
    h2 = make_harness(store=persisted)
    assert h2.out("EnergyKwh") == pytest.approx(0.5)
    assert h2.fw.timers["Tick"] == 60

    h2.send(Power=1000.0, Price=0.25, FlatPrice=0.25)
    h2.tick(30)
    assert h2.out("EnergyKwh") == pytest.approx(1.0)
    assert h2.out("CostEur") == pytest.approx(0.25)
    # The measurement period start survives the restart too.
    assert h2.fw.stores["Since"] == persisted["Since"]


# ----------------------------------------------------------------------
# 8. Zero energy gives Ratio 0 rather than a division error
# ----------------------------------------------------------------------

def test_zero_energy_gives_ratio_zero(make_harness):
    h = make_harness()
    h.send(Power=0.0, Price=0.30, FlatPrice=0.25)
    h.tick(10)

    assert h.out("EnergyKwh") == 0.0
    assert h.out("WeightedPrice") == 0.0
    assert h.out("Ratio") == 0.0
    # The reference side keeps accumulating while the load is off.
    assert h.out("FlatAvgPrice") == pytest.approx(0.25)


def test_zero_flat_price_gives_ratio_zero(make_harness):
    h = make_harness()
    h.send(Power=1000.0, Price=0.25, FlatPrice=0.0)
    h.tick(10)

    assert h.out("WeightedPrice") == pytest.approx(0.25)
    assert h.out("FlatAvgPrice") == 0.0
    assert h.out("Ratio") == 0.0


# ----------------------------------------------------------------------
# Edge behavior beyond the eight acceptance tests
# ----------------------------------------------------------------------

def test_implausible_power_reading_keeps_previous_value(make_harness):
    h = make_harness()
    h.send(Power=1000.0, Price=0.25, FlatPrice=0.25)
    h.send(Power=25000000.0)  # implausible, must be ignored
    h.tick(6)

    assert h.out("EnergyKwh") == pytest.approx(6 * TICK_KWH_1000W)


def test_large_connection_is_measured(make_harness):
    h = make_harness()
    h.send(Power=250000.0, Price=0.25, FlatPrice=0.25)
    h.tick(60)
    assert h.out("EnergyKwh") == pytest.approx(250.0)


def test_nothing_is_counted_without_a_price(make_harness):
    # 20501 sets all prices to 0 without valid data. Energy used then is not free.
    h = make_harness()
    h.send(Power=1000.0, Price=0.25, FlatPrice=0.25)
    h.tick(60)
    h.send(Price=0.0, FlatPrice=0.0)
    h.tick(60)

    assert h.out("EnergyKwh") == pytest.approx(1.0)
    assert h.out("Ratio") == pytest.approx(1.0)
    assert h.out("SavingEur") == pytest.approx(0.0)
    assert h.out("Status").startswith(b"No price, not counting")

    h.send(Price=0.25, FlatPrice=0.25)
    h.tick(60)
    assert h.out("EnergyKwh") == pytest.approx(2.0)
    assert not h.out("Status").startswith(b"No price")


def test_flat_load_scores_one_with_negative_prices(make_harness):
    h = make_harness()
    for price in (0.30, -0.05, 0.20, -0.01):
        h.send(Power=1000.0, Price=price, FlatPrice=price)
        h.tick(60)

    assert h.out("FlatAvgPrice") == pytest.approx(0.11)
    assert h.out("Ratio") == pytest.approx(1.0)


def test_output_types_are_firmware_safe(make_harness):
    # The strict FakeFramework already raises on str/None; this pins the
    # exact types down explicitly.
    h = make_harness()
    h.send(Power=1000.0, Price=0.25, FlatPrice=0.25)
    h.tick(1)

    for key in ("EnergyKwh", "CostEur", "WeightedPrice", "FlatAvgPrice",
                "Ratio", "SavingEur", "Days"):
        assert isinstance(h.out(key), float), key
    assert isinstance(h.out("Heartbeat"), int)
    status = h.out("Status")
    assert isinstance(status, bytes)
    assert b"kWh" in status
    status.decode("iso-8859-15")


def test_heartbeat_toggles_and_timer_rearms(make_harness):
    h = make_harness()
    seen = []
    for _ in range(4):
        h.tick(1)
        seen.append(h.out("Heartbeat"))
        assert h.fw.timers["Tick"] == 60
    assert seen[0] != seen[1]
    assert seen[:2] == seen[2:]


def test_accumulators_persisted_every_tick(make_harness):
    h = make_harness()
    h.send(Power=600.0, Price=0.20, FlatPrice=0.25)
    h.fw.stores.clear()
    h.tick(1)

    assert set(h.fw.stores) == {"EnergyKwh", "CostEur", "FlatSum",
                                "FlatCount", "Since"}
    assert h.fw.stores["EnergyKwh"] == pytest.approx(0.01)
    assert h.fw.stores["CostEur"] == pytest.approx(0.002)


def test_days_tracks_measurement_period(make_harness):
    h = make_harness()
    h.clock.advance(86400 - 60)  # one day minus the tick the harness adds
    h.tick(1)
    assert h.out("Days") == pytest.approx(1.0, abs=0.01)
