"""매뉴얼 목업 HTML → Word 문서(.docx).

표지 · 목차 · 쪽 번호 · 글꼴은 틀 문서에서 가져오고, 본문은 목업의 장으로 채운다.
목업에만 있는 것(작성 메모 aside.memo · .mockup-only · 그림 캡션 · 목업 목차 .toc)은 넣지 않는다.

    python build_docx.py <mockup.html> <out.docx> [--template 틀.docx]
        [--title "제목"] [--version "1.0.0"] [--date 2026-01-01] [--author "작성 부서"]
        [--append 목업.html[::장,장]] …

--template 를 주지 않으면 중립 틀(A4, 여백 위아래 907 · 좌우 1020 twips, 맑은 고딕 10.5pt, 아래 가운데 쪽 번호)을
만들어 쓴다. 틀 문서를 주면 첫 페이지 나누기 앞까지를 표지로 쓰고, 표지 글의 {{TITLE}} · {{VERSION}} · {{DATE}} ·
{{AUTHOR}} 를 인자 값으로 바꾼다(자리 표시는 한 번에 입력해 한 run 안에 있어야 한다).

목차는 필드만 넣는다 — 쪽 번호는 Word 에서 목차를 갱신해야 채워진다(update_docx.ps1 이 한다).
표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import datetime
import html
import os
import re
import shutil
import struct
import sys
import tempfile
import zipfile
from html.parser import HTMLParser

W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
IMG_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/image'
CONTENT_W = 9866  # twips: A4 11906 - 여백 1020 * 2
EMU_PER_TWIP = 635
TEXT_IND = 340  # 단계 · 본문 글자 칸의 왼쪽 들여쓰기(twips)
FULL_W = (CONTENT_W - TEXT_IND) * EMU_PER_TWIP  # 그림 최대 너비 = 글자 칸 너비
TAB_CENTER = (TEXT_IND + CONTENT_W) // 2  # 글자 칸 가운데(그림을 가운데 두는 탭 위치)
NARROW_W = 4680000  # 폭이 1500 px 보다 좁은 그림의 최대 너비(약 13 cm)
FONT = '맑은 고딕'


# ── 아주 작은 HTML 트리 ────────────────────────────────────────────────
class Node:
    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs or {}), parent, []

    @property
    def classes(self):
        return set((self.attrs.get('class') or '').split())

    def text(self):
        return ''.join(c if isinstance(c, str) else c.text() for c in self.children)

    def find_all(self, tag):
        for c in self.children:
            if isinstance(c, Node):
                if c.tag == tag:
                    yield c
                yield from c.find_all(tag)


class TreeBuilder(HTMLParser):
    VOID = {'img', 'br', 'meta', 'link', 'input', 'hr'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node('root')
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.children.append(n)
        if tag not in self.VOID:
            self.cur = n

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


# ── OOXML 조각 ───────────────────────────────────────────────────────
def esc(s):
    return html.escape(s, quote=False)


def run(text, bold=False, color='000000', size=None, font=None, italic=False):
    rpr = '<w:rFonts w:hint="eastAsia"/>' if not font else f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}" w:hint="eastAsia"/>'
    if bold:
        rpr += '<w:b/><w:bCs/>'
    if italic:
        rpr += '<w:i/><w:iCs/>'
    if color:
        rpr += f'<w:color w:val="{color}"/>'
    if size:
        rpr += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{esc(text)}</w:t></w:r>'


def brk():
    return '<w:r><w:br/></w:r>'


def para(runs, ppr=''):
    return f'<w:p><w:pPr>{ppr}</w:pPr>{runs}</w:p>'


def page_break():
    return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def inline_runs(node, bold=False, color='000000'):
    """p · li 안의 글자를 run 으로 — <b> 는 굵게, <br> 은 줄바꿈, <code> 는 그대로 글자."""
    out = []
    for c in node.children:
        if isinstance(c, str):
            t = re.sub(r'\s+', ' ', c)
            if t:
                out.append(run(t, bold=bold, color=color))
        elif c.tag == 'br':
            out.append(brk())
        elif c.tag in ('b', 'strong'):
            out.append(inline_runs(c, bold=True, color=color))
        elif c.tag in ('ul', 'ol', 'figure', 'img', 'div'):
            continue  # 하위 목록 · 그림은 문단 다음에 따로 넣는다
        else:
            out.append(inline_runs(c, bold=bold, color=color))
    s = ''.join(out)
    # 문단 앞 공백 정리 — 첫 글자 run 에서만 지운다(굵은 글씨로 시작하는 문단의 뒤 띄어쓰기를 지키려고)
    head = '<w:t xml:space="preserve">'
    k = s.find(head)
    if k >= 0:
        k += len(head)
        s = s[:k] + s[k:].lstrip()
    return s


def image_size(path):
    """PNG · JPEG 의 가로 · 세로(픽셀)."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return struct.unpack('>II', data[16:24])
    i = 2  # JPEG: SOFn 표지에서 크기를 읽는다
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        length = struct.unpack('>H', data[i + 2:i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack('>HH', data[i + 5:i + 9])
            return w, h
        i += 2 + length
    raise ValueError(f'image size unknown: {path}')


BOX_NOTE = ('F2F2F2', '7F7F7F')  # 안내 상자(회색)
BOX_WARN = ('FFF2CC', 'E6A700')  # 주의 상자(노랑)
PHOTO_W = 2160000  # 하위 목록 안 사진 너비(약 6 cm)
PAIR_W = 2520000   # 두 장 나란히 놓는 사진 한 장 너비(약 7 cm)
MAX_IMG_H = 3492000  # 그림 높이 상한 9.7 cm = 폭 13 cm 4:3 사진의 높이. 세로 사진도 이 높이로 맞춰 크기를 고르게 한다

# 단계 「1)」 · 하위 항목 「①」 번호 정의(abstractNum 의 첫 단계)
STEP_LVL = ('<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1)"/><w:lvlJc w:val="left"/>'
            f'<w:pPr><w:ind w:left="340" w:hanging="340"/></w:pPr><w:rPr><w:rFonts w:ascii="{FONT}" w:eastAsia="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/>'
            '<w:b/><w:bCs/></w:rPr></w:lvl>')
SUB_LVL = ('<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimalEnclosedCircle"/><w:lvlText w:val="%1"/><w:lvlJc w:val="left"/>'
           '<w:pPr><w:ind w:left="720" w:hanging="380"/></w:pPr><w:rPr><w:b/><w:bCs/></w:rPr></w:lvl>')


class Builder:
    def __init__(self, html_dir, numbering_xml, styles):
        self.html_dir = html_dir
        self.st = styles  # 쓰는 문단 스타일의 styleId: h1 · h2 · list · toc1
        self.body = []
        self.images = []  # (rId, media name, src path)
        self.nums = []  # 새 w:num (numId, abstractNumId, start)
        nums = [int(n) for n in re.findall(r'<w:num w:numId="(\d+)"', numbering_xml)]
        abss = [int(n) for n in re.findall(r'w:abstractNumId="(\d+)"', numbering_xml)]
        self.next_num = max(nums, default=0) + 1
        top_abs = max(abss, default=-1)
        self.step_abstract = str(top_abs + 1)
        self.sub_abstract = str(top_abs + 2)
        self.doc_pr = 1000
        self.merge_at = None  # 그림을 넣어도 되는 마지막 문단(단계 · 본문 · 줄표 항목)의 자리

    # 단계 목록 하나마다 시작 번호를 고정한 번호 정의를 새로 만든다.
    def new_list(self, start, sub=False):
        nid = self.next_num
        self.next_num += 1
        self.nums.append((nid, self.sub_abstract if sub else self.step_abstract, start))
        return nid

    def abstract_xml(self):
        # 단계 「1)」, 하위 항목 「①」 — 두 번호가 겹쳐 보이지 않게 꼴을 다르게 한다.
        return ''.join(f'<w:abstractNum w:abstractNumId="{aid}"><w:multiLevelType w:val="singleLevel"/>{lvl}</w:abstractNum>'
                       for aid, lvl in ((self.step_abstract, STEP_LVL), (self.sub_abstract, SUB_LVL)))

    def h1(self, text):
        self.body.append(page_break())
        self.body.append(para(run(text, bold=True, color='auto', size=28),
                              f'<w:pStyle w:val="{self.st["h1"]}"/><w:spacing w:before="200" w:after="100"/><w:rPr><w:color w:val="auto"/></w:rPr>'))

    def h2(self, text):
        self.body.append(para(run(text, bold=True, color='auto', size=23),
                              f'<w:pStyle w:val="{self.st["h2"]}"/><w:spacing w:before="240" w:after="80"/><w:rPr><w:color w:val="auto"/></w:rPr>'))

    def h3(self, text):
        # 절 안의 소제목 — 굵은 글자. 개요 수준 3이라 목차(1 ~ 2 수준)에는 나오지 않고,
        # update_docx.ps1 이 쪽 끝에 혼자 남았는지 본다.
        self.body.append(para(run(text, bold=True, color='auto', size=22),
                              '<w:widowControl/><w:spacing w:before="200" w:after="60"/><w:ind w:left="340"/><w:outlineLvl w:val="2"/><w:rPr><w:color w:val="auto"/></w:rPr>'))

    def text(self, runs, indent=True):
        ind = '<w:ind w:left="340"/>' if indent else ''
        self.body.append(para(runs, f'<w:widowControl/><w:spacing w:before="40" w:after="40"/>{ind}'))
        self.merge_at = len(self.body) - 1

    def step(self, runs, num_id):
        self.body.append(para(runs, f'<w:pStyle w:val="{self.st["list"]}"/><w:widowControl/><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num_id}"/></w:numPr><w:spacing w:before="40" w:after="40"/>'))
        self.merge_at = len(self.body) - 1

    def sub_step(self, runs, num_id):
        self.body.append(para(runs, f'<w:pStyle w:val="{self.st["list"]}"/><w:widowControl/><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num_id}"/></w:numPr><w:spacing w:before="40" w:after="20"/>'))
        self.merge_at = len(self.body) - 1

    def dash(self, runs):
        # 단계 아래 줄표 항목 — 글머리 기호 없이 「-」 만
        self.body.append(para(run('- ') + runs, '<w:widowControl/><w:spacing w:before="20" w:after="20"/><w:ind w:left="600" w:hanging="220"/>'))
        self.merge_at = len(self.body) - 1

    def warn(self, node):
        # 주의 상자 — 굵은 갈색 글자, 노란 바탕 · 테두리. 머리말 · 아이콘은 넣지 않는다.
        runs = inline_runs(node, bold=True, color='80340D')
        self.gap(20)
        self.box(runs, *BOX_WARN)
        self.gap(60)

    def box(self, runs, fill, border):
        # 테두리 상자 — 이어진 문단은 Word 가 한 상자로 합친다
        bdr = ''.join(f'<w:{s} w:val="single" w:sz="12" w:space="4" w:color="{border}"/>' for s in ('top', 'left', 'bottom', 'right'))
        self.body.append(para(runs, f'<w:widowControl/><w:pBdr>{bdr}</w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
                                    '<w:spacing w:before="0" w:after="0"/><w:ind w:left="200" w:right="100"/>'))

    def gap(self, after=80):
        self.body.append(para('', f'<w:spacing w:before="0" w:after="{after}"/>'))

    def image(self, srcs, width=None, indent=False):
        """그림. srcs 가 여럿이면 한 줄에 나란히 놓는다.

        바로 앞이 단계 · 본문 · 줄표 항목이면 그 문단 안에서 줄을 바꿔 넣는다. 이 문단에는
        「단락의 첫 줄 · 마지막 줄 분리 방지」(widowControl)를 켜 둔다 — 글이 3줄 이하면 글과 그림이 한 쪽에 같이 놓인다.
        그래도 갈라지는 곳 · 쪽 끝에 혼자 남은 소제목은 update_docx.ps1 이 Word 로 쪽을 나눠 보고 페이지 나누기를 넣는다.
        「다음 단락과 함께」 · 「줄 나누지 않음」은 쓰지 않는다: Word 가 번호 앞에 검은 네모(편집 기호)를 그려
        글머리 기호처럼 보인다.
        """
        srcs = [srcs] if isinstance(srcs, str) else srcs
        runs = run('   ').join(self.drawing(s, width) for s in srcs)
        if self.merge_at is not None and self.merge_at == len(self.body) - 1:
            last = self.body[-1]
            lead = '<w:r><w:br/></w:r>' + ('' if indent else '<w:r><w:tab/></w:r>')
            last = last[:-len('</w:p>')] + lead + runs + '</w:p>'
            # pPr 순서: pStyle → widowControl → numPr … → tabs → spacing
            tabs = '' if indent else f'<w:tabs><w:tab w:val="center" w:pos="{TAB_CENTER}"/></w:tabs>'
            last = re.sub(r'<w:spacing w:before="(\d+)" w:after="\d+"/>', lambda m: f'{tabs}<w:spacing w:before="{m.group(1)}" w:after="160"/>', last, count=1)
            self.body[-1] = last
            self.merge_at = None
            return
        ind = '<w:ind w:left="720"/>' if indent else ''
        self.body.append(para(runs, f'<w:spacing w:before="80" w:after="120"/>{ind}<w:jc w:val="{"left" if indent else "center"}"/>'))

    def drawing(self, src, width=None):
        path = os.path.join(self.html_dir, src)
        if not os.path.exists(path):
            raise SystemExit(f'그림 파일이 없다: {path}')
        w, h = image_size(path)
        cap = FULL_W if w >= 1500 else NARROW_W
        cx = width or min(cap, w * 9525)
        cy = round(cx * h / w)
        if MAX_IMG_H and cy > MAX_IMG_H:  # 세로로 긴 그림이 쪽 절반 넘게 차지하지 않게 높이를 묶는다(비율 유지)
            cx, cy = round(cx * MAX_IMG_H / cy), MAX_IMG_H
        ext = os.path.splitext(path)[1].lower().replace('.jpeg', '.jpg')
        rid = f'rIdImg{len(self.images) + 1}'
        name = f'manual_img_{len(self.images) + 1:02d}{ext}'
        self.images.append((rid, name, path))
        self.doc_pr += 1
        pid = self.doc_pr
        return (
            f'<w:r><w:rPr><w:noProof/></w:rPr><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
            f'<wp:docPr id="{pid}" name="그림 {pid}"/>'
            '<wp:cNvGraphicFramePr><a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/></wp:cNvGraphicFramePr>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            f'<pic:nvPicPr><pic:cNvPr id="{pid}" name="{name}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            '<a:ln w="6350"><a:solidFill><a:srgbClr val="D9DBE1"/></a:solidFill></a:ln></pic:spPr>'
            '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
        )

    def photo_slot(self, node, indent=False):
        # 아직 찍지 않은 사진 자리 — 점선 상자에 [라벨] 설명
        label_node = next(node.find_all('b'), None)
        label = label_node.text().strip() if label_node else '사진 자리'
        desc = re.sub(r'\s+', ' ', node.text()).strip()
        desc = desc[len(label):].strip() if desc.startswith(label) else desc
        bdr = ''.join(f'<w:{s} w:val="dashed" w:sz="8" w:space="6" w:color="9AA0AA"/>' for s in ('top', 'left', 'bottom', 'right'))
        ind = '<w:ind w:left="900" w:right="4200"/>' if indent else '<w:ind w:left="900" w:right="900"/>'
        self.body.append(para(run(f'[{label}] ', bold=True, color='4B5563') + run(desc, color='4B5563', italic=True),
                              f'<w:pBdr>{bdr}</w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="F6F7F9"/>'
                              f'<w:spacing w:before="160" w:after="160" w:line="600" w:lineRule="atLeast"/>{ind}<w:jc w:val="center"/>'))

    def table(self, node):
        rows = []
        for tr in node.find_all('tr'):
            cells = [c for c in tr.children if isinstance(c, Node) and c.tag in ('th', 'td')]
            rows.append([(c.tag == 'th', c) for c in cells])
        ncol = max((len(r) for r in rows), default=1)
        avail = CONTENT_W - TEXT_IND
        if ncol == 3:
            widths = [2000, 2200, avail - 2000 - 2200]  # 이름 · 짧은 값 · 긴 설명
        else:
            widths = [avail // ncol] * ncol
        grid = ''.join(f'<w:gridCol w:w="{w}"/>' for w in widths)
        out = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblInd w:w="340" w:type="dxa"/>'
               '<w:tblBorders>' + ''.join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
                                         for s in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')) +
               '</w:tblBorders><w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:left w:w="100" w:type="dxa"/>'
               '<w:bottom w:w="60" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>'
               f'<w:tblGrid>{grid}</w:tblGrid>']
        for r in rows:
            out.append('<w:tr>')
            for (is_th, c), w in zip(r, widths):
                shd = '<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/>' if is_th else ''
                out.append(f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shd}</w:tcPr>'
                           + para(inline_runs(c, bold=is_th), '<w:spacing w:before="0" w:after="0"/>') + '</w:tc>')
            out.append('</w:tr>')
        out.append('</w:tbl>')
        self.body.append(''.join(out))
        self.gap(120)

    def photos(self, node):
        for ph in node.children:
            if isinstance(ph, Node) and 'photo' in ph.classes:
                self.photo_slot(ph)


def kids(node, tag=None):
    return [c for c in node.children if isinstance(c, Node) and (tag is None or c.tag == tag)]


def walk_main(b: Builder, main: Node, chapters=None):
    """main 의 본문을 Word 문단으로. chapters 가 있으면 그 장(h1 「N. …」)의 내용만 넣는다."""
    chapter = None
    for n in main.children:
        if not isinstance(n, Node):
            continue
        cls = n.classes
        if 'mockup-only' in cls or 'memo' in cls or n.tag == 'aside' or 'toc' in cls or n.tag == 'script':
            continue
        if n.tag == 'h1':
            m = re.match(r'\s*(\d+)\.', n.text())
            chapter = int(m.group(1)) if m else None
        if chapters is not None and chapter not in chapters:
            continue
        if n.tag == 'h1':
            b.h1(n.text().strip())
        elif n.tag == 'h2':
            b.h2(n.text().strip())
        elif n.tag in ('h3', 'h4'):
            b.h3(n.text().strip())
        elif n.tag == 'ul' and 'dash' in cls:
            for li in kids(n, 'li'):
                b.dash(inline_runs(li))
        elif n.tag == 'p' and 'warn' in cls:
            b.warn(n)
        elif n.tag == 'p' and 'ref' in cls:
            # 안내 상자(회색) 한 줄
            b.gap(40)
            b.box(inline_runs(n), *BOX_NOTE)
            b.gap(80)
        elif n.tag == 'p':
            b.text(inline_runs(n))
        elif n.tag == 'ol' and 'steps' in cls:
            m = re.search(r'counter-reset:\s*s\s+(\d+)', n.attrs.get('style', ''))
            nid = b.new_list(int(m.group(1)) + 1 if m else 1)
            for li in kids(n, 'li'):
                b.step(inline_runs(li), nid)
                for c in kids(li):
                    if c.tag == 'ul' and 'dash' in c.classes:
                        for li2 in kids(c, 'li'):
                            b.dash(inline_runs(li2))
                    elif c.tag == 'ol' and 'sub' in c.classes:
                        sid = b.new_list(1, sub=True)
                        for li2 in kids(c, 'li'):
                            b.sub_step(inline_runs(li2), sid)
                            for g in kids(li2):
                                img = next(g.find_all('img'), None) if g.tag == 'figure' else None
                                if img is not None:
                                    b.image(img.attrs['src'], width=PHOTO_W, indent=True)
                                elif g.tag == 'div' and 'photo' in g.classes:
                                    b.photo_slot(g, indent=True)
        elif n.tag == 'figure':
            imgs = list(n.find_all('img'))
            if 'pair' in cls and imgs:
                b.image([i.attrs['src'] for i in imgs], width=PAIR_W)
            elif imgs:
                b.image(imgs[0].attrs['src'])
            elif 'data-docx-src' in n.attrs:
                # 목업 안 SVG 그림은 같은 그림을 찍어 둔 PNG(data-docx-src)로 넣는다
                b.image(n.attrs['data-docx-src'])
        elif n.tag == 'div' and 'once' in cls:
            # 안내 상자(회색): 굵은 첫 줄 + 설명
            title = ''.join(c for c in n.children if isinstance(c, str)).strip()
            sub = ' '.join(c.text().strip() for c in n.children if isinstance(c, Node))
            b.gap(40)
            b.box(run(title, bold=True, size=23) + brk() + run(sub), *BOX_NOTE)
            b.gap(80)
        elif n.tag == 'div' and 'ref' in cls:
            # 안내 상자(회색): 굵은 제목 + 본문(+ 줄표 항목)
            title_node = next((c for c in n.children if isinstance(c, Node) and c.tag == 'b'), None)
            ul = next((c for c in n.children if isinstance(c, Node) and c.tag == 'ul'), None)
            rest = Node('span')
            rest.children = [c for c in n.children if c is not title_node and c is not ul]
            b.gap(40)
            if title_node is not None:
                b.box(run(title_node.text().strip(), bold=True), *BOX_NOTE)
            body = inline_runs(rest)
            if body:
                b.box(body, *BOX_NOTE)
            if ul is not None:
                for li in kids(ul, 'li'):
                    b.box(run('- ') + inline_runs(li), *BOX_NOTE)
            b.gap(80)
        elif n.tag == 'table':
            b.table(n)
        elif n.tag == 'div' and 'photos' in cls:
            b.photos(n)


# ── 중립 틀 ──────────────────────────────────────────────────────────
NS_MAP = {
    'w': W_NS, 'r': R_NS,
    'wp': 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'pic': 'http://schemas.openxmlformats.org/drawingml/2006/picture',
}
NS_DECL = ' '.join(f'xmlns:{p}="{u}"' for p, u in NS_MAP.items())
XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

STYLE_DEFS = {
    # 이름(w:name) → (기본 styleId, 정의 본문)
    'heading 1': ('Heading1', '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/>'
                              '<w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr>'),
    'heading 2': ('Heading2', '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/>'
                              '<w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:sz w:val="26"/><w:szCs w:val="26"/></w:rPr>'),
    'List Paragraph': ('ListParagraph', '<w:basedOn w:val="Normal"/><w:qFormat/>'),
    'toc 1': ('TOC1', '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:autoRedefine/><w:uiPriority w:val="39"/><w:unhideWhenUsed/>'),
    'toc 2': ('TOC2', '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:autoRedefine/><w:uiPriority w:val="39"/><w:unhideWhenUsed/>'
                      '<w:pPr><w:ind w:left="220"/></w:pPr>'),
}


def neutral_styles():
    styles = ''.join(f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>{body}</w:style>'
                     for name, (sid, body) in STYLE_DEFS.items())
    return (XML_HEAD + f'<w:styles xmlns:w="{W_NS}"><w:docDefaults><w:rPrDefault><w:rPr>'
            f'<w:rFonts w:ascii="{FONT}" w:eastAsia="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/>'
            '<w:sz w:val="21"/><w:szCs w:val="21"/><w:lang w:val="en-US" w:eastAsia="ko-KR" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>'
            '<w:pPrDefault/></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/>'
            '<w:pPr><w:widowControl w:val="0"/><w:wordWrap w:val="0"/><w:autoSpaceDE w:val="0"/><w:autoSpaceDN w:val="0"/></w:pPr></w:style>'
            '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont"><w:name w:val="Default Paragraph Font"/>'
            '<w:uiPriority w:val="1"/><w:semiHidden/><w:unhideWhenUsed/></w:style>'
            + styles + '</w:styles>')


def neutral_cover():
    """표지 — 자리 표시({{…}})는 build 가 인자 값으로 바꾼다."""
    blank = para('', '<w:spacing w:before="0" w:after="0"/>')
    return (blank * 8
            + para(run('{{TITLE}}', bold=True, size=56), '<w:spacing w:before="0" w:after="400"/><w:jc w:val="center"/>')
            + para(run('버전 {{VERSION}}', size=28), '<w:spacing w:before="0" w:after="120"/><w:jc w:val="center"/>')
            + para(run('최종 수정일: {{DATE}}', size=24), '<w:spacing w:before="0" w:after="120"/><w:jc w:val="center"/>')
            + blank * 6
            + para(run('{{AUTHOR}}', size=24), '<w:spacing w:before="0" w:after="0"/><w:jc w:val="center"/>'))


def write_neutral_template(path):
    """A4 · 여백 907/1020 · 맑은 고딕 10.5pt · 아래 가운데 쪽 번호(표지 제외) 틀."""
    sect = ('<w:sectPr><w:footerReference w:type="default" r:id="rIdFooter1"/>'
            '<w:pgSz w:w="11906" w:h="16838" w:code="9"/>'
            '<w:pgMar w:top="907" w:right="1020" w:bottom="907" w:left="1020" w:header="708" w:footer="708" w:gutter="0"/>'
            '<w:cols w:space="720"/><w:titlePg/><w:docGrid w:linePitch="360"/></w:sectPr>')
    document = XML_HEAD + f'<w:document {NS_DECL}><w:body>' + neutral_cover() + page_break() + sect + '</w:body></w:document>'
    footer = (XML_HEAD + f'<w:ftr xmlns:w="{W_NS}" xmlns:r="{R_NS}"><w:p><w:pPr><w:jc w:val="center"/><w:rPr><w:sz w:val="20"/></w:rPr></w:pPr>'
              '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
              '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:t>1</w:t></w:r>'
              '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>')
    numbering = XML_HEAD + f'<w:numbering xmlns:w="{W_NS}"></w:numbering>'
    settings = (XML_HEAD + f'<w:settings xmlns:w="{W_NS}"><w:defaultTabStop w:val="800"/>'
                '<w:characterSpacingControl w:val="doNotCompress"/><w:compat><w:compatSetting w:name="compatibilityMode" '
                'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>')
    doc_rels = (XML_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rIdStyles" Type="{R_NS}/styles" Target="styles.xml"/>'
                f'<Relationship Id="rIdNumbering" Type="{R_NS}/numbering" Target="numbering.xml"/>'
                f'<Relationship Id="rIdSettings" Type="{R_NS}/settings" Target="settings.xml"/>'
                f'<Relationship Id="rIdFooter1" Type="{R_NS}/footer" Target="footer1.xml"/>'
                '</Relationships>')
    root_rels = (XML_HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 f'<Relationship Id="rId1" Type="{R_NS}/officeDocument" Target="word/document.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                 f'<Relationship Id="rId3" Type="{R_NS}/extended-properties" Target="docProps/app.xml"/>'
                 '</Relationships>')
    wml = 'application/vnd.openxmlformats-officedocument.wordprocessingml'
    content_types = (XML_HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Default Extension="png" ContentType="image/png"/>'
                     f'<Override PartName="/word/document.xml" ContentType="{wml}.document.main+xml"/>'
                     f'<Override PartName="/word/styles.xml" ContentType="{wml}.styles+xml"/>'
                     f'<Override PartName="/word/numbering.xml" ContentType="{wml}.numbering+xml"/>'
                     f'<Override PartName="/word/settings.xml" ContentType="{wml}.settings+xml"/>'
                     f'<Override PartName="/word/footer1.xml" ContentType="{wml}.footer+xml"/>'
                     '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                     '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
                     '</Types>')
    core = (XML_HEAD + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title></dc:title><dc:creator></dc:creator>'
            '<cp:lastModifiedBy></cp:lastModifiedBy></cp:coreProperties>')
    app = (XML_HEAD + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
           '<Application>Microsoft Office Word</Application></Properties>')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', root_rels)
        z.writestr('word/document.xml', document)
        z.writestr('word/_rels/document.xml.rels', doc_rels)
        z.writestr('word/styles.xml', neutral_styles())
        z.writestr('word/numbering.xml', numbering)
        z.writestr('word/settings.xml', settings)
        z.writestr('word/footer1.xml', footer)
        z.writestr('docProps/core.xml', core)
        z.writestr('docProps/app.xml', app)


# ── 틀 문서 다루기 ────────────────────────────────────────────────────
def read(path):
    with open(path, encoding='utf8') as f:
        return f.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf8') as f:
        f.write(text)


def ensure_styles(styles_xml):
    """쓰는 문단 스타일의 styleId 를 이름으로 찾는다. 틀에 없으면 중립 정의를 더한다."""
    ids = {}
    for key, name in (('h1', 'heading 1'), ('h2', 'heading 2'), ('list', 'List Paragraph'), ('toc1', 'toc 1'), ('toc2', 'toc 2')):
        m = re.search(r'<w:style [^>]*w:styleId="([^"]+)"[^>]*>\s*<w:name w:val="%s"/>' % re.escape(name), styles_xml, re.I)
        if m:
            ids[key] = m.group(1)
            continue
        sid, body = STYLE_DEFS[name]
        while f'w:styleId="{sid}"' in styles_xml:
            sid += 'X'
        styles_xml = styles_xml.replace('</w:styles>', f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>{body}</w:style></w:styles>')
        ids[key] = sid
    return styles_xml, ids


def ensure_numbering(tmp):
    """numbering.xml 이 없는 틀이면 빈 것을 만들고 관계 · 콘텐츠 형식을 단다."""
    num_path = os.path.join(tmp, 'word', 'numbering.xml')
    if os.path.exists(num_path):
        return num_path
    write(num_path, XML_HEAD + f'<w:numbering xmlns:w="{W_NS}"></w:numbering>')
    rels_path = os.path.join(tmp, 'word', '_rels', 'document.xml.rels')
    rels = read(rels_path)
    rels = rels.replace('</Relationships>', f'<Relationship Id="rIdNumberingAdded" Type="{R_NS}/numbering" Target="numbering.xml"/></Relationships>')
    write(rels_path, rels)
    ct_path = os.path.join(tmp, '[Content_Types].xml')
    ct = read(ct_path)
    ct = ct.replace('</Types>', '<Override PartName="/word/numbering.xml" '
                    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/></Types>')
    write(ct_path, ct)
    return num_path


def fill_placeholders(xml, values):
    def sub(m):
        t = m.group(2)
        for k, v in values.items():
            t = t.replace('{{%s}}' % k, esc(v))
        return m.group(1) + t + m.group(3)
    return re.sub(r'(<w:t(?: [^>]*)?>)([^<]*)(</w:t>)', sub, xml)


def set_core_props(tmp, title, author):
    core_path = os.path.join(tmp, 'docProps', 'core.xml')
    if not os.path.exists(core_path):
        return
    core = read(core_path)
    for tag, val in (('dc:title', title), ('dc:creator', author), ('cp:lastModifiedBy', author)):
        core = re.sub(r'<%s(?: [^>]*)?(?:/>|>.*?</%s>)' % (tag, tag), f'<{tag}>{esc(val)}</{tag}>', core, flags=re.S)
    # 틀의 다른 사람 · 회사 값이 남지 않게 지운다
    for tag in ('cp:keywords', 'dc:subject', 'dc:description', 'cp:category'):
        core = re.sub(r'<%s(?: [^>]*)?(?:/>|>.*?</%s>)' % (tag, tag), '', core, flags=re.S)
    write(core_path, core)
    app_path = os.path.join(tmp, 'docProps', 'app.xml')
    if os.path.exists(app_path):
        app = read(app_path)
        app = re.sub(r'<(Company|Manager)>.*?</\1>', '', app, flags=re.S)
        write(app_path, app)


def prune_template_media(tmp, doc):
    """틀의 그림 중 새 본문(표지 포함)에서 쓰지 않는 것을 관계 · 파일에서 뺀다."""
    rels_path = os.path.join(tmp, 'word', '_rels', 'document.xml.rels')
    rels = read(rels_path)

    def keep(m):
        rid = re.search(r'Id="([^"]+)"', m.group(0)).group(1)
        return m.group(0) if re.search(r'r:(?:embed|id|link)="%s"' % re.escape(rid), doc) else ''
    rels = re.sub(r'<Relationship [^>]*Type="%s"[^>]*/>' % re.escape(IMG_REL), keep, rels)
    write(rels_path, rels)
    used = set()
    rel_dir = os.path.join(tmp, 'word', '_rels')
    for f in os.listdir(rel_dir):
        text = rels if f == 'document.xml.rels' else read(os.path.join(rel_dir, f))
        used.update(os.path.basename(t) for t in re.findall(r'Target="media/([^"]+)"', text))
    media = os.path.join(tmp, 'word', 'media')
    if os.path.isdir(media):
        for f in os.listdir(media):
            if f not in used:
                os.remove(os.path.join(media, f))
    return rels


def main():
    ap = argparse.ArgumentParser(description='매뉴얼 목업 HTML 을 Word(.docx)로 만든다.')
    ap.add_argument('html', help='목업 HTML(본문은 <main> 안)')
    ap.add_argument('out', help='만들 .docx')
    ap.add_argument('--template', help='틀 .docx(표지 · 머리글 · 바닥글 · 스타일). 없으면 중립 틀')
    ap.add_argument('--title', default='작업 매뉴얼', help='표지 제목 · 문서 속성 제목')
    ap.add_argument('--version', default='1.0.0', help='표지 버전')
    ap.add_argument('--date', default=datetime.date.today().isoformat(), help='표지 최종 수정일(기본 오늘)')
    ap.add_argument('--author', default='', help='표지 작성자 줄 · 문서 속성 작성자(기본 비움)')
    ap.add_argument('--toc-title', default='목차', help='목차 쪽 제목')
    ap.add_argument('--append', action='append', default=[], metavar='HTML[::장,장]',
                    help='뒤에 이어 붙일 목업 HTML(여러 번 줄 수 있다). 「파일::5」처럼 장 번호를 붙이면 그 장만 넣는다')
    ap.add_argument('--max-img-h', type=int, default=MAX_IMG_H, metavar='EMU',
                    help='그림 높이 상한(EMU, 기본 3492000 = 9.7 cm). 0 이면 묶지 않는다')
    ap.add_argument('--update-fields-on-open', action='store_true',
                    help='Word 가 열 때 목차 · 필드를 갱신하라고 묻게 한다(update_docx.ps1 을 못 쓸 때)')
    a = ap.parse_args()
    globals()['MAX_IMG_H'] = a.max_img_h

    for p in [a.html, *(s.partition('::')[0] for s in a.append), *([a.template] if a.template else [])]:
        if not os.path.exists(p):
            raise SystemExit(f'파일이 없다: {p}')

    tmp = tempfile.mkdtemp(prefix='manual-docx-')
    try:
        if a.template:
            with zipfile.ZipFile(a.template) as z:
                z.extractall(tmp)
        else:
            neutral = os.path.join(tmp, '_neutral.docx')
            write_neutral_template(neutral)
            with zipfile.ZipFile(neutral) as z:
                z.extractall(tmp)
            os.remove(neutral)
        doc_path = os.path.join(tmp, 'word', 'document.xml')
        styles_path = os.path.join(tmp, 'word', 'styles.xml')
        num_path = ensure_numbering(tmp)
        doc = read(doc_path)
        numbering = read(num_path)
        styles, style_ids = ensure_styles(read(styles_path))
        write(styles_path, styles)

        b = Builder(os.path.dirname(os.path.abspath(a.html)), numbering, style_ids)
        for spec in [a.html, *a.append]:
            path, _, chs = spec.partition('::')
            chapters = {int(c) for c in chs.split(',') if c.strip()} or None
            tree = TreeBuilder()
            tree.feed(read(path))
            main_node = next(tree.root.find_all('main'), None)
            if main_node is None:
                raise SystemExit(f'<main> 이 없다: {path}')
            b.html_dir = os.path.dirname(os.path.abspath(path))  # 그림 경로는 그 HTML 기준
            walk_main(b, main_node, chapters)

        # 본문: 표지(틀의 첫 페이지 나누기 앞) + 목차 + 장들 + 마지막 sectPr
        head, body, tail = re.match(r'(.*<w:body>)(.*)(</w:body>.*)', doc, re.S).groups()
        blocks = re.findall(r'(<w:p[ >].*?</w:p>|<w:p/>|<w:tbl>.*?</w:tbl>|<w:sectPr.*?</w:sectPr>)', body, re.S)
        cover_end = next((i for i, p in enumerate(blocks) if '<w:br w:type="page"/>' in p), None)
        if cover_end is None:
            raise SystemExit('틀 문서에 표지 뒤 페이지 나누기가 없다 — 표지 끝에 페이지 나누기를 넣는다')
        cover = ''.join(blocks[:cover_end])
        cover = fill_placeholders(cover, {'TITLE': a.title, 'VERSION': a.version, 'DATE': a.date, 'AUTHOR': a.author})
        sect = blocks[-1] if blocks[-1].startswith('<w:sectPr') else ''
        toc_title = para(run(a.toc_title, bold=True, size=32), '<w:spacing w:before="200" w:after="240"/>')
        toc = (f'<w:p><w:pPr><w:pStyle w:val="{style_ids["toc1"]}"/><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9856"/></w:tabs></w:pPr>'
               '<w:r><w:fldChar w:fldCharType="begin" w:dirty="true"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\o "1-2" \\h \\z \\u </w:instrText></w:r>'
               '<w:r><w:fldChar w:fldCharType="separate"/></w:r>' + run('(목차는 Word 에서 갱신하면 채워집니다)', color='808080') +
               '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
        new_body = cover + page_break() + toc_title + toc + ''.join(b.body) + sect
        doc = head + new_body + tail
        # 그림 · 관계 이름공간이 틀 문서 루트에 없으면 단다
        root = re.search(r'<w:document[^>]*>', doc).group(0)
        add_ns = ''.join(f' xmlns:{p}="{u}"' for p, u in NS_MAP.items() if f'xmlns:{p}=' not in root)
        if add_ns:
            doc = doc.replace(root, root[:-1] + add_ns + '>', 1)
        write(doc_path, doc)

        # 그림: 틀에서 쓰지 않게 된 그림은 빼고 새 그림을 넣는다
        rels = prune_template_media(tmp, doc)
        media = os.path.join(tmp, 'word', 'media')
        os.makedirs(media, exist_ok=True)
        add = ''
        for rid, name, src in b.images:
            shutil.copyfile(src, os.path.join(media, name))
            add += f'<Relationship Id="{rid}" Type="{IMG_REL}" Target="media/{name}"/>'
        rels = rels.replace('</Relationships>', add + '</Relationships>')
        write(os.path.join(tmp, 'word', '_rels', 'document.xml.rels'), rels)

        # 번호: 목록마다 시작 번호를 고정한 w:num. 단계 · 하위 항목 정의는 abstractNum 들 끝(w:num 앞)에 둔다(스키마 순서).
        nums = ''.join(f'<w:num w:numId="{nid}"><w:abstractNumId w:val="{aid}"/>'
                       f'<w:lvlOverride w:ilvl="0"><w:startOverride w:val="{start}"/></w:lvlOverride></w:num>' for nid, aid, start in b.nums)
        k = numbering.find('<w:num ')
        if k < 0:
            k = numbering.index('</w:numbering>')
        numbering = numbering[:k] + b.abstract_xml() + numbering[k:]
        numbering = numbering.replace('</w:numbering>', nums + '</w:numbering>')
        write(num_path, numbering)

        # 그림 콘텐츠 형식(png · jpg)
        ct_path = os.path.join(tmp, '[Content_Types].xml')
        ct = read(ct_path)
        for ext, typ in (('png', 'image/png'), ('jpg', 'image/jpeg')):
            if f'Extension="{ext}"' not in ct and f'Extension="{ext.upper()}"' not in ct:
                ct = ct.replace('<Default ', f'<Default Extension="{ext}" ContentType="{typ}"/><Default ', 1)
        write(ct_path, ct)

        set_core_props(tmp, a.title, a.author)
        if a.update_fields_on_open:
            s_path = os.path.join(tmp, 'word', 'settings.xml')
            if os.path.exists(s_path):
                s = read(s_path)
                if '<w:updateFields' not in s:
                    s = re.sub(r'(<w:settings[^>]*>)', r'\1<w:updateFields w:val="true"/>', s, count=1)
                    write(s_path, s)

        if os.path.exists(a.out):
            os.remove(a.out)
        out_dir = os.path.dirname(os.path.abspath(a.out))
        os.makedirs(out_dir, exist_ok=True)
        with zipfile.ZipFile(a.out, 'w', zipfile.ZIP_DEFLATED) as z:
            # [Content_Types].xml 을 맨 앞에 둔다(일부 읽기 프로그램이 요구한다)
            z.write(os.path.join(tmp, '[Content_Types].xml'), '[Content_Types].xml')
            for dp, _, files in os.walk(tmp):
                for f in files:
                    full = os.path.join(dp, f)
                    rel = os.path.relpath(full, tmp).replace(os.sep, '/')
                    if rel != '[Content_Types].xml':
                        z.write(full, rel)
        print(f'wrote {a.out}: {len(b.images)} images, {len(b.nums)} step lists')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
