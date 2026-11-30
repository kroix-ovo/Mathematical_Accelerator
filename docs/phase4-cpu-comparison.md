# Phase 4: controlled CPU comparison

This comparison records how each NumPy case sums, uses measured CPU frequency and package energy, and profiles stalls on the FPGA. `tools/evu_report.py` rebuilds the tables from the measured files.

Status: not finished. Still missing: the FPGA board's own energy, which needs a power meter, and the laptop's energy while driving the board, which needs the Ethernet link back.

## Where my FPU stands

I knew going in that the laptop would be faster in real time, and it is, on every rule. That was never the interesting question for a 100 MHz FPGA design. The CPU in this laptop ran at 3.9 to 4.3 GHz during these tests, measured, not assumed. That's **39x to 43x more clock cycles every second** than my FPU gets, and that gap already matters in the single-thread comparison. I measure threaded cases separately; AVX-512 support does not establish which vector instructions each case used. I also compare work per clock to understand the architecture, keeping precision and summing differences visible. Wall time still tells me how long I wait.

### Clock for clock

Measured clocks per point on the rules of 4,096 points or more, one CPU thread against the board's one FPU:

| problem | points | board clocks/pt | NumPy f64 clocks/pt | Numba seq32 clocks/pt | vs NumPy f64 | vs Numba seq32 | CPU clock advantage | board kernel slower than Numba by |
|---|---|---|---|---|---|---|---|---|
| sin | 16,384 | 4.0 | 23.5 | 17.6 | **board 5.9x fewer** | **board 4.4x fewer** | 41x | 9.3x |
| gaussian_2d | 65,536 | 12.1 | 25.6 | 13.8 | **board 2.1x fewer** | **board 1.1x fewer** | 41x | 35.9x |
| gaussian_2d | 1,048,576 | 12.1 | 67.2 | 13.7 | **board 5.6x fewer** | **board 1.1x fewer** | 41x | 36.4x |
| charge_sphere | 4,096 | 16.2 | 102.9 | 5.5 | **board 6.4x fewer** | CPU 3.0x fewer | 41x | 122.1x |
| charge_sphere | 262,144 | 16.1 | 144.6 | 4.4 | **board 9.0x fewer** | CPU 3.6x fewer | 41x | 149.5x |
| plate_potential | 65,536 | 66.6 | 12.7 | 6.2 | CPU 5.2x fewer | CPU 10.8x fewer | 41x | 445.2x |
| plate_potential | 1,048,576 | 66.6 | 63.2 | 6.1 | CPU 1.1x fewer | CPU 11.0x fewer | 41x | 450.3x |
| decay_wide | 65,536 | 7.9 | 21.9 | 12.5 | **board 2.8x fewer** | **board 1.6x fewer** | 41x | 26.1x |
| rf_oscillatory | 65,536 | 10.0 | 29.9 | 22.2 | **board 3.0x fewer** | **board 2.2x fewer** | 42x | 18.7x |
| cube_large | 2,097,152 | 12.0 | 38.5 | 3.8 | **board 3.2x fewer** | CPU 3.2x fewer | 41x | 130.4x |

- **Against the NumPy FP64 baseline, my FPU does the work in fewer clocks on 8 of 10 rules,** up to 9.0x fewer. The two it loses are the `plate_potential` rules, 1/√(x²+y²+…), where every point needs a square root and a divide from the one iterative unit.
- **Against compiled Numba, it still wins 5 of 10.** `sin` takes the board 4.0 clocks per point and the CPU 17.6, so 4.4x fewer. `rf_oscillatory`, which is sin(50x)², is 2.2x fewer, and `decay_wide`, exp(−x), is 1.6x fewer. `gaussian_2d`, exp(−x²−y²), is close to a tie at 1.1x. Every rule it wins is built around a sine or an exponential in the inner loop.
- **The real-time gap comes from both factors.** The last column is the board's kernel time over Numba's on one thread. It's roughly the CPU's clock advantage divided by the board's clocks-per-point advantage. On `sin` a 41x clock gap shrinks to 9.3x in real time, because the FPU does each point in about a quarter of the clocks.
- **The exact sum keeps rounding under control.** Every board result above is within 1.38 ULP of a 40-digit reference on converged rules, and it's the same answer on every run, in any order. A plain fp32 loop on the CPU reaches 16,379 ULP on the same rules and changes with the thread count.

### Why some programs suit my FPU

These come straight out of how the design is built, and the cycle profile further down backs each one with measured clocks.

