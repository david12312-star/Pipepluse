"""Build offline dimensions; steel rows from the sibling OpenPulse data."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
records = []
for family, filename, standard in [('碳钢管', 'carbon_steel', 'ASME B36.10M 2018'), ('不锈钢管', 'stainless_steel', 'ASME B36.19M 2018')]:
    path = root.parent/'OpenPulse/pulse/libraries'/f'standard_cross_sections_{filename}.dat'
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines()):
        if not line.strip() or line.startswith('#'):
            continue
        fields = line.replace('(', '').replace(')', '').split(';')
        offset = 1 if filename == 'carbon_steel' else 0
        if fields[5+offset] == '...':
            continue
        schedule = fields[2+offset]
        identification = fields[2] if offset and fields[2] != '...' else ''
        series = ('Sch '+schedule if schedule != '...' else '') + (' '+identification if identification else '')
        records.append(dict(id=f'{filename}_{number}', family=family, standard=standard,
            nominal=f'DN {fields[1]} / NPS {fields[0]}', series=series.strip() or '指定壁厚（无 Sch 编号）',
            outer_diameter=float(fields[3+offset])*.0254, thickness=float(fields[5+offset])*.0254,
            source=f'https://github.com/open-pulse/OpenPulse/blob/master/pulse/libraries/standard_cross_sections_{filename}.dat',
            basis='本地 OpenPulse 尺寸库，英寸列精确换算为 m；上游注明 2018 版，未宣称为现行最新版。'))
# Published Type L copper tube dimensions (inches); no inferred DN mapping.
for size, od, wall in [('1/2',.625,.040),('3/4',.875,.045),('1',1.125,.050),('1 1/4',1.375,.055),('1 1/2',1.625,.060),('2',2.125,.070)]:
    records.append(dict(id='copper_L_'+size.replace('/','_').replace(' ','_'), family='铜管', standard='ASTM B88 · 厂家尺寸表', nominal=size+' in', series='Type L',
        outer_diameter=od*.0254, thickness=wall*.0254, source='https://www.taylorwalraven.ca/copper-tubing-data-Type-L.php', basis='Taylor Walraven Type L 铜管尺寸表，英寸列换算；网页未注明标准年份。'))
# Published GF ecoFIT PE100 product sizes, do not infer pressure rating from SDR.
for od, wall in [(25,2.3),(32,3.0),(40,3.7),(50,4.6),(63,5.8),(75,6.8),(90,8.2),(110,10.0),(160,14.6),(200,18.2),(250,22.7),(280,25.4),(315,28.6),(355,32.2)]:
    records.append(dict(id=f'pe100_sdr11_{od}', family='塑料管', standard='GF ecoFIT PE100 · 产品尺寸', nominal=f'd {od} mm', series='SDR 11', outer_diameter=od/1000, thickness=wall/1000,
        source='https://www.gfps.com/content/dam/gfps/com/product-ranges/en/gfps-00004-product-range-marine-en.pdf', basis='GF Marine 产品尺寸表 p124，注明 DIN 8074/75；d 为公称外径，非钢管 DN。仅录尺寸，不自动设置材料或额定压力。'))
destination = root/'simplepulse/data/sections.json'
destination.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
print(f'{len(records)} section records')
