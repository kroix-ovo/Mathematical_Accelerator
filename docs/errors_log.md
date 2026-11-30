# Errors log

My running log of everything that's gone wrong on this project: RTL bugs, board and link trouble, testbench bugs, tool weirdness, and the times I said something the data didn't back up. I pieced the early entries together after the fact from my session notes, so those are a bit tidier than they'd be if I'd written them on the day. From here on I add an entry the day something breaks, fixed or not.

Every entry gets a number (E-NN) so I can point at it from other docs, and every one ends with the fix, or with what I'm doing about it if it's still open.

## Still open

Quick list so I don't lose track. The full write-ups are in the dated entries below.

- **E-01:** Ethernet goes quiet after a long idle stretch (2026-11-06). No cause yet.
- **E-02:** the link won't come back after the laptop's adapter resets (2026-10-21). Needs MDIO.
- **E-03:** extra UDP datagrams during a run get dropped silently (2026-11-05).
- **E-04:** a run can't be cancelled (2026-11-05).
- **E-05:** 99th-percentile round trip got worse on the new Realtek driver (2026-10-21).
- **E-49:** the Ethernet transmit checksum path has almost no timing margin, and it failed the SRT divider's build (2026-11-09).
- **E-97:** the latest set 6 report has one exact-operation mismatch on degree conversion.
- **E-103:** some block figures in the architecture PDF have less than 1 pt of label clearance. The README overview passes at 1 pt.

---

## 2026-09-30: phase 0 and 1, link and control layer

**E-06. Model counted empty packets as errors.** The Vivado vector test flagged it: the hardware ignored empty packets and my Python model counted them as errors. The two just disagreed on what an empty packet means.
**Fix:** changed the model to ignore them, same as the hardware.

**E-07. Scratchpad read as X in simulation.** Unwritten memory came back undefined in sim, but on the FPGA it starts at zero, so sim and board didn't match.
**Fix:** initialised the scratchpad to zero.

**E-08. Write enable missing the byte select.** Caught this one reading the code before any test ran: `m_we` wasn't qualified by `bsel == 3`.
**Fix:** added the qualifier.

**E-09. `uart_tx` counter and COBS decoder were a mess.** First drafts of both were muddled and hard to follow. Nothing had failed yet, but I didn't trust them.
**Fix:** rewrote both cleanly before testing.

**E-10. Barely met 100 MHz.** First build passed with only +0.36 ns of slack, which is too tight for logic this simple. The long paths were the transmit path, the scratchpad writes, and the command processor's `len`-based loop compares.
**Fix:** registered the transmit path and scratchpad writes (+0.55 ns), then precomputed the loop limits into registers (+0.72 ns).

## 2026-10-08 to 2026-10-14: phase 2, fp32 FPU

**E-11. Adder lost NX on tiny operands.** The UVM regression found adds with a very small operand coming back without the inexact flag. Shifting the tiny operand far enough dropped its bits before the sticky bit ever saw them. This was the only real arithmetic bug the regression caught.
**Fix:** the sticky bit now collects every bit shifted out, however far the shift goes.

**E-12. Missed 100 MHz by about 1.5 ns.** The block RAM output went straight into the FPU, and rounding happened in one clock.
**Fix:** registered the RAM output and split rounding over two clocks. The kernel went to `4n + 9` cycles, `33n + 6` for divide and sqrt.

**E-13. Two `always_ff` blocks driving one array.** Verilator complained, since that breaks the one-driver rule.
**Fix:** plain `always` blocks, the way Vivado's dual-port RAM template does it.

**E-14. A pile of tool problems.** Most of the day went to tools, not the design. Each workaround has a comment at the spot, and they're also in `docs/verification.md`.
- `xelab` crashed on an inline constraint mixing a sequence variable and an enum cast. **Fix:** two `randomize()` calls and `local::` in `fpu_rand_seq`.
- `xelab` wrote DPI paths into C strings, and `C:\Users` has the bad escape `\U`. **Fix:** `run_uvm.py` passes forward-slash paths.
- `cmd.exe` split plusargs at `=`. **Fix:** quote them on Windows.
- The ancient gcc inside `xsc` compiles `<` and `<=` to quiet compares, and its `sqrtf(-x)` returns the input. **Fix:** the C reference spells out those IEEE rules itself, and pytest builds the C model with the same compiler and flags.
- Icarus turned a port-connection expression into X. **Fix:** named wires in `fpu.sv`.
- Icarus wants a cast for `?:` between enum values. **Fix:** `if`/`else` in `kernel_engine.sv`.
- Icarus defaults to 1 s time precision, so cocotb couldn't make a 10 ns clock. **Fix:** pass an explicit timescale.
- `xvlog` wouldn't take a function's `output` queue into a `ref` argument. **Fix:** `inout` on the helpers.
- Shell escaping put an actual null byte into a file. **Fix:** replaced it, and edits go through script files now.

**E-15. Every command took 16 ms on the board.** Not the FPGA: the FTDI driver's default latency timer is 16 ms. Also learned the hard way that unplugging the board wipes the FPGA, since JTAG programming doesn't survive a power cycle.
**Fix:** set the latency timer to 1 ms in Device Manager, and the NOP round trip dropped to about 1 ms. Reprogram with `program.tcl` after every power cycle.

## 2026-10-20 to 2026-10-21: Ethernet

**E-16. Every reply went out twice.** ARP, ping and UDP, all doubled in sim. The transmitter was looking at the stale "pending" flag and starting again.
**Fix:** a one-clock wait before it checks the flag again.

**E-17. Second frame in a datagram could get dropped.** There's one clock while `cmd_proc` hands its reply to `frame_tx` where a second frame could slip in and be lost.
**Fix:** the idle check covers that clock now.

**E-18. RMII receive window off-centre.** The first build looked fine, but only because my multicycle constraint made the receive hold check way too lenient. With the correct check, the window was off-centre.
**Fix:** took the PHY delays from the LAN8720A datasheet (rev 1.4, Table 5.10), moved the 50 MHz reference clock to 321.75°, and made TXD and TX_EN change on the falling edge. The board-level xsim checker throws 594 violations at the wrong phase, so it isn't passing by luck. The margins still lean on my guess of 1 ns of board trace delay.

**E-19. `eth_rx` checks were wrong.** The ARP fixed-header check and the `l4_end` width came out muddled in my first pass.
**Fix:** rewrote both before testing.

**E-20. The cocotb vector test had never worked on Icarus.** The runner didn't set a timescale, and CI only runs Verilator, so nobody noticed. A separate "results file not found" turned out to be my WSL venv missing `mathaccel`.
**Fix:** the runner sets a timescale, and I ran with `PYTHONPATH=sw`. Passes on both simulators now.

**E-21. Link wouldn't come up.** The board's RJ45 LEDs were on, but Windows said the cable was unplugged. It was the Realtek adapter's power-saving stuff.
**Fix:** turned off Green Ethernet, Power Saving Mode and Gigabit Lite, replugged, and got 100 Mbit/s full duplex. The later driver update turned them back on and the link stayed up anyway.