- **A sine costs the same as an add.** The CORDIC unit is fully pipelined: sin, cos, atan2, hypot, exp and ln take 52 clocks to come out, but a new one goes in every clock. To the EVU every FPU op is one issue slot. On the CPU, `sinf` and `expf` are library routines with range reduction, a polynomial and branches, and strict Numba calls them one point at a time. So the more of a program is transcendental, the better my FPU looks.
- **31 contexts hide the latency.** While one point waits 52 clocks for its sine, 30 other points keep the FPU busy. The profile shows dependency stalls near 0% on every large rule, and divide-free programs issue on 88% to 100% of clocks.
- **I can accept one exact-sum term per clock.** It takes one term per clock with no rounding, then needs a fixed 29 clocks to finish, and the order points finish in can't change the answer. The CPU only gets close to that accuracy by summing pairwise or in float64.
- **No memory hierarchy to miss.** Grid points come from counters, node tables sit in on-chip block RAM, and registers live in the EVU. Nothing waits on a cache or DRAM, so timing is predictable: all 22 cycle counts in milestone 6 came out identical over UDP and the UART, and the simulated profile matched the board to within the same 2 clocks on every run.

### Why others suit the CPU

- **Divides and square roots.** My divide/sqrt unit works one bit per clock, takes 33 clocks, and handles one operation at a time. `plate_potential` needs a square root and a divide per point and spends 82% of its clocks waiting on that unit. The CPU does the whole point, including the square root and divide, in 6.1 clocks.
- **Loop-invariant work.** LLVM moves anything that only depends on the outer grid coordinates out of the inner loop. The EVU runs every instruction at every point, including table LOADs, which are half of `cube_large`'s clocks. That's why `charge_sphere`, r³·sin θ·cos²θ, goes to the CPU even though it uses CORDIC ops: the sine and cosine only depend on θ, so the compiler pays for them once per grid line, not once per point. `cube_large`, (x+y+z)², is a plain polynomial, so the CORDIC advantage never comes into it.
- **One lane against many.** At the same clock the board would still have one FPU against 8 cores with 16-wide vector units, so the threaded and vectorised cases win by much more than the clock gap.
- **The link.** A repeat run costs about 0.3 ms of Ethernet round trips on top of the kernel, which decides every small rule.


## The tests

| test | command | what it measures |
|---|---|---|
| CPU cases | `python tools/cpu_bench.py --seconds 3 --out build/cpu_bench.json` | 11 CPU cases on all 22 rules: time, accuracy, frequency, threads, package energy |
| Host side of the board | `python tools/cpu_bench.py --seconds 3 --board udp:192.168.10.2 --out build/cpu_bench_board.json` | Laptop energy, frequency and threads while it drives the board |
| FPGA board power | `python tools/fpga_power.py` | A logging or read-by-eye power meter on the board's supply, idle against loaded |
| Frequency check | `python tools/cpu_bench.py --calibrate` | The Windows counter against a loop of known clock count |
| Cycle profile | `python hw/scripts/run_pyuvm.py evu --test EvuProfileTest --param PROFILE=1` | Every busy clock of 23 runs sorted into categories, in simulation |
| Same-program checks | `pytest sw/tests/test_cpu_bench.py` | The CPU computes what the board computes |
| Wrapper regression | `python hw/scripts/run_pyuvm.py evu --test EvuRegressTest --lcg-seed 1 --n 120` | The profile counters changed nothing |

Conditions: Intel i7-11800H, 8 cores and 16 logical CPUs, on AC power with the Windows Balanced plan, Python 3.11, NumPy 2.4.6, Numba 0.68.1. The CPU supports AVX-512, and Numba's SVML vector maths library was not active. The laptop was in normal use: Chrome, Task Manager and an idle Vivado window were open, so "idle" means about 2 logical CPUs of background work, not a clean machine. I ran nothing else during the windows. Each window lasted at least 3 s, and the fewest repeats in any window was 156.

### Keeping the comparison fair

