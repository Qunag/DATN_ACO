from pathlib import Path
from collections import Counter
import csv
import gzip
import json
import math
import xml.etree.ElementTree as ET

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from reportlab.graphics.shapes import Drawing, String
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics import renderSVG
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'report'
QA = OUT / 'qa'
QA.mkdir(parents=True, exist_ok=True)


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


groups = [
    ('B1', 'Không có sự cố', 'full', {51, 52, 53}),
    ('B2', 'Một tai nạn cố định', 'incident', {51, 52, 53}),
    ('B3', 'Ba tai nạn cố định', 'multi-incident/verification', {51}),
    ('B4', 'Tai nạn động và 13.169 xe', 'regional-incident/verification', {51}),
    ('B5', 'Tai nạn động và 8.779 xe', 'regional-incident-reduced/verification', {51}),
    ('B6', 'Phân tuyến giữa chuyến và 8.779 xe', 'runtime-check', {51}),
]
runtime_run = ROOT / 'runtime-check/20261121-210907-497192-s51-compare-incident'
fixed_sources = {
    'B5': [ROOT / 'regional-incident-reduced/verification' / name / 'summary.csv' for name in (
        '20261121-155937-585646-s51-original-incident', '20261121-155937-195375-s51-adaptive-incident')],
    'B6': [runtime_run / 'summary.csv'],
}
runtime_policies = ('original', 'equal', 'previous', 'queue', 'adaptive')
data = {}
checks = {}
for code, title, directory, seeds in groups:
    runs = {}
    policies = runtime_policies if code == 'B6' else ('original', 'adaptive')
    summaries = fixed_sources[code] if code in fixed_sources else sorted((ROOT / directory).glob('*/summary.csv'))
    for summary in summaries:
        for m in read_csv(summary):
            if m['policy'] not in policies or m['complete'] != 'True':
                continue
            key = (int(m['seed']), m['policy'])
            assert key not in runs, (code, key)
            folder = summary.parent / m['policy']
            decisions = read_csv(folder / 'decisions.csv')
            requirements = {r['vehicle']: (r['class'], r['origin'], r['destination']) for r in decisions}
            assert len(requirements) == len(decisions) == int(m['requested'])
            trips, times = {}, []
            with gzip.open(folder / 'tripinfo.xml.gz', 'rb') as f:
                for _, node in ET.iterparse(f, events=('end',)):
                    if node.tag != 'tripinfo':
                        continue
                    a = node.attrib
                    assert float(a['arrival']) >= 0 and float(a['depart']) >= 0 and not a['vaporized']
                    scheduled = round(float(a['depart']) - float(a['departDelay']), 2)
                    assert a['id'] not in trips
                    trips[a['id']] = (scheduled, a['vType'], a['speedFactor'])
                    times.append(float(a['arrival']) - scheduled)
                    node.clear()
            assert set(trips) == set(requirements)
            times.sort()
            total = sum(times)
            assert abs(total - float(m['total_s'])) < .01
            assert abs(total / len(times) - float(m['mean_s'])) < .00051
            assert times[math.ceil(.95 * len(times)) - 1] == float(m['p95_s'])
            for field in ('requested', 'considered', 'finished_in_sumo', 'arrived', 'loaded'):
                assert int(m[field]) == len(times)
            for field in ('unfinished', 'ended_by_teleport', 'removed_other', 'rejected', 'colliding_vehicle_events'):
                assert int(m[field]) == 0, (code, key, field)
            jumps = read_csv(folder / 'teleports.csv')
            jumped = {r['vehicle'] for r in jumps}
            assert len(jumps) == int(m['teleports'])
            assert len(jumped) == int(m['teleported_vehicles'])
            assert len(times) - len(jumped) == int(m['arrived_without_teleport'])
            events = read_csv(folder / 'incidents.csv') if (folder / 'incidents.csv').exists() else []
            plan = read_csv(folder / 'incident-plan.csv') if (folder / 'incident-plan.csv').exists() else []
            m.update(source=str(summary.relative_to(ROOT)), raw_count=len(times), raw_total_s=total)
            runs[key] = m
            checks[code, key] = (requirements, trips, events, plan)
    assert set(runs) == {(s, p) for s in seeds for p in policies}, code
    for seed in sorted(seeds):
        for policy in policies[1:]:
            assert checks[code, (seed, 'original')] == checks[code, (seed, policy)], (code, seed, policy)
    data[code] = runs

for policy in ('original', 'adaptive'):
    assert checks['B4', (51, policy)][2:] == checks['B5', (51, policy)][2:]
assert len(checks['B4', (51, 'original')][3]) == 13
for seed in (51, 52, 53):
    assert checks['B1', (seed, 'original')][:2] == checks['B2', (seed, 'original')][:2]
assert checks['B5', (51, 'original')] == checks['B6', (51, 'original')]
assert data['B5'][51, 'original']['total_s'] == data['B6'][51, 'original']['total_s']

runtime = {policy: data['B6'][51, policy] for policy in runtime_policies}
repeat_run = ROOT.parent / 'fleet/20261121-214603-961349-s51-adaptive-incident'
repeat_summary, = read_csv(repeat_run / 'summary.csv')
for field, value in runtime['adaptive'].items():
    if field not in ('source', 'raw_count', 'raw_total_s', 'demand_scale'):
        assert repeat_summary[field] == value, ('B6 repeat', field)
