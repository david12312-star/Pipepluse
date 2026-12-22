"""Curated room-temperature pipe presets; values and assumptions stay explicit."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
records = []
OP = "https://github.com/open-pulse/OpenPulse/blob/737e2502a15e87f2cabd7ae50f62df718d1229a7/pulse/libraries/default_libraries.py"
CORE = "https://otke-cdn.outokumpu.com/-/media/files/products/core/outokumpu-core-range-datasheet.pdf"
SUPRA = "https://www.alleima.com/contentassets/25bc5bd6738148499b011782f7482ee9/datasheet-sanmac-316316l-en-v2025-05-09-0637-version-1.pdf/download"
FORTA = "https://otke-cdn.outokumpu.com/-/media/files/products/forta/outokumpu-forta-range-datasheet.pdf"
SIMONA = "https://www.simona-cz.com/fileadmin/user_upload/Medien/Mediacenter/Technische_Informationen/technical_Informationen/technical.Handbook_SIMONA_Plastics.pdf".replace("/technical_Informationen", "")


def add(identifier, name, category, rho, e_gpa, nu, aliases, title, url, basis, notes="", temperature=20.):
    records.append(dict(id=identifier, kind="solid", name=name, category=category, aliases=aliases,
        properties=dict(density=rho, young_modulus=e_gpa*1e9, poisson_ratio=round(nu, 8)),
        temperature_c=temperature, pressure_pa=None, phase="固体",
        source=dict(title=title, url=url, basis=basis),
        notes=notes+" 常温线弹性参考值；不包含许用应力、温度折减或采购牌号等同性。"))


add("carbon_steel", "碳钢（通用管材）", "钢与铸铁", 7850, 200, .3,
    ["carbon steel", "碳素钢", "20钢", "Q235", "Q245R", "A106", "A53", "API 5L"],
    "OpenPulse 默认碳钢库", OP, "rho, E, nu from upstream generic Carbon_steel",
    "牌号关键词仅用于检索通用类别，具体牌号参数应按材质单修改。")
add("low_alloy_steel", "低合金钢（通用近似）", "钢与铸铁", 7850, 200, .3,
    ["low alloy", "Q355", "Q345", "16Mn", "P11", "P22", "P91", "15CrMo", "12Cr1MoV"],
    "OpenPulse 钢材基准 / 工程近似", OP, "Generic steel elastic constants reused as an explicit approximation",
    "沿用通用钢的弹性常数，不声称覆盖各合金牌号的高温性能。")
add("cast_iron", "灰铸铁（通用）", "钢与铸铁", 7200, 110, .28, ["cast iron", "HT200", "HT250", "灰口铸铁"],
    "OpenPulse 默认铸铁库", OP, "rho, E, nu from upstream Cast_iron", "石墨形态和牌号会改变弹性模量。")
add("ductile_iron", "球墨铸铁管（工程近似）", "钢与铸铁", 7100, 24e6*6894.757293168/1e9, .28,
    ["ductile iron", "QT400", "QT450", "球铁"], "DIPRA · Design of Ductile Iron Pipe on Supports",
    "https://dipra-calc.staging.humanitymedia.net/docs/design-of-ductile-iron-pipe-on-supports/",
    "E=24e6 psi; density 7100 and nu=0.28 are explicit engineering assumptions", "密度与泊松比为工程估计。")
for grade in ("304", "304L", "321", "347"):
    add("ss"+grade.lower(), "不锈钢 "+grade, "不锈钢与双相钢", 7900, 200, .3,
        ["SUS"+grade, "AISI"+grade, "stainless", "奥氏体"], "Outokumpu Core datasheet", CORE,
        "E and density: physical properties table; nu=0.30 engineering assumption", "泊松比按常温奥氏体钢近似。")
for grade in ("316", "316L"):
    add("ss"+grade.lower(), "不锈钢 "+grade, "不锈钢与双相钢", 8000, 200, .3,
        ["SUS"+grade, "AISI"+grade, "stainless", "奥氏体"], "Alleima Sanmac 316/316L datasheet", SUPRA,
        "Room-temperature E=200 GPa, density=8.0 g/cm3; nu=0.30 engineering assumption", "泊松比按常温奥氏体钢近似。")
for grade in ("2205", "2507"):
    add("duplex"+grade, "双相不锈钢 "+grade, "不锈钢与双相钢", 7800, 200, .3,
        ["duplex", "S32205" if grade == "2205" else "S32750", "双相钢"],
        "Outokumpu Forta datasheet", FORTA, "Physical properties Tables 9 and 11")
for alloy, name, rho, e_ksi, g_ksi, aliases in [
    ("C11000", "电解紫铜 C11000", 8910, 17000, 6400, ["ETP", "紫铜"]),
    ("C12200", "脱氧铜管 C12200", 8940, 17000, 6400, ["DHP", "磷脱氧铜", "Cu-DHP"]),
    ("C26000", "黄铜 C26000（70/30）", 8530, 16000, 6000, ["brass", "黄铜"]),
    ("C70600", "铜镍合金 C70600（90/10）", 8940, 18000, 6800, ["CuNi10", "白铜", "铜镍"]),
    ("C71500", "铜镍合金 C71500（70/30）", 8940, 22000, 8300, ["CuNi30", "白铜", "铜镍"]),
]:
    add(alloy.lower(), name, "铜与铜合金", rho, e_ksi*6894757.293168/1e9, e_ksi/(2*g_ksi)-1,
        [alloy, *aliases], "Copper Development Association · "+alloy, "https://alloys.copper.org/alloy/"+alloy,
        "Density from specific gravity; E from ksi; nu derived as E/(2G)-1", "泊松比由同表 E、G 的各向同性关系计算。")
add("al_generic", "铝合金（通用）", "铝与钛合金", 2770, 71, .333, ["aluminum", "aluminium", "铝管"],
    "OpenPulse 默认铝材库", OP, "rho, E, nu from upstream Aluminum")
add("al6061", "铝合金 6061-T6（参考）", "铝与钛合金", 2700, 69, .33, ["6061", "铝管", "aluminum"],
    "NIST · Properties of Aluminum Alloy 6061-T6", "https://srd.nist.gov/NSRDS/NSRDS-NBS-61-V.pdf",
    "Rounded room-temperature engineering values; E=69 GPa, rho=2700; nu=0.33 approximation")
add("al6082", "铝合金 6082（参考）", "铝与钛合金", 2710, 70, .33, ["6082", "AlSi1MgMn", "aluminum"],
    "Hydro · Marine standard items", "https://www.hydro.com/globalassets/02-industries/transportation/marine-offshore/hydro-marine-standard-items.pdf",
    "Physical constants for the catalogue profile alloys, density/E/nu")
add("titanium_gr2", "工业纯钛 Grade 2（参考）", "铝与钛合金", 4510, 105, .34, ["titanium", "Gr2", "纯钛", "TA2"],
    "TIMET · Titanium Alloys", "https://www.timet.com/assets/local/documents/technicalmanuals/TiAlloys.pdf",
    "Representative CP titanium E and density; nu=0.34 engineering assumption", "常温各向同性近似，泊松比为估计。")
add("inconel625", "镍基合金 INCONEL 625（退火）", "镍基耐蚀合金", 8440, 207.5, .278,
    ["N06625", "inconel", "镍基"], "Special Metals · INCONEL alloy 625",
    "https://www.specialmetals.com/documents/technical-bulletins/inconel/inconel-alloy-625.pdf",
    "Density Table 2, annealed dynamic E and nu Table 4 at 21 C", temperature=21.)
add("monel400", "镍铜合金 MONEL 400（参考）", "镍基耐蚀合金", 8800, 179, 179/(2*65.5)-1,
    ["N04400", "monel", "蒙乃尔"], "Elgiloy Specialty Metals · Monel Alloy 400",
    "https://www.elgiloy.com/wire-monel-alloy-400", "rho, E, G at 20 C; nu derived from E/(2G)-1",
    "采用供应商物性表，泊松比由 E、G 推算。")
add("hastelloy_c276", "镍基合金 HASTELLOY C-276", "镍基耐蚀合金", 8890, 205, .31,
    ["N10276", "C276", "哈氏合金"], "Haynes International · HASTELLOY C-276",
    "https://haynesintl.com/en/alloys/alloy-portfolio/corrosion-resistant-alloys/hastelloy-c-276/",
    "Physical properties: room-temperature density, dynamic modulus, Poisson ratio")
for identifier, name, rho, e, nu, aliases, basis in [
    ("pe100", "聚乙烯 PE100", 960, 1.1, .45, ["HDPE", "PE", "PE100", "聚乙烯"], "PE100 black/natural: density and tensile E, printed p28"),
    ("pph", "聚丙烯 PP-H", 900, 1.4, .42, ["PP", "PP-H", "聚丙烯"], "PP-H natural: density and tensile E, printed p30"),
    ("ppc", "共聚聚丙烯 PP-C", 910, 1.2, .42, ["PP-C", "共聚聚丙烯"], "PP-C: density and tensile E, printed p30"),
    ("pvcu", "硬聚氯乙烯 PVC-U", 1440, 3.3, .38, ["PVC", "UPVC", "PVC-U", "聚氯乙烯"], "PVC-CAW: density and tensile E, printed p31"),
    ("cpvc", "氯化聚氯乙烯 CPVC", 1520, 2.5, .38, ["CPVC", "PVC-C", "氯化聚氯乙烯"], "CPVC CORZAN Industrial Grade: density and tensile E, printed p31"),
    ("pvdf", "聚偏氟乙烯 PVDF", 1780, 2.4, .35, ["PVDF", "聚偏氟乙烯"], "PVDF: density p23, representative tensile E p39"),
    ("pfa", "氟塑料 PFA（衬里参考）", 2170, .65, .46, ["PFA", "氟塑料", "衬里"], "PFA: density p23; midpoint of E range 600-700 MPa p39"),
]:
    add(identifier, name, "热塑性管材", rho, e, nu, aliases, "SIMONA · Technical Handbook", SIMONA, basis,
        "泊松比为工程近似；短期拉伸模量不能代表长期蠕变或任意频率下的动态模量。参考试验温度约 23 °C。", temperature=23.)

destination = ROOT/"simplepulse/data/solids.json"
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_text(json.dumps(records, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
print(f"Generated {len(records)} solid presets")
