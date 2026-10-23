# Results summary

## Sanity checks

- kron-s14-l2_256KiB-pf_none-verify: GAPBS verification **PASS**
- kron-s16-l2_256KiB-pf_none-verify: GAPBS verification **PASS**
- urand-s14-l2_256KiB-pf_none-verify: GAPBS verification **PASS**
- urand-s16-l2_256KiB-pf_none-verify: GAPBS verification **PASS**
- Measured start nodes per run: [8]
- kron s14: per-start-node instruction counts across all configs identical (same start nodes in every config)
- kron s16: per-start-node instruction counts across all configs identical (same start nodes in every config)
- urand s14: per-start-node instruction counts across all configs identical (same start nodes in every config)
- urand s16: per-start-node instruction counts across all configs identical (same start nodes in every config)
- kron s14: L2 MPKI non-increasing with L2 size: yes
- kron s16: L2 MPKI non-increasing with L2 size: yes
- urand s14: L2 MPKI non-increasing with L2 size: yes
- urand s16: L2 MPKI non-increasing with L2 size: yes

## Prefetcher check: one sequential pass over a 16 MiB array (L2 = 256 KiB)

| Prefetcher | CPI | Speedup | Candidates | Used | Waited on in-flight prefetch | DRAM reads | Works? |
|---|---|---|---|---|---|---|---|
| none | 2.00 | 1.00x | 0 | 0 | 0 | 262,150 | - |
| Stride | 0.74 | 2.72x | 1,007,604 | 16,446 | 241,598 | 262,155 | yes |
| AMPM | 0.98 | 2.05x | 595,057 | 12,632 | 245,415 | 262,155 | yes |
| BOP | 2.00 | 1.00x | 2,576 | 0 | 0 | 262,150 | **no** |

## Data touched by BFS vs L2 capacity

| Graph | Scale | Graph + BFS data (approx.) | 1 MiB L2 holds |
|---|---|---|---|
| kron | 14 | 1.88 MiB | 53% |
| kron | 16 | 7.96 MiB | 13% |
| urand | 14 | 2.25 MiB | 44% |
| urand | 16 | 9.01 MiB | 11% |

## Baseline (L2 = 256 KiB, 10-cycle hit, no prefetcher)

| Graph | Scale | ROI insts | CPI | L1D MPKI (MSHR) | L2 MPKI | L2 miss rate | ROI time (us) | L2-miss share of CPI |
|---|---|---|---|---|---|---|---|---|
| kron | 14 | 10,440,808 | 1.741 | 19.0 | 13.10 | 0.688 | 6053 | 52% |
| kron | 16 | 34,161,002 | 2.063 | 22.6 | 18.95 | 0.838 | 23468 | 58% |
| urand | 14 | 13,155,253 | 1.642 | 22.9 | 11.46 | 0.501 | 7194 | 63% |
| urand | 16 | 39,130,950 | 2.184 | 29.1 | 23.92 | 0.822 | 28461 | 62% |

## L2 capacity sweep (10-cycle hit at every size, no prefetcher)

| Graph | Scale | L2 | CPI | L2 MPKI | L2 miss rate | Speedup vs 128 KiB |
|---|---|---|---|---|---|---|
| kron | 14 | 128KiB | 1.982 | 16.87 | 0.887 | 1.00x |
| kron | 14 | 256KiB | 1.741 | 13.10 | 0.688 | 1.14x |
| kron | 14 | 512KiB | 1.435 | 8.36 | 0.441 | 1.38x |
| kron | 14 | 1MiB | 0.900 | 0.64 | 0.034 | 2.20x |
| kron | 14 | 16MiB (ideal ref.) | 0.834 | 0.03 | 0.002 | 2.38x |
| kron | 16 | 128KiB | 2.115 | 20.67 | 0.914 | 1.00x |
| kron | 16 | 256KiB | 2.063 | 18.95 | 0.838 | 1.03x |
| kron | 16 | 512KiB | 1.968 | 16.87 | 0.746 | 1.07x |
| kron | 16 | 1MiB | 1.655 | 11.89 | 0.525 | 1.28x |
| kron | 16 | 16MiB (ideal ref.) | 0.867 | 0.01 | 0.000 | 2.44x |
| urand | 14 | 128KiB | 1.779 | 13.53 | 0.591 | 1.00x |
| urand | 14 | 256KiB | 1.642 | 11.46 | 0.501 | 1.08x |
| urand | 14 | 512KiB | 1.462 | 9.15 | 0.399 | 1.22x |
| urand | 14 | 1MiB | 1.232 | 6.39 | 0.279 | 1.44x |
| urand | 14 | 16MiB (ideal ref.) | 0.614 | 0.00 | 0.000 | 2.89x |
| urand | 16 | 128KiB | 2.291 | 26.67 | 0.916 | 1.00x |
| urand | 16 | 256KiB | 2.184 | 23.92 | 0.822 | 1.05x |
| urand | 16 | 512KiB | 2.003 | 20.60 | 0.708 | 1.14x |
| urand | 16 | 1MiB | 1.879 | 18.86 | 0.648 | 1.22x |
| urand | 16 | 16MiB (ideal ref.) | 0.824 | 0.12 | 0.004 | 2.78x |

