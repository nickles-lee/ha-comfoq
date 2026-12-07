"""Constants for the ComfoQ integration."""

from aiocomfoconnect.const import ProductId

DOMAIN = "comfoq"

CONF_LOCAL_UUID = "local_uuid"
CONF_UUID = "uuid"
CONF_MODEL_OVERRIDE = "model_override"

CONF_ADAPTIVE_AIRFLOW = "adaptive_airflow"
CONF_ADAPTIVE_SLOT = "adaptive_slot"
CONF_ADAPTIVE_ORIGINAL = "adaptive_original"
CONF_ADAPTIVE_ORIGINAL_UNIT = "adaptive_original_unit"
CONF_ADAPTIVE_LAST = "adaptive_last"
CONF_ADAPTIVE_KEEP_MANUAL = "adaptive_keep_manual"
DEFAULT_ADAPTIVE_SLOT = "medium"

SERVICE_START_BOOST = "start_boost"
SERVICE_SET_AWAY = "set_away"
ATTR_DURATION = "duration"
ATTR_UNTIL = "until"
ATTR_ENABLED = "enabled"

# Bits of the running preset timers in SENSOR_PRESET_TIMERS.
BOOST_TIMER_BIT = 1 << 6
AWAY_TIMER_BIT = 1 << 11

# The model of a node that doesn't tell its model itself, by product id, as the official app names it. The app calls
# product 5 "ComfoConnect Gateway", but that is the ComfoConnect LAN C, and writes "ComfoConnect PRO" in capitals.
PRODUCT_MODELS = {
    ProductId.COMFOAIRQ: "ComfoAir Q",
    ProductId.COMFOSENSE: "ComfoSense C",
    ProductId.COMFOSWITCH: "ComfoSwitch C",
    ProductId.OPTIONBOX: "Option Box",
    ProductId.ZEHNDERGATEWAY: "ComfoConnect LAN C",
    ProductId.COMFOCOOL: "ComfoCool Q600",
    ProductId.KNXGATEWAY: "ComfoConnect KNX C",
    ProductId.COMFOAIRFLEX: "ComfoAir Flex",
    ProductId.COMFOAIRFLEXCONNECTIONBOARD: "ComfoAir WiFi Connection Module",
    ProductId.CO2SENSOR: "CO2 Sensor C",
    ProductId.COMFOVARNGMAINNODE: "ComfoVar NG Main Node",
    ProductId.COMFOVARNGPERIPHERALNODE: "ComfoVar NG Peripheral Node",
    ProductId.COMFOCLIME: "ComfoClime",
    ProductId.COMFODRY: "ComfoDry",
    ProductId.COMFOPOST: "ComfoPost",
    ProductId.COMFOCONNECTPRO: "ComfoConnect Pro",
}
