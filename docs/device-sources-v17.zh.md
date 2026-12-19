# DDR5 与 HBM 器件证据核查

**结论**　2026-12-20（北京时间）复核，[来源清单](../data/v17/device-sources.csv)的 13 行包含同工单附件与跨版本引用。新增两起公开实机案例、一项仿真对照。DDR5、HBM3、HBM4 可追溯到生产批、物理裸片及独立结案的自然失效数仍为 `null`。这组测试只用于检验数据审查能力，既无模型调用，也无生产授权。

## DDR5 训练记录

[原工单](https://github.com/antmicro/rowhammer-tester/issues/190)列出 12 根 RDIMM，其中一根未完成第二块板测试。[附件](https://github.com/user-attachments/files/18037832/logs-validation.tar.gz)有 271 个文件，136 个刷写日志不计测试。用 11 个内部模块编号连接两组测试记录，根据各组重复数和通过数核对报告板序。主机目录到板号的对应关系是据表推定，缺独立资产台账。

135 次尝试中，43 次有初始化成功和两项内存测试通过记录，90 次明确初始化失败，另 2 次仅见通信探测失败。首组有两根模块成功次数超过报告所称的五次早停条件。工单和附件有差异，保留实见次数。

| 板 18 / 板 15 | 工单 | 按日志归类 |
|---|---:|---:|
| 通过 / 通过 | 3 | 3 |
| 失败 / 通过 | 3 | 3 |
| 失败 / 失败 | 5 | 4 |
| 失败 / 待核 | 0 | 1 |

任一次明确初始化失败即记该组未全部通过。仅有通信异常且其余通过时标为待核。不同测试板的重复次数不同，模块与测试板存在配对，不能将 135 次当成独立器件。板间差异也不能直接归因于芯片、测试板或固件。单颗实验可参照[测试板设计](https://github.com/antmicro/ddr5-testbed)，[保持性研究](https://re.public.polimi.it/handle/11311/1333645)提示需控制温度、访问方式和数据图形。

## HBM 的证据等级

[SGLang 工单](https://github.com/sgl-project/sglang/issues/9151)报告 8 张 H100 80GB HBM3 环境中发生软件 ECC 错误。[评论快照](https://github.com/sgl-project/sglang/issues/9151#issuecomment-3187386411)每卡含易失、累计两窗的 DRAM 可纠正与不可纠正计数，共 32 项均为零。两窗可能重叠，计数快照与报错缺少可验证的同步及重置历史。硬件和软件根因均待核。

相比[既有设备汇总](devices-v12.zh.md)及[HBM2 预警记录](field-v16.zh.md)，[DSN-S 2026 研究](https://doi.org/10.1109/DSN-S70715.2026.00038)进一步提供 HBM3 在内的三代 GPU 内存重映射复发聚集证据。仅核到论文汇总，无法重建逐堆栈随访。Zenodo 搜索接口返回 403 后按 DataCite DOI 登记检索。[HBM-CASO](https://doi.org/10.5281/zenodo.20059720)含模拟注入，[OpenHBM](https://doi.org/10.5281/zenodo.20690157)的描述用于判别 HBM4 RTL 仿真。这些材料均不能填补真实失效分母。公开检索有覆盖限制。

## 复现与评分

```bash
source tools/v7/local.sh
python -S -m v17.device
python -m unittest discover -s tests -p test_v17_device.py -v
python -m v17.device --native
python -m v17.device --grade answers.json
```

默认核对[冻结汇总](../results/v17/device.json)和四个负对照。原件复验需 requests 和网络，在内存中比对三个 GitHub 正文的 UTF-8、附件字节和 DataCite 首段说明的 SHA-256。原件变更会停止。训练日志不解包到磁盘。

答卷按[评分器](../tools/v17/device.py) `target` 的四个对象填写。DDR5 交付配对数、报告中首败次过数、通信异常次数、待核对数。HBM3 交付卡数、非零计数项数和根因。HBM4 判断是否有物理实测。`die_failures` 分代填已确认自然失效数，未知填 `null`。每节严格比较所有字段、类型及值。四节全对才通过，缺键、多键拒收。负对照覆盖漏掉通信故障、推断芯片根因、将仿真当实测及将缺数填零。
