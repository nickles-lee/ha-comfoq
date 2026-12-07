"""Properties that aiocomfoconnect doesn't define yet."""

from __future__ import annotations

from aiocomfoconnect.const import UNIT_NODECONFIGURATION, UNIT_VENTILATIONCONFIG, PdoType
from aiocomfoconnect.properties import Property

# The installed unbalance, in 0.1 %. Positive reduces the supply air (extract bias), negative reduces the extract air.
PROPERTY_UNBALANCE = Property(UNIT_VENTILATIONCONFIG, 0x01, 0x12, PdoType.TYPE_CN_INT16, scale=0.1)

# The airflow unit the unit displays and stores the airflow presets in: 1=kg/h, 2=l/s, 3=m³/h.
PROPERTY_AIRFLOW_UNIT = Property(UNIT_VENTILATIONCONFIG, 0x01, 0x0E, PdoType.TYPE_CN_UINT8)

# The menu level of the unit: 0=basic, 1=advanced, 2=installer.
PROPERTY_USER_LEVEL = Property(
    UNIT_NODECONFIGURATION,
    0x01,
    0x0A,
    PdoType.TYPE_CN_UINT8,
    options={0: "basic", 1: "advanced", 2: "installer"},
)