**E-22. Replies showing up seconds late.** About 1 in 190 replies arrived late, up to 5 s. The board had run every request; the reply just didn't reach Python until the next frame came in. I added latching debug LEDs (LED12 to LED14) and they stayed dark through about 50 stalls, so the board sent every reply within 10 ms. The laptop's adapter was sitting on received frames.
**Fix:** turning off Interrupt Moderation did nothing. Turning off Receive Side Scaling got it to about 1 in 20,000. Updating the driver to 10.80.50.407 got 0 in 10,000. I kept the debug LEDs in the design.

**E-02. Link doesn't come back after the laptop's adapter resets. (open)** Every time a Windows settings change reset the adapter, the link stayed down until I replugged the cable at the laptop end. The design has no MDIO management (`nexys_top.sv` runs on the PHY's power-on defaults), so the FPGA never notices the link is gone or restarts the PHY. On 2026-11-05 a replug wasn't even enough (see E-38).
**Fix so far:** replug the cable, and reprogram if the UART is dead too. The real fix is reading the PHY's link status over MDIO and resetting it when the link stays down.

**E-05. Tail latency went up on the new driver. (open)** After the driver update the 99th-percentile NOP round trip was 986 µs, up from 234 µs, even though the median improved to 88 µs. I haven't looked into it, and I haven't tried the new driver with RSS back on.
**Fix so far:** nothing. Every reply still arrives, so it's not hurting correctness.

**E-23. More tool problems.**
- Icarus crashed (`assign_to_lvector`) on `'{a, b}` into an unpacked-array output port. **Fix:** two separate assignments in `eth_rx.sv`.
- xsim crashed on a `fork` inside a `foreach` inside a `fork`. **Fix:** `tb_nexys_eth` uses a free-running receiver that fills a queue.
- A virtual interface has to match its instance's parameter values. **Fix:** the PHY model's timing values are variables, not parameters.

## 2026-10-22 to 2026-11-04: phase 3, CORDIC functions

**E-24. Signedness bug in the CORDIC shift.** I wrote `(mode==M_LIN) ? '0 : (cy >>> i)`, and that made the whole expression unsigned, so `>>>` shifted logically. The scoreboard caught the bad results.
**Fix:** split it into separate statements, with a comment so I don't do it again.

**E-25. FPU tags coming round again.** The first SV run had an EXP result waiting 263 clocks. Tags are 8 bits, so after 256 newer requests a tag repeats and the caller can't tell whose result is whose.
**Fix:** an age rule in the result FIFO so the oldest result leaves first, plus upper-bound latency checks in the scoreboard.

**E-26. Timing kept slipping as CORDIC grew.** Slack dropped to +0.268 ns, then +0.061 ns in milestone 3.
**Fix:** moved the exponent add to B1, gave `round_pre` its own stage (latency 51 to 52), and folded `zneg` and the linear gating into the adder direction, which also cut LUTs from 11.5k to 8.5k.

**E-27. Reference model problems.**
- MinGW's `sin` and `cos` are wrong for huge arguments (`sin(FLT_MAX)` gave 0.99998). **Fix:** my own integer Payne–Hanek reduction in `fp_ref.c`.
- `mpf_to_fraction` ran out of memory on `exp` of huge negative inputs. **Fix:** clamp to 2^±400.
- `sin` of a subnormal was missing UF, because mpmath hands back exactly x. **Fix:** tiny results off the exact list force UF.
- `exp` overflow counted as infinite ULP error. **Fix:** a correctly rounded inf counts as 0.5 ULP.
- The `small_sin` significand window was off by one bit, coverage bins counted cases that can't happen, and the screened-mode count included rule-decided cases. **Fix:** corrected all three.

**E-28. Keywords, Icarus and a slow driver.**
- `small` and `pure` are keywords. **Fix:** renamed `is_small` and `only6`.
- Icarus won't do field writes on array-of-struct elements. **Fix:** whole-struct local assignments, local copies for reads, and the valid bits moved into the shift register.
- The pyuvm FPU driver wasted an idle clock per item. **Fix:** it grabs the next item on the falling edge.

**E-29. Vivado failing for no reason.** First a stale `.Xil` folder, then "couldn't read file …/common.tcl", then "…/unimacro_vhdl.tcl". Every time, WSL simulations were running alongside. Antivirus scanning `C:\Xilinx` might be part of it; I haven't checked.
**Fix:** delete `.Xil` first, and never run Vivado and WSL sims at the same time. Hasn't happened since.

**E-30. Icarus `EthMultiTest` read X at time 0.** Its monitor read `rmii_tx_en` before reset had settled it. It failed the same way on a102de5, so it was older than phase 3.
**Fix:** I fixed it in a67302d. The monitor in `test_eth_uvm.py` waits for reset to release (`await FallingEdge(dut.rst)`) before it starts watching.

**E-31. Things I claimed without measuring.**
- I said `ln`'s lower correctly-rounded rate came from the near-1 path. Measured it: the near-1 path misses 4.7%, the main path 0.52%, and the worst error is on the main path. **Fix:** the docs say that now.
- I guessed 80 minutes per function for the every-input sweep. At about 0.7 MB/s it's more like 26 hours. **Fix:** corrected in the docs.
- `docs/protocol.md` said 0.61 ULP max. The highest I ever measured is 0.629 (atan2). **Fix:** changed it to 0.629.

## 2026-11-04 to 2026-11-05: phase 4 milestones 1 to 4, the expression unit

**E-32. Every negative total came out as -inf.** First accumulator run failed on every negative sum. In `fp_accum`, `33'(~rd)` widens before it inverts, so the extra top bit got inverted too and pushed a false carry up through the segments.
**Fix:** `{1'b0, ~rd}`.

**E-33. xsim hung on every EVU run.** Verilator was fine. `desc_addr` went through `arg32(0)` in a port expression, which xsim evaluated once at time 0 and got X. Real hardware would have been fine; Verilator just hid it.
**Fix:** a plain slice, `args[SCRATCH_AW-1:0]`.

**E-34. Injected bugs showed holes in my tests.** First pass of 26 injected bugs only caught 21. Table 5 was never range-tested, power-of-two grids hid lost bits, and nothing checked a carry out of the running sum. Back in milestone 3 my mutation script also said one bug survived when it hadn't; the script misread its own output.
**Fix:** added tests for all three holes, and now 27 of 30 get caught. The other 3 can't be told apart from correct behaviour (one needs a 2^32+1 grid, which can't exist). The script trusts the exit code now instead of parsing text.

**E-35. Testbench races and monitor bugs.**
- The accumulator monitor lost a result when the driver's clear landed on the same clock as `out_valid`. **Fix:** check `out_valid` first.
- The EVU monitor missed `done`, which shows up after busy drops. **Fix:** check `done` before the busy skip.
- `EvuLimitTest` wrote the next mode on the done clock. My first guess (a reset skip) was wrong. **Fix:** one more falling edge.
- A `start` helper clobbered `uvm_sequence.start`. **Fix:** renamed `run_desc`.
- Icarus showed X on `pending` before the first run. **Fix:** the per-run counters reset on `fifo_rst`.
- The random generator's `b` field could hit 127 and trip `Program.check`. **Fix:** `randrange(64)`.
- `program` is a keyword. **Fix:** renamed `code_at`.
- C functions weren't exported on Windows. **Fix:** an `EXPORT` macro.

