import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import ble_client, text_sensor


DEPENDENCIES = ["ble_client"]
AUTO_LOAD = ["text_sensor"]

CONF_BLE_CLIENT_ID = "ble_client_id"
CONF_STATUS = "status"

thermo_printer_ns = cg.esphome_ns.namespace("thermo_printer")
ThermoPrinter = thermo_printer_ns.class_(
    "ThermoPrinter",
    ble_client.BLEClientNode,
    cg.Component,
)

CONFIG_SCHEMA = (
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(ThermoPrinter),
            cv.Optional(CONF_STATUS): text_sensor.text_sensor_schema(),
        }
    )
    .extend(ble_client.BLE_CLIENT_SCHEMA)
    .extend(cv.COMPONENT_SCHEMA)
)


async def to_code(config):
    var = await ble_client.new_ble_node_component(config)

    if CONF_STATUS in config:
        status = await text_sensor.new_text_sensor(config[CONF_STATUS])
        cg.add(var.set_status_text_sensor(status))
