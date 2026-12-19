# 器件证据重验与结案时点

**2026-12-20，北京时间。** 新增 4 张已关闭的公开工单、1 份与工单同源的崩溃附件和三星 HBM4 试验载具资料。另从 [v0.12 读过的论文](devices-v12.zh.md)提取两段日志。4 张工单有 2 张的 GitHub 两种关闭时间相差 1 秒，恰好涉及关键复测评论。两段论文日志属于同一节点，不能作为两张独立失效卡。三个产品的企业逐裸片失效数继续记 `null`。

## 公开工单到底证明了什么

| 任务 | 已核实的原件内容 | 结案边界 |
|---|---|---|
| [swap · DDR5 SODIMM](https://github.com/memtest86plus/memtest86plus/issues/603) | 提交者称 48 小时内存测试通过，特定负载平均约 45 分钟锁死。两台同型号笔记本互换内存条后现象随条移动。两根标注 2023 年第 50、51 周 | 工单 `not_planned`。仅支持进一步调查模组。周码不能推出生产批次，也无独立复验、槽位全排列、失效裸片定位或结案 |
| [slot · DDR5 128 GB](https://github.com/openzfs/zfs/issues/15745) | [提交者复测](https://github.com/openzfs/zfs/issues/15745#issuecomment-1881982253)称内存测试从失败变为通过。中间改变过 BIOS 设置和模组位置 | 该评论没有可证实的关单前可见性。后来归因于训练异常仍属提交者猜测，重插接触、槽位与配置存在混杂 |
| [runtime · DDR5 64 GB](https://github.com/knaw-huc/loghi/issues/43) | 换内存后仍崩溃。正文与[崩溃附件](https://github.com/user-attachments/files/18748950/hs_err_pid1.log)的错误行一致，只计一例。[协作者发布修订](https://github.com/knaw-huc/loghi/issues/43#issuecomment-2668017307)后由[原提交者](https://github.com/knaw-huc/loghi/issues/43#issuecomment-2697238305)报告 2.2.9 连续运行超过 13 小时未崩溃 | 软件改动后的有界复测。不能确认芯片全寿命健康。13 小时结论在严格关单前不可用 |
| [star · H100 HBM3](https://github.com/StarHPC/Issues/issues/7) | 原始终端有 2 次 CUDA ECC 异常回溯。[另一账号复测](https://github.com/StarHPC/Issues/issues/7#issuecomment-2640615878)在关单前 276 秒报告未复现 | 驱动、Python 和 PyTorch 均有变化。软件报告的可见容量减少 125 MB。初始记录缺 UUID，无法确认同卡或唯一根因 |

这四个案例为目的性选取。账号不同不能证明技术独立、资历或双签。账号操作时间不代表真实检测时长、复核工时或预警提前量。不能据此估算发生率，也不能替代资深工程师试验组。

### 时间泄漏检查

读取每张工单的 `closed_at` 和 [GitHub 事件流](https://docs.github.com/en/rest/issues/events#list-issue-events)中 `closed` 的 `created_at`，逐一比对关闭账号，拒绝重开、多次关闭、评论缺页或事件分页。当前版本的评论仅在 `updated_at < min(closed_at, closed_event)` 时视为严格提前。与截止时刻同秒的记录因先后不明而排除。旧版评论和正文逐次编辑史无法还原，本检查只限制当前评论版本的时间解释，不能证明整份材料在当时可见。

| 工单 | 工单关单时刻 UTC | 事件流差值 | 未能严格提前的评论数 / 评论总数 |
|---|---|---:|---:|
| [swap](https://api.github.com/repos/memtest86plus/memtest86plus/issues/603/events) | 2026-05-22 10:26:57 | 0 秒 | 0/1 |
| [slot](https://api.github.com/repos/openzfs/zfs/issues/15745/events) | 2024-01-08 23:30:00 | +1 秒 | 1/4 |
| [runtime](https://api.github.com/repos/knaw-huc/loghi/issues/43/events) | 2025-03-04 11:38:21 | +1 秒 | 1/10 |
| [star](https://api.github.com/repos/StarHPC/Issues/issues/7/events) | 2025-02-06 18:07:23 | 0 秒 | 0/1 |

对 slot，复测评论比工单关闭晚一秒，与事件流同秒。对 runtime，复测评论与工单关闭同秒，早于事件流一秒。若仅按事件流且允许同秒，两个案例都会错误取得严格提前资格。真实企业队列应另取数据实际入库时间和决策冻结时间。

## HBM3 的处置时间与预警时间

[SC 2025 论文](https://saurabhjha.one/pubs/SC2025/paper.pdf)图 1 和图 8 第二例在同一 H100 节点。程序从 PDF 校对节点、作业、XID、异常退出和时间顺序。两段错误相隔 497,719 秒。日志无时区，按展示时钟直接相减。

| 图中事件 | 作业启动至错误 | 错误至作业失败 | 作业失败至下一条恢复观察 |
|---|---:|---:|---:|
| XID 48，明确指向帧缓冲 | 81,745 秒 | 11 秒 | 70,246 秒后见新作业分配 |
| XID 94，记录指向 SM | 45,709 秒 | 7 秒 | 125 秒后见重启 |

图 8 文字将第二例列入 GPU 内存错误，但日志只定位到 SM。不能把两例都判定为 HBM 裸片失效。新作业与重启也不是相同的恢复终点。

**事后时间敏感性分析。** 假设错误立刻可见且从此开始处置，按总延迟严格小于作业失败前剩余秒数计。延迟取 0、7、10、11、60 秒时，理论上来得及完成处置的分别为 2、1、1、0、0 例。此计算忽略采集延迟和时钟漂移，没有测量干预效果。两段材料均缺错误前预测记录，预警提前量未知。不能据这两例推断人工或模型谁能避免作业中断。

## HBM4 和数据来源审查

[三星 HBM4 36 GB 机械测试载具](https://semiconductor.samsung.com/news-events/tech-blog/samsung-hbm4-36gb-mtv/)的说明涉及 12 层、2,048 I/O 和封装预评估。原型规格不提供逐层实测失效、跨批母体或独立失效分析。[另一份云端日志说明](https://github.com/cloud-service-dataset/Dataset)将数据访问指向 SmartMem，字段示例出现 DDR5 不能证明存在独立的新 DDR5 失效队列，未另行计数。检索范围限可访问的 GitHub、DataCite、Crossref、作者资料及厂商页面。

## 复算和评分

在仓库根使用 Python 3.12。前四条命令仅需标准库。`--form` 生成待填答卷，`?` 表示未作答。填写后运行评分。最后一条需 [requests 与 pypdf](../requirements-v9.txt)，读取公开网络原件。所有命令均不派发模型请求。

```bash
PYTHONPATH=tools python3 -S -m v18.device
PYTHONPATH=tools python3 -S -m unittest discover -s tests -p 'test_v18_device.py'
PYTHONPATH=tools python3 -S -m v18.device --form
PYTHONPATH=tools python3 -S -m v18.device --grade answer.json
PYTHONPATH=tools python3 -m v18.device --native
```

- [原件清单](../data/v18/device-sources.json)包括 4 组 GitHub 记录、崩溃日志、作者 PDF 和产品说明。GitHub 各组读取工单、评论和事件流，锁定正文、状态、时钟、评论及账号关系的规范 JSON。三星页面锁定三个相关段落的规范文本。附件和论文按原始字节锁定。原件变化时停止复算。无账号、机器标识或原始崩溃文件随仓库发布。
- [评分器](../tools/v18/device.py)按 clocks、swap、slot、runtime、star、sc、vehicle、adjudicated_die_failures 八节核对。`*_minus_close_s` 均以工单时间为基准。`sc.incidents` 依次填写 XID 48 和 94，终点填 `new_job` 和 `reboot`。`later_snapshot` 记录复测转变，`fail_to_pass` 表示由失败转为通过。`scope` 的封装原型填 `package_prototype`。缺证填 `null`，不填零。
- 每节字段、JSON 类型、顺序敏感的列表和值均须一致。八节全部正确方可通过。缺少或增加顶层及分节字段拒收。八个故意错误的对照均被检出。[冻结结果](../results/v18/device.json)仅用于公开方法复验，不纳入未曝光测试、企业验收或模型排名。
