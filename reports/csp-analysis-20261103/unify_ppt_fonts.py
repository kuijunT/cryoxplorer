"""Set Chinese/Latin fonts across the deck without changing text or shape geometry."""

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SOURCE = HERE / '随机结构搜索结构总结_补充结构获取与复杂度.pptx'
OUTPUT = HERE / '随机结构搜索结构总结_补充结构获取与复杂度_统一字体.pptx'
A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
ET.register_namespace('a', A)
ET.register_namespace('p', P)
ET.register_namespace('r', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships')
FONT = {'latin': 'Times New Roman', 'ea': '微软雅黑', 'cs': 'Times New Roman'}


def set_fonts(properties):
    for kind, family in FONT.items():
        element = properties.find(f'{{{A}}}{kind}')
        if element is None:
            element = ET.Element(f'{{{A}}}{kind}')
            following = {'latin': {'ea', 'cs', 'sym'}, 'ea': {'cs', 'sym'}, 'cs': {'sym'}}[kind]
            following |= {'hlinkClick', 'hlinkMouseOver', 'rtl', 'extLst'}
            index = next((i for i, child in enumerate(properties)
                          if child.tag.rsplit('}', 1)[-1] in following), len(properties))
            properties.insert(index, element)
        element.attrib.clear()
        element.set('typeface', family)


def main():
    source_hash = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    changed = []
    with ZipFile(SOURCE) as source, ZipFile(OUTPUT, 'w') as output:
        for entry in source.infolist():
            data = source.read(entry.filename)
            if entry.filename.startswith('ppt/') and entry.filename.endswith('.xml'):
                root = ET.fromstring(data)
                texts = [element.text for element in root.iter(f'{{{A}}}t')]
                geometry = [ET.tostring(element) for element in root.iter(f'{{{P}}}spPr')]
                for run in list(root.iter(f'{{{A}}}r')) + list(root.iter(f'{{{A}}}fld')):
                    properties = run.find(f'{{{A}}}rPr')
                    if properties is None:
                        run.insert(0, ET.Element(f'{{{A}}}rPr'))
                for tag in ('rPr', 'defRPr', 'endParaRPr'):
                    for properties in root.iter(f'{{{A}}}{tag}'):
                        set_fonts(properties)
                for tag in ('majorFont', 'minorFont'):
                    for properties in root.iter(f'{{{A}}}{tag}'):
                        set_fonts(properties)
                        for font in properties.findall(f'{{{A}}}font'):
                            if font.get('script') in {'Hans', 'Hant'}:
                                font.set('typeface', '微软雅黑')
                assert texts == [element.text for element in root.iter(f'{{{A}}}t')]
                assert geometry == [ET.tostring(element) for element in root.iter(f'{{{P}}}spPr')]
                updated = ET.tostring(root, encoding='utf-8', xml_declaration=True)
                if updated != data:
                    changed.append(entry.filename)
                data = updated
            output.writestr(entry, data)
    counts = {kind: 0 for kind in FONT}
    with ZipFile(SOURCE) as source, ZipFile(OUTPUT) as output:
        assert source.namelist() == output.namelist()
        assert output.testzip() is None
        for name in output.namelist():
            if not name.endswith('.xml'):
                continue
            old = ET.fromstring(source.read(name))
            root = ET.fromstring(output.read(name))
            assert [e.text for e in old.iter(f'{{{A}}}t')] == [e.text for e in root.iter(f'{{{A}}}t')]
            if name.startswith('ppt/'):
                for kind, family in FONT.items():
                    for element in root.iter(f'{{{A}}}{kind}'):
                        assert element.get('typeface') == family, (name, kind, element.attrib)
                        counts[kind] += 1
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == source_hash
    validation = {'source_unchanged': True, 'source_sha256': source_hash,
                  'output_sha256': hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
                  'fonts': FONT, 'font_declarations_checked': counts, 'text_and_shape_geometry_unchanged': True,
                  'changed_xml_parts': changed, 'native_office_render_performed': False}
    (HERE / 'font_validation.json').write_text(json.dumps(validation, ensure_ascii=False, indent=2) + '\n')
    print(OUTPUT)
    print(counts)


if __name__ == '__main__':
    main()
