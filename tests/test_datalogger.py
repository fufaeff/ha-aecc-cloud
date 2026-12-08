"""Inverters hang under a Datalogger device (via_device) built from getDeviceBySn."""
from __future__ import annotations

import asyncio
import sys

import pytest

DOMAIN = "aecc_cloud_plugin"
INV_SN = "80311608140057"
DL_SN = "W5C6354413"


class FakeHub:
    def __init__(self, datalog_sn=DL_SN):
        self.senceId = "82979"
        self.plant_name = "Garazh"
        self.plants = []
        self.total_data = {}
        self.device_data = {}
        self.entities = []
        self.datalog_sn = datalog_sn

    def add_entity(self, entity):
        self.entities.append(entity)

    async def fetch_device_info(self, device_type, device_sn):
        res = {
            "deviceType": device_type,
            "updateFreq": "5min",
            "displayMap": {
                "Device Model": "SP100-12000-48",
                "Device Firmware 1 Version": "V1.0.58",
                "Serial Number": device_sn,
            },
        }
        if self.datalog_sn:
            res["datalogSn"] = self.datalog_sn
            res["displayMap"]["datalog sn"] = self.datalog_sn
        self.device_data[device_sn] = res
        return res

    def get_setting_item(self, *a, **k):
        return None

    def get_setting_choice(self, *a, **k):
        return None


def _build(hub, data=None):
    sys.modules.pop("aecc_plugin.device_entity_manager", None)
    from aecc_plugin.device_entity_manager import DeviceEntityManager

    manager = DeviceEntityManager(object(), hub)
    created = asyncio.run(manager.create_entities_from_data(data or {"solarSn": INV_SN, "solarType": 55}))
    return manager, [e for platform in created.values() for e in platform]


@pytest.fixture
def built(entry_module):
    hub = FakeHub()
    manager, entities = _build(hub)
    return hub, manager, entities


def test_datalogger_device_created(built):
    _, manager, _ = built
    assert [d.device_sn for d in manager.dataloggers] == [DL_SN]
    info = manager.dataloggers[0].device_info
    assert info["identifiers"] == {(DOMAIN, DL_SN)}
    assert info["name"] == f"Datalogger {DL_SN}"
    assert info["model"] == "Datalogger"
    assert "via_device" not in info


def test_inverter_entities_point_to_datalogger(built):
    _, _, entities = built
    inverter_entities = [e for e in entities if e.device.device_sn == INV_SN]
    assert inverter_entities
    for entity in inverter_entities:
        info = entity.device_info
        assert info["via_device"] == (DOMAIN, DL_SN), type(entity).__name__
        assert info["model"] == "SP100-12000-48"
        assert info["sw_version"] == "V1.0.58"
        assert info["serial_number"] == INV_SN


def test_inverter_device_info_identical_for_all_entities(built):
    """Master and storage share an HA device: their registry info must not flip-flop."""
    _, _, entities = built
    infos = {repr(sorted(e.device_info.items())) for e in entities if e.device.device_sn == INV_SN}
    assert len(infos) == 1


def test_datalogger_sensors(built):
    hub, manager, entities = built
    dl_entities = [e for e in entities if e.device.device_sn == DL_SN]
    assert {e.name for e in dl_entities} == {"Serial Number", "Update Frequency"}
    for e in dl_entities:
        e.update_data({}, {}, {})
    states = {e.name: e.native_value for e in dl_entities}
    assert states == {"Serial Number": DL_SN, "Update Frequency": "5min"}
    assert all(e.unique_id.startswith("aecc_w5c6354413_") for e in dl_entities)


def test_no_datalogger_when_cloud_has_none(entry_module):
    hub = FakeHub(datalog_sn=None)
    manager, entities = _build(hub)
    assert manager.dataloggers == []
    assert all("via_device" not in e.device_info for e in entities)


def test_one_datalogger_for_inverter_and_meter(entry_module):
    hub = FakeHub()
    manager, _ = _build(hub, {"solarSn": INV_SN, "solarType": 55, "emSn": "EM1", "emType": 7})
    assert len(manager.dataloggers) == 1
    assert sorted(manager.dataloggers[0].inverter_sns) == sorted(["EM1", INV_SN])
