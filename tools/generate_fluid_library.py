"""Rebuild the bundled point-property table with pinned CoolProp 7.2.0.

Development tool only. Run from the project root after installing CoolProp in
.tools/materials, or in a dedicated environment. The application never imports it.
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/".tools/materials"))
import CoolProp
from CoolProp.CoolProp import PropsSI, PhaseSI

assert CoolProp.__version__ == "7.2.0", "Use the pinned version for reproducibility"

# ID, Chinese name, category, backend substance, T Celsius, absolute P Pa, aliases.
STATES = [
    ("water_20", "水 / 纯水（20 °C）", "水与蒸汽", "Water", 20, 101325, ["water", "冷却水", "淡水"]),
    ("water_60", "热水（60 °C）", "水与蒸汽", "Water", 60, 101325, ["water", "热水"]),
    ("water_90", "热水（90 °C）", "水与蒸汽", "Water", 90, 101325, ["water", "热水"]),
    ("steam_150", "过热水蒸汽（150 °C / 0.1 MPa）", "水与蒸汽", "Water", 150, 100000, ["steam", "蒸汽"]),
    ("steam_250", "过热水蒸汽（250 °C / 1 MPa）", "水与蒸汽", "Water", 250, 1000000, ["steam", "蒸汽"]),
    ("air_20", "干空气（20 °C / 常压）", "工业气体", "Air", 20, 101325, ["air", "空气"]),
    ("air_7bar", "压缩干空气（20 °C / 0.7 MPa）", "工业气体", "Air", 20, 700000, ["air", "压缩空气"]),
    ("nitrogen", "氮气 N₂", "工业气体", "Nitrogen", 20, 101325, ["N2", "nitrogen"]),
    ("oxygen", "氧气 O₂", "工业气体", "Oxygen", 20, 101325, ["O2", "oxygen"]),
    ("hydrogen", "氢气 H₂", "工业气体", "Hydrogen", 20, 101325, ["H2", "hydrogen"]),
    ("helium", "氦气 He", "工业气体", "Helium", 20, 101325, ["He", "helium"]),
    ("argon", "氩气 Ar", "工业气体", "Argon", 20, 101325, ["Ar", "argon"]),
    ("co2_gas", "二氧化碳 CO₂（气体）", "工业气体", "CarbonDioxide", 20, 101325, ["CO2", "carbon dioxide"]),
    ("methane", "甲烷 CH₄", "工业气体", "Methane", 20, 101325, ["CH4", "methane"]),
    ("ethane", "乙烷 C₂H₆", "工业气体", "Ethane", 20, 101325, ["C2H6", "ethane"]),
    ("propane_gas", "丙烷（气体）", "工业气体", "Propane", 20, 101325, ["C3H8", "propane"]),
    ("butane_gas", "正丁烷（气体）", "工业气体", "n-Butane", 20, 101325, ["C4H10", "butane"]),
    ("ammonia_gas", "氨气 NH₃", "工业气体", "Ammonia", 20, 101325, ["NH3", "ammonia"]),
    ("carbon_monoxide", "一氧化碳 CO", "工业气体", "CarbonMonoxide", 20, 101325, ["CO", "carbon monoxide"]),
    ("natural_gas_example", "天然气（示例组分 / 常压）", "工业气体",
     "HEOS::Methane[0.9]&Ethane[0.06]&Propane[0.02]&Nitrogen[0.01]&CarbonDioxide[0.01]", 20, 101325, ["NG", "natural gas", "天然气"]),
    ("ethanol", "无水乙醇", "有机液体", "Ethanol", 20, 101325, ["酒精", "ethanol"]),
    ("methanol", "甲醇", "有机液体", "Methanol", 20, 101325, ["methanol"]),
    ("acetone", "丙酮", "有机液体", "Acetone", 20, 101325, ["acetone"]),
    ("benzene", "苯", "有机液体", "Benzene", 20, 101325, ["benzene"]),
    ("toluene", "甲苯", "有机液体", "Toluene", 20, 101325, ["toluene"]),
    ("hexane", "正己烷", "有机液体", "n-Hexane", 20, 101325, ["hexane"]),
    ("heptane", "正庚烷", "有机液体", "n-Heptane", 20, 101325, ["heptane"]),
    ("octane", "正辛烷", "有机液体", "n-Octane", 20, 101325, ["octane"]),
    ("r134a_liquid", "R134a（液态 / 1 MPa）", "制冷剂与液化气", "R134a", 20, 1000000, ["R134a", "HFC134a"]),
    ("r134a_gas", "R134a（气态 / 0.3 MPa）", "制冷剂与液化气", "R134a", 20, 300000, ["R134a", "HFC134a"]),
    ("r32_liquid", "R32（液态 / 2 MPa）", "制冷剂与液化气", "R32", 20, 2000000, ["R32", "二氟甲烷"]),
    ("r22_liquid", "R22（液态 / 1.5 MPa）", "制冷剂与液化气", "R22", 20, 1500000, ["R22"]),
    ("r410a_liquid", "R410A（液态 / 2 MPa）", "制冷剂与液化气", "R410A", 20, 2000000, ["R410A"]),
    ("r1234yf_liquid", "R1234yf（液态 / 1 MPa）", "制冷剂与液化气", "R1234yf", 20, 1000000, ["R1234yf"]),
    ("ammonia_liquid", "液氨 R717（1.5 MPa）", "制冷剂与液化气", "Ammonia", 20, 1500000, ["R717", "NH3", "液氨"]),
    ("propane_liquid", "液态丙烷 R290（1.5 MPa）", "制冷剂与液化气", "Propane", 20, 1500000, ["R290", "propane"]),
    ("co2_liquid", "液态二氧化碳 R744（6 MPa）", "制冷剂与液化气", "CarbonDioxide", 20, 6000000, ["R744", "CO2"]),
    ("meg30", "乙二醇水溶液（质量分数 30%）", "载冷剂与传热介质", "INCOMP::MEG-30%", 20, 101325, ["MEG", "ethylene glycol", "防冻液"]),
    ("meg50", "乙二醇水溶液（质量分数 50%）", "载冷剂与传热介质", "INCOMP::MEG-50%", 20, 101325, ["MEG", "ethylene glycol", "防冻液"]),
    ("mpg30", "丙二醇水溶液（质量分数 30%）", "载冷剂与传热介质", "INCOMP::MPG-30%", 20, 101325, ["MPG", "propylene glycol"]),
    ("mpg50", "丙二醇水溶液（质量分数 50%）", "载冷剂与传热介质", "INCOMP::MPG-50%", 20, 101325, ["MPG", "propylene glycol"]),
    ("nacl10", "氯化钠盐水（质量分数 10%）", "载冷剂与传热介质", "INCOMP::MNA-10%", 20, 101325, ["NaCl", "brine", "盐水"]),
    ("dowtherm_q", "Dowtherm Q 导热油（100 °C）", "载冷剂与传热介质", "INCOMP::DowQ", 100, 101325, ["导热油", "heat transfer oil"]),
]

records = []
for identifier, name, category, fluid, temperature, pressure, aliases in STATES:
    temperature_key = "T|gas" if identifier == "natural_gas_example" else "T"
    rho = PropsSI("Dmass", temperature_key, temperature+273.15, "P", pressure, fluid)
    incomplete = fluid.startswith("INCOMP::")
    speed = None if incomplete else PropsSI("A", temperature_key, temperature+273.15, "P", pressure, fluid)
    phase = "液体" if incomplete else PhaseSI(temperature_key, temperature+273.15, "P", pressure, fluid)
    phase = {"liquid": "液体", "gas": "气体", "supercritical_gas": "气体", "supercritical_liquid": "液体"}.get(phase, phase)
    if category == "工业气体":
        assert phase == "气体", (identifier, phase)
    notes = "固定参考工况，不会按工程温压自动换算。"
    if incomplete:
        notes += "不可压物性后端不提供声速；用于声学时须补充声速，不能使用无限声速。"
    if identifier == "natural_gas_example":
        notes += "摩尔分数：CH4 90%、C2H6 6%、C3H8 2%、N2 1%、CO2 1%；实际天然气需按气质校核。"
    if identifier == "r410a_liquid":
        notes += "使用 CoolProp 的 R410A 拟纯工质模型。"
    url = "https://coolprop.org/fluid_properties/Incompressibles.html" if incomplete else "https://coolprop.org/fluid_properties/fluids/"+fluid+".html"
    if "&" in fluid:
        url = "https://coolprop.org/coolprop/HighLevelAPI.html#user-defined-mixtures"
    records.append(dict(id=identifier, kind="fluid", name=name, category=category, aliases=aliases,
                        properties=dict(density=round(rho, 6), speed_of_sound=None if speed is None else round(speed, 6)),
                        temperature_c=temperature, pressure_pa=pressure, phase=phase,
                        source=dict(title="CoolProp 7.2.0 · "+fluid, url=url,
                                    basis="PropsSI(Dmass/A, T, P); generated 2026-09-13"), notes=notes))

# Supplier density only: do not invent an acoustic speed from the ISO VG grade.
records.append(dict(id="hydraulic_oil_46", kind="fluid", name="液压油 ISO VG 46（Tellus S2 MX 示例）",
    category="载冷剂与传热介质", aliases=["液压油", "矿物油", "hydraulic oil", "ISO VG46"],
    properties=dict(density=856., speed_of_sound=None), temperature_c=15., pressure_pa=101325., phase="液体",
    source=dict(title="Shell Tellus S2 MX 46 · SDS 2023-08-22", url="https://www.epc.shell.com/DocumentManagement/BlobDocumentDownload?DocId=104899782",
                basis="Density at 15 °C, ISO 12185; reference pressure assumed atmospheric"),
    notes="指定产品示例，不代表全部 ISO VG 46 油品；未收录声速，声学计算须按油品和含气量补填。"))

destination = ROOT/"simplepulse/data/fluids.json"
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_text(json.dumps(records, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
print(f"Generated {len(records)} fluid states with CoolProp {CoolProp.__version__}")
for record in records:
    print(record["id"], record["properties"], record["phase"])
