"""Populate only slide 4 using paired formula outcomes and verified newly successful cases."""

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
SOURCE = HERE / '随机结构搜索结构总结_统一字体_补充第3页Generation结果.pptx'
OUTPUT = HERE / '随机结构搜索结构总结_统一字体_补充第4页Relaxation结果.pptx'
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


def analyze():
    results, cases, paired, hashes, parameter_checks = [], [], [], {}, []
    summary = read_csv(DATA / 'summary.csv')
    selected = {'L3': 'SnS', 'L5': 'Li2NiO2', 'L8': 'K3MnO4'}
    for level in ['L1', 'L3', 'L5', 'L8']:
        path = DATA / level / 'matches.csv'
        rows = read_csv(path)
        inputs = read_csv(DATA / 'inputs' / f'{level}.csv')
        refs = {normalize_formula(r['formula']): r for r in inputs}
        assert len(refs) == len(inputs)
        grouped = defaultdict(list)
        for row in rows:
            grouped[(row['formula'], row['stage'])].append(row)
        assert {f for f, stage in grouped if stage == 'generation'} == set(refs)
        assert {f for f, stage in grouped if stage == 'relax'} == set(refs)
        success, unknown = {}, {}
        for stage in ['generation', 'relax']:
            success[stage], unknown[stage] = set(), set()
            for formula in refs:
                group = grouped[(formula, stage)]
                ids = [r['candidate_id'] for r in group if r['candidate_id']]
                assert len(ids) == len(set(ids))
                assert len({r['reference_path'] for r in group}) == 1
                assert group[0]['reference_path'] == grouped[(formula, 'generation')][0]['reference_path']
                if any(r['is_match'] == 'True' for r in group):
                    success[stage].add(formula)
                elif any(r['evaluation'] != 'evaluated' or r['is_match'] not in {'True', 'False'} for r in group):
                    unknown[stage].add(formula)
                if stage == 'relax':
                    assert all(r['relax_status'] == 'CONVERGED' for r in group if r['evaluation'] == 'evaluated')
            item = next(r for r in summary if r['level'] == level and r['stage'] == stage)
            assert len(success[stage]) == int(item['success'])
            assert len(unknown[stage]) == int(item['unknown'])
            assert len(refs) == int(item['formula_total'])
        new = success['relax'] - success['generation']
        lost = success['generation'] - success['relax']
        n, g, r = len(refs), len(success['generation']), len(success['relax'])
        assert g + len(new) - len(lost) == r
        assert unknown['relax'] == ({'CeCu3Mn4O12'} if level == 'L8' else set())
        assert all(row['evaluation'] == 'evaluated' for row in rows
                   if row['formula'] not in unknown[row['stage']])
        results.append(dict(level=level, formula_total=n, generation_success=g, relaxation_success=r,
                            generation_rate_pct=100*g/n, relaxation_rate_pct=100*r/n,
                            increase_percentage_points=100*(r-g)/n, newly_successful=len(new),
                            lost_success=len(lost), relaxation_unknown=len(unknown['relax']),
                            relaxation_fail=n-r-len(unknown['relax'])))
        for formula in sorted(refs):
            def status(stage):
                return 'success' if formula in success[stage] else 'unknown' if formula in unknown[stage] else 'fail'
            paired.append(dict(level=level, formula=formula, material_id=refs[formula]['material_id'],
                               generation_status=status('generation'), relaxation_status=status('relax'),
                               newly_successful=formula in new))
        if level in selected:
            formula = selected[level]
            assert formula in new
            hit = min((r for r in grouped[(formula, 'relax')] if r['is_match'] == 'True'),
                      key=lambda r: (float(r['rms_distance']), r['candidate_id']))
            gen = next(r for r in grouped[(formula, 'generation')] if r['candidate_id'] == hit['candidate_id'])
            assert gen['is_match'] == 'False' and gen['evaluation'] == 'evaluated'
            assert Path(hit['saved_candidate_path']).is_file()
            cases.append(dict(level=level, formula=formula, material_id=refs[formula]['material_id'],
                              candidate_id=hit['candidate_id'], generation_formula_success=False,
                              generation_candidate_match=False, relaxation_candidate_match=True,
                              relaxation_formula_hits=sum(r['is_match']=='True' for r in grouped[(formula, 'relax')]),
                              relaxation_rms_distance=hit['rms_distance'], max_distance=hit['max_distance'],
                              reference_path=hit['reference_path'], relaxed_structure=hit['saved_candidate_path']))
            hashes[hit['saved_candidate_path']] = digest(Path(hit['saved_candidate_path']))
        # Historical per-formula AP invocation records provide actual relaxation settings.
        run_path = HERE.parents[1] / 'data/imported_runs' / f'{level}_1000' / 'run.json'
        run = json.loads(run_path.read_text())
        if 'legacy_sources' not in run['spec']:
            settings = run['spec']['relaxation']
            assert settings['fmax'] == .1 and settings['max_iterations'] == 200
            for formula in refs:
                parameter_checks.append(dict(level=level, formula=formula, path=str(run_path), fmax=.1, steps=200))
        for formula, legacy in run['spec'].get('legacy_sources', {}).items():
            legacy_path = Path(legacy['results']) / 'run.json'
            record = json.loads(legacy_path.read_text())
            commands = []
            def visit(value):
                if isinstance(value, list):
                    if '--fmax' in value and '--max-iterations' in value:
                        commands.append(value)
                    for child in value:
                        visit(child)
                elif isinstance(value, dict):
                    for child in value.values():
                        visit(child)
            visit(record)
            assert commands, legacy_path
            for command in commands:
                assert float(command[command.index('--fmax')+1]) == .1
                assert int(command[command.index('--max-iterations')+1]) == 200
            parameter_checks.append(dict(level=level, formula=formula, path=str(legacy_path), fmax=.1, steps=200))
            hashes[str(legacy_path)] = digest(legacy_path)
        for path in [path, DATA / 'inputs' / f'{level}.csv', run_path]:
            hashes[str(path)] = digest(path)
    hashes[str(DATA / 'summary.csv')] = digest(DATA / 'summary.csv')
    return results, cases, paired, hashes, parameter_checks


