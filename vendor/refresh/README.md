# Public RTL example: refresh-credit manager

This is a **public R2 controller-RTL proxy** for task-pack bring-up. It is not
an official benchmark item and is not evidence of DRAM-device, PHY, retention,
or JEDEC compliance.

## Synthetic mini-spec

The state `debt` records outstanding refresh credits in `[0, MAX_DEBT]`.

1. `interval_tick` creates one credit on the active edge.
2. `refresh_accept` retires one credit only when `debt > 0` before the edge.
3. Creation and retirement occur on the same edge. Therefore, at nonzero debt,
   simultaneous tick and accept leave debt unchanged.
4. State saturates at `MAX_DEBT`; it never wraps.
5. Post-edge `refresh_request` is asserted exactly when `debt > 0`.
6. Post-edge `urgent` is asserted exactly when `debt >= URGENT_THRESHOLD`.
7. Reset synchronously clears debt and both outputs.

For free-form evaluation the model repairs `refresh_credit_manager.sv`. The visible
testbench checks reset, empty acceptance, simultaneous events, saturation and
urgent boundaries. A sealed version would require independently authored
hidden traces, formal properties, an immutable tool image, negative controls
and a second oracle; those assets are intentionally absent here.

Run the public test when Icarus Verilog is installed:

```bash
iverilog -g2012 -o simv \
  refresh_credit_manager.sv public_tb.sv &&
vvp simv
```