assert float(repeat_summary['demand_scale']) == float(runtime['adaptive']['demand_scale'])
for filename in ('decisions.csv', 'reroutes.csv', 'cycles.csv', 'incident-plan.csv', 'incidents.csv', 'teleports.csv'):
    assert (repeat_run / 'adaptive' / filename).read_bytes() == (runtime_run / 'adaptive' / filename).read_bytes(), filename
with gzip.open(repeat_run / 'adaptive/tripinfo.xml.gz', 'rb') as f:
    repeated_trips = {node.attrib['id']: node.attrib for node in ET.parse(f).getroot().findall('tripinfo')}
with gzip.open(runtime_run / 'adaptive/tripinfo.xml.gz', 'rb') as f:
    assert repeated_trips == {node.attrib['id']: node.attrib for node in ET.parse(f).getroot().findall('tripinfo')}
repeat_summary.update(source='../' + (repeat_run / 'summary.csv').relative_to(ROOT.parent).as_posix(),
                      raw_count=len(repeated_trips), raw_total_s=float(repeat_summary['total_s']),
                      counted_as_independent=False)
runtime_decisions = {row['vehicle']: row for row in read_csv(runtime_run / 'adaptive/decisions.csv')}
reviews = read_csv(runtime_run / 'adaptive/reroutes.csv')
reroutes = [row for row in reviews if row['action'] == 'rerouted']
assert len(reroutes) == int(runtime['adaptive']['rerouted_en_route'])
assert sum(row['action'] == 'rejected_by_sumo' for row in reviews) == int(runtime['adaptive']['rejected_en_route'])
for row in reroutes:
    current = json.loads(row['options'])[0]['edges']
    selected = row['route'].split()
    assert selected[:2] == current[:2] and selected[-1] == current[-1] == row['destination']

vehicle = 'Audinot_12_28'
departure = runtime_decisions[vehicle]
example, = [row for row in reroutes if row['vehicle'] == vehicle]
assert departure['action'] == 'kept' and departure['destination'] == example['destination']
example_options = json.loads(example['options'])
chosen = next(option for option in example_options if option['edges'] == example['route'].split())
first_difference = next(i for i, (old, new) in enumerate(zip(example_options[0]['edges'], chosen['edges'])) if old != new)


def pooled(code, policy):
    rows = [r for (_, p), r in data[code].items() if p == policy]
    count = sum(int(r['requested']) for r in rows)
    total = sum(r['raw_total_s'] for r in rows)
    return total / count / 60, total


def num(value, digits=2):
    return f'{value:,.{digits}f}'.replace(',', '_').replace('.', ',').replace('_', '.')


def gain(code, seed=None):
    if seed is None:
        a, b = (pooled(code, p)[1] for p in ('original', 'adaptive'))
    else:
        a, b = (float(data[code][seed, p]['total_s']) for p in ('original', 'adaptive'))
    return 100 * (1 - b / a)


manifest = {code: list(runs.values()) for code, runs in data.items()}
manifest['B6_repeat_check'] = [repeat_summary]
(QA / 'verified_results.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
print('PASS 23 complete runs; verified raw travel times, matched trips and incidents, and route updates in B6')
print('PASS B6 repeat at 21:46; identical trip records and all six decision, traffic and incident logs')
print('Routing gains', {code: round(gain(code), 4) for code in data})

# A standard grouped bar chart compares the two demand levels under one incident schedule.
pdfmetrics.registerFont(TTFont('Arial', r'C:\Windows\Fonts\arial.ttf'))
drawing = Drawing(550, 280)
chart = VerticalBarChart()
chart.x, chart.y, chart.width, chart.height = 65, 48, 440, 180
chart.data = [tuple(pooled(code, p)[0] for code in ('B5', 'B4')) for p in ('original', 'adaptive')]
chart.categoryAxis.categoryNames = ['8.779 xe', '13.169 xe']
chart.categoryAxis.labels.fontName = 'Arial'
chart.categoryAxis.labels.fontSize = 11
chart.valueAxis.valueMin, chart.valueAxis.valueMax, chart.valueAxis.valueStep = 0, 30, 5
chart.valueAxis.labels.fontName = 'Arial'
chart.valueAxis.labels.fontSize = 10
chart.valueAxis.visibleGrid = True
chart.valueAxis.gridStrokeColor = colors.HexColor('#dddddd')
chart.bars[0].fillColor = colors.HexColor('#707983')
chart.bars[1].fillColor = colors.HexColor('#1d5576')
chart.bars.strokeColor = None
chart.groupSpacing, chart.barSpacing = 30, 6
chart.barLabelFormat = lambda v: num(v)
chart.barLabels.fontName = 'Arial'
chart.barLabels.fontSize = 10
chart.barLabels.nudge = 6
drawing.add(chart)
drawing.add(String(65, 253, 'Thời gian trung bình mỗi xe theo mức nhu cầu', fontName='Arial', fontSize=13))
drawing.add(String(11, 130, 'Phút', fontName='Arial', fontSize=10))
drawing.add(String(110, 10, '■ Giữ tuyến gốc', fontName='Arial', fontSize=11, fillColor=colors.HexColor('#707983')))
drawing.add(String(315, 10, '■ Adaptive', fontName='Arial', fontSize=11, fillColor=colors.HexColor('#1d5576')))
renderSVG.drawToFile(drawing, str(QA / 'demand_comparison.svg'))

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
sec.top_margin, sec.bottom_margin = Cm(1.9), Cm(1.8)
sec.left_margin, sec.right_margin = Cm(2.3), Cm(2.0)
sec.footer_distance = Cm(.8)
for name, size in [('Normal', 12), ('Title', 23), ('Subtitle', 12), ('Heading 1', 16), ('Heading 2', 13), ('Caption', 10)]:
    style = doc.styles[name]
    style.font.name = 'Times New Roman'
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor(0, 0, 0)
    style._element.get_or_add_rPr().get_or_add_rFonts().set(qn('w:eastAsia'), 'Times New Roman')
    for fonts in style._element.xpath('.//w:rFonts'):
        for attr in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):
            fonts.attrib.pop(qn('w:' + attr), None)
    for border in style._element.xpath('.//w:pBdr'):
        border.getparent().remove(border)
    pf = style.paragraph_format
    pf.space_after = Pt(6)
    pf.line_spacing = 1.1
