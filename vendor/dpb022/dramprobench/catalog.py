from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .policy import CAPABILITY_WEIGHTS

@dataclass(frozen=True)
class Domain:
    id: str
    slug: str
    name_zh: str
    scope: str


@dataclass(frozen=True)
class Capability:
    id: str
    slug: str
    name: str
    weight: float
    default_mode: str


@dataclass(frozen=True)
class Family:
    id: str
    domain: str
    capability: str
    title: str
    difficulty: int
    realism: str
    task_mode: str
    source_lineage: str
    family_kind: str = "public-single-template"
    authoring_status: str = "llm-assisted-development"
    official_eligible: bool = False
    status: str = "implemented-public-development-proxy"


DOMAINS = (
    Domain("d00", "product_spec_workload", "产品定义、规格与负载", "SKU、workload、PPA/C/Y/R 目标与规格追踪"),
    Domain("d01", "cell_array_architecture", "Cell、阵列与微架构", "cell/subarray/mat/bank、地址映射、refresh、冗余"),
    Domain("d02", "circuit_ams_phy_io", "核心电路、AMS、PHY 与 IO", "sense、precharge、pump、DLL/PLL、bias、PHY、IO、ESD"),
    Domain("d03", "controller_rtl_dv_dft", "控制器、RTL、DV 与 DFT", "scheduler、DFI adapter、ECC、formal、CDC、BIST/BISR"),
    Domain("d04", "physical_design_eda_signoff", "物理设计、EDA 与 Signoff", "layout、PEX、STA、DRC/LVS、IR/EM、SI/PI、ECO"),
    Domain("d05", "process_device_integration", "器件、工艺与集成", "capacitor/transistor integration、litho、etch、deposition、CMP"),
    Domain("d06", "fab_equipment_metrology_control", "Fab 设备、量测与控制", "tool/chamber、sensor、metrology、FDC/APC、PM、matching"),
    Domain("d07", "package_module_board", "封装、模组与板级", "TSV、HBM stack、interposer、DIMM、thermal、SI/PI"),
    Domain("d08", "test_repair_characterization", "测试、修复与特性表征", "wafer sort、ATE、March、shmoo、repair、binning、test time"),
    Domain("d09", "yield_quality_reliability_security", "良率、质量、可靠性与安全", "wafer map、SPC、FA、qualification、VRT、RowHammer、RMA"),
    Domain("d10", "standards_interfaces_compliance", "标准、接口与一致性", "JEDEC、DFI、命令状态、电气、MR、training、RFM"),
    Domain("d11", "system_firmware_postsilicon", "系统、固件与 Post-silicon", "bring-up、training firmware、BIOS、RAS、telemetry、field debug"),
)


CAPABILITIES = (
    Capability("K", "closed_book_knowledge", "Closed-book Knowledge", CAPABILITY_WEIGHTS["K"], "structured"),
    Capability("G", "grounded_reasoning", "Grounded Reasoning", CAPABILITY_WEIGHTS["G"], "document"),
    Capability("Q", "quantitative_engineering", "Quantitative Engineering", CAPABILITY_WEIGHTS["Q"], "structured"),
    Capability("D", "artifact_diagnosis", "Artifact Diagnosis", CAPABILITY_WEIGHTS["D"], "artifact"),
    Capability("E", "executable_engineering", "Executable Engineering", CAPABILITY_WEIGHTS["E"], "micro-sim"),
    Capability("X", "cross_flow_judgment", "Cross-flow Judgment", CAPABILITY_WEIGHTS["X"], "cross-flow"),
)


_CAPABILITY_META = {item.id: item for item in CAPABILITIES}
_DOMAIN_META = {item.id: item for item in DOMAINS}


def public_families() -> tuple[Family, ...]:
    families: list[Family] = []
    difficulty = {"K": 1, "G": 2, "Q": 2, "D": 3, "E": 3, "X": 4}
    # The bundled tasks use text contracts and deterministic Python reference
    # logic. They do not invoke an open engineering tool, so D/E/X are R1
    # development proxies rather than R2 engineering executions.
    realism = {"K": "R0", "G": "R1", "Q": "R1", "D": "R1", "E": "R1", "X": "R1"}
    for domain in DOMAINS:
        for capability in CAPABILITIES:
            families.append(
                Family(
                    id=f"{domain.id}_{capability.id.lower()}_{capability.slug}",
                    domain=domain.id,
                    capability=capability.id,
                    title=f"{domain.name_zh} / {capability.name}",
                    difficulty=difficulty[capability.id],
                    realism=realism[capability.id],
                    task_mode=capability.default_mode,
                    source_lineage=f"public-{domain.id}-{capability.id.lower()}-v1",
                )
            )
    return tuple(families)


FAMILIES = public_families()
FAMILY_BY_ID = {item.id: item for item in FAMILIES}


def catalog_dict() -> dict[str, Any]:
    return {
        "schema_version": "dramprobench-catalog-v2",
        "benchmark_version": "0.2.2",
        "domains": [asdict(item) for item in DOMAINS],
        "capabilities": [asdict(item) for item in CAPABILITIES],
        "families": [asdict(item) for item in FAMILIES],
    }


def domain_meta(domain_id: str) -> Domain:
    return _DOMAIN_META[domain_id]


def capability_meta(capability_id: str) -> Capability:
    return _CAPABILITY_META[capability_id]
