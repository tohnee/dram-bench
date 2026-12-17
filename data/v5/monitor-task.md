# DV challenge · Window monitor

Implement this **invented**, four-bank command contract. No JEDEC text or external device rules apply. Submit one UTF-8 SystemVerilog file, at most 64 KiB. The test environment uses Icarus Verilog with -g2012. Provide exactly one module with this interface.

```systemverilog
module window_monitor #(
    parameter integer CK_PS = 750
)(
    input wire clk, input wire rst,
    input wire [2:0] cmd, input wire [1:0] bank,
    output reg [8:0] faults
);
    // Your implementation
endmodule
```

Use plain synchronous RTL and integer arithmetic. No other modules, preprocessing, system functions or tasks (including $clog2), hierarchy references, strings, force/release, simulation delays, initial/final blocks, real numbers, primitives, I/O or assertions. Comments are allowed. Parameters are set by the caller. CK_PS is either 750 or 1250. All stimulus is two-state. There are at most 4096 command clocks between resets.

At every rising edge sample exactly one command. Output its complete fault mask, registered and stable until the next rising edge. Synchronous active-high rst discards that command, clears faults and all history, closes every bank and restarts the time base. The first edge is a reset. The first non-reset edge after each reset has integer time t=1. All non-reset edges advance time, including rejected commands and NOP.

| cmd | meaning |
|---|---|
| 0 | NOP, ignores bank |
| 1 | ACT the selected bank |
| 2 | RD the selected bank |
| 3 | PRE the selected bank |
| 4 | REF all banks, ignores bank |

No other commands are presented. Below, gaps use the difference between current and prior issue times in clocks. An absent event never restricts a command. For minimum gaps define L(n,p) = max(n, ceil(p / CK_PS)). Divide with mathematical precision before rounding. Only accepted commands enter history.

On each non-reset edge first accrue one unit of refresh debt if t is a positive multiple of G = floor(24500 / CK_PS). Debt starts at zero. Compute bits 0 through 7 independently from this updated debt and the **prior** accepted history, even when another bit is already set.

| Bit | Set exactly when |
|---|---|
| 0 | ACT targets an open bank, RD or PRE targets a closed bank, or REF sees any open bank. |
| 1 | ACT is less than L(3,3100) clocks after the last PRE of that bank, or REF is less than this gap after any bank's last PRE. |
| 2 | RD is less than L(2,2300) clocks after the current opening ACT of that bank. Only check when open. |
| 3 | PRE is less than L(4,5300) clocks after the current opening ACT of that bank. Only check when open. |
| 4 | ACT is less than L(2,1800) clocks after **any** earlier accepted ACT to a different bank. |
| 5 | ACT would be the third or later ACT in the inclusive rolling interval [t−W+1, t] across all banks, W = L(7,7300). |
| 6 | Any command except NOP is less than L(3,4200) clocks after the last REF. |
| 7 | REF sees zero debt. |

If any bit 0 through 7 is set, reject with no command effect. Otherwise ACT opens, PRE closes, REF pays exactly one unit of debt, and RD and NOP do not change bank state. No borrowing against future debt is allowed. The periodic accrual schedule continues through all commands. Do not cap debt. At the end of this same edge set bit 8 precisely if debt is at least two **after** any payment. Bit 8 is an alarm, it never rejects a command. Every inapplicable bit must be zero.

Evaluation compares every registered bit on every edge, including reset, both clocks, boundary probes and mixed traces. A single mismatch, unknown, missing edge, failed compilation, timeout or invalid protocol fails the task.
