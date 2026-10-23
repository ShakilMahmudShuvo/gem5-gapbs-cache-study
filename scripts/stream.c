// Prefetcher check: sequential reads over a 16 MiB array (larger than any L2
// we simulate). Each pass is one ROI; argv[1] = number of passes.
#include <stdio.h>
#include <stdlib.h>

#ifdef GEM5
#include <gem5/m5ops.h>
#endif

#define N (4 * 1024 * 1024)

int main(int argc, char **argv) {
  int passes = argc > 1 ? atoi(argv[1]) : 1;
  int *a = malloc(N * sizeof(int));
  for (long i = 0; i < N; i++)
    a[i] = (int)i;
  long sum = 0;
  for (int p = 0; p < passes; p++) {
#ifdef GEM5
    m5_work_begin(0, 0);
#endif
    for (long i = 0; i < N; i++)
      sum += a[i];
#ifdef GEM5
    m5_work_end(0, 0);
#endif
  }
  printf("sum = %ld\n", sum);
  return 0;
}
