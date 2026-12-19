// One or two independent outstanding reads. The checker is in eda_axi.py.
`include "axi/typedef.svh"
module witness (
  input logic clk, rst_n, issue, ready, respond, last, tag, upper,
  input logic [1:0] sid, mid, error, input logic [7:0] len,
  input logic [63:0] low, high, input logic [4:0] variant,
  output logic accepted, consumed, req, valid, finish, user_bit,
  output logic [1:0] requested, returned, status,
  output logic [2:0] size, output logic [7:0] length,
  output logic [31:0] address, output logic [63:0] data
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
    si.ar.cache=2; si.ar.len=len; si.ar_valid=issue;
    si.ar.addr={22'd0, sid, 4'd0, upper, 3'd0}; si.ar.id=sid;
    si.ar.size=3; si.ar.burst=1; si.r_ready=ready;
    mi.ar_ready=1; mi.r_valid=respond;
    mi.r.data={high,low}; mi.r.last=last; mi.r.id=mid; mi.r.resp=error; mi.r.user=tag;
    accepted=so.ar_ready; consumed=mo.r_ready; req=mo.ar_valid;
    requested=mo.ar.id; address=mo.ar.addr; size=mo.ar.size; length=mo.ar.len;
    valid=so.r_valid; data=so.r.data; finish=so.r.last;
    returned=so.r.id; status=so.r.resp; user_bit=so.r.user;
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