doc.styles['Normal'].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
doc.styles['Title'].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
doc.styles['Subtitle'].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
for name in ('Heading 1', 'Heading 2'):
    doc.styles[name].paragraph_format.space_before = Pt(9)
    doc.styles[name].paragraph_format.keep_with_next = True
code_style = doc.styles.add_style('Commands', 1)
code_style.font.name, code_style.font.size = 'Consolas', Pt(9)
code_style.paragraph_format.space_after = Pt(3)
code_style.paragraph_format.line_spacing = 1.0
footer = sec.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
footer.add_run('Trang ').font.size = Pt(10)
field = OxmlElement('w:fldSimple')
field.set(qn('w:instr'), 'PAGE')
footer._p.append(field)
doc.core_properties.title = 'Báo cáo thực nghiệm điều phối giao thông Bologna bằng ACO có xét giao thông'
doc.core_properties.subject = 'So sánh các mức nhu cầu và mô hình tai nạn trong SUMO'
doc.core_properties.author = ''


def p(text, style=None):
    return doc.add_paragraph(text, style)


def h(text, level=1):
    return doc.add_heading(text, level)


def page(title):
    doc.add_page_break()
    h(title)


def link(paragraph, label, target):
    if not target.startswith('https://'):
        assert (OUT / target).resolve().is_file(), target
    rel = paragraph.part.relate_to(target, RT.HYPERLINK, is_external=True)
    elem = OxmlElement('w:hyperlink')
    elem.set(qn('r:id'), rel)
    run = OxmlElement('w:r')
    props = OxmlElement('w:rPr')
    color = OxmlElement('w:color')
    color.set(qn('w:val'), '145578')
    props.append(color)
    run.append(props)
    text = OxmlElement('w:t')
    text.text = label
    run.append(text)
    elem.append(run)
    paragraph._p.append(elem)


def table(headers, rows, widths, font_size=10.5):
    tab = doc.add_table(rows=1, cols=len(headers))
    tab.alignment, tab.autofit = WD_TABLE_ALIGNMENT.CENTER, False
    for col, width in zip(tab.columns, widths):
        col.width = Cm(width)
    pr = tab._tbl.tblPr
    borders = OxmlElement('w:tblBorders')
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        border = OxmlElement('w:' + side)
        for key, value in [('val', 'single'), ('sz', '4'), ('color', 'D9D9D9')]:
            border.set(qn('w:' + key), value)
        borders.append(border)
    pr.append(borders)
    for index, record in enumerate([headers, *rows]):
        row = tab.rows[0] if index == 0 else tab.add_row()
        rowpr = row._tr.get_or_add_trPr()
        rowpr.append(OxmlElement('w:cantSplit'))
        if index == 0:
            rowpr.append(OxmlElement('w:tblHeader'))
        for j, (cell, value) in enumerate(zip(row.cells, record)):
            cell.width = Cm(widths[j])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tcpr = cell._tc.get_or_add_tcPr()
            shade = OxmlElement('w:shd')
            shade.set(qn('w:fill'), 'DCE6EE' if index == 0 else ('F5F7F9' if index % 2 == 0 else 'FFFFFF'))
            tcpr.append(shade)
            margins = OxmlElement('w:tcMar')
            for side in ('top', 'left', 'bottom', 'right'):
                margin = OxmlElement('w:' + side)
                margin.set(qn('w:w'), '75')
                margin.set(qn('w:type'), 'dxa')
                margins.append(margin)
            tcpr.append(margins)
            para = cell.paragraphs[0]
            para.alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
            para.paragraph_format.space_before = Pt(1)
            para.paragraph_format.space_after = Pt(1)
            para.paragraph_format.line_spacing = 1.0
            run = para.add_run(str(value))
            run.font.size, run.bold = Pt(font_size), index == 0
    p('') .paragraph_format.space_after = Pt(0)
    return tab