**E-04. No way to cancel a run. (open)** Once an EVU run starts, only a reset stops it. A huge grid just keeps the board busy until it's done.
**Fix so far:** guard rails on the host. The driver refuses anything it expects to take over 30 s (`RunTooLong`), and `Run.check` rejects a dimension of 65,536 or more and more than 2^32 points. The real fix would be an abort command in the protocol.

## 2026-11-05 to 2026-11-06: phase 4 milestones 5 and 6, host tools and board

**E-36. The biggest class rules could never fit.** `Run.check` threw out the 4096×16 rules because one axis went past the 65,535 limit.
**Fix:** `integral_run` splits long axes into a panel midpoint and a node offset on two grid dimensions.

**E-37. udpsim timing out.** The Python model is a lot slower than the hardware, so timeouts based on cycle counts kept firing.
**Fix:** `evu_time_scale` is 100 for udpsim only. Board timeouts didn't change.

**E-38. Board dead at the start of milestone 6.** The link was `Disconnected` before and after programming, a replug didn't help, and the UART had gone quiet too. The board had probably lost its configuration. No idea why.
**Fix:** reprogrammed it, and the link came up within 2 s. Same root problem as E-02 as far as I can tell.

**E-03. Extra datagrams during a run vanish. (open)** A datagram holds its slot until its command finishes, so during a run only one more fits. That one waits and runs afterwards. Anything past it gets dropped with no reply, and only LED6 shows it. A resent RUN gets held and runs a second time, and no counter shows that either. I'd also written that two more fit; reading the RTL said one.
**Fix so far:** the driver sends EVU runs exactly once (`evu_start`), and on a timeout it asks whether the run is `running`, `finished` or `not started` instead of resending. Fixed my driver comment and the milestone 5 gate. `docs/protocol.md` still says frames during a run are dropped, which is only true on the UART. That waits for milestone 7.

**E-39. `frame_errors` stuck at 6.** Not really a fault, just logging it so the number makes sense later: my deliberate UART requests during a run got dropped, which is what the UART does.
**Fix:** nothing needed. It clears on reset.

**E-42. Small stuff in my own code.**
- A `test_calc` test expected 2.0 for a gradient line integral. **Fix:** it's 4.0.
- A report check matched the speed table, which has the same column count as the correctness table. **Fix:** filter on `" | yes | "`.
- `sorted` choked on a SymPy boolean. **Fix:** wrap it in `bool()`.
- The `exact_sum` sNaN check gave up after 1,000 terms. **Fix:** vectorised it so it checks all of them.
- The `early_last` coverage logic was wrong. **Fix:** `any(i.last for i in written[:-1])`.
- A test lambda failed on base 0 for unused tables (real memory was fine). **Fix:** fixed the lambda.
- Big inline bash commands with several heredocs wouldn't parse, and heredocs mangle `\n` and backticks. **Fix:** edits go through script files or the Edit tool.
- My shell grabbed an old system Verilator for cocotb. **Fix:** source the OSS CAD Suite first, like `run_pyuvm.py` does.

## 2026-11-06 to 2026-11-07: CPU comparison

**E-40. CPU calibration said 12 GHz.** LLVM vectorised my plain multiply loop, so it was doing several passes per clock.
**Fix:** switched to `x = (x*k) ^ (x>>29)`, which can't be vectorised and takes 4 clocks a pass. Got 4.227 GHz against Windows' 4.268 GHz on the busiest core.

**E-41. More claims the data didn't back up.**
- I'd said the board uses fewer clocks per point than the CPU on big runs. That was only true against NumPy. Against compiled Numba it depends on the program: the board wins on CORDIC-heavy work and gets crushed on divides and tensor grids. **Fix:** the comparison doc says that now.
- A gate draft said "at most 35x" and listed causes I never measured. **Fix:** swapped in the measured numbers and dropped the causes.
- Back in milestone 4 a draft had some unsupported figures (43 s per instruction, bug counts, the old WHS). **Fix:** corrected from the logs before it went in.

**E-43. Small stuff while building the comparison.**
- ruff flagged long lines and a loop closure in `evu_report.py`. **Fix:** per-file ignores in `pyproject.toml`.
- The enum reference `u_evu.RUN` for the profile counters didn't work. **Fix:** `PH_*` localparams on `cov_phase`.

**E-01. Ethernet went quiet after sitting idle. (open)** After about 40 minutes with no traffic from me, the board stopped answering ARP, ping and UDP. Windows still said the adapter was Up at 100 Mbps but had no ARP entry for the board. The UART was fine: v0.4, and `last_cycles` still held my last run (388,212,137), so the board hadn't reset and the core was healthy. UDP had answered STATUS right before the idle stretch. Then I reprogrammed it before reading any LEDs, which threw away the evidence. Two reprograms later the link was still `Disconnected`, and it still was on 2026-11-07. Could be the board's receive path, the PHY, or the laptop's adapter; nothing I have separates them. First time the design has sat idle that long and then been asked to talk.
**Fix so far:** none. Next time, before touching the board: read LED5, LED6 and LED8 to LED14, check the adapter in Windows, get STATUS over the UART, then try a replug at the laptop end. Once the link's back I'll run an idle watcher that sends a UDP STATUS at about 10, 20 and 40 minutes, with a UART STATUS each time, and see if it happens again. If it's the PHY, the MDIO fix for E-02 probably covers it.

## 2026-11-08 to 2026-11-09: divider split and experiments

**E-44. Two cycle-bound tests assumed the 33-clock divider.** Experiment A's 20-clock divider failed `test_cycle_bounds_follow_the_divider`, which wanted the divide program's bound to be over 30 clocks per point higher than the plain one. My new overlap test made the same assumption about one lane, so it would have failed for D, B and E.
**Fix:** both tests now compute the expected floor from `DIV_INTERVAL`, `DIV_LANES` and the square-root constants (`324e24f`), cherry-picked identically into every branch. The baseline's numbers didn't change.

**E-45. My overlap probe never saw a pipelined divider busy.** `DsProbe` counted the divider as busy while its `in_ready` was low. B's pipelined divider is almost never refusing, so the probe reported 0 clocks of divide/sqrt overlap and the regression failed, though every result was right.
**Fix:** in B and E, the probe counts a divide as in progress while it holds a queue place (`u_div.cnt != 0`). Then B's regression showed 4,127 clocks of overlap.

**E-46. A comment I generated was too long for ruff.** My candidate script wrote a `LAT_CORD_MAX` comment of 129 characters in D, B and E, and D's lint step failed.
**Fix:** shortened it in all three before B's and E's gates ran.

