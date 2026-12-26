# -*- coding: iso-8859-15 -*-
"""
HSL3 logic module 20503 - Energy and cost meter

Integrates the power of one load against the price of the running block and
publishes the numbers that answer whether price control actually works.

The number that matters is Ratio
--------------------------------
    WeightedPrice = CostEur / EnergyKwh      what this load actually paid
    FlatAvgPrice                             what it would have paid at a flat
                                             consumption profile
    Ratio = WeightedPrice / FlatAvgPrice

Below 1.00 means consumption moved to cheaper blocks. Above 1.00 means it did
not. Ratio is insensitive to weather, season and volume, which is exactly what
comparing monthly bills is not. Take a baseline before any steering is enabled;
unsteered consumption usually lands between 1.00 and 1.02.

Judge each load on its own instance. The house total is dominated by a flat
base load which will drown the effect of a heat pump.

Integration
-----------
Energy is integrated on a fixed one minute tick rather than on every incoming
telegram, so the result does not depend on how often the meter happens to
report. Power is treated as the average over the tick.

The flat reference is the time average of FlatPrice over the same period, so
both sides of the ratio cover exactly the same window. Connect the price of the
running block to both Price and FlatPrice: its time average is exactly what a
flat load would have paid. An average that looks ahead is not, because it
contains blocks that are not part of the window yet.

Module 20501 sets every price to exactly 0 when it has no valid data. While
both prices are 0 nothing is counted, otherwise that energy would look free.
Negative prices are real prices and do count.

Accumulators are retentive. A restart does not lose a month of measurement.
"""

import time

TICK_S = 60

# Ignore obviously bogus power readings. High enough for a large connection.
MAX_POWER_W = 10000000.0


class LogicModule:

    # ------------------------------------------------------------------
    # Life cycle
    # ------------------------------------------------------------------

    def __init__(self, hsl3):
        self.fw = hsl3
        self.logger = None
        self.debug = None

        self.power = 0.0
        self.price = 0.0
        self.flat_price = 0.0

        self.energy_kwh = 0.0
        self.cost_eur = 0.0
        self.flat_sum = 0.0        # sum of FlatPrice samples
        self.flat_count = 0.0      # number of samples
        self.since = 0.0           # epoch of the last reset

        self.heartbeat = 0

    def on_init(self, inputs, store):
        self.logger = self.fw.get_logger()
        self.debug = self.fw.create_debug_section()

        self._read_inputs(inputs)

        self.energy_kwh = self._as_number(store.value("EnergyKwh"), 0.0)
        self.cost_eur = self._as_number(store.value("CostEur"), 0.0)
        self.flat_sum = self._as_number(store.value("FlatSum"), 0.0)
        self.flat_count = self._as_number(store.value("FlatCount"), 0.0)
        self.since = self._as_number(store.value("Since"), 0.0)

        if self.since <= 0.0:
            self.since = time.time()

        self.debug.set("EnergyKwh", round(self.energy_kwh, 3))
        self.debug.timestamp("Init")

        self._publish()
        self.fw.set_timer("Tick", TICK_S)

    def on_calc(self, inputs):
        if inputs.changed("Reset"):
            self._reset()
            self._read_inputs(inputs)
            return

        self._read_inputs(inputs)

    def on_timer(self, timer):
        if timer.changed("Tick"):
            self._integrate()
            self._publish()
            self.fw.set_timer("Tick", TICK_S)

    # ------------------------------------------------------------------
    # Inputs
    # ------------------------------------------------------------------

    def _read_inputs(self, inputs):
        power = self._as_number(inputs.value("Power"), self.power)
        if -MAX_POWER_W < power < MAX_POWER_W:
            self.power = power

        self.price = self._as_number(inputs.value("Price"), self.price)
        self.flat_price = self._as_number(inputs.value("FlatPrice"), self.flat_price)

    # ------------------------------------------------------------------
    # Integration
    # ------------------------------------------------------------------

    def _integrate(self):
        """One tick of energy and cost. Import only: negative power is export
        and is not a purchase, so it does not belong in a purchase price."""
        if not self._has_price():
            return

        power = self.power if self.power > 0.0 else 0.0

        kwh = (power / 1000.0) * (TICK_S / 3600.0)
        self.energy_kwh += kwh
        self.cost_eur += kwh * self.price

        # The flat reference is the time average over the same window, so it
        # must be sampled every tick regardless of whether anything was used
        self.flat_sum += self.flat_price
        self.flat_count += 1.0

        self.fw.set_store("EnergyKwh", float(self.energy_kwh))
        self.fw.set_store("CostEur", float(self.cost_eur))
        self.fw.set_store("FlatSum", float(self.flat_sum))
        self.fw.set_store("FlatCount", float(self.flat_count))
        self.fw.set_store("Since", float(self.since))

    def _has_price(self):
        return self.price != 0.0 or self.flat_price != 0.0

    def _reset(self):
        self.energy_kwh = 0.0
        self.cost_eur = 0.0
        self.flat_sum = 0.0
        self.flat_count = 0.0
        self.since = time.time()

        self.fw.set_store("EnergyKwh", 0.0)
        self.fw.set_store("CostEur", 0.0)
        self.fw.set_store("FlatSum", 0.0)
        self.fw.set_store("FlatCount", 0.0)
        self.fw.set_store("Since", float(self.since))

        self.debug.log("Accumulators reset")
        self._publish()

    # ------------------------------------------------------------------
    # Publishing
    # ------------------------------------------------------------------

    def _publish(self):
        weighted = self.cost_eur / self.energy_kwh if self.energy_kwh > 0.0 else 0.0
        flat = self.flat_sum / self.flat_count if self.flat_count > 0.0 else 0.0
        ratio = weighted / flat if flat > 0.0 and weighted > 0.0 else 0.0
        days = (time.time() - self.since) / 86400.0 if self.since > 0.0 else 0.0

        self.heartbeat = 1 - self.heartbeat

        self.fw.set_output("EnergyKwh", float(round(self.energy_kwh, 3)))
        self.fw.set_output("CostEur", float(round(self.cost_eur, 3)))
        self.fw.set_output("WeightedPrice", float(round(weighted, 5)))
        self.fw.set_output("FlatAvgPrice", float(round(flat, 5)))
        self.fw.set_output("Ratio", float(round(ratio, 4)))
        self.fw.set_output("SavingEur", float(round((flat - weighted) * self.energy_kwh, 2)))
        self.fw.set_output("Days", float(round(days, 2)))
        self.fw.set_output("Heartbeat", int(self.heartbeat))
        status = "{0} kWh, ratio {1}, {2} days".format(
            round(self.energy_kwh, 1), round(ratio, 3), round(days, 1))
        if not self._has_price():
            status = "No price, not counting - " + status
        self.fw.set_output("Status", status.encode("iso-8859-15", "replace"))

        self.debug.set("EnergyKwh", round(self.energy_kwh, 2))
        self.debug.set("CostEur", round(self.cost_eur, 2))
        self.debug.set("WeightedPrice", round(weighted, 4))
        self.debug.set("FlatAvgPrice", round(flat, 4))
        self.debug.set("Ratio", round(ratio, 4))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _as_number(self, value, default):
        try:
            if value is None:
                return default
            if isinstance(value, bytes):
                value = value.decode("iso-8859-15", "replace")
            return float(value)
        except (TypeError, ValueError):
            return default