- **Same program.** Every FP32 case reads the same `Run` the board executes: the same instructions, the same constants, and the same table bits. Only the elementary functions differ: the board uses its CORDIC unit, and the CPU its own `sinf` and `expf`.
- **Checked.** `test_cpu_bench.py` shows NumPy's per-point outputs equal the bit-accurate model's exactly on the four programs with no CORDIC op, and an exact sum of them gives the board's own word. Numba's strict sum equals a plain loop bit for bit.
- **Compile time.** Numba's JIT is left out of every measurement, as SymPy's setup is. It was at most 0.48 s per kernel, and it happens once.
- **Hoisting.** I didn't move anything out of inner loops by hand, so each point nominally runs every instruction, as on the EVU. LLVM may move work out itself, and it does. That's normal for a CPU compiler, and the EVU has no equivalent.
- **Not controlled.** Turbo, the thread scheduler, and what the rest of the laptop was doing. Runs weren't pinned to cores.

### How each case sums

| name | what it does |
|---|---|
| pairwise | `np.sum` with `dtype=float32`. NumPy splits the array and adds halves, down to blocks of 128 |
| seq32 | One fp32 running total in grid order |
| wide64 | Each fp32 term added to a float64 total, then rounded once |
| fast32 | seq32 with LLVM allowed to reorder the sum (`fastmath` `reassoc`, `nsz`), so it can vectorize |
| exact | Every term added exactly and rounded once, as the EVU's accumulator does. Arbitrary-precision Python here, for accuracy only |
| parallel | One total per thread over its slice of the first grid dimension, added at the end, so a seq32 result depends on the thread count |

## Speed

Times are milliseconds per run. Board times are from the milestone 6 Ethernet run, kernel and repeat as defined there. CPU times are the mean over the window.

| problem | points | board kernel | board repeat | NumPy f64 | NumPy f32 | Numba seq32 1t | Numba fast32 1t | Numba wide64 8t | Numba wide64 16t | board vs Numba 1t | board vs fastest |
|---|---|---|---|---|---|---|---|---|---|---|---|
| sin | 16 | 0.003 | 0.32 | 0.00352 | 0.0074 | 0.000774 | 0.000765 | 0.00497 | 0.0122 | 413x | 418x |
| sin | 16,384 | 0.657 | 0.97 | 0.0943 | 0.03 | 0.0704 | 0.0693 | 0.0272 | 0.029 | 14x | 37x |
| poly_box | 64 | 0.009 | 0.31 | 0.00606 | 0.0141 | 0.000883 | 0.000869 | 0.00514 | 0.0128 | 351x | 357x |
| gaussian_2d | 1,024 | 0.127 | 0.54 | 0.0111 | 0.0164 | 0.00425 | 0.00833 | 0.00585 | 0.0143 | 127x | 127x |
| gaussian_2d | 65,536 | 7.92 | 8.43 | 0.409 | 0.129 | 0.221 | 0.193 | 0.0673 | 0.0637 | 38x | 133x |
| gaussian_2d | 1,048,576 | 127 | 127 | 16.9 | 5.14 | 3.49 | 3.03 | 0.975 | 0.885 | 37x | 173x |
| charge_sphere | 4,096 | 0.663 | 1.13 | 0.103 | 0.0229 | 0.00543 | 0.00118 | 0.00633 | 0.0146 | 208x | 960x |
| charge_sphere | 262,144 | 42.3 | 42.9 | 9.13 | 0.638 | 0.283 | 0.14 | 0.0795 | 0.0742 | 152x | 675x |
| circulation | 32 | 0.002 | 0.33 | 0.00329 | 0.00672 | 0.000667 | 0.000684 | 0.00476 | 0.0121 | 495x | 495x |
| flux_sphere | 1,024 | 0.25 | 0.68 | 0.114 | 0.0264 | 0.013 | 0.00153 | 0.00778 | 0.0142 | 52x | 443x |
| dipole_power | 32 | 0.015 | 0.36 | 0.00592 | 0.011 | 0.00119 | 0.0012 | 0.00489 | 0.0143 | 301x | 301x |
| loop_bfield | 64 | 0.045 | 0.44 | 0.00824 | 0.0139 | 0.0011 | 0.00108 | 0.00484 | 0.0117 | 401x | 406x |
| plate_potential | 1,024 | 0.684 | 1.13 | 0.00976 | 0.0165 | 0.00236 | 0.00231 | 0.00517 | 0.0137 | 479x | 489x |
| plate_potential | 65,536 | 43.6 | 44.3 | 0.203 | 0.0928 | 0.098 | 0.095 | 0.0314 | 0.0314 | 452x | 1446x |
| plate_potential | 1,048,576 | 698 | 699 | 15.9 | 5.4 | 1.55 | 1.62 | 0.416 | 0.297 | 451x | 2445x |
| fermi_half | 64 | 0.024 | 0.44 | 0.00721 | 0.0107 | 0.00097 | 0.00095 | 0.00492 | 0.013 | 454x | 463x |
| decay_wide | 128 | 0.009 | 0.39 | 0.00432 | 0.00801 | 0.00107 | 0.00106 | 0.00471 | 0.0117 | 365x | 369x |
| decay_wide | 65,536 | 5.2 | 5.68 | 0.351 | 0.178 | 0.2 | 0.337 | 0.0614 | 0.0556 | 28x | 102x |
| rf_oscillatory | 512 | 0.036 | 0.45 | 0.0104 | 0.0099 | 0.00333 | 0.00315 | 0.00594 | 0.0123 | 135x | 143x |
| rf_oscillatory | 65,536 | 6.54 | 7.21 | 0.477 | 0.197 | 0.349 | 0.597 | 0.0979 | 0.0905 | 21x | 85x |
| cube_large | 512 | 0.064 | 0.36 | 0.00543 | 0.0169 | 0.00144 | 0.00103 | 0.00712 | 0.0125 | 251x | 350x |
| cube_large | 2,097,152 | 252 | 252 | 19.3 | 11.4 | 1.93 | 0.178 | 0.498 | 0.386 | 131x | 1416x |

