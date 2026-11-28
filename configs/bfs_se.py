"""GAPBS BFS in SE mode: build the graph on an ATOMIC core, then run
--warmup-trials unmeasured BFS trials followed by --trials measured ones, each
from the next start node in GAPBS's fixed-seed sequence.

Warm-up trials run on O3 by default (--warmup-cpu o3), so they warm the caches
and the branch predictor. Stats are reset at m5_work_begin and dumped at
m5_work_end of every measured trial, giving one stats.txt section per trial;
the simulation stops after the last one.

--workload stream runs bin/stream_gem5 (one sequential pass over an array)
instead of BFS; it is only used to check that a prefetcher works.

Usage: gem5.opt -re -d <outdir> configs/bfs_se.py --graph kron --scale 16 \
           --l2 256KiB --pf none [--warmup-trials 1] [--trials 8] [--verify]
"""

import argparse
import os

import m5

from gem5.components.boards.simple_board import SimpleBoard
from gem5.components.memory.single_channel import SingleChannelDDR4_2400
from gem5.components.processors.cpu_types import CPUTypes
from gem5.components.processors.simple_switchable_processor import (
    SimpleSwitchableProcessor,
)
from gem5.isas import ISA
from gem5.resources.resource import BinaryResource
from gem5.simulate.exit_event import ExitEvent
from gem5.simulate.simulator import Simulator

from hierarchy import (
    DEFAULT_L2_LATENCY,
    PREFETCHERS,
    PrefetchControlledHierarchy,
)

parser = argparse.ArgumentParser()
parser.add_argument("--workload", choices=["bfs", "stream"], default="bfs")
parser.add_argument("--graph", choices=["kron", "urand"])
parser.add_argument("--scale", type=int)
parser.add_argument("--degree", type=int, default=16)
parser.add_argument("--l1", default="32KiB")
parser.add_argument("--l1d", default=None, help="L1D size (default: --l1)")
parser.add_argument("--l2", default="256KiB")
parser.add_argument(
    "--snoop-filter-capacity",
    default=None,
    help="snoop filter max_capacity (default: gem5's 8MiB)",
)
parser.add_argument("--pf", choices=sorted(PREFETCHERS), default="none")
parser.add_argument("--pf-degree", type=int, default=None)
parser.add_argument("--l2-latency", type=int, default=DEFAULT_L2_LATENCY)
parser.add_argument("--warmup-trials", type=int, default=0)
parser.add_argument("--trials", type=int, default=1, help="measured BFS trials")
parser.add_argument("--warmup-cpu", choices=["atomic", "o3"], default="o3")
parser.add_argument(
    "--roi-debug-flags",
    default=None,
    help="comma-separated gem5 debug flags to enable at the first measured trial; "
    "also prints ROI begin/end ticks (instrumented runs only; does not change timing)",
)
parser.add_argument(
    "--roi-debug-searches",
    type=int,
    default=None,
    help="switch the --roi-debug-flags off again after this many measured searches",
)
parser.add_argument(
    "--env",
    action="append",
    default=None,
    help="KEY=VALUE environment variable for the simulated process (repeatable)",
)
parser.add_argument(
    "--verify",
    action="store_true",
    help="stay on the ATOMIC core and run GAPBS verification after the ROI",
)
args = parser.parse_args()
if args.workload == "bfs" and (args.graph is None or args.scale is None):
    parser.error("--graph and --scale are required for bfs")

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

cache_hierarchy = PrefetchControlledHierarchy(
    l1d_size=args.l1d or args.l1,
    l1i_size=args.l1,
    l2_size=args.l2,
    l2_prefetcher=args.pf,
    l2_latency=args.l2_latency,
    pf_degree=args.pf_degree,
    snoop_filter_capacity=args.snoop_filter_capacity,
)
processor = SimpleSwitchableProcessor(
    starting_core_type=CPUTypes.ATOMIC,
    switch_core_type=CPUTypes.O3,
    isa=ISA.X86,
    num_cores=1,
)
board = SimpleBoard(
    clk_freq="3GHz",
    processor=processor,
    memory=SingleChannelDDR4_2400(),
    cache_hierarchy=cache_hierarchy,
)

if args.workload == "bfs":
    binary = "bfs_gem5"
    bin_args = ["-g" if args.graph == "kron" else "-u", str(args.scale)]
    bin_args += ["-k", str(args.degree), "-n", str(args.warmup_trials + args.trials)]
    if args.verify:
        bin_args.append("-v")
else:
    binary = "stream_gem5"
    bin_args = [str(args.warmup_trials + args.trials)]
board.set_se_binary_workload(
    binary=BinaryResource(local_path=os.path.join(PROJECT, "bin", binary)),
    arguments=bin_args,
    env_list=args.env,
)


TOTAL_TRIALS = args.warmup_trials + args.trials
SWITCH_AT = 0 if args.warmup_cpu == "o3" else args.warmup_trials


def on_work_begin():
    for trial in range(TOTAL_TRIALS):
        if trial == SWITCH_AT and not args.verify:
            processor.switch()  # caches stay warm from graph build
        if trial >= args.warmup_trials:
            m5.stats.reset()
        if args.roi_debug_flags:
            if trial == args.warmup_trials:
                for flag in args.roi_debug_flags.split(","):
                    m5.debug.flags[flag].enable()
            if args.roi_debug_searches and (
                trial == args.warmup_trials + args.roi_debug_searches
            ):
                for flag in args.roi_debug_flags.split(","):
                    m5.debug.flags[flag].disable()
            print(f"ROI_BEGIN trial={trial} tick={m5.curTick()}", flush=True)
        yield False
    while True:
        yield False


def on_work_end():
    for trial in range(TOTAL_TRIALS):
        if args.roi_debug_flags:
            print(f"ROI_END trial={trial} tick={m5.curTick()}", flush=True)
        if trial < args.warmup_trials:
            yield False
        elif args.verify or trial < TOTAL_TRIALS - 1:
            m5.stats.dump()  # one section per measured trial
            yield False
        else:
            yield True  # gem5 dumps the last trial's stats at exit
    while True:
        yield False


simulator = Simulator(
    board=board,
    on_exit_event={
        ExitEvent.WORKBEGIN: on_work_begin(),
        ExitEvent.WORKEND: on_work_end(),
    },
)
simulator.run()
print(
    f"Exited: {simulator.get_last_exit_event_cause()} "
    f"at tick {simulator.get_current_tick()}"
)