## L2 hit latency sensitivity (no prefetcher)

| Graph | Scale | L2 | Hit latency | CPI | Speedup vs 128 KiB | Speedup vs 256 KiB baseline |
|---|---|---|---|---|---|---|
| kron | 14 | 512KiB | 10 cycles | 1.435 | 1.38x | 1.21x |
| kron | 14 | 512KiB | 12 cycles | 1.449 | 1.37x | 1.20x |
| kron | 14 | 512KiB | 14 cycles | 1.462 | 1.36x | 1.19x |
| kron | 14 | 1MiB | 10 cycles | 0.900 | 2.20x | 1.93x |
| kron | 14 | 1MiB | 12 cycles | 0.912 | 2.17x | 1.91x |
| kron | 14 | 1MiB | 14 cycles | 0.925 | 2.14x | 1.88x |
| kron | 16 | 512KiB | 10 cycles | 1.968 | 1.07x | 1.05x |
| kron | 16 | 512KiB | 12 cycles | 1.985 | 1.07x | 1.04x |
| kron | 16 | 512KiB | 14 cycles | 2.002 | 1.06x | 1.03x |
| kron | 16 | 1MiB | 10 cycles | 1.655 | 1.28x | 1.25x |
| kron | 16 | 1MiB | 12 cycles | 1.668 | 1.27x | 1.24x |
| kron | 16 | 1MiB | 14 cycles | 1.682 | 1.26x | 1.23x |
| urand | 14 | 512KiB | 10 cycles | 1.462 | 1.22x | 1.12x |
| urand | 14 | 512KiB | 12 cycles | 1.480 | 1.20x | 1.11x |
| urand | 14 | 512KiB | 14 cycles | 1.498 | 1.19x | 1.10x |
| urand | 14 | 1MiB | 10 cycles | 1.232 | 1.44x | 1.33x |
| urand | 14 | 1MiB | 12 cycles | 1.250 | 1.42x | 1.31x |
| urand | 14 | 1MiB | 14 cycles | 1.268 | 1.40x | 1.30x |
| urand | 16 | 512KiB | 10 cycles | 2.003 | 1.14x | 1.09x |
| urand | 16 | 512KiB | 12 cycles | 2.022 | 1.13x | 1.08x |
| urand | 16 | 512KiB | 14 cycles | 2.038 | 1.12x | 1.07x |
| urand | 16 | 1MiB | 10 cycles | 1.879 | 1.22x | 1.16x |
| urand | 16 | 1MiB | 12 cycles | 1.897 | 1.21x | 1.15x |
| urand | 16 | 1MiB | 14 cycles | 1.914 | 1.20x | 1.14x |

## L2 prefetchers at 256 KiB

gem5's pfIssued counts every prefetch candidate. Candidates are dropped before being sent if the line is already cached or already being fetched (gem5 calls these pfLate). Used / sent is the accuracy of prefetches that actually went to memory. Waited on in-flight prefetch counts demands that arrived while their prefetch was still in flight (L2 demand MSHR hits, ~0 without a prefetcher).