- **The gap is much wider than NumPy showed.** On repeat runs the board is 14x to 495x slower than single-threaded Numba, median 229x, and 37x to 2,445x slower than the fastest CPU case, median 388x.
- **Compiling mattered more than threads for simple programs.** Removing NumPy's intermediate arrays and letting LLVM move work out of the inner loop took `cube_large` from 11.4 ms to 1.93 ms on one thread.
- **Two kinds of case are not worth comparing directly.** Below a few hundred points the parallel cases mostly measure thread start-up, so a single thread wins, and fast32's accuracy needs reading alongside its time. See the next table.

## Accuracy, by how the sum is done

Error in ULPs of the true answer against the 40-digit reference. The double-precision reference case is 0.00 on every rule except where its own rule hasn't converged: the 1,024-point plate rule misses by about 25,600 ULP in every column here, which is truncation, not summing.

| problem | points | board (exact) | CPU terms, exact | NumPy pairwise | NumPy wide64 | Numba wide64 | seq32 1t | fast32 1t | seq32 8t | seq32 16t |
|---|---|---|---|---|---|---|---|---|---|---|
| sin | 16 | 0.00 | 0.00 | 0.00 | 0.00 | 0.23 | 0.50 | 0.50 | 0.50 | 0.50 |
| sin | 16,384 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 15.50 | 0.50 | 4.50 | 0.00 |
| poly_box | 64 | 0.33 | 0.33 | 0.33 | 0.33 | 0.58 | 0.33 | 1.33 | 0.33 | 0.33 |
| gaussian_2d | 1,024 | 0.52 | 0.52 | 0.52 | 0.52 | 0.95 | 7.52 | 1.52 | 1.52 | 0.52 |
| gaussian_2d | 65,536 | 0.48 | 0.48 | 0.48 | 0.48 | 0.54 | 782 | 38.48 | 44.48 | 16.48 |
| gaussian_2d | 1,048,576 | 0.48 | 0.48 | 0.48 | 0.48 | 0.54 | 16,381 | 550 | 1,278 | 484 |
| charge_sphere | 4,096 | 0.24 | 0.76 | 0.76 | 0.76 | 0.25 | 24.24 | 0.24 | 1.24 | 0.24 |
| charge_sphere | 262,144 | 0.24 | 0.24 | 0.24 | 0.24 | 0.22 | 203 | 4.24 | 27.76 | 12.76 |
| circulation | 32 | 0.37 | 0.37 | 0.63 | 0.37 | 0.01 | 0.63 | 0.63 | 0.63 | 0.63 |
| flux_sphere | 1,024 | 0.44 | 0.44 | 0.44 | 0.44 | 0.47 | 2.56 | 8.56 | 1.56 | 0.44 |
| dipole_power | 32 | 1.38 | 1.38 | 1.38 | 1.38 | 0.99 | 0.38 | 0.62 | 1.38 | 0.38 |
| loop_bfield | 64 | 1.05 | 1.05 | 1.05 | 1.05 | 0.91 | 2.05 | 2.05 | 1.05 | 3.05 |
| plate_potential | 1,024 | 25,621 | 25,621 | 25,621 | 25,621 | 25,620 | 25,622 | 25,622 | 25,621 | 25,620 |
| plate_potential | 65,536 | 0.30 | 0.30 | 0.30 | 0.30 | 0.06 | 2.30 | 2.30 | 6.70 | 10.70 |
| plate_potential | 1,048,576 | 0.30 | 0.30 | 0.30 | 0.30 | 0.04 | 1,262 | 1,262 | 109 | 33.30 |
| fermi_half | 64 | 0.13 | 0.13 | 0.87 | 0.13 | 0.11 | 1.13 | 1.13 | 0.13 | 1.13 |
| decay_wide | 128 | 0.00 | 0.00 | 1.00 | 0.00 | 0.24 | 0.00 | 1.00 | 1.00 | 1.00 |
| decay_wide | 65,536 | 0.00 | 0.00 | 0.00 | 0.00 | 0.01 | 591 | 9.00 | 28.00 | 8.00 |
| rf_oscillatory | 512 | 0.37 | 0.37 | 0.37 | 0.37 | 0.44 | 9.37 | 0.63 | 0.63 | 0.37 |
| rf_oscillatory | 65,536 | 0.37 | 0.37 | 0.37 | 0.37 | 0.57 | 178 | 1.63 | 2.63 | 0.63 |
| cube_large | 512 | 1.00 | 1.00 | 2.00 | 1.00 | 0.76 | 9.00 | 1.00 | 0.00 | 0.00 |
| cube_large | 2,097,152 | 0.00 | 0.00 | 0.00 | 0.00 | 0.01 | 1,582 | 261 | 331 | 211 |