p('BÁO CÁO THỰC NGHIỆM\nĐIỀU PHỐI GIAO THÔNG BOLOGNA\nBẰNG ACO CÓ XÉT GIAO THÔNG', 'Title')
p('Mô phỏng SUMO với nhu cầu gốc và nhu cầu tăng cùng các kịch bản tai nạn', 'Subtitle')
p('Cập nhật ngày 21 tháng 11 năm 2026 gồm lượt kiểm tra lặp lúc 21 giờ 46')
p(f'Ở phép thử B6 trên 8.779 chuyến, adaptive có xét lại xe đang chạy giảm {num(gain("B6"))}% tổng thời gian so với giữ tuyến gốc và thực hiện {runtime["adaptive"]["rerouted_en_route"]} lần đổi tuyến giữa chuyến. Số xe bị SUMO dịch chuyển tăng từ 1 lên 2. Báo cáo trình bày lượt đối chứng năm chính sách này cùng 18 lượt thuộc 9 cặp thực nghiệm trước trên mạng Bologna Andrea Costa.')
h('1 Mục tiêu và phạm vi')
p('Mục tiêu của đồ án là giảm tổng thời gian từ giờ xuất phát theo lịch đến khi kết thúc chuyến của toàn bộ phương tiện. Khi nhiều xe cùng chọn một tuyến đang nhanh, tải mới có thể làm tuyến đó chậm đi. Hệ thống cần dùng tình trạng giao thông và xác suất phân tuyến để hạn chế hiện tượng dồn xe vào một đường.')
p('Phạm vi thực nghiệm gồm mạng đường, luồng xe, xe buýt, điểm dừng và đèn tín hiệu của cấu hình Bologna có sẵn. Tai nạn được mô phỏng bằng giảm giới hạn tốc độ trên một đoạn đường. Các lượt đối chứng so sánh giữ tuyến gốc của SUMO với adaptive của dự án.')
table(['Mã', 'Nhu cầu mỗi lượt', 'Điều kiện', 'Hạt giống'], [
    ['B1', '8.779 xe', 'Không có sự cố', '51 52 53'],
    ['B2', '8.779 xe', 'Một tai nạn cố định', '51 52 53'],
    ['B3', '13.169 xe', 'Ba tai nạn cố định đồng thời', '51'],
    ['B4', '13.169 xe', 'Tai nạn động trong vùng', '51'],
    ['B5', '8.779 xe', 'Cùng lịch tai nạn động với B4', '51'],
    ['B6', '8.779 xe', 'Cùng lịch với B5, xét lại tuyến giữa chuyến', '51'],
], [1.2, 3, 8, 2.5])
p('B1 đến B5 dùng bản adaptive chỉ quyết định khi xe xuất phát. B6 dùng bản cập nhật gợi ý đa tuyến và xét lại xe đang chạy. Cả hai phiên bản được đánh giá theo tổng thời gian, thời gian của các chuyến chậm và số xe bị SUMO dịch chuyển.')

page('2 Cơ chế gợi ý và gán tuyến')
p('Mô phỏng dùng Eclipse SUMO 1.27.1. Qua TraCI, bộ điều phối đọc tốc độ và số xe đang chờ, sau đó gán tuyến thay thế cho từng mã xe [5]. Điểm đến, loại xe và các điểm dừng bắt buộc được giữ theo hành trình đã yêu cầu.')
p('Dijkstra dựng đường vòng qua các lượt rẽ hợp lệ. ACO dùng bốn kiến và ba vòng lặp để tìm tuyến trong tối đa ba hành lang. Pheromone hướng dẫn kiến tìm đường. Xác suất gợi ý cho phương tiện được tính riêng từ thời gian di chuyển dự kiến của các tuyến [1].')
p('Ước tính thời gian gồm thời gian chạy thông thoáng, thời gian chờ lượt rẽ và độ trễ. Mô hình lấy giá trị lớn hơn giữa độ trễ quan sát và phần tải vượt năng lực dự kiến. Khi một xe được xét, phần tải dự kiến cũ của xe được thay bằng tải trên tuyến còn lại. Xe được xét tiếp theo dùng ngay trọng số đã cập nhật.')
table(['Thành phần', 'Thiết lập trong B6'], [
    ['Lấy mẫu giao thông', 'Tối đa một lần mỗi 30 giây'],
    ['Làm trơn độ trễ', 'Hằng số thời gian 60 giây'],
    ['Dự báo tải theo mã xe', 'Cửa sổ 120 giây cho các lượt rẽ sắp tới'],
    ['Giới hạn đường vòng', 'Thời gian thông thoáng tối đa bằng 130% tuyến đang xét cộng 15 giây'],
    ['Lúc xe xuất phát', 'Gợi ý giữa tuyến đang xét và tối đa ba tuyến thay thế'],
    ['Khi xe đang chạy', 'Xét lại mỗi 60 giây. Đường vòng phải tiết kiệm ít nhất 15 giây và 10% thời gian dự kiến còn lại'],
], [5.2, 9.5])
p('Gợi ý dùng softmax với tham số 30 giây, trộn 0,1% xác suất đều để các tuyến hợp lệ vẫn có cơ hội được chọn. Gọi G là số giây tiết kiệm của tuyến thay thế tốt nhất sau khi trừ ngưỡng lớn hơn giữa 15 giây và 10%. Xác suất áp dụng gợi ý là giá trị lớn hơn giữa 1% và 0,85 × G / (G + 30), với G tối thiểu bằng 0. Xe giữ tuyến hiện tại nếu không áp dụng gợi ý.')
p('Khi xét lại, hệ thống giữ lượt rẽ sắp tới và bỏ qua xe đang trong nút giao hoặc có lịch trình, điểm qua hay điểm dừng bắt buộc. B1 đến B5 dùng một tuyến thay thế và xác suất có thể bằng 0 tại lúc xuất phát. Các tham số trong cả hai phiên bản cần được hiệu chỉnh theo dữ liệu thực tế.')

