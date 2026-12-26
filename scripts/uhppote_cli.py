#!/usr/bin/env python3
"""Standalone stdlib-only CLI for UHPPOTE / WGACCESS controllers.

Reuses custom_components/uhppote/{const,protocol,cards_store}.py without
loading __init__.py (so Home Assistant is not required).
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
from pathlib import Path
import sys
import types

REPO_ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = REPO_ROOT / "custom_components" / "uhppote"


def _load_uhppote_modules():
    pkg_name = "_uhppote_standalone"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(PKG_DIR)]
        sys.modules[pkg_name] = pkg
    import importlib

    const = importlib.import_module(f"{pkg_name}.const")
    protocol = importlib.import_module(f"{pkg_name}.protocol")
    cards_store = importlib.import_module(f"{pkg_name}.cards_store")
    return const, protocol, cards_store


_const, _proto, _cards = _load_uhppote_modules()


async def _cmd_discover(args: argparse.Namespace) -> int:
    found = await _proto.async_discover_controllers(
        broadcast_addr=args.broadcast,
        port=args.port,
        timeout=args.timeout,
        verify_unicast=not args.no_verify,
    )
    if not found:
        print("No controllers discovered.")
        return 1
    for info in found:
        print(
            f"SN={info.serial} (0x{info.serial:08x}) "
            f"ip={info.ip} mask={info.subnet_mask} gw={info.gateway} "
            f"mac={info.mac} fw=v{info.firmware_version} ({info.firmware_date})"
        )
    return 0


async def _cmd_status(args: argparse.Namespace) -> int:
    rc = 0
    for ip in args.ips:
        client = _proto.UhppoteClient(host=ip, port=args.port, timeout=1.5, retries=1)
        try:
            info = await client.get_controller()
            status = await client.get_status()
            t_dt, t_raw = await client.get_time()
            cards = await client.get_cards_count()
            ev_idx = await client.get_event_index()
            listener = await client.get_listener()
            doors = [await client.get_door_control(d) for d in (1, 2, 3, 4)]
            active = await client.detect_active_doors(sample_last=200)
        except _proto.UhppoteError as err:
            print(f"{ip}: ERROR {err}")
            rc = 1
            continue

        now_local = datetime.now().replace(microsecond=0)
        drift_s = (
            f"{(status.controller_time - now_local).total_seconds():+.1f}s"
            if status.controller_time is not None
            else "INVALID"
        )
        print(
            f"\n=== {info.ip} | SN={info.serial} (0x{info.serial:08x}) | "
            f"MAC={info.mac} | fw=v{info.firmware_version} ({info.firmware_date}) ==="
        )
        print(
            f"  Clock (0x32): {t_raw} | Status clock (0x20): {status.raw_time} | "
            f"Drift: {drift_s} | sys_err=0x{status.system_error:02x} (rtc_fault={status.rtc_fault})"
        )
        print(
            f"  Cards: {cards} | Last event: #{status.last_event.index} "
            f"door={status.last_event.door} card={status.last_event.card_id} "
            f"granted={status.last_event.granted} reason={status.last_event.reason} ({status.last_event.reason_code}) "
            f"ts={status.last_event.raw_timestamp} | Stored ptr (0xB4): #{ev_idx}"
        )
        print(
            f"  Listener (0x92): {listener.ip}:{listener.port} (interval={listener.interval}) | "
            f"Active doors (last 200 events): {active}"
        )
        door_desc = ", ".join(
            f"D{d.door}:{d.mode_name}/{d.delay_seconds}s"
            f"(sensor={int(status.door_sensors[d.door - 1])},btn={int(status.door_buttons[d.door - 1])},relay={int(status.relay_active(d.door))})"
            for d in doors
        )
        print(f"  Doors: {door_desc}")
    return rc


async def _cmd_sync_clock(args: argparse.Namespace) -> int:
    rc = 0
    for ip in args.ips:
        client = _proto.UhppoteClient(host=ip, port=args.port, timeout=1.5, retries=1)
        try:
            info = await client.get_controller()
            before_status = await client.get_status()
            target_now = datetime.now()
            echoed_dt, echoed_raw = await client.set_time(target_now)
            after_status = await client.get_status()
            await asyncio.sleep(args.verify_wait)
            later_status = await client.get_status()
        except _proto.UhppoteError as err:
            print(f"{ip}: ERROR {err}")
            rc = 1
            continue

        ticked = (
            later_status.controller_time is not None
            and after_status.controller_time is not None
            and (later_status.controller_time - after_status.controller_time).total_seconds()
            >= max(1.0, args.verify_wait - 1.5)
        )
        print(
            f"\n=== Clock Sync: {info.ip} (SN={info.serial}, fw=v{info.firmware_version}) ==="
        )
        print(
            f"  Before:   raw={before_status.raw_time} | sys_err=0x{before_status.system_error:02x} | rtc_fault={before_status.rtc_fault}"
        )
        print(
            f"  Target:   {target_now.strftime('%Y-%m-%d %H:%M:%S')} | Echoed: {echoed_raw} (valid={echoed_dt is not None})"
        )
        print(
            f"  After:    raw={after_status.raw_time} | sys_err=0x{after_status.system_error:02x} | rtc_fault={after_status.rtc_fault}"
        )
        print(
            f"  +{args.verify_wait:.1f}s:    raw={later_status.raw_time} | sys_err=0x{later_status.system_error:02x} | rtc_fault={later_status.rtc_fault} | ticked={ticked}"
        )
    return rc


async def _cmd_export_cards(args: argparse.Namespace) -> int:
    client = _proto.UhppoteClient(host=args.ip, port=args.port, timeout=1.5, retries=1)
    info = await client.get_controller()
    cards = await client.list_cards()
    store = _cards.CardsStore(args.out)
    out_path = store.export_cards(cards)
    print(
        f"Exported {len(cards)} cards from {info.ip} (SN={info.serial}) to {out_path}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="UHPPOTE / WGACCESS CLI")
    parser.add_argument("--port", type=int, default=_const.DEFAULT_PORT)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_disc = sub.add_parser("discover", help="Broadcast UDP 0x94 discovery")
    p_disc.add_argument("--broadcast", default="255.255.255.255")
    p_disc.add_argument("--timeout", type=float, default=1.5)
    p_disc.add_argument("--no-verify", action="store_true")

    p_status = sub.add_parser("status", help="Query status and config (read-only)")
    p_status.add_argument("ips", nargs="+")

    p_sync = sub.add_parser(
        "sync-clock", help="Sync controller clock(s) to local time (0x30) and verify"
    )
    p_sync.add_argument("ips", nargs="+")
    p_sync.add_argument("--verify-wait", type=float, default=3.0)

    p_exp = sub.add_parser(
        "export-cards", help="Read cards and merge into uhppote_cards.yaml"
    )
    p_exp.add_argument("ip")
    p_exp.add_argument("--out", default="uhppote_cards.yaml")

    args = parser.parse_args()
    if args.cmd == "discover":
        return asyncio.run(_cmd_discover(args))
    if args.cmd == "status":
        return asyncio.run(_cmd_status(args))
    if args.cmd == "sync-clock":
        return asyncio.run(_cmd_sync_clock(args))
    if args.cmd == "export-cards":
        return asyncio.run(_cmd_export_cards(args))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