- **Summing is what separates the columns.** On converged rules, plain seq32 reaches 16,379 ULP. Pairwise and wide64 stay within 2.00 ULP, close to the board's exact accumulator. So the exact sum beats a naive fp32 total by a wide margin, but NumPy's default gets nearly the same accuracy at no real cost.
- **A seq32 answer depends on the thread count.** The same fixed program gives a different result at 1, 8 and 16 threads, because each thread's total stays smaller. The EVU's sum is the same in any order.
- **fast32 is fastest and can be worse.** Reordering the sum gave up to 1,262 ULP here.
- **The CPU's terms aren't the board's terms** on programs with CORDIC ops, so "CPU terms, exact" differs a little from the board column. Both are within about 1.4 ULP on converged rules.

## Frequency and utilization

"Median" is across the 22 rules. "GHz" weights each logical CPU's `% Processor Performance` by how busy it was, across the whole machine, so background work is included. "Fastest CPU" is the single fastest logical CPU, which is the better number for a one-thread case. "My threads" is this process's CPU seconds per wall second.

| case | GHz, median | lowest | highest | fastest CPU | my threads | all logical CPUs busy | package W |
|---|---|---|---|---|---|---|---|
| numpy_f64 | 4.11 | 4.07 | 4.18 | 4.31 | 0.99 | 2.5 | 32.9 |
| numpy_f32_pairwise | 4.11 | 4.05 | 4.17 | 4.30 | 0.99 | 2.6 | 33.1 |
| numpy_f32_seq32 | 4.11 | 4.07 | 4.16 | 4.33 | 1.00 | 2.5 | 31.8 |
| numpy_f32_wide64 | 4.12 | 4.08 | 4.18 | 4.28 | 0.99 | 3.0 | 34.1 |
| numba_seq32_t1 | 4.12 | 4.08 | 4.16 | 4.32 | 0.99 | 2.6 | 31.8 |
| numba_wide64_t1 | 4.13 | 4.09 | 4.17 | 4.31 | 0.99 | 2.8 | 32.7 |
| numba_fast32_t1 | 4.11 | 4.05 | 4.18 | 4.32 | 0.99 | 2.5 | 32.1 |
| numba_seq32_t8 | 4.15 | 3.81 | 4.24 | 4.17 | 7.87 | 9.6 | 57.0 |
| numba_wide64_t8 | 4.13 | 3.83 | 4.21 | 4.15 | 7.93 | 9.2 | 57.0 |
| numba_seq32_t16 | 3.92 | 3.63 | 4.00 | 3.92 | 13.95 | 16.0 | 63.5 |
| numba_wide64_t16 | 3.89 | 3.68 | 3.96 | 3.89 | 14.01 | 16.0 | 63.0 |