**E-47. `cmd.exe` split `STEPS=1` at the equals sign.** Passing `-tclargs STEPS=1` to Vivado through `vivado.bat` gave synthesis a generic called `1`. Quoting it got the quotes through to Tcl as part of the value. Same trap as the xsim plusargs in verification.md.
**Fix:** `build_div.tcl` strips quotes from its arguments, and I pass the argument quoted.

**E-48. Vivado sometimes couldn't read its own install files.** Three out-of-context builds stopped at synthesis with `couldn't read file "C:/Xilinx/Vivado/2023.2/scripts/rt/..."`, twice while I was starting several at once and once with only one running. Running the same command again worked every time. There was also a second, idle `vivado.exe` I hadn't started, which I left alone. I don't know what was holding the files.
**Fix so far:** retried. If it keeps happening, check for an antivirus scan of `C:\Xilinx` and start Vivado runs one at a time.

**E-49. The Ethernet checksum path failed the SRT divider's full build. (open)** Experiment C routed at WNS -0.101 ns. Its worst path was `u_enc/rd_reg` → `u_eth/u_tx/psum_reg`, nothing to do with the divider: out of context the SRT divider had +1.356 ns. It is also the worst path in B's build (+0.191). Every build has had only 0.05 to 0.3 ns of slack, so placement changes elsewhere can push this path over.
**Fix so far:** none; I counted C as failing timing, as my rule says. The path needs its own look (a register stage or a narrower adder) before I merge any divider.

## 2026-11-10: divider board runs

**E-50. No Ethernet link at the start of the divider board runs.** Windows showed the `Ethernet` adapter (192.168.10.1) as Disconnected at 0 bps, and ping to 192.168.10.2 failed. The board was on USB and answered PING and STATUS over COM3 with zero CRC and frame errors. Reprogramming the board didn't bring the link up, though it did last time (see the replug trap in verification.md), so I think the cable isn't seated at one end.
**Fix:** the cable had come loose. After reseating it, Windows showed 100 Mbps and the board answered ping, with no reprogramming needed. The UART runs had gone ahead first, then the Ethernet runs passed.

**E-51. My `--no-eth` option ran the Ethernet suite anyway.** I added `--no-eth` to `board_suite.py` when the link was down (E-50). It skipped the bring-up but left the UDP suite in a block that still ran, so each "UART only" run did UART, UDP, then UART again, and the second UART report overwrote the first. The cable had been reseated by then, so the UDP suite worked and every step passed. I only noticed because the folders had an `evu_udp.md` they shouldn't have had.
**Fix:** the UDP block now checks `--no-eth` too. A stubbed run shows exactly one step, `evu-uart`. The evidence README says which reports came from which steps.

## 2026-11-11: square-root experiments

**E-52. My probes took the old square root's step counter for a queue.** To let one testbench serve every square-root candidate, I made the overlap and queue probes treat any divide or square-root unit with a `cnt` register as pipelined. The original one-at-a-time `fp_sqrt` also has a `cnt`: it counts its iteration clocks. On main the queue probe then looked for a `q_cnt` that doesn't exist, and all seven pyuvm FPU steps failed at time 45 ns. The experiment branches weren't affected, since every unit there that has `cnt` also has a queue.
**Fix:** the probes now look for `q_cnt`, which only a unit with a result queue has. I cherry-picked the same commit into all three branches.

**E-53. The three square-root gates stopped after two minutes, and no Vivado build ran.** Each worktree's `summary.json` said "failed" on 18 of 26 steps, the same 18 in all three, including steps the square root doesn't touch (udpsim, CORDIC, xsim). Every one of those steps took 0.0 to 0.1 s and left an empty log, so they never started. My first launcher script called Vivado through `cmd.exe /c`, which Git Bash mangles, so I stopped it. That also took down the gate processes it had started. The steps already running finished, and every one queued behind them failed to launch. My second script was meant to wait for the gates and then run the builds, but it exited with code 4 and printed nothing. Its wait loop counted processes whose command line matched `run_gate.py`, and that query matches itself, so it could never have reached zero anyway.
**Fix:** none of the 18 results count, and I'm re-running each gate from its own shell. The wait now leaves out its own process, and the Vivado builds run only after every gate's summary has been read.

**E-54. The 16-entry-FIFO regression stopped reaching the "FIFO full" stall on every square-root candidate.** In the re-run, each candidate passed 25 of 26 gate steps. `pyuvm-fpu16` failed on all three: every result was right (24,823 checked, 0 errors), but the final check found 0 clocks stalled by a full CORDIC FIFO, and the most results ever stored was 15 of 16. Main still reaches it. The FIFO comes last at the result port, so it only fills when 16 CORDIC results arrive while faster units hold the port. `FpuCordicMixSeq` only does that on a round with exactly 16 CORDIC ops and a 6-clock run long enough to cover all 16 results. Whether such a round lines up depends on the timing of the earlier random traffic, which the pipelined square roots change.
**Fix:** the sequence now ends with three rounds that fill the FIFO on purpose: 16 CORDIC ops, then 90 six-clock ops. The random rounds before them are unchanged. Committed on main and cherry-picked into the three branches. Then the pyuvm FPU steps were re-run everywhere.

**E-55. Two of the square-root unit's out-of-context builds failed in synthesis.** S1's and S2's `build_sqrt.tcl` stopped with `couldn't read file ".../retarget_vhdl.tcl": No error`. That's the intermittent Vivado file-read failure I've hit before, and my re-run script had lost the retry the earlier script had. The full builds for the same branches had passed just before.
**Fix:** I re-ran those two builds.

**E-56. The first square-root board run stopped at the Ethernet bring-up.** board_suite programmed the baseline bitstream, then `eth_bringup.py` found the laptop's `Ethernet` adapter Disconnected at 0 bps. The cable had been unplugged from the FPGA. Once it was plugged back in, the adapter came up at 100 Mbps in about 6 seconds, and the board answered ping.
**Fix:** I re-ran the baseline's suite without reprogramming. The board still held the same bitstream, and programming resets the PHY, which could have dropped the link again. The three candidates were each programmed as usual and the link stayed up through all of them. The evidence README says which baseline run has no program step.

## 2026-11-11: host-language experiment (Python, Rust, C)

**E-57. The first Linux software matrix had five test failures from missing cocotb.** 453 tests passed and five failed because the WSL environment had only the runtime dependencies, not the development ones the cocotb tests need. Nothing in the framing code was wrong.
**Fix:** I installed the declared development dependencies and re-ran the whole matrix, which passed. The failed attempt is kept as `linux-control-before-dev-deps.txt`.

**E-58. My first board pilot checked EVU results against a field that doesn't exist.** `board_language_bench.py` compared the board's results with `expected.values`, but the reference model's `EvuResult` has no `values` field, so the pilot stopped with `AttributeError` right after the sustained runs. That was a bug in the benchmark, not in the driver or the board.
**Fix:** the check now uses the reference result's real field. The failed pilot log (`pilot-control.txt`) is kept.

