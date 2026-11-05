"""Populate slide 3 from verified generation matches, leaving three empty case panels."""

from collections import defaultdict
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import unicodedata
from zipfile import ZipFile
import xml.etree.ElementTree as ET

from cryoxplorer.datasets.schema import normalize_formula

HERE = Path(__file__).resolve().parent
SOURCE = HERE / '随机结构搜索结构总结_补充结构获取与复杂度_统一字体.pptx'
OUTPUT = HERE / '随机结构搜索结构总结_统一字体_补充第3页Generation结果.pptx'
DATA = HERE.parent / 'matching/20261103-104209-L1-L3-L5-L8-both'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
NS = {'a': A, 'p': P}
EMU = 914400
for prefix, uri in [('a', A), ('p', P), ('r', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships')]:
    ET.register_namespace(prefix, uri)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def node(parent, namespace, tag, **attrs):
    return ET.SubElement(parent, f'{{{namespace}}}{tag}', {k: str(v) for k, v in attrs.items()})


def add_text(body, text, font, color, bold=False, align='l'):
    for line in text.split('\n'):
        paragraph = node(body, A, 'p')
        props = node(paragraph, A, 'pPr', algn=align)
        node(node(props, A, 'lnSpc'), A, 'spcPts', val=round(font * 130))
        node(node(props, A, 'spcAft'), A, 'spcPts', val=0)
        run = node(paragraph, A, 'r')
        rp = node(run, A, 'rPr', lang='zh-CN', sz=round(font * 100), b=int(bold))
        node(node(rp, A, 'solidFill'), A, 'srgbClr', val=color)
        for kind, family in [('latin', 'Times New Roman'), ('ea', '微软雅黑'), ('cs', 'Times New Roman')]:
            node(rp, A, kind, typeface=family)
        node(run, A, 't').text = line
        node(paragraph, A, 'endParaRPr', lang='zh-CN', sz=round(font * 100))


def generation_results():
    summary = read_csv(DATA / 'summary.csv')
    rows, hashes = [], {}
    for level in ['L1', 'L3', 'L5', 'L8']:
        main = DATA / level / 'matches.csv'
        grouped = defaultdict(list)
        for row in read_csv(main):
            if row['stage'] == 'generation':
                grouped[row['formula']].append(row)
        expected = [row for row in summary if row['level'] == level and row['stage'] == 'generation']
        assert len(expected) == 1, f'Missing/duplicate generation summary: {level}'
        item = expected[0]
        inputs = read_csv(DATA / 'inputs' / f'{level}.csv')
        formulas = [normalize_formula(row['formula']) for row in inputs]
        assert len(formulas) == len(set(formulas)) and set(grouped) == set(formulas)
        for formula, candidates in grouped.items():
            assert len({row['candidate_id'] for row in candidates}) == len(candidates), formula
            assert all(row['is_match'] in {'True', 'False'} and row['evaluation'] == 'evaluated'
                       for row in candidates), f'Unknown generation data: {level}/{formula}'
        successes = sum(any(row['is_match'] == 'True' for row in group) for group in grouped.values())
        matches = sum(row['is_match'] == 'True' for group in grouped.values() for row in group)
        total = len(formulas)
        candidates = sum(len(group) for group in grouped.values())
        assert (total, successes, candidates, matches) == tuple(int(item[key]) for key in
               ['formula_total', 'success', 'evaluated_count', 'match_count'])
        assert int(item['unknown']) == 0 and int(item['error_count']) == 0
        assert abs(100 * successes / total - float(item['success_pct'])) < .0001
        rows.append({'level': level, 'stage': 'generation', 'formula_total': total,
                     'successful_formulas': successes, 'formula_match_rate_pct': 100 * successes / total,
                     'unknown_formulas': 0, 'evaluated_candidates': candidates, 'matched_candidates': matches})
        hashes[str(main)] = digest(main)
        hashes[str(DATA / 'inputs' / f'{level}.csv')] = digest(DATA / 'inputs' / f'{level}.csv')
    hashes[str(DATA / 'summary.csv')] = digest(DATA / 'summary.csv')
    return rows, hashes


def main():
    results, data_hashes = generation_results()
    source_hash = digest(SOURCE)
    matched = sum(row['successful_formulas'] for row in results)
    total = sum(row['formula_total'] for row in results)
    with ZipFile(SOURCE) as source:
        old = ET.fromstring(source.read('ppt/slides/slide3.xml'))
        size = ET.fromstring(source.read('ppt/presentation.xml')).find('p:sldSz', NS)
        width, height = int(size.get('cx')) / EMU, int(size.get('cy')) / EMU
        slide = ET.Element(f'{{{P}}}sld')
        tree = node(node(slide, P, 'cSld'), P, 'spTree')
        tree.extend(deepcopy(element) for element in list(old.find('p:cSld/p:spTree', NS))[:2])
        serial = 1
        text_boxes = []

        def shape(name, x, y, w, h, *, fill=None, border=None, text=None, font=14,
                  color='334155', bold=False, align='l', rounded=False, dashed=False):
            nonlocal serial
            serial += 1
            sp = node(tree, P, 'sp')
            nv = node(sp, P, 'nvSpPr')
            node(nv, P, 'cNvPr', id=serial, name=name)
            node(nv, P, 'cNvSpPr', **({'txBox': '1'} if text is not None else {}))
            node(nv, P, 'nvPr')
            props = node(sp, P, 'spPr')
            xf = node(props, A, 'xfrm')
            node(xf, A, 'off', x=round(x * EMU), y=round(y * EMU))
            node(xf, A, 'ext', cx=round(w * EMU), cy=round(h * EMU))
            node(node(props, A, 'prstGeom', prst='roundRect' if rounded else 'rect'), A, 'avLst')
            if fill:
                node(node(props, A, 'solidFill'), A, 'srgbClr', val=fill)
            else:
                node(props, A, 'noFill')
            ln = node(props, A, 'ln', w=9525)
            if border:
                node(node(ln, A, 'solidFill'), A, 'srgbClr', val=border)
            else:
                node(ln, A, 'noFill')
            if dashed:
                node(ln, A, 'prstDash', val='dash')
            if text is not None:
                body = node(sp, P, 'txBody')
                node(node(body, A, 'bodyPr', wrap='square', anchor='t', lIns=0, rIns=0, tIns=0, bIns=0),
                     A, 'noAutofit')
                node(body, A, 'lstStyle')
                add_text(body, text, font, color, bold, align)
                for line in text.split('\n'):
                    units = sum(1 if unicodedata.east_asian_width(c) in 'WF' else .3 if c.isspace()
                                else .65 for c in line)
                    assert units * font <= w * 72, (name, line, 'width')
                assert len(text.split('\n')) * font * 1.3 <= h * 72, (name, 'height')
                text_boxes.append(name)
            assert 0 <= x and 0 <= y and x + w <= width + .001 and y + h <= height + .001, name

        shape('Background', 0, 0, width, height, fill='F8FAFC')
        shape('Title', .55, .38, 9.60, .53, text='Structure Generation Results', font=26,
              bold=True, color='1E293B')
        shape('Stage badge', 10.53, .48, 2.23, .28, text='GENERATION ONLY', font=12.5,
              bold=True, align='r', color='2563EB')
        shape('Subtitle', .55, 1.00, 12.20, .35, text='未经弛豫的初始结构，已能直接匹配部分 MP 参考结构',
              font=16, color='475569')
        shape('Results card', .55, 1.57, 5.72, 4.94, fill='FFFFFF', border='CBD5E1', rounded=True)
        shape('Cases card', 6.52, 1.57, 6.26, 4.94, fill='FFFFFF', border='CBD5E1', rounded=True)
        shape('Results heading', .80, 1.80, 5.20, .36, text='四级匹配结果（formula 级）', font=17,
              bold=True, color='2563EB')
        shape('Cases heading', 6.78, 1.80, 5.73, .36, text='典型初始结构｜可视化预留', font=17,
              bold=True, color='2563EB')
        shape('Cases instruction', 6.78, 2.19, 5.73, .24,
              text='尚未选定案例；后续从 generation 命中结构中选取', font=10.5, color='64748B')

        # Native editable table, not a picture of data.
        serial += 1
        frame = node(tree, P, 'graphicFrame')
        nv = node(frame, P, 'nvGraphicFramePr')
        node(nv, P, 'cNvPr', id=serial, name='Generation formula matching results')
        node(node(nv, P, 'cNvGraphicFramePr'), A, 'graphicFrameLocks', noGrp=1)
        node(nv, P, 'nvPr')
        transform = node(frame, P, 'xfrm')
        node(transform, A, 'off', x=round(.80 * EMU), y=round(2.43 * EMU))
        node(transform, A, 'ext', cx=round(5.20 * EMU), cy=round(2.42 * EMU))
        graphic = node(node(frame, A, 'graphic'), A, 'graphicData',
                       uri='http://schemas.openxmlformats.org/drawingml/2006/table')
        table = node(graphic, A, 'tbl')
        node(table, A, 'tblPr', firstRow=1, bandRow=0)
        grid = node(table, A, 'tblGrid')
        for col_width in [.75, 1.30, 1.60, 1.55]:
            node(grid, A, 'gridCol', w=round(col_width * EMU))
        table_values = [['等级', '总 formula', '成功 formula', '匹配率']]
        table_values += [[r['level'], str(r['formula_total']), str(r['successful_formulas']),
                          f"{r['formula_match_rate_pct']:.2f}%"] for r in results]
        for row_index, values in enumerate(table_values):
            row = node(table, A, 'tr', h=round((.50 if row_index == 0 else .48) * EMU))
            for column, value in enumerate(values):
                cell = node(row, A, 'tc')
                body = node(cell, A, 'txBody')
                node(body, A, 'bodyPr', anchor='ctr', wrap='square')
                node(body, A, 'lstStyle')
                color = '1E40AF' if row_index == 0 else '2563EB' if column == 3 else '334155'
                add_text(body, value, 12 if row_index == 0 else 16, color,
                         bold=row_index == 0 or column in {0, 3}, align='ctr')
                props = node(cell, A, 'tcPr', marL=round(.06 * EMU), marR=round(.06 * EMU),
                             marT=0, marB=0, anchor='ctr')
                for direction in ['lnL', 'lnR', 'lnT', 'lnB']:
                    node(node(node(props, A, direction, w=6350), A, 'solidFill'), A, 'srgbClr', val='E2E8F0')
                fill = 'EFF6FF' if row_index == 0 else 'FFFFFF' if row_index % 2 else 'F8FAFC'
                node(node(props, A, 'solidFill'), A, 'srgbClr', val=fill)
        shape('Overall callout', .80, 5.10, 5.20, .78, fill='EFF6FF', rounded=True)
        shape('Overall number', .96, 5.22, 4.88, .33,
              text=f'{matched} / {total} 个 formula（{100 * matched / total:.2f}%）',
              font=17, color='1E40AF', bold=True)
        shape('Overall meaning', .96, 5.60, 4.88, .25,
              text='至少一个初始候选直接命中参考结构', font=12.5, color='1E40AF')
        shape('Data quality', .80, 6.10, 5.20, .24,
              text='缺失/未知：0；每个 formula 生成 1,000 个候选。', font=10.5, color='64748B')
        for index, y in enumerate([2.65, 3.88, 5.11], 1):
            shape(f'Case {index} background', 6.78, y, 5.74, 1.13,
                  fill='F8FAFC', border='E2E8F0', rounded=True)
            shape(f'Case {index} image placeholder', 6.91, y + .12, 1.18, .88,
                  border='94A3B8', dashed=True)
            shape(f'Case {index} image label', 7.00, y + .36, 1.00, .42,
                  text='结构图\n待插入', font=10.5, color='94A3B8', align='ctr')
            shape(f'Case {index} formula placeholder', 8.30, y + .16, 4.02, .28,
                  text=f'案例 {index} · formula：待选', font=13.5, bold=True, color='64748B')
            shape(f'Case {index} candidate placeholder', 8.30, y + .52, 4.02, .23,
                  text='候选 ID / MP ID：待填', font=10.5, color='94A3B8')
            shape(f'Case {index} caption placeholder', 8.30, y + .82, 4.02, .22,
                  text='简短说明：待补充匹配依据与结构特征', font=10, color='94A3B8')
        shape('Metric definition', .55, 6.71, 12.20, .44,
              text='口径：成功 formula = 至少 1 个 generation 候选匹配参考；匹配率 = 成功 formula 数 / 总数。\n'
                   '本页仅统计未经弛豫的 generation，不包含 relax；L8 的 0 为实际未命中，并非缺失。',
              font=11, color='475569')
        shape('Source', .55, 7.21, 12.20, .18,
              text='数据：reports/matching/20261103-104209-L1-L3-L5-L8-both/；当前 CLI RMS 判据，详细核查见配套文件。',
              font=9, color='64748B')
        slide.append(deepcopy(old.find('p:clrMapOvr', NS)))
        updated = ET.tostring(slide, encoding='utf-8', xml_declaration=True)
        with ZipFile(OUTPUT, 'w') as output:
            for entry in source.infolist():
                output.writestr(entry, updated if entry.filename == 'ppt/slides/slide3.xml'
                                else source.read(entry.filename))

    with ZipFile(SOURCE) as source, ZipFile(OUTPUT) as output:
        assert source.namelist() == output.namelist()
        changed = [name for name in source.namelist() if source.read(name) != output.read(name)]
        assert changed == ['ppt/slides/slide3.xml'], changed
        assert output.testzip() is None
        for name in output.namelist():
            if name.endswith('.xml') or name.endswith('.rels'):
                ET.fromstring(output.read(name))
        root = ET.fromstring(output.read('ppt/slides/slide3.xml'))
        actual_table = [[''.join(t.text or '' for t in cell.findall('.//a:t', NS))
                         for cell in row.findall('a:tc', NS)] for row in root.findall('.//a:tbl/a:tr', NS)]
        assert actual_table == table_values
        assert not root.findall('.//p:pic', NS)
        for props in root.findall('.//a:rPr', NS):
            assert props.find('a:latin', NS).get('typeface') == 'Times New Roman'
            assert props.find('a:ea', NS).get('typeface') == '微软雅黑'
    assert digest(SOURCE) == source_hash
    for path, expected in data_hashes.items():
        assert digest(Path(path)) == expected
    with (HERE / 'slide3_generation_results.csv').open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    validation = {'source_pptx': str(SOURCE), 'source_sha256': source_hash,
                  'output_pptx': str(OUTPUT), 'output_sha256': digest(OUTPUT),
                  'only_modified_part': changed, 'all_other_pages_and_parts_unchanged': True,
                  'source_data_sha256': data_hashes, 'stage': 'generation', 'formula_total': total,
                  'matched_formulas': matched, 'unknown_formulas': 0,
                  'evaluated_candidates': sum(r['evaluated_candidates'] for r in results),
                  'matched_candidates': sum(r['matched_candidates'] for r in results),
                  'editable_native_table_checked': True, 'empty_case_panels': 3, 'structure_images_created': 0,
                  'fonts_checked': {'chinese': '微软雅黑', 'latin': 'Times New Roman'},
                  'text_boxes_bounds_checked': len(text_boxes), 'native_office_render_performed': False}
    (HERE / 'slide3_validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2) + '\n')
    print(OUTPUT)
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