page('3 Thiết lập các kịch bản tai nạn')
p('B1 dùng nhu cầu gốc 8.779 xe và không thêm sự cố. B2 giữ nhu cầu này, hạ tốc độ còn 20% từ giây 900 đến trước giây 1.800 trên một đoạn chọn ngẫu nhiên. Với hạt giống 51, 52 và 53, các đoạn tương ứng là 200, 38 và 44. B3 dùng hệ số nhu cầu 1,5, tạo 13.169 xe cùng ba đoạn 200, 33 và 135 bị giảm tốc trong cùng khoảng thời gian.')
p('B4, B5 và B6 dùng cùng lịch động trong vùng chữ nhật 300 200 1500 1150 theo tọa độ SUMO địa phương, đơn vị mét. Vùng có 65 đoạn đủ điều kiện. Đoạn được chọn dài ít nhất 50 m, cho phép ô tô con, có đường vào và ra, toàn bộ đường hình học nằm trong vùng. Hệ thống thử tạo sự cố cách nhau 120–300 giây, từ giây 900 đến trước 3.600, tối đa năm sự cố đồng thời.')
table(['Mức độ', 'Tốc độ còn lại', 'Thời gian', 'Trọng số lấy mẫu'], [
    ['Nhẹ', '70%', '5 phút', '4'], ['Vừa', '40%', '10 phút', '3'],
    ['Nặng', '20%', '20 phút', '2'], ['Rất nặng', '10%', '30 phút', '1'],
], [3.5, 3.7, 3.7, 3.8])
p('Lịch được tạo trước khi chạy, độc lập với quyết định điều phối. Một đoạn đang có sự cố sẽ tạm bị loại khỏi danh sách chọn. Sau phục hồi, đoạn đó có thể được chọn lại. Tai nạn trong mô hình tác động lên toàn bộ các làn của đoạn một chiều bằng lệnh setMaxSpeed [2]. Đây là giả định giảm tốc, chưa mô phỏng va chạm vật lý, xe cứu hộ hoặc đóng từng làn.')
plan = checks['B4', (51, 'original')][3]
level_names = {'light': 'Nhẹ', 'moderate': 'Vừa', 'severe': 'Nặng', 'critical': 'Rất nặng'}
table(['Sự cố', 'Đoạn', 'Mức độ', 'Bắt đầu phút', 'Phục hồi phút'], [
    [r['id'].split('-')[-1], r['edge'], level_names[r['severity']], num(float(r['start_s']) / 60), num(float(r['end_s']) / 60)] for r in plan
], [1.7, 2.7, 3.1, 3.9, 3.3], font_size=10)
p('Có 13 sự cố gồm sáu nhẹ, ba vừa, ba nặng và một rất nặng. Sự cố cuối phục hồi ở phút 79. Giới hạn năm điểm là số đang hoạt động đồng thời, không phải tổng số sự cố của cả lượt.')

page('4 Kết quả tổng hợp')
p('Bảng so sánh các lượt hoàn tất. B1 và B2 gộp 26.337 chuyến của ba hạt giống cho mỗi chính sách. B3 đến B6 dùng hạt giống 51. Mức cải thiện là 100 × (tổng thời gian gốc − tổng thời gian adaptive) / tổng thời gian gốc. Giá trị âm biểu thị adaptive chậm hơn.')
overview = []
for code, title, directory, seeds in groups:
    jumps = [sum(int(m['teleported_vehicles']) for (_, pol), m in data[code].items() if pol == policy) for policy in ('original', 'adaptive')]
    overview.append([code, num(pooled(code, 'original')[0]), num(pooled(code, 'adaptive')[0]), num(gain(code)) + '%', f'{jumps[0]} / {jumps[1]}'])
table(['Mã', 'Gốc phút mỗi xe', 'Adaptive phút mỗi xe', 'Cải thiện', 'Xe dịch chuyển gốc và adaptive'], overview, [1.2, 3.2, 3.5, 2.5, 4.3])
p(f'B1 và B2 cải thiện thời gian, với tất cả xe tự về đích. Ở mức 13.169 xe, tổng thời gian tăng 2,21% trong B3 và 9,41% trong B4. Ở mức 8.779 xe với lịch động, adaptive chỉ xét lúc xuất phát cải thiện 9,12% trong B5. Bản xét lại giữa chuyến cải thiện {num(gain("B6"))}% trong B6.')
image_path = QA / 'demand_comparison.png'
if image_path.exists():
    para = p('')
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run()
    picture = run.add_picture(str(image_path), width=Cm(15.5))
    picture._inline.docPr.set('descr', 'Thời gian trung bình với cùng lịch tai nạn động. Với 8.779 xe, giữ tuyến gốc 7,73 phút và adaptive 7,02 phút. Với 13.169 xe, giữ tuyến gốc 23,46 phút và adaptive 25,67 phút.')
    p('Hình 1 Hai mức nhu cầu trong B4 và B5 với bản chỉ xét lúc xuất phát', 'Caption')
p('Giảm từ 13.169 xuống 8.779 xe tương đương khoảng 33,3% số xe. Thời gian giảm giữa hai mức nhu cầu phản ánh việc giảm tải. Lợi ích của điều phối được xác định bằng cách so sánh hai chính sách tại cùng số xe. Không thể quy toàn bộ mức giảm giữa hai nhu cầu cho thuật toán.')