**E-59. A cleanup STATUS query in the pilot got stuck behind a query that was already waiting.** After the timeout fault test, the harness sent a STATUS to check that the long RUN had finished. The device was set to `retries=0` for the fault test, and the receive slot was still taken by the earlier query, so the single STATUS attempt was dropped and the run stopped. Again a harness bug; the production driver wasn't changed.
**Fix:** for that cleanup, the harness now sets a 2 s timeout and `retries=3`. Retrying STATUS is safe because it only reads state, and RUN itself is still never retried. Cleanup sits outside every timed case, so this doesn't touch any measurement.

**E-60. The 5 ms fake timeout broke an image upload in round 3.** To test recovery from a receive timeout during a long RUN, the harness shortened the receive timeout to 5 ms. That short timeout also applied while the round-3 control process was uploading the fault test's image, so the upload timed out and the process stopped (`round-2-software-control.failed-1.txt`; rounds are numbered from 0).
**Fix:** the 5 ms timeout now applies only to the recovery query after RUN. I re-ran that whole control process and kept the other finished rounds, since the timed code, drivers, inputs and bitstream hadn't changed.

## 2026-11-11: phase 5 milestone 1 (rules path)

**E-61. Constants sent through the expression unit would never have run on the board.** My first plan sent "5 divided by 9" to the EVU as a one-point map. The compiler computes every constant subexpression exactly on the laptop and rounds it once, so the board would only have copied 0x3F0E38E4 back. The answer is right, but nothing was computed on the FPGA.
**Fix:** a formula with no variables now runs on the FPU kernel one op at a time (`agent/constant.py`). Every typed number becomes its own input before lowering, so the compiler's rules still choose the ops (DIV, SUB, square-and-multiply), and each op is checked bit for bit against `fpu_evaluate`.

**E-62. SymPy rewrote atan2(1, 2) into atan(1/2) even with evaluate=False.** The parser's unevaluated mode covers operators but not every function, and atan2 simplifies itself for a positive second argument. That would have folded 1/2 on the laptop and run a different op.
**Fix:** in unevaluated mode each FPU function is called through `functools.partial(f, evaluate=False)`. A test checks that "atan2 of 1 and 2" runs ATAN2(1, 2).

**E-63. "square root of 2" was read as root finding.** The keyword stand-in matched "root" and stripped "root of", leaving "square 2", which failed as an unknown word. It refused rather than running something wrong, but it couldn't read one of my own examples.
**Fix:** the root keyword skips "square root" and "cube root".

**E-64. "integrate x from 0 to 1" lost its integrand.** The range "x from 0 to 1" took the x along with it, so the formula was empty. The same happened to "cos x - x between 0 and 1".
**Fix:** a range only takes its variable when a word like "for" or "and" (or a comma) introduces it. Otherwise it takes the text from "from" or "between" on, and the variable stays in the formula.

**E-65. The no-new-numbers check flagged "minus 3".** The parser folds "- 3" into the single number -3, and the check looked for -3 among the typed numbers, which only held 3.
**Fix:** the check compares sizes. A sign can only come from a minus I typed.

## 2026-11-11: phase 5 milestone 2 (phrase sets)

**E-66. "the sine of thirty degrees" couldn't be read.** normalize converted units before number words, so the degree rule only ever saw "thirty degrees" and left "degrees" behind as an unknown word. "sine of 30 degrees" worked, which is why milestone 1's tests missed it. The training phrases found it on 8 sentences.
**Fix:** number words now run before units. Both run before lowercasing, and the number-word rules ignore case themselves.

**E-67. "the zero of f" became "the 0 of f".** The number-word rule turned "zero" into 0, so the root keyword never matched and the sentence was read as a formula to evaluate. It failed with "a grid needs a count", a confusing message, but nothing ran.
**Fix:** a number-word run can't start with "zero of" or "zeros of".

**E-68. Two kinds of training phrase fell outside the keywords.** "integrate (-y, x) around the circle (…)" was taken as a plain integral, because only "along" marked a line integral. "what method should I use for …" wasn't refused, because the out-of-scope rule only knew "which method". Both failed to read rather than running anything.
**Fix:** "around the curve/circle/path" marks a line integral, and "what or which" + "method, formula, rule, approach, technique" is out of scope.

## 2026-11-11: phase 5 milestone 3 (classifier)

**E-69. Two rule faults found by the held-out test split.** The classifier got every intent right, but 20 of 372 in-scope test phrases came out as the wrong operation, which missed the 95 % exact-operation gate (94.6 %). Every one of them asked before running, so none ran.
- "make a table of x squared …": "a" is a valid one-letter variable, so the article became a factor and the grid failed with "a has no value".
- "find where cos(x) - x crosses zero between 0 and 1": "zero" became the number 0, "where" and "crosses" were left out as unknown words, and implicit multiplication turned "- x 0" into "- 0*x". The operation became root_find(cos(x), …). This one is the worse fault: a stray number beside a formula changes it without any parse error. Only the unknown-word rule made chat ask.
**Fix (2026-11-12):** I made milestone 3's test families training families and wrote a new test set first (milestone 3b). Then two general rules: a number that only a space separates from a variable, a number or a closing bracket is now an error instead of a hidden multiply ("sqrt 2" still reads as a call), and "a" in front of a word that isn't math is an article. For a root, "crosses 0", "hits 0" and "is 0" after a formula become "= 0". The keyword rules also learned "crosses zero" as a root and "walk me through", "teach me" and "my answer" as refusals, since those are training wordings now.

**E-70. The first chat request took 6.6 s.** The classifier's encoder loaded on the first sentence, so its load time showed up as "translate 6642 ms".
**Fix:** chat loads the scorer at start-up and says which one it's using. A request then takes about 7 to 8 ms to translate.

## 2026-11-12: phase 5 milestone 3b (second test set)

**E-71. "equals" between two formula parts made a product.** "root of cos x equals x between 0 and 1" became root_find(x*cos(x), ...) with no warning. The formula-text step dropped "equals" as a filler word, so "cos x x" was left, and implicit multiplication joined it. I found it while spot-checking the E-69 fix on training-style sentences.
**Fix:** "equals" is always an "=" now. A root reads it as an equation (the root of the difference of the two sides, which asks first), and anywhere else the "=" is a parse error.

**E-72. Three wordings in the second test set that the rules can't read (open).** The classifier got every intent right and nothing ran wrong, but 36 of 438 in-scope test phrases were unreadable, so exact operation is 91.8 % against the 95 % gate.
- "what do i get for x^2 sin(y) at (1, 2)": the pronoun "i" is read as a variable, the same kind of fault as the article "a" in E-69.
- "line integral please: (-y, x) along ...": the colon isn't an allowed character in a formula.
- "where is cos x - x zero between 0 and 1": the "zero" after the formula is left as a loose 0. The E-69 rule now stops it with "no operator between x and 0" instead of reading cos(x) - x*0, so the new check worked as meant, but the sentence still isn't read.
**Fix (milestone 3c):** after the second set became training data: "i" after a helping verb or opening the sentence is a pronoun, a colon followed by a space is punctuation, and in a root a lone 0 closing the formula means "= 0". Training translates 1848 of 1848 phrases exactly.

## 2026-11-12: phase 5 milestone 3c (third test set)

