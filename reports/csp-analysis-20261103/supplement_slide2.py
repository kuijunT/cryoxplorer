"""Supplement only slide 2 using editable native PowerPoint text and shapes."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SOURCE = HERE / '随机结构搜索结构总结.pptx'
OUTPUT = HERE / '随机结构搜索结构总结_补充结构获取与复杂度.pptx'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
ET.register_namespace('p', P)
ET.register_namespace('a', A)
ET.register_namespace('r', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships')
NS = {'p': P, 'a': A}
EMU = 914400


def node(parent, namespace, tag, **attrs):
    return ET.SubElement(parent, f'{{{namespace}}}{tag}', {k: str(v) for k, v in attrs.items()})


def main():
    original_hash = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    with ZipFile(SOURCE) as source:
        old = ET.fromstring(source.read('ppt/slides/slide2.xml'))
        presentation = ET.fromstring(source.read('ppt/presentation.xml'))
        size = presentation.find('p:sldSz', NS)
        width, height = int(size.attrib['cx']) / EMU, int(size.attrib['cy']) / EMU
        slide = ET.Element(f'{{{P}}}sld')
        common = node(slide, P, 'cSld')
        tree = node(common, P, 'spTree')
        old_tree = old.find('p:cSld/p:spTree', NS)
        tree.extend(deepcopy(part) for part in list(old_tree)[:2])
        shapes = []

        def shape(name, x, y, w, h, *, fill=None, border=None, rounded=False,
                  text=None, font=15, color='334155', bold=False, align='l', latin='Calibri'):
            ident = len(shapes) + 2
            element = node(tree, P, 'sp')
            props = node(element, P, 'nvSpPr')
            node(props, P, 'cNvPr', id=ident, name=name)
            view = node(props, P, 'cNvSpPr')
            if text is not None:
                view.set('txBox', '1')
            node(props, P, 'nvPr')
            geometry = node(element, P, 'spPr')
            transform = node(geometry, A, 'xfrm')
            node(transform, A, 'off', x=round(x * EMU), y=round(y * EMU))
            node(transform, A, 'ext', cx=round(w * EMU), cy=round(h * EMU))
            node(node(geometry, A, 'prstGeom', prst='roundRect' if rounded else 'rect'), A, 'avLst')
            if fill:
                node(node(geometry, A, 'solidFill'), A, 'srgbClr', val=fill)
            else:
                node(geometry, A, 'noFill')
            line = node(geometry, A, 'ln', w=9525)
            if border:
                node(node(line, A, 'solidFill'), A, 'srgbClr', val=border)
            else:
                node(line, A, 'noFill')
            if text is not None:
                body = node(element, P, 'txBody')
                body_props = node(body, A, 'bodyPr', wrap='square', anchor='t',
                                  lIns=0, rIns=0, tIns=0, bIns=0)
                node(body_props, A, 'noAutofit')
                node(body, A, 'lstStyle')
                for line_text in text.split('\n'):
                    paragraph = node(body, A, 'p')
                    paragraph_props = node(paragraph, A, 'pPr', algn=align)
                    node(node(paragraph_props, A, 'lnSpc'), A, 'spcPts', val=round(font * 130))
                    node(node(paragraph_props, A, 'spcAft'), A, 'spcPts', val=0)
                    run = node(paragraph, A, 'r')
                    run_props = node(run, A, 'rPr', lang='zh-CN', sz=round(font * 100), b=int(bold))
                    node(node(run_props, A, 'solidFill'), A, 'srgbClr', val=color)
                    node(run_props, A, 'latin', typeface=latin)
                    node(run_props, A, 'ea', typeface='微软雅黑')
                    node(run_props, A, 'cs', typeface=latin)
                    node(run, A, 't').text = line_text
                    node(paragraph, A, 'endParaRPr', lang='zh-CN', sz=round(font * 100))
            assert x >= 0 and y >= 0 and x + w <= width + 0.001 and y + h <= height + 0.001, name
            if text:
                # Conservative geometry check: CJK characters take one em, Latin <=0.65 em.
                import unicodedata
                for line_text in text.split('\n'):
                    units = sum(1 if unicodedata.east_asian_width(c) in 'WF' else .30 if c.isspace()
                                else .65 for c in line_text)
                    assert units * font <= w * 72, (name, line_text, 'text too wide')
                assert len(text.split('\n')) * font * 1.3 <= h * 72, (name, 'text too tall')
            shapes.append({'id': ident, 'name': name, 'x': x, 'y': y, 'w': w, 'h': h, 'text': text})

        shape('Background', 0, 0, width, height, fill='F8FAFC')
        shape('Title', .55, .38, 12.2, .53, text='结构获取和复杂度分级', font=26, bold=True, color='1E293B')
        shape('Subtitle', .55, .99, 12.2, .27,
              text='固定 MP 参考  →  结构有效性校验  →  经验复杂度评分  →  四级基准集',
              font=13, color='64748B')
        shape('MP card', .55, 1.43, 4.20, 5.05, fill='FFFFFF', border='CBD5E1', rounded=True)
        shape('Score card', 4.98, 1.43, 7.80, 5.05, fill='FFFFFF', border='CBD5E1', rounded=True)
        shape('MP header', .79, 1.65, 3.72, .39, text='01  MP 参考结构获取', font=18, bold=True, color='2563EB')
        shape('MP source', .79, 2.18, 3.72, .68,
              text='按指定 MP ID 从 MP 获取结构，\n固定 formula ↔ MP ID ↔ CIF 对应。', font=14)
        shape('MP requirements', .79, 3.02, 3.72, 1.66,
              text='• MP API 查询需有效 API key\n• 未弃用条目：deprecated=False\n• 结构有序，无部分占位/无序\n• 晶格、坐标可解析，组成须一致\n• 对称性可识别；每式保留一个参考', font=13.5)
        shape('Reference policy background', .79, 4.82, 3.72, .65, fill='EFF6FF', rounded=True)
        shape('Reference policy', .91, 4.91, 3.48, .46,
              text='本批按 MP ID 固定参考多晶型；\n未设统一的能量凸包筛选阈值。', font=12.5, color='1E40AF')
        shape('Dataset size', .79, 5.72, 3.72, .50, text='当前基准：178 个材料',
              font=19, color='1E293B', bold=True)
        shape('Score header', 5.23, 1.65, 7.29, .39, text='02  结构复杂度评分',
              font=18, bold=True, color='2563EB')
        shape('Equation background', 5.23, 2.18, 7.29, .65, fill='EFF6FF', rounded=True)
        shape('Editable equation', 5.36, 2.34, 7.03, .40,
              text='C = log₂(N + 1) + 1.5E + 2log₂(I + 1) + P', font=19,
              color='1E40AF', latin='Cambria Math')
        shape('Variable meanings', 5.35, 3.04, 7.04, 1.29,
              text='N：输入参考晶胞的原子数 → 描述结构规模\n'
                   'E：元素种类数 → 描述化学组成复杂度\n'
                   'I：对称不等价位点数 → 描述独立原子环境\n'
                   'P：晶系附加项 → 用晶系近似反映对称性', font=14)
        shape('Weight interpretation', 5.35, 4.41, 7.04, .55,
              text='对数缓和规模增长；1.5 与 2 是经验权重。\n其他项相同时，N、E、I 越大，评分越高。', font=13, color='64748B')
        shape('Crystal penalties', 5.35, 5.04, 7.04, .34,
              text='P：立方 0；六方/四方/三方 1；正交 2；单斜 3；三斜 4', font=12.5)
        shape('Ranking explanation', 5.35, 5.56, 7.04, .32,
              text='按（C，MP ID）升序排序，近等分为四组：', font=13, bold=True)
        for index, (label, color) in enumerate([('L1 · 45', '2563EB'), ('L3 · 45', '0F766E'),
                                               ('L5 · 44', 'B45309'), ('L8 · 44', '9F1239')]):
            x = 5.35 + 1.78 * index
            shape(label + ' background', x, 6.00, 1.58, .31, fill=color, rounded=True)
            shape(label, x, 6.025, 1.58, .26, text=label, font=12.5, bold=True, color='FFFFFF', align='ctr')
        shape('Method caveat', .55, 6.72, 12.20, .43,
              text='说明：C 为项目自定义经验分数，非 MP 官方评级；N 按输入晶胞计数，晶胞表示会影响评分。',
              font=11.5, color='475569')
        shape('Sources', .55, 7.20, 12.20, .20,
              text='依据：项目 datasets/benchmark.py、datasets/mp.py；Materials Project API 官方文档。详细定义及来源见配套说明。',
              font=9.5, color='64748B')
        slide.append(deepcopy(old.find('p:clrMapOvr', NS)))
        replacement = ET.tostring(slide, encoding='utf-8', xml_declaration=True)
        with ZipFile(OUTPUT, 'w') as destination:
            for entry in source.infolist():
                destination.writestr(entry, replacement if entry.filename == 'ppt/slides/slide2.xml'
                                     else source.read(entry.filename))
    with ZipFile(SOURCE) as source, ZipFile(OUTPUT) as destination:
        assert source.namelist() == destination.namelist()
        modified = [name for name in source.namelist() if source.read(name) != destination.read(name)]
        assert modified == ['ppt/slides/slide2.xml'], modified
        assert destination.testzip() is None
        for name in destination.namelist():
            if name.endswith('.xml') or name.endswith('.rels'):
                ET.fromstring(destination.read(name))
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == original_hash
    validation = {'source_sha256': original_hash, 'output_sha256': hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
                  'source_unchanged': True, 'modified_parts': modified, 'slides': 5,
                  'editable_native_shapes': len(shapes), 'shape_and_text_bounds_checked': True,
                  'all_package_xml_parses': True, 'native_office_render_performed': False}
    (HERE / 'slide2_validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2) + '\n')
    print(OUTPUT)


if __name__ == '__main__':
    main()
