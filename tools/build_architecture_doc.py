"""Build docs/architecture/architecture.docx and architecture.pdf from the figures.

I write the text here, next to the figure list, so a figure and the paragraph
that explains it change together. The steps:

  1. (optional, --figures) redraw every figure with tools/arch_diagrams.py
  2. write the .docx with python-docx, page numbers in the contents left blank
  3. convert it to PDF with LibreOffice inside WSL (soffice --headless)
  4. find the page each chapter and figure landed on, write those numbers into
     the contents and the list of figures, and convert once more

Run it with the system Python (it has python-docx, matplotlib and PyMuPDF):
    python tools/build_architecture_doc.py --figures
LibreOffice comes from the WSL Ubuntu install. I point its fontconfig at
C:\\Windows\\Fonts so the PDF uses the same Cambria, Arial and Consolas as Word.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import subprocess
import sys
import tempfile
from itertools import pairwise

import fitz  # PyMuPDF
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUTDIR = ROOT / "docs" / "architecture"
FIGDIR = OUTDIR / "figures"
DOCX = OUTDIR / "architecture.docx"
PDF = OUTDIR / "architecture.pdf"

BODY_FONT = "Cambria"
HEAD_FONT = "Arial"
INK = RGBColor(0x16, 0x16, 0x16)
GREY = RGBColor(0x5A, 0x5A, 0x5A)

COMMIT = "2b3a48d"
DATE = "November 2026"

# ---------------------------------------------------------------------------
# Content. Each chapter: (title, [items]); an item is ("p", text),
# ("fig", name, caption, landscape), ("table", caption, rows) or ("h2", text).
# ---------------------------------------------------------------------------
CHAPTERS = [
    (
        "Overall design",
        [
            (
                "p",
                "I built this accelerator so I can check numerical results for my semiconductor physics, "
                "electromagnetics and RF classes without handing the work to a generative model. The split is "
                "simple: the laptop parses what I typed, does the symbolic setup and compiles it, and the FPGA does "
                "the fp32 arithmetic. Figure 1.1 shows the whole system. Every later figure zooms into one of its "
                "blocks, and the small map in the top right corner of each figure shows which one.",
            ),
            (
                "fig",
                "overview",
                "The whole system: host software on the laptop, the two links, and the FPGA design "
                "(nexys_top around accel_core).",
                True,
            ),
            (
                "p",
                "A request is one frame: an opcode, a tag, a length, a payload and a CRC-16. The host sends it over "
                "the USB serial bridge or as a UDP datagram over Ethernet. On the board, each link has its own COBS "
                "decoder and frame_rx, an arbiter hands one checked frame at a time to the single command processor, "
                "and the reply goes back out on the link the request came from, carrying the same tag. The command "
                "processor reads and writes a 256 KiB scratchpad and starts kernels. A kernel either fills memory, "
                "applies one FPU operation to whole arrays, or runs a compiled expression program over a grid of "
                "points in the expression unit (EVU).",
            ),
            (
                "p",
                "Everything in accel_core runs on one 100 MHz clock. The only exception is the pair of RMII shifters "
                "next to the Ethernet PHY, which run at 50 MHz from the same MMCM, so their edges line up with the "
                "core clock and Vivado times the paths between them directly.",
            ),
            (
                "table",
                "Key parameters",
                [
                    ("Core clock", "100 MHz; RMII side 50 MHz from the same MMCM"),
                    ("Scratchpad", "65,536 × 32-bit words (256 KiB), true dual-port block RAM"),
                    ("Serial link", "2 Mbaud, 8 data bits, through the board's FTDI bridge"),
                    ("Ethernet link", "100 Mbit/s RMII to a LAN8720A; UDP port 50000 at 192.168.10.2"),
                    ("Framing", "COBS with a 0x00 delimiter; CRC-16/CCITT-FALSE; payload up to 1,024 bytes"),
                    ("Commands", "PING, WRITE_MEM, READ_MEM, RUN, STATUS (protocol version 0.4)"),
                    ("Kernels", "NOP, FILL, FPU over arrays, EVU over a grid"),
                    (
                        "FPU operations",
                        "18: add, sub, mul, div, sqrt, i2f, f2i, min, max, eq, lt, le, sin, cos, atan2, hypot, exp, ln",
                    ),
                    (
                        "Numerics",
                        "IEEE binary32, round to nearest even, subnormals kept, five flags (NV, DZ, OF, UF, NX)",
                    ),
                ],
            ),
        ],
    ),
    (
        "Board wrapper: clocks, resets and pins",
        [
            (
                "p",
                "nexys_top keeps everything that belongs to this particular board: the clock primitives, the pins, "
                "reset release and the LEDs. The computation itself lives in accel_core, which is also what most "
                "simulations instantiate.",
            ),
            (
                "fig",
                "nexys_top",
                "nexys_top: the MMCM and its three clocks, the reset synchronizer, the PHY reset "
                "counter and the LED logic around accel_core.",
                False,
            ),
            (
                "p",
                "One MMCM multiplies the 100 MHz oscillator up to a 1 GHz VCO and divides it back down into three "
                "clocks: clk at 100 MHz for the core, clk_rmii at 50 MHz for the RMII shifters, and clk_ref, also "
                "50 MHz but shifted by 321.75 degrees. The LAN8720A has no crystal of its own, so an ODDR copies "
                "clk_ref to the ETH_REFCLK pin. The PHY changes RXD between 3 and 14 ns after it sees a rising "
                "REFCLK edge; shifting the forwarded clock 2 ns earlier puts my own sampling edge near the middle of "
                "that window, with about 1.8 ns to spare on each side. Transmit data leaves on the falling edge for "
                "the same reason.",
            ),
            (
                "p",
                "Pressing CPU_RESETN, or losing MMCM lock, resets the core at once; release waits for three clock "
                "edges, so every flip-flop leaves reset on the same edge. The PHY gets its own reset: ETH_RSTN stays "
                "low for 2^{17} clocks (1.3 ms) after lock, which is longer than the 100 µs the datasheet asks "
                "for, and "
                "the reset button does not touch it, so the Ethernet link stays up while I reset the accelerator.",
            ),
        ],
    ),
    (
        "accel_core: the command path",
        [
            (
                "p",
                "accel_core is mostly wiring between the blocks of Figure 3.1. Reading it left to right follows a "
                "request in; reading the bottom row right to left follows the reply out.",
            ),
            (
                "fig",
                "accel_core",
                "accel_core: two receive paths into one command processor, the shared scratchpad, "
                "the kernel engine, and the reply path with its routing FIFO.",
                True,
            ),
            (
                "p",
                "Each transport has its own cobs_decoder and frame_rx, so a frame can arrive on one while the other is "
                "busy. The arbiter takes op, tag and length from whichever frame_rx raises frame_valid while the "
                "command processor is idle; if both finish on the same clock the UDP frame wins and the UART frame is "
                "dropped, and the host's retry covers it, exactly as for a frame that arrives while the core is busy. "
                "The src register remembers the winner for the payload reads that follow and for the reply.",
            ),
            (
                "p",
                "The scratchpad has two ports. Port A is shared: cmd_proc owns it until a kernel starts, and the "
                "kernel engine owns it while k_busy is high. Port B belongs to the kernel engine, which writes "
                "results through it while port A fetches the next operands. The reply route is a four-entry FIFO of "
                "sources: frame_tx pushes the source when it starts a reply, and the entry pops when the encoder "
                "sends that reply's 0x00 delimiter, so every encoded byte goes to the right transmitter.",
            ),
        ],
    ),
    (
        "Serial link and framing",
        [
            (
                "p",
                "Both links carry the same frames. Figure 4.1 shows the blocks that turn serial bytes into checked "
                "frames and back, and Figure 4.2 shows the frame layouts on each link.",
            ),
            (
                "fig",
                "link_layer",
                "Receive and transmit byte paths: uart_rx, cobs_decoder, frame_rx, and frame_tx, "
                "stream_reg, cobs_encoder, uart_tx; (c) one UART character.",
                False,
            ),
            (
                "p",
                "uart_rx passes the line through two flip-flops, waits half a bit after the falling start edge to "
                "check it again, then samples each data bit at its centre, 50 clocks apart. A byte with a bad stop "
                "bit is dropped. cobs_decoder restores the zeros COBS removed and reports the frame end on the 0x00 "
                "delimiter. frame_rx stores the raw frame in a 2 KiB buffer and releases a one-clock frame_valid "
                "only when the length field matches the byte count and the CRC matches; anything else increments one "
                "of two 16-bit error counters that STATUS reports. A frame that starts while the command processor "
                "is busy is dropped.",
            ),
            (
                "p",
                "On the way out, frame_tx steps through op | 0x80, tag, length, payload and CRC, one byte per "
                "ready/valid handshake. stream_reg is a one-entry register that cuts the timing path from frame_tx's "
                "output mux into the encoder. cobs_encoder has to know a block's length before it can send it, so "
                "it gathers up to 254 nonzero bytes in a buffer, sends the code byte and then the block.",
            ),
            (
                "fig",
                "packets",
                "Frame formats: the command frame, its COBS form on the UART, its place inside a UDP "
                "datagram, and the RUN payload of each kernel.",
                False,
            ),
        ],
    ),
    (
        "Ethernet and UDP transport",
        [
            (
                "p",
                "eth_stack lets accel_core treat Ethernet almost like a second UART: one side has the PHY's RMII pins, "
                "the other hands out command bytes and takes encoded reply bytes.",
            ),
            (
                "fig",
                "eth_stack",
                "eth_stack: the 50 MHz RMII shifters, eth_rx with its two-slot frame memory, the replay "
                "engine, and eth_tx.",
                True,
            ),
            (
                "p",
                "rmii_rx assembles four 2-bit RMII samples into a byte and passes each byte or end-of-frame event to "
                "eth_rx through a toggle bit. eth_rx keeps a copy of the frame in one of two 2 KiB slots while it "
                "parses the fields by byte position. At the end of the frame it decides, in order: a PHY error, a bad "
                "FCS or a runt is counted as an error; anything over 1,522 bytes is dropped; frames for another MAC "
                "are ignored; an ARP request for my IP queues an ARP reply; a ping queues an echo reply; a UDP "
                "datagram to port 50000 commits its slot for the command path. Everything else is ignored.",
            ),
            (
                "p",
                "The replay engine feeds the stored UDP payload to the command path one byte every two clocks. After "
                "each 0x00 delimiter it waits eight clocks, then until the core is idle and the previous reply has "
                "left, so cmd_proc never sees a frame it would have to drop. It also adds a closing 0x00 when the "
                "sender left it off. eth_tx builds one frame at a time with the priority ARP, then ICMP, then UDP: it "
                "fills a 42-byte header (about 20 clocks, including the IPv4 and UDP checksums), then sends preamble, "
                "header, payload, zero padding to 60 bytes and the CRC-32 FCS to rmii_tx.",
            ),
        ],
    ),
    (
        "Command processor",
        [
            (
                "p",
                "cmd_proc interprets one validated frame at a time. Its state machine (Figure 6.1) checks the length "
                "and opcode before it reads any argument and checks every address range before it writes anything, "
                "so a bad request gets an error reply and leaves the scratchpad as it was.",
            ),
            ("fig", "cmd_proc", "cmd_proc's eleven states and the conditions between them.", False),
            (
                "p",
                "LOAD copies only the argument bytes the opcode needs; WRITE_MEM later streams its data straight from "
                "the receive buffer, building one word from four bytes and writing it a clock later so the RAM sees "
                "registered address and data. READ_MEM takes two clocks per word to issue the read and wait for the "
                "registered RAM output, then four to copy its bytes into the reply. A RUN is checked in the same order "
                "as the Python model: length, then operation code, then address ranges. KWAIT waits for the kernel's "
                "done pulse; an EVU that refused its descriptor comes back with a status, and cmd_proc sends that as "
                "a one-byte error reply instead of a cycle count.",
            ),
        ],
    ),
    (
        "Kernel engine and scratchpad",
        [
            (
                "p",
                "kernel_engine runs one kernel at a time. It owns the one FPU and the scratchpad ports while it runs, "
                "and hands both to evu_core for an EVU run.",
            ),
            (
                "fig",
                "kernel_engine",
                "kernel_engine: (a) its state machine, (b) the FPU array kernel's datapath.",
                False,
            ),
            (
                "p",
                "An FPU element takes four clocks: RA reads a[i], RB reads b[i] and captures a[i], RC captures b[i], "
                "and ISSUE offers both to the FPU and waits there if the FPU is not ready. RC exists only for timing: "
                "block RAM data arrives late in the clock, and feeding it straight into the FPU's first stage missed "
                "100 MHz by about 1.5 ns. Results come back in issue order, because a run uses one operation and so "
                "one unit; the result word is written through port B in the clock it arrives and the flag word in the "
                "next. A run of n elements takes 4n + 9 clocks for the 6-clock operations, 4n + 28 for divide and "
                "square root, and 4n + 56 for the CORDIC functions, counting every clock from start to FIN.",
            ),
            (
                "fig",
                "kernel_timing",
                "The FPU array kernel running an add: each element takes four clocks, and its "
                "result word and flag word are written 7 and 8 clocks after acceptance.",
                False,
            ),
        ],
    ),
    (
        "Floating-point unit",
        [
            (
                "p",
                "fpu has one request port with a ready/valid handshake and one result port without a ready: the caller "
                "must take every result. Results can come back in a different order from the requests, so each one "
                "carries the request's tag.",
            ),
            (
                "fig",
                "fpu",
                "fpu: dispatch by operation, the five execution units, the CORDIC result FIFO and the "
                "priority merge onto the result port.",
                True,
            ),
            (
                "p",
                "The three 6-clock units have the same latency and take at most one request per clock, so at most one "
                "of them finishes in any clock, and they always win the result port. fp_divsqrt and fp_cordic cannot "
                "stall either, so each reserves a place for its result when it accepts a request: fp_divsqrt in its "
                "own 32-entry queue, fp_cordic in a 64-entry FIFO here. Their results take the port in clocks the "
                "6-clock units leave free, the divide/root queue first. Under a steady mix of operations that could "
                "starve the FIFO, so two rules stop new requests for a moment: a divide or root result that has "
                "waited 8 clocks, and a CORDIC result that has waited 32. With them, no CORDIC result waits longer "
                "than 128 clocks from acceptance.",
            ),
            ("h2", "Rounding"),
            (
                "p",
                "Every unit hands its exact or nearly exact answer to the same two functions in fp_pkg, the only "
                "rounding logic in the design. round_pre decides whether the result is subnormal, shifts it into "
                "place keeping a sticky bit, and works out tininess after rounding; round_post adds the rounding "
                "increment, handles the carry and overflow and packs the fields. Each unit puts a register between "
                "the two halves, because done in one clock it did not meet 100 MHz.",
            ),
            (
                "fig",
                "rounding",
                "Rounding in fp_pkg: (a) the 26-bit significand with guard and sticky bits every unit "
                "produces, (b) round_pre and round_post with the register between them.",
                False,
            ),
        ],
    ),
    (
        "Pipelined arithmetic units",
        [
            (
                "fig",
                "fp_addsub",
                "fp_addsub: swap, align, add or subtract, renormalize, and the two halves of rounding.",
                False,
            ),
            (
                "p",
                "fp_addsub, fp_mul and fp_misc each accept one operation per clock and return it exactly six clocks "
                "later. Every stage in Figures 9.1 to 9.3 is one always_ff block in the source. Special values (NaN, "
                "infinity, exact zero) are decided in stage 1 and travel down the side band so they come out on the "
                "same clock as ordinary results.",
            ),
            (
                "p",
                "Addition lines up the exponents, adds the significands and renormalizes. Stage 1 orders the operands "
                "so that |x| ≥ |y|, which keeps the difference non-negative. The alignment shift keeps three extra low "
                "bits and ORs everything shifted past them into the sticky bit. When the operands nearly cancel, "
                "the alignment shifted y by at most one place, so the left shift in stage 4 brings in exact zeros.",
            ),
            (
                "fig",
                "fp_mul",
                "fp_mul: normalize subnormal inputs, add exponents, multiply on two DSP48s, pick the "
                "product window, round.",
                False,
            ),
            (
                "p",
                "Multiplication normalizes subnormal inputs first so the 24 × 24 product always lies in [1, 4). "
                "Vivado puts the multiply and the two registers after it inside two DSP48E1 slices. Stage 4 also "
                "computes e + 1 ahead of time, which took one adder out of stage 5, the slowest path in the design at "
                "the time.",
            ),
            (
                "fig",
                "fp_misc",
                "fp_misc: conversions, minimum and maximum, comparisons and the EVU's MOVE, all padded to six clocks.",
                False,
            ),
        ],
    ),
    (
        "Divide and square root",
        [
            (
                "p",
                "fp_divsqrt is one pipeline shared by division and square root. Both start from a seed table, refine "
                "the estimate with a few multiplies, and finish with an exact integer correction, so the result is "
                "correctly rounded. A bit beside each stage, sq, picks which numbers that stage's multiplier and adder "
                "see, so a root and a divide can sit in neighbouring stages.",
            ),
            (
                "fig",
                "fp_divsqrt",
                "fp_divsqrt (experiment S3): the shared stage schedule, the side band and the result "
                "queue. The upper line in each stage is the divide, the lower line the square root.",
                True,
            ),
            (
                "p",
                "For a divide the target is Q = floor(X · 2^{26} / D) and whether the remainder is zero; for a root it "
                "is R = isqrt(N) with N = na << (27 + p). Stage s19 compares the remainder against D, or against "
                "2R0 + 1, and moves the estimate by −1, 0 or +1. M1, M3, M4 and M5 serve both operations; M2 is only "
                "needed by the root and M6 only by the divide. Either operation reaches the FPU output 26 clocks after "
                "acceptance when the port is free, and the unit accepts one operation per clock while its queue has "
                "an unreserved place.",
            ),
        ],
    ),
    (
        "CORDIC unit",
        [
            (
                "p",
                "fp_cordic computes sin, cos, atan2, hypot, exp and ln with one pipeline of shifts and adds. It "
                "accepts "
                "one request per clock, takes 52 clocks whatever the operation, and carries a mode with each request "
                "so neighbouring requests can use different kinds of step.",
            ),
            (
                "fig",
                "fp_cordic",
                "fp_cordic: argument reduction in stages 1–5, the load in stage 6, 42 iteration stages, "
                "the small-angle path, and normalization and rounding in stages 49–52.",
                True,
            ),
            (
                "p",
                "Sine and cosine use Payne–Hanek reduction: a ROM indexed by the exponent gives a 96-bit window of "
                "2/π, and multiplying the significand by it gives the quadrant and the fraction of a quarter turn "
                "directly, for any fp32 input. exp uses the same multiplier with 1/ln2. atan2 and hypot sort and "
                "normalize their operands; ln folds its significand at √2 and handles inputs near 1 separately. "
                "Stage 6 picks the starting vector and the mode. The small-angle path computes sin t = t with full "
                "relative precision when the reduced angle is tiny, which fixed point cannot.",
            ),
            (
                "fig",
                "cordic_stage",
                "One iteration stage: a shift and an add for each of x, y and z; the mode decides the "
                "direction and the step angle.",
                False,
            ),
            (
                "p",
                "Each iteration stage turns the vector by ±atan(2^{−i}): x and y each add a shifted copy of the other, "
                "and z adds or subtracts the step angle. Rotation modes steer z to zero, vectoring modes steer y to "
                "zero, hyperbolic modes repeat shifts 4 and 13 so they converge, and linear mode turns the same "
                "hardware into a shift-and-subtract divider. Measured against 256-bit mpmath over a million inputs, "
                "the board's worst errors were 0.554 ULP for sin, 0.566 for cos, 0.599 for atan2, 0.502 for hypot, "
                "0.500 for exp and 0.588 for ln (docs/numerics.md).",
            ),
        ],
    ),
    (
        "Expression unit",
        [
            (
                "p",
                "evu_core runs one straight-line program once per grid point. A context is one point partway through "
                "the program: it owns 64 registers and has at most one instruction in flight, so the FPU tag only has "
                "to name the context. Running up to 31 contexts at once is how a 52-clock sine holds up its own point "
                "and nobody else's.",
            ),
            (
                "fig",
                "evu_core",
                "evu_core: the load phase, the seven-stage issue pipeline, the register file, the ready "
                "and retry queues, write-back, and the two ways a point finishes.",
                True,
            ),
            (
                "p",
                "S0 picks a context from the ready queue or the retry queue, taking turns when both have work, and "
                "starts a new context only when neither does. The instruction then takes a fixed path to the FPU, so "
                "everything reaches it in order and nothing stalls: if the FPU refuses an offer, the context goes to "
                "the retry queue and tries again later. When a result comes back, its tag finds the context's "
                "destination register and next pc, the register is written, and the context returns to the ready "
                "queue. A finished point either adds its term to fp_accum (reduce) or waits in the output FIFO for "
                "its two scratchpad writes (map).",
            ),
            ("fig", "evu_control", "evu_core's run phases, the instruction word and the 16-word descriptor.", False),
            (
                "p",
                "Nothing in a descriptor is trusted. Before any instruction runs, CHECK works out the point count with "
                "a shift-and-add multiply and checks every address span; PROG checks each instruction word as it is "
                "copied. A refused run writes nothing to the scratchpad and ends with its status, which cmd_proc "
                "sends as the reply.",
            ),
        ],
    ),
    (
        "Exact accumulator",
        [
            (
                "p",
                "Adding many fp32 values one at a time rounds on every add; on my integrals that reached about 17,800 "
                "ULP at a million points and depended on the order of the terms. fp_accum adds them as one long "
                "fixed-point integer in units of 2^{−149}, so every add is exact and the order cannot matter. It "
                "rounds "
                "once, at the end.",
            ),
            (
                "fig",
                "fp_accum",
                "fp_accum: three input stages, ten 32-bit segments with carry flip-flops, and the "
                "fixed-length finish sequence.",
                False,
            ),
            (
                "p",
                "A carry cannot cross 320 bits in one clock, so the total is split into ten 32-bit segments, each with "
                "its own carry flip-flop. A carry out of one segment is added into the next one a clock later. Until "
                "the carries settle the segments don't show the total, but none is lost, and a new term can enter "
                "every clock. After finish, SETTLE gives the carries time to reach the top, SCAN reads the magnitude "
                "from the lowest segment up, and NORM rounds it once with the same round_pre and round_post as the "
                "FPU. The finish always takes 29 clocks.",
            ),
        ],
    ),
    (
        "Host software",
        [
            (
                "p",
                "The host does everything that is not arithmetic: reading what I type, symbolic setup, compiling, "
                "moving data and checking results against reference models.",
            ),
            (
                "fig",
                "host_software",
                "The host software stack from mathaccel chat down to the transport, with the "
                "reference models and generators beside it.",
                False,
            ),
            (
                "p",
                "mathaccel chat turns a sentence into one explicit operation and shows it before running. A frozen "
                "sentence encoder with a logistic-regression head only picks the kind of request; fixed rules read "
                "the formula, variables, limits and points, and every number in the operation has to come from my "
                "text. Requests to solve, derive or explain are refused before the classifier runs. calc.py and the "
                "compiler turn integrals, line and flux integrals, gradients, divergence, curl and roots into EVU "
                "bytecode with SymPy; device.py moves frames; the framing is optimized Python or, optionally, Rust "
                "through PyO3.",
            ),
        ],
    ),
]

# Landscape figures are 9 inches wide unless they need to be smaller to fit
# under a chapter heading on one page.
WIDE_WIDTH = {"evu_core": 8.4, "accel_core": 8.8}

SHORT = {
    "overview": "The whole system",
    "nexys_top": "nexys_top: clocks, resets and pins",
    "accel_core": "accel_core: the command path",
    "link_layer": "Serial link and framing blocks",
    "packets": "Frame formats",
    "eth_stack": "eth_stack: RMII, receive, replay, transmit",
    "cmd_proc": "cmd_proc state machine",
    "kernel_engine": "kernel_engine: control and datapath",
    "kernel_timing": "FPU array kernel timing",
    "fpu": "fpu: dispatch, units and result merge",
    "rounding": "Rounding in fp_pkg",
    "fp_addsub": "fp_addsub pipeline",
    "fp_mul": "fp_mul pipeline",
    "fp_misc": "fp_misc pipeline",
    "fp_divsqrt": "fp_divsqrt shared divide and root pipeline",
    "fp_cordic": "fp_cordic pipeline",
    "cordic_stage": "One CORDIC iteration stage",
    "evu_core": "evu_core: issue pipeline and queues",
    "evu_control": "EVU run phases, instruction and descriptor",
    "fp_accum": "fp_accum: segmented exact sum",
    "host_software": "Host software stack",
}

APPENDIX = [
    (
        "p",
        "The figures are drawn from the RTL by tools/arch_diagrams.py using a small drawing kit in "
        "tools/archdraw.py (matplotlib). Each figure function follows one module: its pipeline stages are the "
        "always_ff blocks in the source, its memories have the declared sizes, and its multiplexers are the ?: "
        "and case statements that steer data. When a module changes, its figure function is the place to change "
        "the drawing.",
    ),
    (
        "p",
        "python tools/arch_diagrams.py --check redraws every figure and reports any label that touches a line, "
        "another label or the figure edge, and any wire that crosses a block. Labels that move along a wire, such "
        "as state-machine conditions, are placed automatically at the first nearby spot that is clear. "
        "python tools/build_architecture_doc.py --figures redraws the figures, writes this document, converts "
        "it to PDF with LibreOffice and fills in the page numbers.",
    ),
]


# ---------------------------------------------------------------------------
# python-docx helpers
# ---------------------------------------------------------------------------
def set_cell_shading(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def add_field(run, instr):
    """Insert a simple field such as PAGE into a run."""
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), instr)
    r = OxmlElement("w:r")
    rpr = run._r.find(qn("w:rPr"))
    if rpr is not None:
        import copy

        r.append(copy.deepcopy(rpr))
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    run._r.addnext(fld)


def style_document(doc):
    st = doc.styles
    normal = st["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
    pf = normal.paragraph_format
    pf.space_after = Pt(6)
    pf.line_spacing = 1.15
    for name, size, before, after in (("Heading 1", 18, 0, 12), ("Heading 2", 12.5, 10, 4), ("Title", 30, 0, 6)):
        s = st[name]
        s.font.name = HEAD_FONT
        rf = s.element.rPr.rFonts
        for att in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rf.get(qn(att)) is not None:
                del rf.attrib[qn(att)]
        s.element.rPr.rFonts.set(qn("w:eastAsia"), HEAD_FONT)
        s.element.rPr.rFonts.set(qn("w:ascii"), HEAD_FONT)
        s.element.rPr.rFonts.set(qn("w:hAnsi"), HEAD_FONT)
        s.font.size = Pt(size)
        s.font.bold = True
        s.font.color.rgb = INK
        s.paragraph_format.space_before = Pt(before)
        s.paragraph_format.space_after = Pt(after)
        s.paragraph_format.keep_with_next = True


def portrait(section):
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = Inches(1.0)
    section.top_margin = Inches(0.75)
    section.bottom_margin = Inches(0.75)


def landscape(section):
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Inches(11), Inches(8.5)
    section.left_margin = section.right_margin = Inches(0.9)
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)


def footer(section, first_blank=False):
    section.footer.is_linked_to_previous = False
    p = section.footer.paragraphs[0]
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Mathematical Accelerator · hardware architecture · ")
    r.font.size = Pt(8)
    r.font.name = HEAD_FONT
    r.font.color.rgb = GREY
    r2 = p.add_run("")
    r2.font.size = Pt(8)
    r2.font.name = HEAD_FONT
    add_field(r2, "PAGE")
    if first_blank:
        section.different_first_page_header_footer = True


def para(
    doc, text, size=None, color=None, align=None, space_after=None, italic=False, font=None, bold=False, keep_next=False
):
    """A paragraph; ^{...} in the text becomes a superscript run."""
    p = doc.add_paragraph()
    for k, piece in enumerate(re.split(r"\^\{([^}]*)\}", text)):
        if not piece:
            continue
        r = p.add_run(piece)
        r.font.superscript = k % 2 == 1
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = color
        if font:
            r.font.name = font
        r.italic = italic
        r.bold = bold
    if align is not None:
        p.alignment = align
    if space_after is not None:
        p.paragraph_format.space_after = Pt(space_after)
    if keep_next:
        p.paragraph_format.keep_with_next = True
    return p


def caption(doc, label, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(12)
    r = p.add_run(label + "  ")
    r.bold = True
    r.font.name = HEAD_FONT
    r.font.size = Pt(8.5)
    r2 = p.add_run(text)
    r2.font.name = HEAD_FONT
    r2.font.size = Pt(8.5)
    r2.font.color.rgb = GREY
    return p


def figure(doc, name, width_in):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(0)
    p.add_run().add_picture(str(FIGDIR / f"{name}.png"), width=Inches(width_in))


def toc_line(doc, text, page, indent=0.0, bold=False, size=10.5):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Inches(indent)
    pf.space_after = Pt(2)
    pf.tab_stops.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    r = p.add_run(f"{text}\t{page}")
    r.bold = bold
    r.font.size = Pt(size)
    return p


def facts_table(doc, rows):
    t = doc.add_table(rows=len(rows), cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.style = "Table Grid"
    widths = (Inches(1.6), Inches(4.9))
    for i, (k, v) in enumerate(rows):
        for j, txt in enumerate((k, v)):
            c = t.cell(i, j)
            c.width = widths[j]
            c.text = ""
            r = c.paragraphs[0].add_run(txt)
            r.font.size = Pt(9)
            r.font.name = HEAD_FONT if j == 0 else BODY_FONT
            r.bold = j == 0
            c.paragraphs[0].paragraph_format.space_after = Pt(1)
            if j == 0:
                set_cell_shading(c, "F2F2F2")
    return t


# ---------------------------------------------------------------------------
def figure_list():
    """(label, name, caption, landscape, chapter) for every figure, numbered by chapter."""
    out = []
    for ci, (_title, items) in enumerate(CHAPTERS, 1):
        k = 0
        for it in items:
            if it[0] == "fig":
                k += 1
                out.append((f"Figure {ci}.{k}", it[1], it[2], it[3], ci))
    return out


def build(pages=None):
    pages = pages or {}
    doc = Document()
    style_document(doc)
    sec = doc.sections[0]
    portrait(sec)
    footer(sec, first_blank=True)

    # ---- title page ----
    for _ in range(7):
        para(doc, "", space_after=12)
    para(doc, "Mathematical Accelerator", size=30, font=HEAD_FONT, bold=True, space_after=4)
    para(doc, "Hardware architecture", size=18, font=HEAD_FONT, color=GREY, space_after=18)
    para(
        doc,
        "An IEEE fp32 math coprocessor on the Digilent Nexys A7-100T, with a UART and a UDP link, an "
        "expression unit and an exact accumulator, drawn block by block from its SystemVerilog source.",
        size=11.5,
        space_after=30,
    )
    para(doc, f"Drawn from hw/rtl at commit {COMMIT} (main)", size=10, color=GREY, space_after=2)
    para(doc, DATE, size=10, color=GREY)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ---- contents ----
    doc.add_heading("Contents", level=1)
    toc_line(doc, "How to read the figures", pages.get("legend", ""), bold=True)
    for ci, (title, _) in enumerate(CHAPTERS, 1):
        toc_line(doc, f"{ci}   {title}", pages.get(f"ch{ci}", ""), bold=True)
    toc_line(doc, "Appendix   How the figures are made", pages.get("appendix", ""), bold=True)
    para(doc, "", space_after=10)
    h = doc.add_heading("Figures", level=2)
    for label, name, _cap, _, _ in figure_list():
        toc_line(doc, f"{label}   {SHORT[name]}", pages.get(name, ""), indent=0.0, size=9.5)

    # ---- how to read the figures ----
    h = doc.add_heading("How to read the figures", level=1)
    h.paragraph_format.page_break_before = True
    para(
        doc,
        "I drew every figure from the RTL, not from a plan, in the style digital design textbooks use. "
        "Data flows left to right or top to bottom. A pipeline register is a tall or wide grey bar, and "
        "everything between two bars happens in one clock. Data wires are black and control signals blue; "
        "a slash with a number gives a bus width, a dot joins two wires, and a small hop marks two wires that "
        "cross without connecting.",
    )
    para(
        doc,
        "The band at the top of each block figure gives the module's place in the hierarchy and its source "
        "file on the left. On the right, a small map of the whole design (Figure 1.1) highlights the block "
        "the figure shows, so the overall design stays at the top of every diagram.",
    )
    figure(doc, "legend", 6.5)
    caption(doc, "Symbols", "The symbols used in this document.")

    # ---- chapters ----
    figs = {f[1]: f for f in figure_list()}
    current_land = False
    for ci, (title, items) in enumerate(CHAPTERS, 1):
        # A chapter whose first figure is landscape opens on that landscape page,
        # so its heading doesn't sit alone on a nearly empty portrait page.
        first_fig = next((it for it in items if it[0] == "fig"), None)
        opens_wide = first_fig is not None and first_fig[3]
        new = doc.add_section(WD_SECTION.NEW_PAGE)
        if opens_wide:
            landscape(new)
            footer(new)
            doc.add_heading(f"{ci}   {title}", level=1)
            label, name, cap, _, _ = figs[first_fig[1]]
            figure(doc, name, WIDE_WIDTH.get(name, 9.0))
            caption(doc, label, cap)
            items = [it for it in items if it is not first_fig]
            new = doc.add_section(WD_SECTION.NEW_PAGE)
        portrait(new)
        footer(new)
        current_land = False
        if not opens_wide:
            doc.add_heading(f"{ci}   {title}", level=1)
        for it in items:
            kind = it[0]
            if kind == "p":
                para(doc, it[1])
            elif kind == "h2":
                doc.add_heading(it[1], level=2)
            elif kind == "table":
                para(doc, it[1], font=HEAD_FONT, size=9, bold=True, space_after=3, keep_next=True)
                facts_table(doc, it[2])
                para(doc, "", space_after=4)
            elif kind == "fig":
                label, name, cap, land, _ = figs[it[1]]
                if land and not current_land:
                    s = doc.add_section(WD_SECTION.NEW_PAGE)
                    landscape(s)
                    footer(s)
                    current_land = True
                elif not land and current_land:
                    s = doc.add_section(WD_SECTION.NEW_PAGE)
                    portrait(s)
                    footer(s)
                    current_land = False
                figure(doc, name, 9.0 if land else 6.5)
                caption(doc, label, cap)
                if land:
                    # text after a wide figure goes back to a portrait page
                    s = doc.add_section(WD_SECTION.NEW_PAGE)
                    portrait(s)
                    footer(s)
                    current_land = False

    # ---- appendix ----
    new = doc.add_section(WD_SECTION.NEW_PAGE)
    portrait(new)
    footer(new)
    doc.add_heading("Appendix   How the figures are made", level=1)
    for _, txt in APPENDIX:
        para(doc, txt)
    _drop_empty_portrait_pages(doc)
    return doc


def _drop_empty_portrait_pages(doc):
    """python-docx closes a section with an empty paragraph that holds its sectPr.
    Two of those in a row mean an empty section (a blank page) between them,
    which happens when a chapter ends on a landscape figure: drop the second."""
    body = doc.element.body
    kids = list(body.iterchildren())
    for prev, cur in pairwise(kids):
        if prev.tag != qn("w:p") or cur.tag != qn("w:p"):
            continue
        ps, cs = prev.find(qn("w:pPr")), cur.find(qn("w:pPr"))
        if (
            ps is not None
            and ps.find(qn("w:sectPr")) is not None
            and cs is not None
            and cs.find(qn("w:sectPr")) is not None
            and not "".join(cur.itertext()).strip()
        ):
            body.remove(cur)


# ---------------------------------------------------------------------------
def to_wsl(path: pathlib.Path) -> str:
    p = str(path.resolve()).replace("\\", "/")
    return "/mnt/" + p[0].lower() + p[2:]


def convert(docx: pathlib.Path, outdir: pathlib.Path):
    tmp = pathlib.Path(tempfile.gettempdir()) / "mathaccel_fonts.conf"
    tmp.write_bytes(
        b'<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n<fontconfig>\n'
        b'  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>\n'
        b"  <dir>/mnt/c/Windows/Fonts</dir>\n  <cachedir>/tmp/mathaccel-fc-cache</cachedir>\n"
        b"</fontconfig>\n"
    )
    cmd = [
        "wsl.exe",
        "-d",
        "Ubuntu-22.04",
        "--",
        "env",
        f"FONTCONFIG_FILE={to_wsl(tmp)}",
        "soffice",
        "--headless",
        "--convert-to",
        "pdf",
        "--outdir",
        to_wsl(outdir),
        to_wsl(docx),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        sys.exit(f"soffice failed:\n{r.stdout}\n{r.stderr}")


def find_pages(pdf: pathlib.Path):
    """Page number (1-based, as printed) where each chapter heading and figure caption lands.
    A chapter heading is the first line of its page; the contents pages come before
    the page that starts with "How to read the figures" and are skipped."""
    doc = fitz.open(str(pdf))
    norm = lambda t: " ".join(t.split())  # noqa: E731
    heads = {f"ch{ci}": norm(f"{ci} {title}") for ci, (title, _) in enumerate(CHAPTERS, 1)}
    heads["legend"] = "How to read the figures"
    heads["appendix"] = norm("Appendix How the figures are made")
    labels = {name: norm(label) for label, name, _, _, _ in figure_list()}
    pages, body_started = {}, False
    for i in range(1, len(doc)):
        lines = [norm(x) for x in doc[i].get_text().splitlines() if x.strip()]
        if not lines:
            continue
        if lines[0] == heads["legend"]:
            body_started = True
        if not body_started:
            continue
        for key, h in heads.items():
            if key not in pages and lines[0] == h:
                pages[key] = str(i + 1)
        for name, lab in labels.items():
            if name not in pages and any(x == lab or x.startswith(lab + " ") for x in lines):
                pages[name] = str(i + 1)
    return pages


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--figures", action="store_true", help="redraw the figures first")
    a = ap.parse_args()
    if a.figures:
        subprocess.run([sys.executable, str(ROOT / "tools" / "arch_diagrams.py")], check=True)
    OUTDIR.mkdir(parents=True, exist_ok=True)
    build().save(str(DOCX))
    convert(DOCX, OUTDIR)
    pages = find_pages(PDF)
    missing = [
        k for k in [f"ch{i}" for i in range(1, len(CHAPTERS) + 1)] + [f[1] for f in figure_list()] if k not in pages
    ]
    if missing:
        print("could not find pages for:", missing)
    build(pages).save(str(DOCX))
    convert(DOCX, OUTDIR)
    again = find_pages(PDF)
    if again != pages:
        print("page numbers moved on the second pass; run again")
    print("wrote", DOCX, "and", PDF, f"({len(fitz.open(str(PDF)))} pages)")


if __name__ == "__main__":
    main()
