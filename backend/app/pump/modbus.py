"""Polling a controller over Modbus RTU/TCP.

Optional and off by default, for two reasons.

First, `pymodbus` is not in requirements — install it only if you need
this path, and the loop degrades to a log line rather than crashing the
app if it's absent.

Second and more importantly: **the register map is not shipped.**
Addresses differ between models and firmware revisions, and a wrong
address doesn't fail, it returns a plausible number. Litres invented that
way would flow straight into fills and flags that people are held to.
So the map comes from your unit's manual, via MODBUS_REGISTERS, and the
poller refuses to run without it.

Expected shape:

    {"totalizer":   {"address": 40001, "words": 2, "scale": 0.01},
     "last_txn":    {"address": 40010, "words": 1, "scale": 1},
     "last_liters": {"address": 40011, "words": 2, "scale": 0.01},
     "last_tag":    {"address": 40020, "words": 4, "type": "string"}}

Only `totalizer` is required — on its own it already gives the meter
cross-check, which is the highest-value read. Per-transaction registers
add live dispense capture on units that expose them.
"""

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.pump import PumpDevice
from app.pump.service import DispenseEvent, ingest

log = logging.getLogger("fuelwatch.modbus")


def _decode(words: list[int], spec: dict) -> float | str:
    if spec.get("type") == "string":
        raw = b"".join(w.to_bytes(2, "big") for w in words)
        return raw.decode("ascii", errors="ignore").strip("\x00 ").strip()
    value = 0
    for w in words:  # big-endian word order; flip here if your unit differs
        value = (value << 16) | w
    return value * float(spec.get("scale", 1))


async def _read(client, spec: dict, unit: int):
    count = int(spec.get("words", 1))
    address = int(spec["address"])
    # 4xxxx addresses are holding registers; Modbus is zero-based on the wire.
    if address >= 40001:
        address -= 40001
    result = await client.read_holding_registers(address, count=count, slave=unit)
    if result.isError():
        raise IOError(f"Modbus read failed at {spec['address']}")
    return _decode(list(result.registers), spec)


async def poll_loop() -> None:
    if not settings.MODBUS_ENABLED:
        return

    registers = settings.modbus_registers
    if "totalizer" not in registers:
        log.warning(
            "MODBUS_ENABLED is on but MODBUS_REGISTERS has no 'totalizer' entry — "
            "refusing to poll rather than guess addresses. Copy them from the "
            "device manual."
        )
        return

    try:
        if settings.MODBUS_MODE == "tcp":
            from pymodbus.client import AsyncModbusTcpClient as Client
            make_client = lambda: Client(settings.MODBUS_HOST, port=settings.MODBUS_TCP_PORT)
        else:
            from pymodbus.client import AsyncModbusSerialClient as Client
            make_client = lambda: Client(
                port=settings.MODBUS_PORT, baudrate=settings.MODBUS_BAUDRATE
            )
    except ImportError:
        log.warning("MODBUS_ENABLED is on but pymodbus isn't installed — skipping")
        return

    last_txn: str | None = None

    while True:
        try:
            client = make_client()
            await client.connect()
            try:
                async with AsyncSessionLocal() as db:
                    device = (
                        await db.execute(
                            select(PumpDevice).where(
                                PumpDevice.serial_no == settings.MODBUS_DEVICE_SERIAL
                            )
                        )
                    ).scalar_one_or_none()
                    if device is None:
                        log.warning(
                            "No pump device with serial %s", settings.MODBUS_DEVICE_SERIAL
                        )
                        await asyncio.sleep(settings.MODBUS_POLL_SECONDS)
                        continue

                    total = await _read(client, registers["totalizer"], settings.MODBUS_UNIT_ID)
                    device.totalizer_liters = float(total)
                    device.totalizer_at = datetime.now(timezone.utc)
                    device.last_seen_at = datetime.now(timezone.utc)
                    await db.commit()

                    # Per-transaction capture, when the unit exposes it.
                    if "last_txn" in registers and "last_liters" in registers:
                        txn = str(
                            await _read(client, registers["last_txn"], settings.MODBUS_UNIT_ID)
                        )
                        if txn and txn != last_txn:
                            liters = float(
                                await _read(
                                    client, registers["last_liters"], settings.MODBUS_UNIT_ID
                                )
                            )
                            tag = None
                            if "last_tag" in registers:
                                tag = str(
                                    await _read(
                                        client, registers["last_tag"], settings.MODBUS_UNIT_ID
                                    )
                                ) or None
                            if liters > 0:
                                await ingest(db, device, [DispenseEvent(
                                    external_ref=txn,
                                    dispensed_at=datetime.now(timezone.utc),
                                    liters=liters,
                                    tag_code=tag,
                                    raw={"source": "modbus", "txn": txn},
                                )], import_batch="modbus")
                            last_txn = txn
            finally:
                client.close()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a flaky RS-485 line must not kill the app
            log.warning("modbus poll failed: %s", exc)

        await asyncio.sleep(settings.MODBUS_POLL_SECONDS)