| Graph | Scale | Prefetcher | Degree | Speedup | Candidates | Dropped: cached | Dropped: in flight | Sent | Used | Used / sent | Waited on in-flight prefetch | DRAM reads vs none |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| kron | 14 | Stride | default | 1.13x | 137,561 | 97,618 | 2,754 | 37,189 | 35,891 | 97% | 182 | +0.0% |
| kron | 14 | Stride | 8 | 1.13x | 266,161 | 223,840 | 2,612 | 39,709 | 37,460 | 94% | 77 | +0.8% |
| kron | 14 | Stride | 16 | 1.14x | 493,102 | 446,680 | 2,916 | 43,505 | 38,992 | 90% | 86 | +2.0% |
| kron | 14 | AMPM | default | 1.29x | 228,985 | 94,435 | 15,825 | 118,725 | 61,049 | 51% | 23,480 | +27.1% |
| kron | 14 | BOP | default | 1.00x | 834 | 61 | 0 | 773 | 388 | 50% | 5 | +0.3% |
| kron | 16 | Stride | default | 1.30x | 1,068,823 | 617,405 | 165,122 | 286,293 | 272,097 | 95% | 13,089 | -0.1% |
| kron | 16 | Stride | 8 | 1.31x | 2,056,575 | 1,573,982 | 190,225 | 292,359 | 285,749 | 98% | 4,326 | +0.1% |
| kron | 16 | Stride | 16 | 1.31x | 3,788,943 | 3,295,830 | 194,308 | 298,804 | 291,463 | 98% | 2,272 | +0.6% |
| kron | 16 | AMPM | default | 1.40x | 1,101,760 | 470,053 | 97,936 | 533,771 | 276,559 | 52% | 163,229 | +15.7% |
| kron | 16 | BOP | default | 1.00x | 4,225 | 751 | 421 | 3,053 | 1,863 | 61% | 66 | +0.2% |
| urand | 14 | Stride | default | 1.10x | 132,180 | 68,759 | 27,822 | 35,599 | 29,276 | 82% | 5,616 | +0.4% |
| urand | 14 | Stride | 8 | 1.11x | 251,882 | 176,151 | 37,756 | 37,975 | 35,472 | 93% | 1,145 | +0.8% |
| urand | 14 | Stride | 16 | 1.12x | 451,787 | 373,172 | 37,309 | 41,300 | 38,480 | 93% | 372 | +1.5% |
| urand | 14 | AMPM | default | 1.34x | 458,495 | 245,209 | 90,678 | 122,608 | 69,111 | 56% | 28,247 | +20.3% |
| urand | 14 | BOP | default | 1.00x | 854 | 193 | 3 | 658 | 381 | 58% | 2 | +0.2% |
| urand | 16 | Stride | default | 1.20x | 952,168 | 313,434 | 384,347 | 254,387 | 187,799 | 74% | 65,964 | +0.0% |
| urand | 16 | Stride | 8 | 1.21x | 1,827,778 | 961,916 | 603,975 | 261,885 | 228,979 | 87% | 30,694 | +0.3% |
| urand | 16 | Stride | 16 | 1.22x | 3,201,722 | 2,298,153 | 631,268 | 272,299 | 259,823 | 95% | 7,546 | +0.7% |
| urand | 16 | AMPM | default | 1.28x | 2,314,386 | 1,087,577 | 489,513 | 737,287 | 349,839 | 47% | 166,704 | +26.0% |
| urand | 16 | BOP | default | 1.00x | 6,423 | 1,317 | 790 | 4,316 | 2,127 | 49% | 138 | +0.2% |

## Design choice: upgrade from 256 KiB L2, no prefetcher

Speedup over all measured start nodes; range = min-max of per-start-node speedups.

