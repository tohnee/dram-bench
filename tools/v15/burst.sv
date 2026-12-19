// One in-flight transaction. Signals sampled just before each clock edge.
`include "axi/typedef.svh"
module witness (
  input logic clk, rst_n, start, send, upper, accept, respond,
  input logic [7:0] mask, len, input logic final_in, output logic [7:0] length, output logic [2:0] size, input logic [63:0] word, input logic [4:0] variant,
  output logic took_aw, took_w, aw, valid, last, done,
  output logic [15:0] strobes, output logic [63:0] low, high
);
  typedef logic [31:0] addr_t;
  typedef logic [1:0] id_t;
  typedef logic [63:0] data64;
  typedef logic [127:0] data128;
  typedef logic [7:0] strb8;
  typedef logic [15:0] strb16;
  `AXI_TYPEDEF_ALL(s, addr_t, id_t, data64, strb8, logic)
  `AXI_TYPEDEF_ALL(m, addr_t, id_t, data128, strb16, logic)
  s_req_t si; s_resp_t so;
  m_req_t mo; m_resp_t mi;
  always_comb begin
    si='0; mi='0;
    si.aw.cache=2; si.aw.len=len; si.aw_valid=start; si.aw.addr=upper ? 8:0; si.aw.size=3; si.aw.burst=1;
    si.w_valid=send; si.w.strb=mask; si.w.data=word; si.w.last=final_in; length=mo.aw.len; size=mo.aw.size;
    si.b_ready=1; mi.aw_ready=1; mi.w_ready=accept; mi.b_valid=respond;
    took_aw=so.aw_ready; took_w=so.w_ready; aw=mo.aw_valid; valid=mo.w_valid;
    last=mo.w.last; strobes=mo.w.strb; low=mo.w.data[63:0]; high=mo.w.data[127:64]; done=so.b_valid;
  end
  axi_dw_upsizer #(
    .AxiMaxReads(2), .AxiSlvPortDataWidth(64), .AxiMstPortDataWidth(128),
    .AxiAddrWidth(32), .AxiIdWidth(2), .aw_chan_t(s_aw_chan_t),
    .mst_w_chan_t(m_w_chan_t), .slv_w_chan_t(s_w_chan_t), .b_chan_t(s_b_chan_t),
    .ar_chan_t(s_ar_chan_t), .mst_r_chan_t(m_r_chan_t), .slv_r_chan_t(s_r_chan_t),
    .axi_mst_req_t(m_req_t), .axi_mst_resp_t(m_resp_t), .axi_slv_req_t(s_req_t), .axi_slv_resp_t(s_resp_t)
  ) dut (.clk_i(clk),.rst_ni(rst_n),.slv_req_i(si),.slv_resp_o(so),.mst_req_o(mo),.mst_resp_i(mi)
`ifdef MUTATED
    ,.variant(variant)
`endif
  );
endmodule