- **The 4 GHz assumption was about right, and slightly low.** One-thread cases held about 4.1 GHz across the machine and about 4.3 GHz on the busiest CPU. 16 threads dropped to about 3.9 GHz. So the clock gap against the FPGA's 100 MHz is 39x to 43x, not exactly 40x.
- **Checked independently.** A loop of known length gave 4.227 GHz against the counter's reading on the busiest CPU, which agree within about 1%. An earlier version of that loop read 12 GHz because LLVM vectorized it, and I replaced it.
- **16 threads aren't 16 cores.** 8 threads got 7.9 of 8 threads' worth of CPU time. 16 threads got about 14, and the machine was then fully busy with its background work. The two extra threads per core bought little time: see the speed table.

### Clocks per point

Board clocks are its reported cycles. CPU clocks are measured time multiplied by measured frequency, on one thread. This replaces the earlier estimate, which assumed 4 GHz and compared against NumPy only.

| problem | points | instructions | board | NumPy f64 | NumPy f32 | Numba seq32 | Numba fast32 |
|---|---|---|---|---|---|---|---|
| sin | 16,384 | 4 | 4.0 | 23.5 | 7.4 | 17.6 | 17.23 |
| gaussian_2d | 65,536 | 11 | 12.1 | 25.6 | 8.1 | 13.8 | 11.95 |
| gaussian_2d | 1,048,576 | 11 | 12.1 | 67.2 | 20.4 | 13.7 | 11.84 |
| charge_sphere | 4,096 | 15 | 16.2 | 102.9 | 23.0 | 5.5 | 1.18 |
| charge_sphere | 262,144 | 15 | 16.1 | 144.6 | 10.1 | 4.4 | 2.19 |
| plate_potential | 65,536 | 12 | 66.6 | 12.7 | 5.9 | 6.2 | 5.99 |
| plate_potential | 1,048,576 | 12 | 66.6 | 63.2 | 21.3 | 6.1 | 6.46 |
| decay_wide | 65,536 | 7 | 7.9 | 21.9 | 11.2 | 12.5 | 21.10 |
| rf_oscillatory | 65,536 | 9 | 10.0 | 29.9 | 12.3 | 22.2 | 37.49 |
| cube_large | 2,097,152 | 12 | 12.0 | 38.5 | 22.7 | 3.8 | 0.34 |

This replaces what I said earlier, that the board uses fewer clocks per point on large runs. It depends on the program:

- **CORDIC-heavy programs: the board really does use fewer clocks.** `sin` takes it 4.0 clocks per point against 17.6 for strict Numba, and it's also ahead on `rf_oscillatory`, `decay_wide` and `gaussian_2d`. A pipelined CORDIC starts a new sine every clock, while strict Numba calls `sinf` one point at a time. NumPy's vectorized `sinf` is closer, and SVML in Numba would likely close the gap. I haven't measured that.
- **Divides and tensor grids: the CPU uses far fewer.** `plate_potential` takes 6.1 clocks on the CPU against 66.6, and `cube_large` takes 3.8 against 12.0. LLVM moves most of the program out of the inner loop, which leaves about 4 clocks for a strict fp32 add, and the EVU repeats every instruction at every point.

This is per clock on one thread. In real time the CPU's roughly 40x clock and its other cores win every rule.

## Energy

Energy comes from the CPU's own RAPL package counter, read through the Windows `Energy Meter` counters. That covers the package only: not DRAM, whose counter reads 0 here, not the NVIDIA GPU, and not the rest of the laptop. I checked the units: over 5 s the energy counter and the power counter agreed to about 2%.

Net energy is the window's energy minus idle power times its length, with idle measured for 1.5 s just before each case. Idle is noisy on a laptop in use: those windows ranged from 16.7 to 36.8 W, median 20.7 W, standard deviation 3.5 W. A value that doesn't clear twice that noise is shown as `<` the limit. Don't read small differences here as real.

Millijoules per run, CPU package only, on rules of 65,536 points or more:

| problem | points | NumPy f64 | NumPy f32 | Numba seq32 1t | Numba wide64 8t | Numba wide64 16t | board power to tie Numba 8t |
|---|---|---|---|---|---|---|---|
| gaussian_2d | 65,536 | 4.36 | 1.38 | 3.3 | 2.11 | 2.31 | 250 mW |
| gaussian_2d | 1,048,576 | 204 | 73.7 | 41.7 | 26.2 | 32.3 | 206 mW |
| charge_sphere | 262,144 | 89.5 | 5.39 | 3.29 | 2.38 | 2.69 | 55 mW |
| plate_potential | 65,536 | 3.01 | 0.904 | 0.775 | 1.01 | 1.39 | 23 mW |
| plate_potential | 1,048,576 | 271 | 67.5 | 13 | 10.7 | 9.63 | 15 mW |
| decay_wide | 65,536 | 5.83 | 2.45 | 2.53 | 2.12 | 2.11 | 374 mW |
| rf_oscillatory | 65,536 | 5.72 | 1.98 | 5.04 | 3.38 | 3.71 | 469 mW |
| cube_large | 2,097,152 | 196 | 88 | 17.8 | 15.5 | 14.4 | 61 mW |

