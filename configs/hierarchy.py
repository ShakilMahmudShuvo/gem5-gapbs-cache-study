"""Private L1 + private L2 hierarchy with explicit prefetcher control.

gem5's PrivateL1PrivateL2CacheHierarchy always builds L1I, L1D and L2 with
the default StridePrefetcher. Here the L1s never prefetch (L1 stays fixed) and
the L2 prefetcher, its degree and the L2 hit latency are chosen per run.
"""

from m5.objects import AMPMPrefetcher, BOPPrefetcher, L2XBar, StridePrefetcher
from m5.params import NULL

from gem5.components.cachehierarchies.classic.caches.l1dcache import L1DCache
from gem5.components.cachehierarchies.classic.caches.l1icache import L1ICache
from gem5.components.cachehierarchies.classic.caches.l2cache import L2Cache
from gem5.components.cachehierarchies.classic.private_l1_private_l2_cache_hierarchy import (
    PrivateL1PrivateL2CacheHierarchy,
)
from gem5.isas import ISA


def NoPrefetcher():
    return NULL


PREFETCHERS = {
    "none": NoPrefetcher,
    "stride": StridePrefetcher,
    "bop": BOPPrefetcher,
    "ampm": AMPMPrefetcher,
}

DEFAULT_L2_LATENCY = 10


class PrefetchControlledHierarchy(PrivateL1PrivateL2CacheHierarchy):
    def __init__(
        self,
        l1d_size,
        l1i_size,
        l2_size,
        l2_prefetcher="none",
        l2_latency=DEFAULT_L2_LATENCY,
        pf_degree=None,
        snoop_filter_capacity=None,
    ):
        super().__init__(l1d_size=l1d_size, l1i_size=l1i_size, l2_size=l2_size)
        self._l2_pf_cls = PREFETCHERS[l2_prefetcher]
        self._l2_latency = l2_latency
        self._pf_degree = pf_degree
        # None keeps gem5's default (8 MiB). Only the idealized 16 MiB-L1D runs
        # need more; the value is used only for a sanity panic in the filter.
        self._snoop_filter_capacity = snoop_filter_capacity

    def _make_l2(self):
        # Tag and data are looked up in parallel, so the hit latency is
        # max(tag, data); raise both to model a slower, larger L2.
        l2 = L2Cache(
            size=self._l2_size,
            tag_latency=self._l2_latency,
            data_latency=self._l2_latency,
            PrefetcherCls=self._l2_pf_cls,
        )
        if self._pf_degree is not None:
            l2.prefetcher.degree = self._pf_degree
        return l2

    def incorporate_cache(self, board):
        # Same wiring as the parent class; only the cache constructors differ.
        board.connect_system_port(self.membus.cpu_side_ports)

        for _, port in board.get_memory().get_mem_ports():
            self.membus.mem_side_ports = port

        self.l2buses = [
            L2XBar() for i in range(board.get_processor().get_num_cores())
        ]

        for i, cpu in enumerate(board.get_processor().get_cores()):
            l2_node = self.add_root_child(
                f"l2-cache-{i}", self._make_l2()
            )
            l1i_node = l2_node.add_child(
                f"l1i-cache-{i}",
                L1ICache(size=self._l1i_size, PrefetcherCls=NoPrefetcher),
            )
            l1d_node = l2_node.add_child(
                f"l1d-cache-{i}",
                L1DCache(size=self._l1d_size, PrefetcherCls=NoPrefetcher),
            )

            self.l2buses[i].mem_side_ports = l2_node.cache.cpu_side
            self.membus.cpu_side_ports = l2_node.cache.mem_side

            l1i_node.cache.mem_side = self.l2buses[i].cpu_side_ports
            l1d_node.cache.mem_side = self.l2buses[i].cpu_side_ports

            cpu.connect_icache(l1i_node.cache.cpu_side)
            cpu.connect_dcache(l1d_node.cache.cpu_side)

            self._connect_table_walker(i, cpu)

            if board.get_processor().get_isa() == ISA.X86:
                int_req_port = self.membus.mem_side_ports
                int_resp_port = self.membus.cpu_side_ports
                cpu.connect_interrupt(int_req_port, int_resp_port)
            else:
                cpu.connect_interrupt()

        if board.has_coherent_io():
            self._setup_io_cache(board)

        if self._snoop_filter_capacity is not None:
            for xbar in self.l2buses + [self.membus]:
                xbar.snoop_filter.max_capacity = self._snoop_filter_capacity