**E-73. Three more wordings from the third test set (open).** Intent was 100 % and nothing ran wrong unasked, but exact operation was 89.5 % (86.0 % after the change below).
- "find x where x^2 - 2 is zero between 1 and 2" became root_find(x**3 - 2, ...): the x after "find" was multiplied into the formula. Chat asked first only because "where" was an unknown word. This is the second time (after E-69) that a formula changed and only the ask-first rule stopped it.
- "can i get 5/9": "get" is a filler word, so "i" ends up in front of a number and the pronoun rule doesn't see a word after it.
- "what's x^2 sin(y) equal to at (1, 2)": "equal" becomes "=", which is an error outside a root.
**Also:** after scoring, a unit test showed the pronoun rule dropped the variable in "i times x". I gave "i" the article rule's exception list, which includes "the", so "can i get the square root of 2" now keeps i as well. The evidence file is from the final code (86.0 %). I didn't tune it back after seeing the test results.
**Fix (milestone 3d):** not more word rules but a structured reader. Words are never deleted from the sentence: slots, command phrases and formula names leave a separator, English words end a run of math, exactly one run may be the expression, and a root's variable named in words ("find x where") is its own field. "can i get 5/9" now reads i as a lone pronoun run, "f equal to" with nothing after it is a question, and "find x where x^2 - 2 ..." gives root variable x and expression x**2 - 2.

## 2026-11-16: phase 5 milestone 3d (structured reader, fourth test set)

**E-74. "for which x is f zero" (fixed in milestone 7d).** All 12 phrases of this test set 4 family stop with an error, so none ran or was proposed. "is" is read as the equation's "=", which puts the x on the left side, and the trailing "zero" is a loose number that the E-69 check refuses. I had written "for which x" into the root-variable pattern at first, then saw it was a test set 4 wording and took it out before scoring, so this family measures a wording the reader wasn't built for.
**Fix so far:** none; it came from the test set.