page('5 Chỉ số và số liệu chi tiết')
p('Thời gian một chuyến T được tính từ giờ xuất phát yêu cầu đến lúc tới đích bằng các trường của TripInfo [3]. T = arrival − depart + departDelay. Cách tính này bao gồm cả thời gian chờ để được đưa vào mạng. Tổng thời gian là tổng T của các xe; trung bình là tổng chia số chuyến. Trong báo cáo, P95 là giá trị tại vị trí làm tròn lên của 95% số chuyến sau khi sắp xếp tăng dần.')
details = []
for code, title, directory, seeds in groups[:-1]:
    for seed in sorted(seeds):
        o, a = (data[code][seed, policy] for policy in ('original', 'adaptive'))
        details.append([f'{code}  seed {seed}', num(float(o['mean_s']) / 60), num(float(a['mean_s']) / 60), num(float(o['p95_s']) / 60), num(float(a['p95_s']) / 60), f"{o['teleported_vehicles']} / {a['teleported_vehicles']}", a['rerouted']])
table(['Nhóm và seed', 'TB gốc', 'TB adaptive', 'P95 gốc', 'P95 adaptive', 'Xe dịch chuyển gốc và adaptive', 'Đổi tuyến lúc xuất phát'], details, [3.0, 1.65, 2.0, 1.65, 2.0, 2.9, 2.0], font_size=9.8)
p('Bốn cột thời gian trong bảng B1 đến B5 dùng phút. P95 được tính riêng cho từng lượt từ dữ liệu chuyến gốc. Cột cuối đếm số lần adaptive gán tuyến mới thành công lúc xuất phát. B6 được trình bày trong mục kế tiếp.')
p('Cả 23 lượt kết thúc đủ số chuyến yêu cầu. Số chuyến chưa kết thúc, số lần SUMO từ chối tuyến và chỉ số xe va chạm đều bằng 0. Các chỉ số này mô tả hành vi trong mô phỏng.')
h('Cách đọc các lần dịch chuyển xe', 2)
p('Teleport là cơ chế SUMO đưa xe ra khỏi dòng giao thông rồi tìm cách đưa trở lại tuyến, chẳng hạn khi xe đứng chờ quá lâu [4]. Một xe có thể bị dịch chuyển nhiều lần. Vì vậy cần phân biệt số xe bị ảnh hưởng với số sự kiện. B4 adaptive có 66 xe bị ảnh hưởng và 69 sự kiện, so với 8 xe và 8 sự kiện của tuyến gốc.')
p('Thời gian báo cáo vẫn bao gồm các chuyến từng bị dịch chuyển. Việc complete=True chỉ xác nhận nhu cầu đã kết thúc trong SUMO. Ở các lượt có teleport, kết quả cần được đọc cùng số xe bị ảnh hưởng. Khi tải cao, một số xe buýt của B4 adaptive còn được SUMO bỏ qua điểm dừng sau dịch chuyển, nên chưa thể kết luận chất lượng phục vụ vận tải công cộng được bảo đảm.')

page('6 Kiểm chứng phân tuyến giữa chuyến')
p('Trong B6, cả năm chính sách dùng đúng cùng 8.779 hành trình, hạt giống 51 và nhật ký 13 sự cố. Equal chia xác suất bằng nhau giữa hai tuyến. Previous tính thêm tải của các xe sắp đến. Queue ước tính thời gian giải tỏa hàng chờ tại các lối vào đèn.')
table(['Chính sách', 'Tổng giây', 'TB giây', 'P95 giây', 'Xe dịch chuyển', 'Đổi giữa chuyến'], [
    [policy, num(float(r['total_s']), 0), num(float(r['mean_s'])), num(float(r['p95_s']), 0),
     r['teleported_vehicles'], r['rerouted_en_route']] for policy, r in runtime.items()
], [2.65, 3.2, 2.15, 2.15, 2.2, 2.35])
adaptive = runtime['adaptive']
p(f'Adaptive giảm {num(gain("B6"))}% tổng thời gian so với giữ tuyến gốc và đưa P95 từ 1.873 xuống 1.795 giây. SUMO chấp nhận {adaptive["rerouted"]} lần đổi tuyến lúc xuất phát và {len(reroutes)} lần giữa chuyến trên {len({row["vehicle"] for row in reroutes})} xe. Số xe về đích mà không bị dịch chuyển là 8.777, so với 8.778 khi giữ tuyến gốc.')
h('Ví dụ điều phối một xe', 2)
p(f'Xe {vehicle} giữ tuyến khi được xét lúc xuất phát ở giây {num(float(departure["time_s"]), 0)}. Ở giây {num(float(example["time_s"]), 0)}, xe đang ở đoạn {example["edge"]}. TraCI giữ lượt rẽ kế tiếp vào đoạn {chosen["edges"][1]} và đích {example["destination"]}. Sau đoạn {chosen["edges"][first_difference - 1]}, tuyến mới đi vào {chosen["edges"][first_difference]} thay cho {example_options[0]["edges"][first_difference]}.')
p(f'Tại thời điểm chọn, hệ thống dự báo {num(example_options[0]["estimated_s"])} giây cho tuyến đang đi và {num(chosen["estimated_s"])} giây cho tuyến mới. Tuyến được áp dụng có xác suất gợi ý {num(100 * chosen["recommendation_probability"])}% và xác suất gán {num(100 * chosen["probability"])}% sau khi tính mức chấp nhận gợi ý.')
legacy_adaptive = data['B5'][51, 'adaptive']
extra_time = 100 * (float(adaptive['total_s']) / float(legacy_adaptive['total_s']) - 1)
p(f'Trên cùng kịch bản, bản B6 có tổng thời gian cao hơn {num(extra_time)}% so với bản B5 chỉ xét lúc xuất phát. B6 xác nhận khả năng đổi tuyến khi xe đang lưu thông. Cần phép thử riêng để đo tác động của tính năng này vì B6 đồng thời thay đổi tập tuyến, xác suất gán và dự báo tải.')
h('Kiểm tra chạy lặp cùng cấu hình', 2)
p('Lượt adaptive bắt đầu lúc 21 giờ 46 ngày 21 tháng 11 cho kết quả trùng B6 trên cả 8.779 bản ghi TripInfo và sáu nhật ký quyết định, xét lại tuyến, giao thông, lịch sự cố, diễn biến sự cố và dịch chuyển. Tổng thời gian vẫn là 3.803.488 giây, với 304 lần đổi tuyến giữa chuyến. Đây là kiểm tra tái lập cùng seed 51, không làm tăng số mẫu độc lập hoặc chứng minh hiệu quả trên các seed khác.')