**FPGA board energy isn't in this table yet.** The last column is what the board would have to draw above its idle power to tie 8-thread Numba on energy for one run. It uses only measured numbers: CPU net energy divided by the board's repeat time. Whether the board clears that bar is what a meter would show.

- **A multi-core run costs more power and usually less energy.** About 57 W at 8 threads against about 33 W at 1, while finishing 3x to 4x sooner. On the short `plate_potential` rule the 8-thread case cost more, and that difference is close to the noise.
- **NumPy FP64 is the expensive one on large rules,** at 5x to 27x the energy of one-thread Numba on the four largest.

## EVU cycle profile

Every busy clock of a run lands in exactly one category. Percent of the run's clocks:

| problem | points | clocks | clocks/pt | useful arithmetic % | LOAD % | division stall % | dependency stall % | result FIFO rules % | context scheduling % | setup and finish % |
|---|---|---|---|---|---|---|---|---|---|---|
| sin | 16 | 261 | 16.3 | 12.3 | 12.3 | 0.0 | 0.0 | 0.0 | 34.1 | 41.4 |
| sin | 16,384 | 65,747 | 4.0 | 49.8 | 49.8 | 0.0 | 0.0 | 0.1 | 0.1 | 0.2 |
| poly_box | 64 | 944 | 14.8 | 47.5 | 27.1 | 0.0 | 0.0 | 0.0 | 13.2 | 12.2 |
| gaussian_2d | 1,024 | 12,689 | 12.4 | 56.5 | 32.3 | 0.0 | 0.0 | 9.4 | 0.9 | 0.9 |
| gaussian_2d | 65,536 | 791,775 | 12.1 | 57.9 | 33.1 | 0.0 | 0.0 | 8.9 | 0.0 | 0.0 |
| gaussian_2d | 1,048,576 | 12,678,601 | 12.1 | 57.9 | 33.1 | 0.0 | 0.0 | 9.0 | 0.0 | 0.0 |
| charge_sphere | 4,096 | 66,312 | 16.2 | 61.8 | 30.9 | 0.0 | 0.0 | 7.0 | 0.2 | 0.2 |
| charge_sphere | 262,144 | 4,232,817 | 16.1 | 61.9 | 31.0 | 0.0 | 0.0 | 7.1 | 0.0 | 0.0 |
| circulation | 32 | 202 | 6.3 | 15.8 | 15.8 | 0.0 | 0.0 | 0.0 | 13.9 | 54.5 |
| flux_sphere | 1,024 | 24,992 | 24.4 | 77.8 | 16.4 | 0.0 | 0.2 | 4.4 | 0.7 | 0.5 |
| dipole_power | 32 | 1,465 | 45.8 | 17.5 | 4.4 | 55.7 | 2.0 | 0.1 | 12.2 | 8.1 |
| loop_bfield | 64 | 4,511 | 70.5 | 12.8 | 2.8 | 77.4 | 0.3 | 0.0 | 4.0 | 2.7 |
| plate_potential | 1,024 | 68,432 | 66.8 | 12.0 | 6.0 | 81.5 | 0.0 | 0.0 | 0.4 | 0.2 |
| plate_potential | 65,536 | 4,361,807 | 66.6 | 12.0 | 6.0 | 82.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| plate_potential | 1,048,576 | 69,784,628 | 66.6 | 12.0 | 6.0 | 82.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| fermi_half | 64 | 2,425 | 37.9 | 18.5 | 5.3 | 63.7 | 0.0 | 0.0 | 7.7 | 4.9 |
| decay_wide | 128 | 909 | 7.1 | 42.2 | 28.2 | 0.0 | 0.1 | 7.9 | 9.1 | 12.4 |
| decay_wide | 65,536 | 520,260 | 7.9 | 50.4 | 37.8 | 0.0 | 0.0 | 11.8 | 0.0 | 0.0 |
| rf_oscillatory | 512 | 3,607 | 7.0 | 56.8 | 28.4 | 0.0 | 0.1 | 10.3 | 1.4 | 3.2 |
| rf_oscillatory | 65,536 | 653,527 | 10.0 | 60.2 | 30.1 | 0.0 | 0.0 | 9.7 | 0.0 | 0.0 |
| cube_large | 512 | 6,418 | 12.5 | 47.9 | 47.9 | 0.0 | 0.0 | 0.0 | 2.5 | 1.8 |
| cube_large | 2,097,152 | 25,166,098 | 12.0 | 50.0 | 50.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| long_mixed | 65,536 | 4,385,406 | 66.9 | 22.4 | 6.0 | 71.6 | 0.0 | 0.0 | 0.0 | 0.0 |