| Graph | Scale | Option | Added storage | Speedup | Range across start nodes |
|---|---|---|---|---|---|
| kron | 14 | 512 KiB L2, 10 cyc | 256 KiB | 1.21x | 1.14-1.30x |
| kron | 14 | 512 KiB L2, 12 cyc | 256 KiB | 1.20x | 1.13-1.29x |
| kron | 14 | 1 MiB L2, 10 cyc | 768 KiB | 1.93x | 1.71-2.05x |
| kron | 14 | 1 MiB L2, 14 cyc | 768 KiB | 1.88x | 1.68-1.99x |
| kron | 14 | Stride, degree 4 | ~1 KiB | 1.13x | 1.09-1.20x |
| kron | 14 | Stride, degree 16 | ~1 KiB | 1.14x | 1.10-1.21x |
| kron | 14 | AMPM | ~3 KiB | 1.29x | 1.21-1.39x |
| kron | 16 | 512 KiB L2, 10 cyc | 256 KiB | 1.05x | 1.03-1.09x |
| kron | 16 | 512 KiB L2, 12 cyc | 256 KiB | 1.04x | 1.02-1.08x |
| kron | 16 | 1 MiB L2, 10 cyc | 768 KiB | 1.25x | 1.22-1.28x |
| kron | 16 | 1 MiB L2, 14 cyc | 768 KiB | 1.23x | 1.20-1.26x |
| kron | 16 | Stride, degree 4 | ~1 KiB | 1.30x | 1.26-1.35x |
| kron | 16 | Stride, degree 16 | ~1 KiB | 1.31x | 1.26-1.36x |
| kron | 16 | AMPM | ~3 KiB | 1.40x | 1.35-1.44x |
| urand | 14 | 512 KiB L2, 10 cyc | 256 KiB | 1.12x | 1.03-1.21x |
| urand | 14 | 512 KiB L2, 12 cyc | 256 KiB | 1.11x | 1.02-1.20x |
| urand | 14 | 1 MiB L2, 10 cyc | 768 KiB | 1.33x | 1.09-1.64x |
| urand | 14 | 1 MiB L2, 14 cyc | 768 KiB | 1.30x | 1.07-1.57x |
| urand | 14 | Stride, degree 4 | ~1 KiB | 1.10x | 1.06-1.15x |
| urand | 14 | Stride, degree 16 | ~1 KiB | 1.12x | 1.09-1.15x |
| urand | 14 | AMPM | ~3 KiB | 1.34x | 1.19-1.57x |
| urand | 16 | 512 KiB L2, 10 cyc | 256 KiB | 1.09x | 1.08-1.10x |
| urand | 16 | 512 KiB L2, 12 cyc | 256 KiB | 1.08x | 1.07-1.09x |
| urand | 16 | 1 MiB L2, 10 cyc | 768 KiB | 1.16x | 1.14-1.18x |
| urand | 16 | 1 MiB L2, 14 cyc | 768 KiB | 1.14x | 1.11-1.16x |
| urand | 16 | Stride, degree 4 | ~1 KiB | 1.20x | 1.20-1.21x |
| urand | 16 | Stride, degree 16 | ~1 KiB | 1.22x | 1.21-1.22x |
| urand | 16 | AMPM | ~3 KiB | 1.28x | 1.26-1.30x |

## Does the winner flip between start nodes?

For each pair, the overall winner (total time over all start nodes) and the number of start nodes on which the larger L2 is faster than the prefetcher.

| Graph | Scale | Larger L2 | Prefetcher | L2 / PF speedup | Overall winner | Larger L2 faster on | Flips? |
|---|---|---|---|---|---|---|---|
| kron | 14 | 512 KiB L2, 12 cyc | Stride, degree 4 | 1.068 | larger L2 | 8/8 | no |
| kron | 14 | 512 KiB L2, 12 cyc | AMPM | 0.930 | prefetcher | 3/8 | **yes** |
| kron | 14 | 1 MiB L2, 14 cyc | Stride, degree 4 | 1.673 | larger L2 | 8/8 | no |
| kron | 14 | 1 MiB L2, 14 cyc | AMPM | 1.458 | larger L2 | 8/8 | no |
| kron | 16 | 512 KiB L2, 12 cyc | Stride, degree 4 | 0.798 | prefetcher | 0/8 | no |
| kron | 16 | 512 KiB L2, 12 cyc | AMPM | 0.745 | prefetcher | 0/8 | no |
| kron | 16 | 1 MiB L2, 14 cyc | Stride, degree 4 | 0.942 | prefetcher | 0/8 | no |
| kron | 16 | 1 MiB L2, 14 cyc | AMPM | 0.879 | prefetcher | 0/8 | no |
| urand | 14 | 512 KiB L2, 12 cyc | Stride, degree 4 | 1.009 | larger L2 | 6/8 | **yes** |
| urand | 14 | 512 KiB L2, 12 cyc | AMPM | 0.830 | prefetcher | 1/8 | **yes** |
| urand | 14 | 1 MiB L2, 14 cyc | Stride, degree 4 | 1.178 | larger L2 | 8/8 | no |
| urand | 14 | 1 MiB L2, 14 cyc | AMPM | 0.969 | prefetcher | 6/8 | **yes** |
| urand | 16 | 512 KiB L2, 12 cyc | Stride, degree 4 | 0.898 | prefetcher | 0/8 | no |
| urand | 16 | 512 KiB L2, 12 cyc | AMPM | 0.846 | prefetcher | 0/8 | no |
| urand | 16 | 1 MiB L2, 14 cyc | Stride, degree 4 | 0.949 | prefetcher | 0/8 | no |
| urand | 16 | 1 MiB L2, 14 cyc | AMPM | 0.893 | prefetcher | 0/8 | no |