def main():
    results, cases, paired, data_hashes, parameters = analyze()
    source_hash = digest(SOURCE)
    assert sum(r['newly_successful'] for r in results) == 40
    assert sum(r['lost_success'] for r in results) == 0
    assert [r['relaxation_success'] for r in results] == [42, 25, 7, 1]
    assert len(parameters) == len(paired) == 178
    with ZipFile(SOURCE) as source:
        previous = ET.fromstring(source.read('ppt/slides/slide3.xml'))
        generation_table = [[''.join(t.text or '' for t in cell.findall('.//a:t', NS))
                             for cell in row.findall('a:tc', NS)]
                            for row in previous.findall('.//a:tbl/a:tr', NS)][1:]
        assert generation_table == [[r['level'], str(r['formula_total']), str(r['generation_success']),
                                     f"{r['generation_rate_pct']:.2f}%"] for r in results]
        old = ET.fromstring(source.read('ppt/slides/slide4.xml'))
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
        shape('Title', .55, .38, 9.60, .53, text='Structure Relaxation Results', font=26,
              bold=True, color='1E293B')
        shape('Stage badge', 10.15, .48, 2.62, .28, text='CONVERGED RELAX', font=12.5,
              bold=True, align='r', color='2563EB')
        shape('Subtitle', .55, 1.00, 7.10, .35, text='弛豫新增 40 个成功 formula；总体成功率提升 22.47 个百分点',
              font=14.2, color='475569')
        shape('Parameters', 8.25, 1.02, 4.52, .29, text='fmax = 0.1 eV/Å   |   steps = 200',
              font=14, color='2563EB', bold=True, align='r')
        shape('Results card', .55, 1.57, 7.25, 4.94, fill='FFFFFF', border='CBD5E1', rounded=True)
        shape('Cases card', 8.05, 1.57, 4.73, 4.94, fill='FFFFFF', border='CBD5E1', rounded=True)
        shape('Results heading', .80, 1.80, 6.75, .36, text='Generation → Relaxation（formula 级）',
              font=17, bold=True, color='2563EB')
        shape('Table explanation', .80, 2.19, 6.75, .25,
              text='成功数为弛豫后结果；新增 = 初始失败、弛豫后成功', font=11, color='64748B')
        serial += 1
        frame = node(tree, P, 'graphicFrame')
        nv = node(frame, P, 'nvGraphicFramePr')
        node(nv, P, 'cNvPr', id=serial, name='Relaxation and generation comparison')
        node(node(nv, P, 'cNvGraphicFramePr'), A, 'graphicFrameLocks', noGrp=1)
        node(nv, P, 'nvPr')
        xf = node(frame, P, 'xfrm')
        node(xf, A, 'off', x=round(.80*EMU), y=round(2.57*EMU))
        node(xf, A, 'ext', cx=round(6.75*EMU), cy=round(2.30*EMU))
        graphic = node(node(frame, A, 'graphic'), A, 'graphicData',
                       uri='http://schemas.openxmlformats.org/drawingml/2006/table')
        table = node(graphic, A, 'tbl')
        node(table, A, 'tblPr', firstRow=1, bandRow=0)
        grid = node(table, A, 'tblGrid')
        for col_width in [.55, .68, .82, 2.25, 1.43, 1.02]:
            node(grid, A, 'gridCol', w=round(col_width*EMU))
        table_values = [['等级', '总数', '成功数', '匹配率 G → R', '提升 / 百分点', '新增数']]
        table_values += [[r['level'], str(r['formula_total']), str(r['relaxation_success']),
                          f"{r['generation_rate_pct']:.2f}% → {r['relaxation_rate_pct']:.2f}%",
                          f"+{r['increase_percentage_points']:.2f}", f"+{r['newly_successful']}"] for r in results]
        for ri, values in enumerate(table_values):
            row = node(table, A, 'tr', h=round(.46*EMU))
            for ci, value in enumerate(values):
                cell = node(row, A, 'tc')
                body = node(cell, A, 'txBody')
                node(body, A, 'bodyPr', anchor='ctr', wrap='square')
                node(body, A, 'lstStyle')
                add_text(body, value, 10 if ri == 0 else 13.5 if ci == 3 else 15,
                         '1E40AF' if ri == 0 else '2563EB' if ci in {4, 5} else '334155',
                         bold=ri == 0 or ci in {0, 4, 5}, align='ctr')
                props = node(cell, A, 'tcPr', marL=round(.025*EMU), marR=round(.025*EMU),
                             marT=0, marB=0, anchor='ctr')
                for direction in ['lnL', 'lnR', 'lnT', 'lnB']:
                    node(node(node(props, A, direction, w=6350), A, 'solidFill'), A, 'srgbClr', val='E2E8F0')
                node(node(props, A, 'solidFill'), A, 'srgbClr',
                     val='EFF6FF' if ri == 0 else 'FFFFFF' if ri % 2 else 'F8FAFC')
        shape('Overall callout', .80, 5.06, 6.75, .60, fill='EFF6FF', rounded=True)
        shape('Overall', .96, 5.20, 6.43, .29,
              text='35 → 75 / 178 成功（19.66% → 42.13%）｜新增 40，流失 0',
              font=13, color='1E40AF', bold=True)
        shape('Interpretation', .80, 5.86, 6.75, .46,
              text='L1 改善最明显（新增 18，+40.00 个百分点）；L3 次之。\n'
                   'L5、L8 弛豫后仍低于 16%；弛豫未消除高等级的匹配困难。', font=11.2, color='475569')
        shape('Cases heading', 8.30, 1.80, 4.23, .36, text='弛豫后新增匹配案例', font=17,
              bold=True, color='2563EB')
        shape('Cases instruction', 8.30, 2.19, 4.23, .25,
              text='均为初始未命中 → 已收敛终态命中', font=11, color='64748B')
        for case, y in zip(cases, [2.65, 3.88, 5.11]):
            level, formula = case['level'], case['formula']
            shape(f'{level} case panel', 8.30, y, 4.23, 1.13, fill='F8FAFC', border='E2E8F0', rounded=True)
            shape(f'{level} image placeholder', 8.42, y+.12, 1.03, .88, border='94A3B8', dashed=True)
            shape(f'{level} image label', 8.48, y+.35, .91, .42,
                  text='弛豫结构\n待插入', font=10, color='94A3B8', align='ctr')
            shape(f'{level} formula', 9.62, y+.12, 2.78, .28,
                  text=f'{level}  ·  {formula}', font=14, bold=True, color='2563EB')
            shape(f'{level} MP ID', 9.62, y+.45, 2.78, .24,
                  text=case['material_id'], font=11.5, color='475569')
            shape(f'{level} evidence', 9.62, y+.77, 2.78, .23,
                  text=f"初始 0 命中；弛豫 {case['relaxation_formula_hits']} 命中", font=10.5, color='475569')
        shape('Metric definition', .55, 6.71, 12.20, .44,
              text='口径：同一批 formula、同一参考与 RMS 匹配判据；至少 1 个候选命中即成功。Relax 仅评价已收敛终态。\n'
                   'L8：42 个失败、1 个未知（CeCu3Mn4O12 无已收敛候选）；成功率分母仍为全部 44 个 formula。',
              font=10.5, color='475569')
        shape('Source', .55, 7.21, 12.20, .18,
              text='数据：reports/matching/20261103-104209-L1-L3-L5-L8-both/；新增案例与结构路径见配套数据说明。',
              font=9, color='64748B')
        slide.append(deepcopy(old.find('p:clrMapOvr', NS)))
        updated = ET.tostring(slide, encoding='utf-8', xml_declaration=True)
        with ZipFile(OUTPUT, 'w') as output:
            for entry in source.infolist():
                output.writestr(entry, updated if entry.filename == 'ppt/slides/slide4.xml'
                                else source.read(entry.filename))
    with ZipFile(SOURCE) as source, ZipFile(OUTPUT) as output:
        assert source.namelist() == output.namelist()
        changed = [n for n in source.namelist() if source.read(n) != output.read(n)]
        assert changed == ['ppt/slides/slide4.xml'], changed
        assert output.testzip() is None
        for name in output.namelist():
            if name.endswith(('.xml', '.rels')):
                ET.fromstring(output.read(name))
        root = ET.fromstring(output.read('ppt/slides/slide4.xml'))
        actual = [[''.join(t.text or '' for t in cell.findall('.//a:t', NS)) for cell in row.findall('a:tc', NS)]
                  for row in root.findall('.//a:tbl/a:tr', NS)]
        assert actual == table_values
        assert not root.findall('.//p:pic', NS)
        ids = [e.get('id') for e in root.findall('.//p:cNvPr', NS)]
        assert len(ids) == len(set(ids))
        for props in root.findall('.//a:rPr', NS):
            assert props.find('a:latin', NS).get('typeface') == 'Times New Roman'
            assert props.find('a:ea', NS).get('typeface') == '微软雅黑'
    assert digest(SOURCE) == source_hash
    for path, expected in data_hashes.items():
        assert digest(Path(path)) == expected
    for filename, rows in [('slide4_relaxation_results.csv', results), ('slide4_paired_formula_results.csv', paired),
                           ('slide4_new_match_cases.csv', cases), ('slide4_relaxation_parameters.csv', parameters)]:
        with (HERE / filename).open('w', encoding='utf-8-sig', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    validation = dict(source_pptx=str(SOURCE), output_pptx=str(OUTPUT), source_sha256=source_hash,
                      output_sha256=digest(OUTPUT), only_modified_parts=changed,
                      all_other_pages_and_parts_unchanged=True, data_sha256=data_hashes,
                      paired_formulas=len(paired), newly_successful=sum(r['newly_successful'] for r in results),
                      lost_success=sum(r['lost_success'] for r in results), verified_cases=cases,
                      historical_parameter_records_checked=len(parameters),
                      editable_table_checked=True, structure_images_created=0, empty_image_panels=3,
                      text_boxes_bounds_checked=len(text_boxes), fonts_checked=True,
                      native_office_render_performed=False)
    (HERE / 'slide4_validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print(OUTPUT)


if __name__ == '__main__':
    main()
