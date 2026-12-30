"""Measure simulated Y displacement at each visited instruction.

Independent diagnostic for the mapped startup check. No image export, hardware
or stack-size inference from the APK. Use the same compiler, binutils, SDK
reference and local stock APK as the mapped XAP replay. Only the short writer
cases run here. The full catalog assertions live in pr03_writer.py.
"""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import patch

from pr03_antenna import CALLBACK
from pr03_play import Replay, STACK, Y, require
from pr03_start import Combined, Shutdown
from pr03_writer import TimerModel
from xap_objects import measure


class Samples:
    """Forward the replay's coverage marks and measure the register before each op."""
    def __init__(self, machine, covered):
        self.machine = machine
        self.covered = covered
        self.low = STACK
        self.at = 0

    def add(self, pc):
        self.covered.add(pc)
        sp = self.machine.mem[Y]
        if sp < self.low:
            self.low,self.at = sp,pc

    def __contains__(self, pc):
        return pc in self.covered


def sample_run(action):
    high = {}
    run = Replay.run

    def measured(machine, pc, until=None):
        # Watch from the outer callback through all nested calls. Retain
        # the actual coverage set, including on an expected execution limit.
        visited = machine.visited
        if isinstance(visited,Samples) or not isinstance(machine,(Combined,Shutdown)):
            return run(machine,pc,until)
        if isinstance(machine,TimerModel):
            name = "writer timer" if pc==machine.symbol["expired"] else "writer commands or direct play"
        elif isinstance(machine,Shutdown):
            name = "events and shutdown"
        elif pc==CALLBACK:
            name = "scan callback"
        else:
            name = "startup and link events"
        samples = Samples(machine,visited)
        machine.visited = samples
        try:
            return run(machine,pc,until)
        finally:
            machine.visited = visited
            depth = STACK-samples.low
            if depth>high.get(name,(0,))[0]:
                high[name] = depth,samples.at

    with patch.object(Replay,"run",measured):
        action()
    require(len(high)==5, "incomplete stack sample")
    for name,(words,pc) in sorted(high.items()):
        print(f"{name} used at least {words} modeled words, observed at {pc:#06x}.")
        require(words<=512,"modeled use already exceeds the A05 reference user stack")
    print("Omitted radio, ROM, interrupt and library frames can increase actual usage.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        sample_run(lambda: measure(Path(folder),args.compiler.resolve(strict=True),
                                   args.binutils,None,args.reference,args.stock_apk,mapped_only=True))
