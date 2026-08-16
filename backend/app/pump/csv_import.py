"""Reading a fuel-management controller's export file.

Piusi's MC Box / Self Service family exports transactions to a USB stick
or through its desktop software, and the exact layout varies by model,
firmware and the language the unit is configured in. Rather than hard-code
one vendor's spelling, this sniffs the delimiter and matches columns
against a list of known aliases — and lets an explicit mapping override
everything when the guess is wrong.

`preview` parses without writing anything, so an unfamiliar file can be
checked before it is allowed to create fills. Getting this wrong would
put fabricated litres into a record people are answerable for, so the
default posture is: parse, show, then commit.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime

from app.pump.service import DispenseEvent

# Column aliases seen across Piusi exports (English/Italian firmwares) and
# comparable controllers. Lower-cased and stripped before comparison.
ALIASES: dict[str, tuple[str, ...]] = {
    "external_ref": (
        "n", "no", "num", "number", "id", "record", "rec", "transaction",
        "transaction no", "transaction number", "erogazione", "n.", "n°",
        "progressivo", "seq", "sequence", "index",
    ),
    "dispensed_at": (
        "date", "datetime", "date time", "date/time", "data", "data ora",
        "timestamp", "date and time", "when",
    ),
    "date_only": ("date", "data", "giorno"),
    "time_only": ("time", "ora", "hour"),
    "liters": (
        "litres", "liters", "litri", "quantity", "qty", "volume", "amount",
        "dispensed", "erogato", "l", "lt", "litres dispensed",
    ),
    "tag_code": (
        "tag", "key", "ibutton", "rfid", "badge", "chiave", "vehicle",
        "vehicle code", "vehicle id", "plate", "targa", "mezzo", "user key",
        "tag code", "code",
    ),
    "user_code": (
        "user", "driver", "operator", "utente", "autista", "pin", "user id",
        "user code", "driver code",
    ),
    "odometer_km": (
        "km", "odometer", "odo", "mileage", "kilometers", "kilometres",
        "chilometri", "contakm", "hours", "ore", "counter reading",
    ),
    "nozzle": ("nozzle", "pump", "gun", "pistola", "erogatore", "dispenser"),
}

DATE_FORMATS = (
    "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%y %H:%M",
    "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M",
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S",
    "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
    "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y",
)


class ParseError(Exception):
    pass


@dataclass
class ParsedFile:
    events: list[DispenseEvent]
    mapping: dict[str, str]      # our field -> the file's column name
    headers: list[str]
    skipped: list[str]
    delimiter: str


def _norm(s: str) -> str:
    return re.sub(r"[\s_.\-]+", " ", (s or "").strip().lower()).strip(" :#")


def _sniff_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        # Piusi units configured for European locales usually emit ';'.
        return ";" if sample.count(";") > sample.count(",") else ","


def _match_columns(headers: list[str]) -> dict[str, str]:
    """Best-effort field -> column mapping. Exact alias hits win over
    substring hits, so a 'Vehicle km' column can't steal the tag slot."""
    normalised = {h: _norm(h) for h in headers}
    mapping: dict[str, str] = {}

    # Split date and time columns are resolved BEFORE the general pass.
    # Otherwise a lone "Date" column matches `dispensed_at`, the "Time"
    # beside it is ignored, and every fill on a given day collapses to
    # midnight — which silently destroys ordering and the rapid-refill
    # check without anything looking wrong.
    split_date = next((h for h, n in normalised.items() if n in ALIASES["date_only"]), None)
    split_time = next((h for h, n in normalised.items() if n in ALIASES["time_only"]), None)
    if split_date and split_time:
        mapping["date_only"] = split_date
        mapping["time_only"] = split_time

    for field, aliases in ALIASES.items():
        if field in ("date_only", "time_only"):
            continue
        if field == "dispensed_at" and "date_only" in mapping:
            continue
        for header, norm in normalised.items():
            if header in mapping.values():
                continue
            if norm in aliases:
                mapping[field] = header
                break
        if field in mapping:
            continue
        for header, norm in normalised.items():
            if header in mapping.values():
                continue
            if any(a in norm for a in aliases if len(a) > 2):
                mapping[field] = header
                break

    return mapping


def _parse_number(value: str) -> float:
    """Handle both 1,234.56 and the European 1.234,56."""
    v = (value or "").strip().replace(" ", "")
    v = re.sub(r"[^\d,.\-]", "", v)
    if not v:
        raise ValueError("empty")
    if "," in v and "." in v:
        # Whichever separator is rightmost is the decimal one.
        v = v.replace(".", "").replace(",", ".") if v.rfind(",") > v.rfind(".") else v.replace(",", "")
    elif "," in v:
        v = v.replace(",", ".")
    return float(v)


def _parse_datetime(value: str) -> datetime:
    v = (value or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(v, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(v)
    except ValueError as exc:
        raise ValueError(f"unrecognised date {v!r}") from exc


def parse(content: bytes, override: dict[str, str] | None = None) -> ParsedFile:
    """Parse an export into dispense events without touching the database."""
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ParseError("Could not read the file as text")

    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ParseError("The file is empty")

    delimiter = _sniff_delimiter("\n".join(lines[:20]))
    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    headers = [h for h in (reader.fieldnames or []) if h is not None]
    if not headers:
        raise ParseError("No column headers found")

    mapping = _match_columns(headers)
    if override:
        mapping.update({k: v for k, v in override.items() if v})

    missing = [f for f in ("liters",) if f not in mapping]
    if "dispensed_at" not in mapping and "date_only" not in mapping:
        missing.append("dispensed_at")
    if missing:
        raise ParseError(
            "Couldn't find these columns: "
            + ", ".join(missing)
            + ". Columns in the file: "
            + ", ".join(headers)
        )

    events: list[DispenseEvent] = []
    skipped: list[str] = []

    for i, row in enumerate(reader, start=2):
        try:
            liters = _parse_number(row.get(mapping["liters"], ""))
            if "dispensed_at" in mapping:
                when = _parse_datetime(row.get(mapping["dispensed_at"], ""))
            else:
                when = _parse_datetime(
                    f"{row.get(mapping['date_only'], '')} {row.get(mapping['time_only'], '')}".strip()
                )

            odometer = None
            if "odometer_km" in mapping:
                try:
                    odometer = int(_parse_number(row.get(mapping["odometer_km"], "")))
                except ValueError:
                    odometer = None

            ref = (row.get(mapping.get("external_ref", ""), "") or "").strip()
            if not ref:
                # No transaction number in the file — synthesise a stable
                # one so re-importing still can't duplicate. Timestamp and
                # litres together are unique in practice for one nozzle.
                ref = f"{when.strftime('%Y%m%d%H%M%S')}-{liters:.2f}"

            events.append(DispenseEvent(
                external_ref=ref,
                dispensed_at=when,
                liters=liters,
                tag_code=(row.get(mapping.get("tag_code", ""), "") or "").strip() or None,
                user_code=(row.get(mapping.get("user_code", ""), "") or "").strip() or None,
                nozzle=(row.get(mapping.get("nozzle", ""), "") or "").strip() or None,
                odometer_km=odometer,
                raw={k: v for k, v in row.items() if k},
            ))
        except (ValueError, KeyError) as exc:
            skipped.append(f"line {i}: {exc}")

    if not events and skipped:
        raise ParseError(
            "No usable rows. First problems: " + "; ".join(skipped[:3])
        )

    return ParsedFile(
        events=events, mapping=mapping, headers=headers,
        skipped=skipped, delimiter=delimiter,
    )
