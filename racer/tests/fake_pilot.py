"""Stands in for `jbot-track race` in the server tests: same options, scripted behaviour."""

import argparse
import asyncio
import sys

from websockets.asyncio.client import connect

from jbot_racing_wire import Drive, MapPose, PilotView, RunStatus, WheelCalibration, encode_client


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--racer")
    commands = parser.add_subparsers(dest="command")
    race = commands.add_parser("race")
    race.add_argument("--preset")
    race.add_argument("--laps", type=int)
    race.add_argument("--run")
    race.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if args.preset == "crash":
        print("jbot-track: no camera frame for 2 s", file=sys.stderr)
        sys.exit(1)

    def status(phase: str, lap: int) -> str:
        return encode_client(
            RunStatus(
                args.run,
                args.preset,
                phase,
                f"{phase} {lap}",
                args.laps,
                lap,
                0,
                float(lap),
                1.0 if lap else 0.0,
                1.0 if lap else 0.0,
                False,
                0.0,
                1.0,
            )
        )

    async with connect(args.racer) as racer:
        if args.preset == "look":
            view = PilotView(
                args.run,
                0.4,
                1.7,
                0.5,
                False,
                0.0,
                0.0,
                2.0,
                "0.1,0.2",
                "g.",
                2,
                1,
                -2.0,
                2.0,
                0.3,
                3.3,
            )
            while True:
                await racer.send(status("running", 0))
                await racer.send(encode_client(view))
                await asyncio.sleep(0.05)
        if args.preset == "wheels":
            await racer.send(status("running", 0))
            await racer.send(encode_client(WheelCalibration(args.run, 0.09, 0.1, 20.0, 13.0, 1.0)))
            await racer.send(status("finished", 0))
            return
        await racer.send(status("placing", 0))
        if args.preset == "placing":
            await asyncio.sleep(0.4)
            await racer.send(status("countdown", 0))
            await asyncio.sleep(3600)
        await racer.send(encode_client(Drive(0.2, 0.2)))
        if args.preset == "forever":
            while True:
                await racer.send(status("running", 0))
                await racer.send(encode_client(Drive(0.2, 0.2)))
                await asyncio.sleep(0.02)
        for lap in range(1, args.laps + 1):
            await racer.send(status("running", lap))
            await racer.send(encode_client(MapPose(args.run, 750.0, 694.0, 0.0, float(lap), 2.0)))
            await racer.send(encode_client(MapPose("another-run", 0.0, 0.0, 0.0, 0.0, 0.0)))
        await racer.send(status("finished", args.laps))


asyncio.run(main())