page('7 Nhận định và hướng phát triển')
h('Những kết luận được số liệu hỗ trợ', 2)
p('Ở nhu cầu gốc 8.779 xe, adaptive cải thiện thời gian so với giữ tuyến gốc trong các nhóm đã thử. Cả hai cấu hình 13.169 xe đều cho bản chỉ xét lúc xuất phát chậm hơn. Lượt B6 kiểm chứng cách gán tuyến giữa chuyến ở mức nhu cầu gốc. Khả năng chịu tải của bản cập nhật vẫn cần được đo ở mức 13.169 xe.')
p('Một giả thuyết cần kiểm tra là đường vòng và nút giao thay thế thiếu khả năng tiếp nhận khi tải tăng. Có thể kiểm tra nhóm xe bị chậm bằng số xe qua nút, độ dài hàng đợi và thời điểm các xe được phân vào tuyến. Kết quả tổng hợp cho biết mức chênh lệch thời gian giữa chính sách.')
h('Giới hạn của thí nghiệm', 2)
p('B3 đến B6 chỉ dùng hạt giống 51. Mức giảm tốc và thời gian phục hồi là giả thiết thí nghiệm. Sự cố được mô hình hóa theo từng đoạn đường. Kết quả phản ánh nhu cầu và hành vi phương tiện trong SUMO. Bộ điều phối này đã được kiểm chứng qua TraCI và chưa kết nối điều khiển từ Flutter.')
p('Chưa có cặp 13.169 xe không sự cố trong bộ kết quả này để tách riêng tác động của tai nạn khi tải cao. B3 và B4 khác cả vị trí, thời gian và mức độ sự cố nên chưa thể dùng chênh lệch của chúng làm phép đo riêng cho ưu thế của mô hình động. Chưa có phép thử tách ACO khỏi Dijkstra và xác suất điều phối.')
h('Các bước đề xuất tiếp theo', 2)
p('Trước hết, lặp B6 với nhiều hạt giống và cả hai mức nhu cầu. Bổ sung lượt 13.169 xe không sự cố để có đối chứng khi tải cao. Tách hạt giống lịch sự cố và hạt giống tạo nhu cầu khi cần đo độ nhạy với từng yếu tố.')
p('Để đo riêng tác động của xét lại giữa chuyến, chạy hai lượt với cùng cách tìm và phân tuyến lúc xuất phát, rồi bật xét lại ở một lượt. Dùng decisions.csv, reroutes.csv và cycles.csv để đối chiếu thời điểm đổi tuyến với hàng đợi tại các nút tiếp nhận.')
p('Cuối cùng, làm phép thử tách thành phần giữa giữ tuyến, Dijkstra theo giao thông và Dijkstra kết hợp ACO, đồng thời đo thời gian tính toán. Để tiến gần ứng dụng thực, cần kiểm chứng dữ liệu tốc độ thực, độ trễ quan sát và tỷ lệ tài xế làm theo gợi ý. Các bước này là đề xuất nghiên cứu, chưa có kết quả trong báo cáo.')

page('8 Cách tái lập và quan sát trong SUMO GUI')
p('Các lệnh PowerShell dưới đây dùng mã nguồn hiện tại để chạy lại B6 và quan sát xe mẫu. Cần cài SUMO, Python và thiết lập SUMO_HOME.')
commands = '''Set-Location "D:\\study\\DATN\\traffic-simulation"
$cfg = "scenarios/sumo-scenarios/bologna/acosta/run.sumocfg"
$common = @("-B", "-m", "scripts.osm.osm_runner",
    "--mode", "fleet", "--cfg", $cfg, "--seed", "51", "--reroute", "60")
$dynamic = @("--incident-dynamic", "--incident-area",
    "300", "200", "1500", "1150", "--incident-count", "5")

python @common @dynamic --nogui --policy compare `
    --demand-scale 1 --output-dir output/bologna/runtime-check

python @common @dynamic --policy adaptive --demand-scale 1 `
    --gui-delay 5 --pause-at 899 `
    --output-dir output/bologna/runtime-check-gui'''
for line in commands.splitlines():
    p(line, 'Commands')