The categories:

- **Useful arithmetic:** the FPU accepted an FPU op.
- **LOAD:** the FPU accepted a table read. It takes an issue slot like any other op, so I keep it apart.
- **Division stall:** the divider refused an instruction, the divider's result took the port, or a slot went empty while a context was going round on a divider refusal or had a divide in the FPU.
- **Dependency stall:** an empty slot where every context was waiting for the result of its own last instruction, with no refusal involved.
- **Result FIFO rules:** the FPU's age or full rule refused an instruction, or a slot went empty because of one. This traffic is CORDIC. It doesn't appear anywhere else.
- **Context scheduling:** the pipeline filling at the start, the output side holding a finished context, and the end of the run when no points are left.
- **Setup and finish:** copying the descriptor, program and constants, and the accumulator's finish and final writes.

**This is the real hardware's behaviour.** The counters live in the testbench wrapper `evu_dut.sv`, so the RTL and bitstream are unchanged, and `PROFILE` defaults to 0. On 22 rules up to 70 million clocks, the board's cycles are the simulated clocks plus 2 every time, with no exceptions, and that's the two clocks `kernel_engine` adds around the unit. Each run's categories add up to its length, its issue count equals instructions times points, and its sum and flags equal the model's. Results came from simulation, because the board has no such counters.

- **Without divides, the pipeline is close to full.** Divide-free rules of 1,024 points or more issue on 88% to 100% of clocks. So scheduling and dependencies aren't the limit, and neither of them shows up above 1% on any of those rules.
- **The limit is one instruction per clock.** `cube_large` issues on every clock, and half of those are LOADs: 6 of its 12 instructions read tables. Doing that once per grid line, as LLVM effectively does, would be the most useful change for tensor grids.
- **Dependency stalls are almost zero.** That's direct evidence that 31 contexts are enough for these programs.
- **Division is the one real stall.** It takes 82% of `plate_potential`, 77% of `loop_bfield` and 64% of `fermi_half`, and it's the only thing that takes the board far below one instruction per clock.
- **The result FIFO's rules cost 4% to 12% on CORDIC programs of 1,024 points or more.** That's the first measurement of what those rules cost, and it answers the milestone 6 gap: they do fire on the real traffic.
- **Small runs are mostly overhead.** The 16-point `sin` run spends 75% of its clocks outside the points.

## Open: Ethernet stopped answering

After the laptop-only benchmark, about 40 minutes with no traffic from me, the board stopped answering over Ethernet. I don't have a cause yet.

- The adapter still reported Up at 100 Mbps, but ping and UDP both failed, and Windows had no ARP entry for the board.
- The UART still answered v0.4, and `last_cycles` still held the last run, 388,212,137. So the board kept its configuration, and `cmd_proc` and the kernels were healthy.
- UDP had worked just before the idle stretch: STATUS answered after the resend experiment.
- Reprogramming reset the board and the link then stayed down, so the state was lost before I could see LED5, LED6 or LED8 to LED14.

It could be the board's Ethernet stack, the PHY, or the laptop's adapter, and this evidence doesn't separate them. It's also the first time this design has sat idle for that long and then been asked to talk.

## What wasn't measured

- CPU energy excludes DRAM, the GPU and everything outside the package.
- **FPGA board energy.** The Nexys A7 has no power sensors I can read, so this needs an external meter.
- **Laptop energy while driving the board.** The Ethernet link went down before this ran.
- A run pinned to chosen cores, and a machine with nothing else open.
- SVML in Numba, which would speed up its `sin` and `exp`. I expect that to make the CPU faster still.
- Which stall rule fired on the board itself. The profile comes from simulation, tied to the board by clock count.