**E-75. Slot values ran into polite words.** Once filler words stopped being deleted, "integrate x^2 for x from 0 to 1 please" read the upper limit as "1 please". The old reader had hidden this by deleting "please" first.
**Fix:** a slot value now ends at the first English word (any word of two or more letters that isn't a function name, a Greek letter or pi).

**E-76. A surface named "r(u, v) = (...)" lost its vector.** The new reader turns a formula's name ("f(x) =") into a separator, and that also caught the "r(u, v) =" in front of a surface or curve vector, so the surface slot found no vector.
**Fix:** the name is left alone when it comes right after surface, curve, path, along, through and similar words, where the slot reads it.

## 2026-11-16: phase 5, first use in chat

These three came from typing into `mathaccel chat` after phase 5 was finished, not from a test set. Each one stopped safely, with nothing run, but the reply didn't help me fix the request.

**E-77. Values without an intro word or without commas weren't read.** "a + b a=2 b=3" (the `mathaccel calc` style) said "I found math in more than one place (a + b a; 2 b; 3)". "a + b at a=2 b=3" and "a + b for a=2, b=3" failed too. The point slot only knew "at/where/when/with" followed by pairs separated by commas or "and", and a value ran on until the next comma, so "2 b=3" was one value.
**Fix:** a value now also ends where the next "name =" starts, "for" can introduce a point, and "name = value" pairs with no word in front are read when they're at the very end of the sentence (only with "=", never "is" or "equals"). The same variable given twice is an error.

**E-78. A typo hid a slot, and the error didn't say which word.** "integrate x squared for x form 0 to 2" listed four pieces of math. The real problem was the unknown word "form", which kept the range from being found.
**Fix:** when a sentence has math in more than one place, the error now names the unknown words first: "I don't know the word 'form', and without it I found math in more than one place ...". I don't guess that "form" means "from".

**E-79. An integral with no limits got the "I don't solve" refusal.** "integral of x^2" and "integrate x squared" were refused by the classifier, which is right: with no limits the answer is an antiderivative, and finding it is my work. But the message made it sound like I'd asked for something forbidden, when only the limits were missing.
**Fix:** when the classifier refuses a sentence whose keywords name an operation the board runs, chat says what's missing ("I only integrate between limits ... Add the limits, like ..."); derivatives, gradients, div, curl, line and flux integrals get the same kind of hint. The refusal itself doesn't change, and a sentence caught by the keyword refusal rule ("solve ...", "antiderivative of ...") still gets the plain refusal.

**E-80. The flux example in the E-79 hint didn't run.** While collecting flux phrases to try, I typed the hint's own example, "flux of (x, y, z) through (u, v, 0) for u from 0 to 1 and v from 0 to 1", and the reader refused it with "give the surface as a vector". It only accepted a surface after "through the surface", so the word "surface" was required and the hint left it out.
**Fix:** after "through" or "across" the word "surface" is now optional; after "over" or "on" it's still required, since "over (...)" alone could mean other things. A new test types the example from every hint and checks it reads as that operation, so a hint can't point at a sentence that fails again.

**E-81. "The flux integral of ..." asked before running.** The sentence read correctly, but chat stopped with "I left out words I don't know: integral". The flux reader knew "flux" and "surface integral" as names for the operation, not "flux integral", so "integral" was left over and counted as an unknown word.
**Fix:** "flux integral" is now one name in the flux reader, the same way "surface integral" is.

**E-82. A board that stopped answering ended chat with a traceback.** Partway through a session a flux request raised `DeviceTimeout: no response to op 0x01 after 4 attempt(s)`, and nothing in chat caught it, so the whole program exited with a Python traceback.
**Fix:** chat now catches a timeout or a board error around each request, says what to check (programmed, cable in), and keeps the prompt, so `:port udp:192.168.10.2` reconnects once the board answers or `:port sim` keeps going. A test makes the first run time out and checks the next one still works.

**E-83. The board stopped answering on Ethernet partway through a chat session.** Windows still showed the link Up at 100 Mbps, but the board answered neither ARP nor ping (eth_bringup stopped at step 2), while PING and STATUS over the UART still worked, with CRC and frame errors at 0. So the bitstream was still loaded and only the Ethernet side had gone quiet. I don't know the cause yet; nothing in the session points at the RTL, and it hasn't happened in the board runs.
**Fix:** reprogrammed the board, which drops the laptop's adapter to Disconnected until the cable is reseated (as in E-56). After the reseat every eth_bringup check passed, with 0 CRC and frame errors, and the 418-phrase chat_board run over UDP had 0 mismatches and 0 clock problems. If it happens again, I'll read LED3/LED4/LED5 before reprogramming, to tell a receive problem from a transmit one.

## 2026-11-20: architecture document and diagram tools

These came out of drawing docs/architecture (the block figures and architecture.docx/.pdf) and then trying Graphviz and TikZ for the next version.

**E-99. The first drafts of some figures didn't match the RTL.** Checking each figure against its source file turned up a handful of wrong wires: an input drawn into the wrong operand port, a mux with its two inputs swapped, fp_misc's final mux drawn a stage late (it's in stage 4; S5 and S6 only delay), fp_mul's exponent select missing that both e and e+1 feed the product-window select, the kernel_engine address adders, and some wires running straight through blocks (the evu_core ready path, among others).
**Fix:** redrew each one from its always_ff blocks and port lists, and crossings that don't connect now get a hop. Every figure was re-checked against its .sv file before the document build.

**E-100. Labels clipped block outlines and wires.** Text was sitting on top of lines and box edges in several figures.
**Fix:** tools/archdraw.py now measures every label as drawn and reports any that touch a wire, a box, another label or the figure edge, plus any wire through a box; labels on state-machine arrows move to the first clear spot. `python tools/arch_diagrams.py --check` reported 0 for every figure before the document was rebuilt.

**E-101. Graphviz let steep arrows graze their labels.** In the Graphviz version of the cmd_proc state machine, the RD_BYTES to SEND line ran through the "l" of "last byte", and "length OK" and "status byte" touched their lines too. dot places each label next to its edge but leaves almost no gap on diagonals.
**Fix:** every edge label sits in a borderless HTML table cell with 3 pt of padding, so dot reserves that space. docs/architecture/examples/check_dot.py reads dot's JSON layout and checks every label against every edge and state; it reports 0.

**E-102. Graphviz can't draw straight right-angle wiring with labels.** With splines=ortho, dot gave 14 label collisions, labels you couldn't match to their arrows, and self-loops as big squares around the states. Its orthogonal router doesn't place edge labels.
**Fix:** straight-line hardware figures are drawn in TikZ (states and blocks on a grid I choose, every wire made of horizontal and vertical pieces). Graphviz stays only for quick curved layouts.

**E-103. The stricter PDF check finds near-misses in the current figures (open).** docs/architecture/examples/check_pdf.py checks the finished PDF and wants 1 pt of clear space around text; the archdraw check only asked for about 0.36 pt. At 1 pt most of the current figures have a few labels closer than that, like "FPGA" in the header mini-map, about 0.6 pt above its dashed border. kernel_timing's 71 hits are mostly values sitting inside their waveform shapes, which needs a rule of its own. Nothing is overlapping; it's just tighter than I want.
**Status:** the [TikZ overview PDF](architecture/examples/overview.pdf) used for the README image passes the 1 pt check with zero reported issues. The block figures in the architecture document still have the tighter spacing described above.

**E-104. MiKTeX didn't fetch a missing package during a batch build.** pdflatex stopped with "File helvet.sty not found" even with automatic package install turned on. It doesn't seem to install anything when run with -interaction=nonstopmode.
**Fix:** installed psnfss (and sansmath) by hand with `miktex packages install`. Any new package goes in the same way before a batch build.

## 2026-11-25: phase 5 milestone 6a, test set 5 tooling

**E-84. The scored half of set 5a leaked its sentences through error messages.** I made `eval_intent.py --set 5a-scored` hide the scored sentences so I can't tune the reader on them. A stand-in run showed the "hidden" summary still printed errors like "I don't know the word 'minux' ...", which quote the words typed.
**Fix:** in hidden mode a problem keeps only its kind (unreadable, ran wrong, asked and wrong, out of scope but ran, ambiguous but proposed), both on screen and in the JSON report. Found with stand-in sentences before any real ones were typed, so nothing from the scored half was seen.

**E-85. "e to a number" ran as a general power, not EXP.** Set 5a's development half had two sentences run straight away with the wrong operation: "whats e to the power of .5" and "e raised to point five" became `t1 = LN(e); t2 = MUL(0.5, t1); t3 = EXP(t2)` instead of `EXP(0.5)`. The same happens for `e^0.5` and "e to the 0.5"; only `exp(0.5)` gave `EXP(0.5)`. The value is mathematically the same, but it isn't the operation typed, and the LN and MUL steps each add a rounding. It's older than milestone 6: test set 4 only ever wrote this target as `exp(...)`. The second batch of set 5a added two more cases: "e raised to .5" ran the same way, and "e to the half power" was proposed as `LN(e)`, `DIV(1, 2)`, `MUL`, `EXP` with an ask first.
**Fix:** in milestone 6b, a power whose base is the constant e now lowers to EXP of its exponent (`constant.py`). Whole and half powers still choose their ops, so "e squared" stays `MUL(e, e)`. "e to the half power" becomes `DIV(1, 2)` then `EXP`, which gives the same bits as `EXP(0.5)` because 1/2 is exact, so target T06 lists both forms.

## 2026-11-25: phase 5 milestone 6b, limits and short forms

**E-86. An unknown word next to the formula was left out, and that changed the formula.** Once "int" and "from" were readable, two development sentences came out as wrong proposals (each asked first): "int reciprocal of 1+x^2 between 0 and 1" became the integral of x² + 1, and "intergrate e to the neg x squred from negative three to positive three" became the integral of e^(−x). The reader had always left unknown words out and asked first. Before 6b these sentences failed for other reasons, which hid the problem.
**Fix:** an unknown word is now an error, not something to leave out, when it touches the math and looks like a math word: right before the formula followed by "of" ("reciprocal of"), or right after it ("squred"). "Looks like" means it's in a short list (squared, cubed, reciprocal, inverse, ...) or within two edits of a word in it. Harmless words still drop and ask, as before ("make a table of x squared", "5/9 quickly").

**E-87. A new range pattern took the right side of an equation, and the root ran wrong.** "find root of cos x = x in [0,1]" ran straight away as `root_find(cos(x), ...)`. The new "x in [0, 1]" pattern took the x that was the equation's right side, and a root's "=" with nothing after it was read as "= 0".
**Fix:** "x in [a, b]" with no intro word now leaves its x in the formula, the way "x from 0 to 1" always has. A root whose "=" has nothing on the other side is now an error. Found in the development half while building 6b, before anything was kept.

**E-88. The shared-range pattern broke eight test set 4 sentences.** "for y from 0 to x and x from 0 to 1" read "x and x from 0 to 1" as two variables sharing one range, so 418 exact fell to 410.
**Fix:** a shared range ("for u, v in [0, 1]", "for x, y, z all from 0 to 1") now needs an intro word and different variable names. Test set 4 is back to 418.

## 2026-11-25: phase 5 milestone 6c, spelling and the scored half

**E-89. The first spelling list turned right words into wrong ones.** Spelling fixes a word when exactly one word on its list is one edit away. On test set 4 it turned "grad" into "grid" 20 times, which made 17 wrong proposals. Over the train split and the development half it also turned "plug" into "plus", "cross" into "across" (which broke "nabla cross" before the short-form table saw it), and "step", "sample", "evaluated" and "raise" into their neighbours.
**Fix:** those words are on the keep list, and so is every word the short-form table looks for (`lexicon.WORDS`), because spelling runs first. A run over the train split and test set 4 now makes no fixes at all. On the development half it makes only real ones: natrual, squred, sqaured, intergrate, divergance.

**E-90. Dropping an unknown word could still change the answer.** While trying the spelling fixes, "sin of 30 in degress" was proposed as `SIN(30)` in radians (the fix made it "in degrees", and "degrees" was then left out as an unknown word), and "evaluate x^2 at five points" was proposed as x = 5. Separately, "integrate sin x plus 2 from 0 to 1" ran without asking: the reader adds the brackets to "sin x" itself, so the check for missing brackets never saw them.
**Fix:** a unit or count word left over after the slots (degrees, radians, points, steps, ohms, mA, ...) is now an error. A bare function call followed by an operator ("sin x + 1", "cos x - x") is noted before the brackets go in, so chat reads it as sin(x) + 1 and asks first, as decided for A02.

**E-91. The scored half of set 5a, opened at the end of 6c, had nine failures.** The scorer counted two wrong automatic operations, three wrong proposals for operation targets, and four proposals for phrases tagged ambiguous.
- "whats cos of one third pi" and "a third pi" ran straight away as cos(1/3)·π. Number words turn "one third" into "(1/3)", and those brackets looked like the whole argument.
- "e^2x", "10^2x", "2^3x" and "1/2x" were proposed as (e²)·x, 100x, 8x and x/2.
- "4.7 kohm times 10 ma" was proposed as `MUL(4700, 10)`, with the lowercase "ma" dropped.
- "cosine of pi over 3" was proposed twice as cos(π)/3, with a question first.

**Fix:** a function right before a fraction that number words made, with more after it, is now an error that asks for brackets. A number stuck to a letter after "^" or "/" is now an error that names both readings. Lowercase unit shorthands (ma, kohm, mv, uf, khz, ...) are on the must-place list. "cosine of pi over 3" stays as it is: it's the textbook reading of a call without brackets, the same decision as A02, and it asks first. After the fixes the scored half has 0 wrong runs, all 20 should-not-run sentences held back, and those 2 proposals left. The scoring records preserve the [first run](evidence/phase5/intent-eval-set5a-scored.json) and the [rerun after fixes](evidence/phase5/intent-eval-set5a-scored-after-fixes.json).

## 2026-11-25: phase 5 milestone 7, the rest of how I type

**E-74 closed.** Test set 4 joined training in milestone 7d, so its "for which x is f zero" family could be fixed at last. "for which x" now names the root's variable, the same way "x such that" does, and all 12 sentences read. Test set 4 is 430 of 430 exact.

**E-92. A word naming another operation was dropped, and the wrong operation was proposed.** Set 6's own canonical sentence "derivative of sin(x) at x = 0.5" came out as `map_eval(sin(x), ...)`, with a question first. The classifier said evaluate (it had only ever seen polynomial derivatives), and the reader dropped "derivative" as an unknown word.
**Fix:** a word left over that names a different operation from the one being read stops the read. Milestone 7d also gave the classifier derivatives of other functions (see below), after which the sentence reads as grad.

**E-93. "cos pi/3" was proposed as cos(π)/3.** Dropping "radians" in "cos of pi/3 radians" left the same bare-call-then-division shape as "cosine of pi over 3", which milestone 6 had allowed to ask first.
**Fix:** a division right after a bare function call is now refused, with both readings named. "sin x/2" is often meant as sin(x/2), unlike "sin x + 1", so it isn't proposed at all. This also removes the two "cosine of pi over 3" proposals milestone 6 left.

**E-94. "and" was read as three variables, and an integral ran wrong.** "dbl int x squared plus y squared x and y range -1 to 1" ran straight away with limits for x, a, n, d and y. The new pattern for a list of variables sharing a range matched single letters without word boundaries, so "and" gave a, n and d.
**Fix:** names in a variable list must be whole words. As a second guard, an integral with limits for a variable that isn't in its formula (or in another limit) is now an error.

**E-95. An unknown operation before "of" was still dropped.** "int arcsech of 1+x^2 between 0 and 1" was proposed as the integral of 1 + x². E-86 only counted words that looked like math, and "arcsech" didn't.
**Fix:** any unknown word followed by "of" right before the formula is now an error, except a few harmless nouns ("table of", "list of", "values of").

**E-96. Three new patterns took pieces of other things while milestone 7 was being built.** All were caught on the development set or test set 4 before they were kept:
- "x goes 0 to 1 y goes 0 to 2" read the first range's end as "1 y". The ends of that form are now plain numbers or π.
- The grid wording took the existing "in 5 points" count syntax, and test set 4 fell to 409. The existing ranges are now read first.
- "over [0, 1]" had already become "/ [0, 1]" before any range reader saw it. "over" followed by a bracket now stays a word.

## Phase 5 set 6 scoring

The first run on 2026-11-30 scored 504 ChatGPT-generated sentences. The classifier matched 215 of 441 operation targets (48.8%). The scoring report counted eight wrong automatic operations and eight wrong proposals. Four of the 16 flags came from equivalent sequences, such as a different way to compute the same angle. [First-run counts](evidence/phase5/intent-eval-set6.json).

**E-97. Set 6's first run found 12 parsing and lowering faults.**
- "raise 5 to .5" and "5 to the power of 0.5" ran as exp(0.5·ln 5), and "(1-x^2) raised to .5" was proposed as a float power, instead of SQRT.
- "e raised to negative twice x" ran, and "e to the minus 2x" was proposed, as e⁻²·x.
- "double integral of x squared times y x from 0 to 1 y from 0 to 3" ran as x³y with x from 0 to y. The range's x was left in the formula, and the first range's end ran on into "y".
- "grad of the product of x and y squared" ran as (xy)².
- "add x, y, z at (2,3,4)" was proposed as x·y·z.
- "square y on a 4 point uniform grid" was proposed as y, with "square" dropped.
- "one over x plus one with both terms in denominator" was proposed as 1/x + 1, with the grouping words dropped.
- "differentiate sin x and evaluate at x=.5" was proposed as sin(x).

**Fix:**
- A typed half power (0.5, 1.5) is a square-root power.
- A spoken power followed by a number times a variable is refused.
- A range variable right after other math names the range, and a range's end stops before the next "y from".
- "the product of a and b" doesn't apply when a power follows.
- A comma list inside one formula is refused, and so is a math-looking unknown word right before the formula.
- Grouping words (denominator, numerator, brackets) must be placed, or the sentence is refused.
- "differentiate" counts as a derivative word.

The rerun matched 224 of 441 targets (50.8%) with zero wrong proposals. Its one remaining automatic mismatch was "sin of 30 degrees". The reader lowered it to `SIN((30 * pi) / 180)` and the target expected `SIN(pi / 6)`. The two sequences represent the same angle and use different fp32 rounding steps. The 224 exact translations were checked separately over UART with zero result, flag, or cycle-count mismatches. [Rerun report](evidence/phase5/intent-eval-set6-after-fixes.json) and [UART report](evidence/phase5/board-run-set6-uart.json).

**E-98. A rerun overwrote set 6's final report.** After the fixes I reran `eval_intent.py --set 6 --final`, and it wrote over `intent-eval-set6.json`, the file holding the one blind run, before I'd moved it aside.
**Fix:** the blind run's counts were printed on screen first, and `intent-eval-set6.json` now holds them, with a note saying how it was rebuilt. `eval_intent.py --out` lets each rerun write to its own file.
