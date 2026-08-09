# -*- coding: utf-8 -*-
"""Fake HSL3 framework mirroring the API surface documented in the Gira
HSL3 SDK: Hsl3Framework, Hsl3Slots/Hsl3Slot and Hsl3DebugSection.

The fakes are deliberately strict where the firmware is strict:
set_output / set_store reject str and None, exactly like the HomeServer,
so a test run also proves the bytes-encoding rule for string outputs.
"""

import importlib.util
import logging
import os
import time

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULE_PATH = os.path.join(REPO_ROOT, "hsl3_20503_cost_meter.py")

TICK_S = 60


def _load_module():
    spec = importlib.util.spec_from_file_location("hsl3_20503_cost_meter", MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeSlot:
    def __init__(self, value, changed=False):
        self.value = value
        self.changed = changed


class FakeSlots:
    """Access by identifier key or 1-based index, like Hsl3Slots."""

    def __init__(self, values, changed_keys=()):
        self._order = list(values.keys())
        self._slots = {
            key: FakeSlot(val, key in changed_keys) for key, val in values.items()
        }

    def __getitem__(self, key_or_index):
        return self.get(key_or_index)

    def get(self, key_or_index):
        if isinstance(key_or_index, int):
            return self._slots[self._order[key_or_index - 1]]
        return self._slots[key_or_index]

    def keys(self):
        return list(self._order)

    def value(self, key_or_index):
        try:
            return self.get(key_or_index).value
        except (KeyError, IndexError):
            return None

    def changed(self, key_or_index):
        try:
            return self.get(key_or_index).changed
        except (KeyError, IndexError):
            return False


class FakeDebugSection:
    def __init__(self):
        self.fields = {}
        self.logs = []

    def set(self, name, value):
        self.fields[name] = value

    def inc(self, name, value=1):
        self.fields[name] = self.fields.get(name, 0) + value

    def avg(self, name, value):
        self.fields[name] = value

    def timestamp(self, name, value=None):
        self.fields[name] = value

    def log(self, msg):
        self.logs.append(msg)

    def exception(self, msg):
        self.logs.append(msg)


class FakeFramework:
    """Strict fake of Hsl3Framework: only float, int and bytes pass."""

    def __init__(self):
        self.outputs = {}
        self.output_history = []
        self.stores = {}
        self.timers = {}
        self.debug = FakeDebugSection()

    def _check(self, what, key, value):
        if value is None or isinstance(value, str):
            raise ValueError(
                "%s %r: %r is not allowed, use float, int or bytes"
                % (what, key, type(value).__name__)
            )
        if not isinstance(value, (int, float, bytes)):
            raise ValueError("%s %r: unsupported type %r" % (what, key, type(value)))

    def set_output(self, key, value):
        self._check("output", key, value)
        self.outputs[key] = value
        self.output_history.append((key, value))

    def set_store(self, key, value):
        self._check("store", key, value)
        self.stores[key] = value

    def set_timer(self, key, seconds):
        self.timers[key] = seconds

    def run_in_context(self, callback, params):
        callback(*params)

    def get_logger(self, host=None, port=None, console=False, level=logging.INFO):
        return logging.getLogger("fake-hsl3")

    def create_debug_section(self):
        return self.debug

    def get_instance(self, instance_id):
        return None

    def get_context_id(self):
        return "test"

    def get_instance_id(self):
        return 1

    def get_module_id(self):
        return 20503


class FakeClock:
    def __init__(self, start=1700000000.0):
        self.now = float(start)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


INPUT_DEFAULTS = {"Power": 0.0, "Price": 0.0, "FlatPrice": 0.0, "Reset": 0.0}
STORE_DEFAULTS = {
    "EnergyKwh": 0.0,
    "CostEur": 0.0,
    "FlatSum": 0.0,
    "FlatCount": 0.0,
    "Since": 0.0,
}


class Harness:
    """Drives one LogicModule instance the way the firmware would:
    on_init once, telegrams via on_calc, ticks via on_timer.
    The clock advances 60 s per tick."""

    def __init__(self, module, clock, store=None, inputs=None):
        self.clock = clock
        self.fw = FakeFramework()
        self.lm = module.LogicModule(self.fw)
        self.inputs = dict(INPUT_DEFAULTS)
        if inputs:
            self.inputs.update(inputs)
        store_values = dict(STORE_DEFAULTS)
        if store:
            store_values.update(store)
        self.lm.on_init(FakeSlots(self.inputs), FakeSlots(store_values))

    def send(self, **kwargs):
        """Deliver input telegrams; the named inputs carry the changed flag."""
        self.inputs.update(kwargs)
        self.lm.on_calc(FakeSlots(self.inputs, changed_keys=set(kwargs)))

    def tick(self, n=1):
        for _ in range(n):
            self.clock.advance(TICK_S)
            self.lm.on_timer(FakeSlots({"Tick": TICK_S}, changed_keys={"Tick"}))

    def out(self, key):
        return self.fw.outputs[key]


@pytest.fixture
def module():
    return _load_module()


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(time, "time", fake)
    return fake


@pytest.fixture
def make_harness(module, clock):
    def factory(store=None, inputs=None):
        return Harness(module, clock, store=store, inputs=inputs)

    return factory