(QA / 'reproduce.ps1').write_text(commands, encoding='utf-8-sig')
p('Lệnh đầu chạy đủ năm chính sách. Khi kết thúc, lấy đường dẫn tại dòng Fleet output và mở summary.csv để so original với adaptive. Khóa seed, tệp cấu hình, lịch sự cố và nhu cầu khi lặp lại đối chứng.')
p(f'Với lệnh GUI, mô phỏng dừng ở giây 899. Tìm xe {vehicle} theo mã rồi chạy tiếp qua giây 900. Xe vừa đổi tuyến có màu xanh ngọc. Dùng decisions.csv để xem quyết định lúc xuất phát và reroutes.csv để xem lượt xét lại giữa chuyến.')
h('Cấu hình các thực nghiệm trước', 2)
p('Kết quả B1 đến B5 dùng bản điều phối chỉ xét lúc xuất phát. Để tái lập các số liệu đó, cần dùng phiên bản điều phối tương ứng với các thiết lập dưới đây.')
table(['Nhóm', 'Thiết lập trên cấu hình Bologna'], [
    ['B1', 'Không thêm $dynamic, demand-scale 1, chạy seed 51 52 53'],
    ['B2', 'Không thêm $dynamic, dùng --incident, demand-scale 1, seed 51 52 53'],
    ['B3', 'Không thêm $dynamic, dùng --incident --incident-count 3, demand-scale 1.5, seed 51'],
    ['B4', 'Thêm $dynamic, demand-scale 1.5, seed 51'],
    ['B5', 'Thêm $dynamic, demand-scale 1, seed 51'],
], [1.5, 13.2])
p('Để đối chứng toàn bộ nhu cầu, để SUMO chạy đến khi hết xe. Lượt dừng ở 120 giây chỉ dùng để kiểm tra khả năng khởi chạy.')

page('9 Nguồn dữ liệu và tài liệu tham khảo')
p('Các nguồn dưới đây trỏ đến bảng tổng hợp gốc. Thư mục chính sách cạnh mỗi bảng chứa nhật ký chuyến, phân tuyến, hàng đợi và sự cố. Các lượt GUI trùng kết quả được loại khỏi phép gộp để tránh đếm lại cùng một thí nghiệm.')
for code, title, directory, seeds in groups:
    para = p(f'{code}  {title}. ')
    unique = {}
    for (seed, policy), m in data[code].items():
        unique.setdefault((seed, m['source']), []).append(policy)
    for n, ((seed, source), policies) in enumerate(sorted(unique.items())):
        if n:
            para.add_run('  |  ')
        name = 'năm chính sách' if code == 'B6' else 'hai chính sách' if len(policies) == 2 else policies[0]
        link(para, f'Seed {seed} {name}', '../' + source.replace('\\', '/'))
para = p('Kiểm tra lặp B6 lúc 21 giờ 46 cùng seed 51 không gộp thêm vào kết quả. ')
link(para, 'Bảng tổng hợp lượt chạy lặp', '../' + repeat_summary['source'])
para = p('Nhật ký B6. ')
for label, filename in [('Quyết định xuất phát', 'decisions.csv'), ('Xét lại giữa chuyến', 'reroutes.csv')]:
    link(para, label, '../' + (runtime_run / 'adaptive' / filename).relative_to(ROOT).as_posix())
    if filename == 'decisions.csv':
        para.add_run('  |  ')
p('Tổng thời gian, trung bình và P95 của 23 lượt được tính lại từ TripInfo. Đối chứng kiểm tra mã xe, điểm đi và đến, giờ xuất phát, loại xe và hệ số tốc độ. Lịch và nhật ký sự cố khớp trong mỗi nhóm đối chứng. B4, B5 và B6 dùng cùng lịch động.')
h('Tài liệu phương pháp và mô phỏng', 2)
references = [
    ('[1] Dorigo M Di Caro G và Gambardella L M 1999 Ant Colony Optimization A New Meta Heuristic', 'https://www.cs.yale.edu/homes/lans/readings/routing/dorigo-ants-1999.pdf'),
    ('[2] Eclipse SUMO Change Lane State', 'https://sumo.dlr.de/docs/TraCI/Change_Lane_State.html'),
    ('[3] Eclipse SUMO TripInfo Output', 'https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html'),
    ('[4] Eclipse SUMO Why Vehicles are teleporting', 'https://sumo.dlr.de/docs/Simulation/Why_Vehicles_are_teleporting.html'),
    ('[5] Eclipse SUMO Change Vehicle State', 'https://sumo.dlr.de/docs/TraCI/Change_Vehicle_State.html'),
]
for label, url in references:
    para = p('')
    link(para, label, url)
p('Tài liệu SUMO được truy cập ngày 21 tháng 11 năm 2026. Định nghĩa P95 và cách gộp các lượt trong báo cáo được nêu tại phần chỉ số; các trường depart, departDelay và arrival lấy từ TripInfo.')
h('Các phần mã nguồn liên quan', 2)
for label, target in [('Điểm vào lệnh osm_runner.py', '../../../scripts/osm/osm_runner.py'), ('Điều phối và tổng hợp fleet.py', '../../../scripts/osm/fleet.py'), ('Mô hình sự cố incidents.py', '../../../scripts/osm/incidents.py'), ('Lõi ACO osm_graph.py', '../../../scripts/core/osm_graph.py')]:
    para = p('')
    link(para, label, target)

output = OUT / 'bao-cao-thuc-nghiem-bologna.docx'
doc.save(output)
print('Saved', output)
