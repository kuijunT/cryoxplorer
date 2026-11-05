"""Design four analysis pages only after the saved analysis, figures and report exist."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import sys
import unicodedata
from zipfile import ZipFile, ZIP_DEFLATED
import xml.etree.ElementTree as ET

import pandas as pd
from PIL import Image

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from supplement_slide4 import A,P,NS,EMU,node,add_text

R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG='http://schemas.openxmlformats.org/package/2006/relationships'
CT='http://schemas.openxmlformats.org/package/2006/content-types'
EP='http://schemas.openxmlformats.org/officeDocument/2006/extended-properties'
VT='http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes'
SOURCE=HERE.parent/'随机结构搜索结构总结_统一字体_补充第4页Relaxation结果.pptx'
OUTPUT=HERE.parent/'随机结构搜索结构总结_完整统计分析.pptx'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def xml(root):
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)


class Page:
    def __init__(self,template,width,height):
        self.root=ET.Element(f'{{{P}}}sld')
        self.tree=node(node(self.root,P,'cSld'),P,'spTree')
        self.tree.extend(deepcopy(e) for e in list(template.find('p:cSld/p:spTree',NS))[:2])
        self.root.append(deepcopy(template.find('p:clrMapOvr',NS)))
        self.width,self.height=width,height
        self.serial=1
        self.boxes=[]

    def shape(self,name,x,y,w,h,text=None,font=14,color='334155',bold=False,fill=None,border=None,rounded=False):
        self.serial+=1
        sp=node(self.tree,P,'sp')
        nv=node(sp,P,'nvSpPr');node(nv,P,'cNvPr',id=self.serial,name=name)
        node(nv,P,'cNvSpPr',**({'txBox':'1'} if text is not None else {}));node(nv,P,'nvPr')
        props=node(sp,P,'spPr');xf=node(props,A,'xfrm')
        node(xf,A,'off',x=round(x*EMU),y=round(y*EMU));node(xf,A,'ext',cx=round(w*EMU),cy=round(h*EMU))
        node(node(props,A,'prstGeom',prst='roundRect' if rounded else 'rect'),A,'avLst')
        node(node(props,A,'solidFill'),A,'srgbClr',val=fill) if fill else node(props,A,'noFill')
        ln=node(props,A,'ln',w=9525)
        node(node(ln,A,'solidFill'),A,'srgbClr',val=border) if border else node(ln,A,'noFill')
        assert 0<=x and 0<=y and x+w<=self.width+.001 and y+h<=self.height+.001,name
        if text is not None:
            body=node(sp,P,'txBody')
            node(node(body,A,'bodyPr',wrap='square',anchor='t',lIns=0,rIns=0,tIns=0,bIns=0),A,'noAutofit')
            node(body,A,'lstStyle');add_text(body,text,font,color,bold)
            for line in text.split('\n'):
                units=sum(1 if unicodedata.east_asian_width(c) in 'WF' else .3 if c.isspace() else .65 for c in line)
                assert units*font<=w*72,(name,line,'width')
            assert len(text.split('\n'))*font*1.3<=h*72,(name,'height')
            self.boxes.append(name)

    def picture(self,path,description):
        with Image.open(path) as im:
            iw,ih=im.size
        x,y,w,h=.82,1.88,11.68,3.45
        scale=min(w/iw,h/ih);dw,dh=iw*scale,ih*scale
        x+=(w-dw)/2;y+=(h-dh)/2
        self.serial+=1
        pic=node(self.tree,P,'pic');nv=node(pic,P,'nvPicPr')
        node(nv,P,'cNvPr',id=self.serial,name=path.stem,descr=description)
        node(node(nv,P,'cNvPicPr'),A,'picLocks',noChangeAspect=1);node(nv,P,'nvPr')
        fill=node(pic,P,'blipFill');node(fill,A,'blip',**{f'{{{R}}}embed':'rId2'})
        node(node(fill,A,'stretch'),A,'fillRect')
        props=node(pic,P,'spPr');xf=node(props,A,'xfrm')
        node(xf,A,'off',x=round(x*EMU),y=round(y*EMU));node(xf,A,'ext',cx=round(dw*EMU),cy=round(dh*EMU))
        node(node(props,A,'prstGeom',prst='rect'),A,'avLst')
        assert x+dw<=self.width and y+dh<=5.50

    def callout(self,x,title,detail):
        self.shape(title+' card',x,5.70,6.00,1.14,fill='EFF6FF',rounded=True)
        self.shape(title,x+.18,5.85,5.64,.28,text=title,font=13.0,color='1E40AF',bold=True)
        self.shape(title+' evidence',x+.18,6.21,5.64,.46,text=detail,font=11.7,color='334155')


def slide_content():
    f=pd.read_csv(HERE/'formula_features.csv')
    a=pd.read_csv(HERE/'feature_associations.csv')
    source=json.loads((HERE/'source_verification.json').read_text())
    assert source['candidate_stage_files_rehashed']==223008 and source['formula_record_sets_verified']==178
    assert (HERE/'report.md').is_file()
    assert f.groupby('level',sort=False).primitive_atoms.median().tolist()==[4,6,10,14.5]
    assert f.groupby('level',sort=False).relax_candidates.median().tolist()==[439,271,129,92]
    atom=a[(a.stage=='relax')&(a.feature=='primitive_atoms')].iloc[0]
    ops=a[(a.stage=='relax')&(a.feature=='symmetry_operations')].iloc[0]
    specs=[
        dict(question='四个等级的复杂度，具体差在哪里？',figure='01_level_complexity',
             left=('高等级包含更大原胞和更多独立位点',
                   'N 中位数：4 / 6 / 10 / 14.5；I：2 / 3 / 4 / 5。\nC 中位数：9.49 / 12.08 / 14.10 / 15.98。'),
             right=('高等级也有更少的已收敛候选',
                    '每 formula 已收敛候选中位数：439 / 271 / 129 / 92。\n结构复杂度与评价机会共同变化，不能仅归因单一指标。'),
             footer='单位：178 个 formula 各计一次；MP 标准原胞 N ≠ 分级 C 的输入晶胞原子数。等级按预定义 C 排序划分。'),
        dict(question='原子数较少的结构是否更容易匹配？同等级内仍支持这一关联',figure='02_atoms_and_associations',
             left=('原胞规模是本数据中最稳定的关联指标',
                   f'弛豫：等级内 r = {atom.within_level_rank_correlation:.3f}，BH q = {atom.bh_q_all_10_tests:.3f}。\n2–4 原子成功 42/43；13–24 原子已评价任务 0/43。'),
             right=('总体相关不等于独立贡献，更不等于因果',
                    '元素数、独立位点和对称性的关联受等级混杂影响。\n1 个未知任务排除；误差线为 95% Wilson 区间。'),
             footer='左图 k/n 为成功/已知 formula 数；右图为弛豫结果。等级内相关：去等级均值后的秩关联；4999 次分层置换，10 项检验 BH 校正。'),
        dict(question='高对称性是否更容易匹配？参考特征与终态容差需要分开',figure='03_symmetry',
             left=('参考晶系有差异，并非对称性越高越好',
                   f'弛豫：四方 22/41、立方 30/61、单斜 1/12。\n点群操作等级内 r = {ops.within_level_rank_correlation:.3f}，q = {ops.bh_q_all_10_tests:.3f}。'),
             right=('终态的 P1 标签对识别容差敏感',
                    '命中终态 P1 占比：24.6% → 3.2%。\n仅将 symprec 从 0.01 Å 放宽到 0.10 Å；匹配不变。'),
             footer='左图为 MP 参考、formula 级；右图为实际候选、structure 级（非独立材料）。主分析 symprec=0.01 Å，角容差 5°；编号为类别。'),
        dict(question='弛豫新增的成功结构有什么特征？收益主要集中在中小原胞',figure='04_relaxation_groups',
             left=('新增 40 个 formula：原胞稍大、位点稍多',
                   '直接成功 / 新增 / 未匹配：N 中位数 4 / 5 / 12；\n独立位点 2 / 3 / 4，点群操作数 24 / 16 / 16。'),
             right=('新增集中在 5–8 原子任务和四方晶系',
                    '5–8 原子贡献 22/40；四方晶系贡献 19/40（可重叠）。\n>12 原子的已评价任务仍无命中；不能视为普适上限。'),
             footer='图为各组 MP 参考特征；35 / 40 / 102 个 formula 互斥，未知 1 个单列不入图。组别等级构成不同，中位数差异不是因果效应。')]
    return specs


def main():
    specs=slide_content()
    before=digest(SOURCE)
    additions={};checks=[]
    with ZipFile(SOURCE) as source:
        parts={n:source.read(n) for n in source.namelist()}
    presentation=ET.fromstring(parts['ppt/presentation.xml'])
    size=presentation.find('p:sldSz',NS);width,height=int(size.get('cx'))/EMU,int(size.get('cy'))/EMU
    template=ET.fromstring(parts['ppt/slides/slide5.xml'])
    for index,spec in enumerate(specs,5):
        page=Page(template,width,height)
        page.shape('Background',0,0,width,height,fill='F8FAFC')
        page.shape('Part title',.55,.38,10.96,.53,text='Structural Characteristics and Statistical Analysis',
                   font=22,bold=True,color='1E293B')
        page.shape('Section number',11.72,.49,1.06,.28,text=f'5.{index-4} / 5.4',font=12,color='2563EB',bold=True)
        page.shape('Question',.55,1.03,12.20,.38,text=spec['question'],font=17,color='475569')
        page.shape('Figure card',.55,1.62,12.23,3.94,fill='FFFFFF',border='CBD5E1',rounded=True)
        path=HERE/'figures'/f"{spec['figure']}.png"
        page.picture(path,spec['question'])
        page.callout(.55,*spec['left']);page.callout(6.78,*spec['right'])
        page.shape('Metric and caveat',.55,7.03,12.20,.23,text=spec['footer'],font=9,color='64748B')
        page.shape('Data source',.55,7.32,12.20,.17,
                   text='来源：20261103-104209-L1-L3-L5-L8-both；结构特征与统计方法见配套 structural-analysis/report.md。',
                   font=8.2,color='64748B')
        additions[f'ppt/slides/slide{index}.xml']=xml(page.root)
        rels=ET.Element(f'{{{PKG}}}Relationships')
        node(rels,PKG,'Relationship',Id='rId1',Type=R+'/slideLayout',Target='../slideLayouts/slideLayout7.xml')
        node(rels,PKG,'Relationship',Id='rId2',Type=R+'/image',Target=f'../media/statistical_analysis_{index}.png')
        additions[f'ppt/slides/_rels/slide{index}.xml.rels']=xml(rels)
        additions[f'ppt/media/statistical_analysis_{index}.png']=path.read_bytes()
        checks.append(dict(page=index,question=spec['question'],figure=str(path),figure_sha256=digest(path),
                           text_boxes_checked=len(page.boxes)))
    ids=presentation.find('p:sldIdLst',NS)
    rels=ET.fromstring(parts['ppt/_rels/presentation.xml.rels'])
    next_id=max(int(r.get('Id')[3:]) for r in rels)+1
    next_slide_id=max(int(r.get('id')) for r in ids)+1
    content=ET.fromstring(parts['[Content_Types].xml'])
    if not any(e.get('Extension')=='png' for e in content):
        node(content,CT,'Default',Extension='png',ContentType='image/png')
    for index in range(6,9):
        node(ids,P,'sldId',id=next_slide_id,**{f'{{{R}}}id':f'rId{next_id}'})
        node(rels,PKG,'Relationship',Id=f'rId{next_id}',Type=R+'/slide',Target=f'slides/slide{index}.xml')
        node(content,CT,'Override',PartName=f'/ppt/slides/slide{index}.xml',
             ContentType='application/vnd.openxmlformats-officedocument.presentationml.slide+xml')
        next_id+=1;next_slide_id+=1
    additions['ppt/presentation.xml']=xml(presentation)
    additions['ppt/_rels/presentation.xml.rels']=xml(rels)
    additions['[Content_Types].xml']=xml(content)
    app=ET.fromstring(parts['docProps/app.xml'])
    app.find(f'{{{EP}}}Slides').text='8'
    heading=app.find(f'{{{EP}}}HeadingPairs/{{{VT}}}vector')
    list(heading)[-1].find(f'{{{VT}}}i4').text='8'
    titles=app.find(f'{{{EP}}}TitlesOfParts/{{{VT}}}vector')
    list(titles)[-1].text=specs[0]['question']
    for spec in specs[1:]:node(titles,VT,'lpstr').text=spec['question']
    titles.set('size',str(len(titles)))
    additions['docProps/app.xml']=xml(app)
    with ZipFile(OUTPUT,'w',compression=ZIP_DEFLATED) as dest:
        for name,data in parts.items():dest.writestr(name,additions.pop(name,data))
        for name,data in additions.items():dest.writestr(name,data)
    with ZipFile(OUTPUT) as dest:
        assert dest.testzip() is None
        all_names=set(dest.namelist())
        for name in all_names:
            if name.endswith(('.xml','.rels')):ET.fromstring(dest.read(name))
        changed=[n for n,b in parts.items() if b!=dest.read(n)]
        allowed={'[Content_Types].xml','docProps/app.xml','ppt/presentation.xml',
                 'ppt/_rels/presentation.xml.rels','ppt/slides/slide5.xml','ppt/slides/_rels/slide5.xml.rels'}
        assert set(changed)<=allowed,changed
        for index in range(1,5):
            for name in [f'ppt/slides/slide{index}.xml',f'ppt/slides/_rels/slide{index}.xml.rels']:
                assert parts[name]==dest.read(name),name
        new_presentation=ET.fromstring(dest.read('ppt/presentation.xml'))
        assert len(new_presentation.find('p:sldIdLst',NS))==8
        for index in range(5,9):
            root=ET.fromstring(dest.read(f'ppt/slides/slide{index}.xml'))
            assert len(root.findall('.//p:pic',NS))==1
            shape_ids=[e.get('id') for e in root.findall('.//p:cNvPr',NS)]
            assert len(shape_ids)==len(set(shape_ids))
            for run in root.findall('.//a:rPr',NS):
                assert run.find('a:latin',NS).get('typeface')=='Times New Roman'
                assert run.find('a:ea',NS).get('typeface')=='微软雅黑'
        # Every internal relationship resolves to an existing package entry.
        for name in all_names:
            if not name.endswith('.rels'):continue
            root=ET.fromstring(dest.read(name))
            base=PurePosixPath(name).parent.parent
            for rel in root:
                if rel.get('TargetMode')=='External':continue
                target=rel.get('Target')
                resolved=posixpath.normpath(str(base/target)).lstrip('/')
                assert resolved in all_names,(name,resolved)
    assert digest(SOURCE)==before
    validation=dict(source=str(SOURCE),source_sha256=before,output=str(OUTPUT),output_sha256=digest(OUTPUT),
                    first_four_slides_and_all_shared_style_parts_byte_identical=True,
                    changed_existing_parts=changed,total_pages=8,analysis_pages=checks,
                    native_text_fonts={'Chinese':'微软雅黑','Latin':'Times New Roman'},
                    figure_formats=['PNG','PDF'],zip_xml_and_relationships_checked=True,
                    scientific_charts_visually_inspected=True,native_office_render_performed=False)
    (HERE/'ppt_validation.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n')
    print(OUTPUT)


if __name__=='__main__':
    main()
