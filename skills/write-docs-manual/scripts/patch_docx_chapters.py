"""기존 매뉴얼 docx 에서 고른 장만 새 빌드의 같은 장으로 바꿔 끼운다 — 나머지 장(사람이 Word 에서 고친 곳 포함)은 그대로 둔다.

    python patch_docx_chapters.py <기존.docx> <새 빌드(build_docx.py 출력).docx> <출력.docx> --chapters 2,5

장은 본문의 장 제목(「제목 1」 스타일, 글이 「N. 」 또는 「부록 N.」으로 시작) 문단부터 다음 장 제목 앞까지다. 장 끝의 페이지 나누기 ·
빈 문단은 바꾸지 않는다(장마다 새 쪽에서 시작하므로 다른 장의 쪽 배치는 그대로다). 바꾼 장 안의 그림 · 번호 정의 · 그림 id 는
기존 파일에 새로 매긴다. 그 뒤 `update_docx.ps1 -Chapters 2,5` 로 바꾼 장만 쪽을 다듬고 목차 · PDF 를 갱신한다.

출력 파일이 이미 있으면(기존 파일을 덮어쓸 때 포함) 쓰기 전에 백업 폴더에 복사한다. 쓴 뒤에는 바꾼 장 밖의 글을 기존 파일과
비교하고, 다르면 오류(종료 코드 1)로 알린다. 표준 라이브러리만 쓴다.
"""
import argparse
import datetime
import os
import re
import shutil
import sys
import zipfile

TAG = re.compile(r'<(/?)([A-Za-z][\w.-]*:[\w.-]+|[A-Za-z][\w.-]*)((?:[^>"\']|"[^"]*"|\'[^\']*\')*?)(/?)>')
CHAPTER_RE = re.compile(r'(부록\s*)?(\d+)\.\s')
PAGE_BREAK = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def top_level(body):
    """<w:body> 안의 맨 위 요소들 — (시작, 끝) 목록."""
    out, depth, start = [], 0, None
    for m in TAG.finditer(body):
        closing, selfclose = m.group(1) == '/', m.group(4) == '/'
        if closing:
            depth -= 1
            if depth == 0:
                out.append((start, m.end()))
        elif selfclose:
            if depth == 0:
                out.append((m.start(), m.end()))
        else:
            if depth == 0:
                start = m.start()
            depth += 1
    return out


def text_of(xml):
    return ''.join(re.findall(r'<w:t(?: [^>]*)?>([^<]*)</w:t>', xml))


def is_para(el):
    return re.match(r'<w:p[ >/]', el) is not None


def heading1_ids(styles_xml):
    """「heading 1」 스타일의 styleId 들(틀마다 다르다: Heading1, 1 등)."""
    ids = set(re.findall(r'<w:style [^>]*w:styleId="([^"]+)"[^>]*>\s*<w:name w:val="heading 1"/>', styles_xml, re.I))
    return ids or {'Heading1', '1'}


def style_names(styles_xml):
    return {m.group(1): m.group(2) for m in re.finditer(r'<w:style [^>]*w:styleId="([^"]+)"[^>]*>\s*<w:name w:val="([^"]+)"/>', styles_xml)}


def chapter_key(el, h1_ids):
    if not is_para(el):
        return None
    m = re.search(r'<w:pStyle w:val="([^"]+)"/>', el)
    if not m or m.group(1) not in h1_ids:
        return None
    t = text_of(el).strip()
    m = CHAPTER_RE.match(t)
    if not m:
        return None
    return ('A' if m.group(1) else '') + m.group(2)


def is_filler(el):
    """장 끝의 페이지 나누기 · 빈 문단(글 · 그림 없음)."""
    return is_para(el) and not text_of(el).strip() and '<w:drawing' not in el and '<w:sectPr' not in el


def split_doc(doc):
    b0 = doc.index('<w:body>') + len('<w:body>')
    b1 = doc.rindex('</w:body>')
    body = doc[b0:b1]
    spans = top_level(body)
    # 요소 사이에는 공백만 있어야 한다 — 아니면 나누기가 틀렸다
    edges = [0] + [x for s, e in spans for x in (s, e)] + [len(body)]
    for g0, g1 in zip(edges[::2], edges[1::2]):
        if body[g0:g1].strip():
            raise SystemExit(f'본문을 요소로 나누지 못했다: {body[g0:g0 + 80]!r}')
    return doc[:b0], [body[s:e] for s, e in spans], doc[b1:]


def chapter_ranges(els, h1_ids):
    """장 → (제목 자리, 장 내용 끝, 다음 장 제목 자리)."""
    heads = [(i, chapter_key(e, h1_ids)) for i, e in enumerate(els)]
    heads = [(i, k) for i, k in heads if k]
    ranges = {}
    for n, (i, k) in enumerate(heads):
        nxt = heads[n + 1][0] if n + 1 < len(heads) else next(j for j in range(len(els) - 1, -1, -1) if els[j].startswith('<w:sectPr'))
        end = nxt
        while end > i + 1 and is_filler(els[end - 1]):
            end -= 1
        ranges[k] = (i, end, nxt)
    return ranges


def outside_text(doc, h1_ids, keys):
    """고른 장 밖의 글 줄 목록(비교용)."""
    _, els, _ = split_doc(doc)
    r = chapter_ranges(els, h1_ids)
    skip = set()
    for k in keys:
        if k in r:
            skip.update(range(r[k][0], r[k][1]))
    return [text_of(e).strip() for i, e in enumerate(els) if i not in skip and text_of(e).strip()]


def backup(path, backup_dir):
    os.makedirs(backup_dir, exist_ok=True)
    stem, ext = os.path.splitext(os.path.basename(path))
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    dst = os.path.join(backup_dir, f'{stem}-{stamp}{ext}')
    shutil.copy2(path, dst)
    return dst


def main():
    ap = argparse.ArgumentParser(description='기존 docx 의 고른 장만 새 빌드의 같은 장으로 바꾼다.')
    ap.add_argument('base', help='기존 .docx(사람이 고친 판)')
    ap.add_argument('new', help='새 빌드 .docx(build_docx.py 출력)')
    ap.add_argument('out', help='출력 .docx(기존 파일과 같은 경로여도 된다 — 먼저 백업한다)')
    ap.add_argument('--chapters', required=True, help='바꿀 장(쉼표로 나눔, 예: 2,5 · 부록 1 은 A1)')
    ap.add_argument('--backup-dir', help='백업 폴더(기본: 출력 파일 옆 backup/)')
    ap.add_argument('--no-backup', action='store_true', help='출력 파일이 있어도 백업하지 않는다')
    a = ap.parse_args()
    want = [c.strip() for c in a.chapters.split(',') if c.strip()]
    for p in (a.base, a.new):
        if not os.path.exists(p):
            raise SystemExit(f'파일이 없다: {p}')

    zb, zn = zipfile.ZipFile(a.base), zipfile.ZipFile(a.new)
    bdoc = zb.read('word/document.xml').decode('utf-8')
    ndoc = zn.read('word/document.xml').decode('utf-8')
    brels = zb.read('word/_rels/document.xml.rels').decode('utf-8')
    nrels = zn.read('word/_rels/document.xml.rels').decode('utf-8')
    if 'word/numbering.xml' not in zb.namelist():
        raise SystemExit('기존 파일에 numbering.xml 이 없다 — build_docx.py 로 만든 파일이 아니다')
    bnum = zb.read('word/numbering.xml').decode('utf-8')
    nnum = zn.read('word/numbering.xml').decode('utf-8')
    bstyles = zb.read('word/styles.xml').decode('utf-8')
    nstyles = zn.read('word/styles.xml').decode('utf-8')
    ct = zb.read('[Content_Types].xml').decode('utf-8')
    b_h1, n_h1 = heading1_ids(bstyles), heading1_ids(nstyles)

    # 새 빌드의 스타일 id → 기존 파일에서 같은 이름의 스타일 id(틀이 달라 id 가 다를 수 있다)
    b_by_name = {v.lower(): k for k, v in style_names(bstyles).items()}
    style_map = {sid: b_by_name[name.lower()] for sid, name in style_names(nstyles).items() if name.lower() in b_by_name}

    bhead, bels, btail = split_doc(bdoc)
    _, nels, _ = split_doc(ndoc)
    br, nr = chapter_ranges(bels, b_h1), chapter_ranges(nels, n_h1)
    for k in want:
        if k not in nr:
            raise SystemExit(f'장 {k} 를 새 빌드에서 찾지 못했다 — 새 빌드: {sorted(nr)}')
    # 기존 파일에 없는 장(예: 새로 만든 부록)은 맨 끝에 덧붙인다 — 새 빌드에서도 기존 장보다 모두 뒤에 있어야 한다
    added = sorted((k for k in want if k not in br), key=lambda c: nr[c][0])
    if added:
        last_existing = max((nr[k][0] for k in br if k in nr), default=-1)
        early = [k for k in added if nr[k][0] < last_existing]
        if early:
            raise SystemExit(f'장 {early} 는 기존 장 사이에 들어가야 한다 — 이 스크립트는 맨 끝에만 덧붙인다')

    next_doc_pr = max([int(x) for x in re.findall(r'<wp:docPr id="(\d+)"', bdoc)] or [0]) + 1000
    next_num = max([int(x) for x in re.findall(r'<w:num w:numId="(\d+)"', bnum)] or [0]) + 1
    next_abs = max([int(x) for x in re.findall(r'w:abstractNumId="(\d+)"', bnum)] or [-1]) + 1
    rel_targets = dict(re.findall(r'<Relationship Id="([^"]+)"[^>]*Target="([^"]+)"', nrels))
    add_rels, add_media, add_nums, add_abs = [], {}, [], []
    abs_map = {}

    def lvl0(abstract_xml):
        """첫 단계 번호의 꼴 — 번호 형식 · 글 · 들여쓰기."""
        m = re.search(r'<w:lvl w:ilvl="0"[^>]*>(.*?)</w:lvl>', abstract_xml, re.S)
        lv = m.group(1) if m else ''
        return tuple((re.search(p, lv) or [None, None])[1] for p in (
            r'<w:numFmt w:val="([^"]+)"', r'<w:lvlText w:val="([^"]*)"', r'<w:ind ([^>]*)/>'))

    def abstract(numbering, aid):
        m = re.search(r'<w:abstractNum [^>]*w:abstractNumId="%s"[^>]*>.*?</w:abstractNum>' % aid, numbering, re.S)
        return m.group(0) if m else None

    # Word 는 저장할 때 abstractNum 번호를 다시 매긴다(쓰는 것만 0, 1, …) — 번호가 아니라 꼴이 같은 정의를 찾는다
    base_abs = {m.group(1): m.group(0) for m in re.finditer(r'<w:abstractNum [^>]*w:abstractNumId="(\d+)"[^>]*>.*?</w:abstractNum>', bnum, re.S)}

    def map_abstract(aid):
        nonlocal next_abs
        if aid in abs_map:
            return abs_map[aid]
        n_abs = abstract(nnum, aid)
        same = [bid for bid, x in base_abs.items() if lvl0(x) == lvl0(n_abs)]
        if same:
            abs_map[aid] = same[0]
        else:
            new_id = str(next_abs)
            next_abs += 1
            add_abs.append(re.sub(r'w:abstractNumId="%s"' % aid, f'w:abstractNumId="{new_id}"', n_abs, count=1))
            abs_map[aid] = new_id
        return abs_map[aid]

    num_map = {}

    def map_num(m):
        nonlocal next_num
        old = m.group(1)
        if old not in num_map:
            nm = re.search(r'<w:num w:numId="%s"[^>]*>.*?</w:num>' % old, nnum, re.S)
            if not nm:
                raise SystemExit(f'새 빌드에 번호 정의 {old} 가 없다')
            num_xml = nm.group(0)
            aid = re.search(r'<w:abstractNumId w:val="(\d+)"/>', num_xml).group(1)
            new_aid = map_abstract(aid)
            new_id = str(next_num)
            next_num += 1
            num_xml = re.sub(r'w:numId="%s"' % old, f'w:numId="{new_id}"', num_xml, count=1)
            num_xml = num_xml.replace(f'<w:abstractNumId w:val="{aid}"/>', f'<w:abstractNumId w:val="{new_aid}"/>')
            add_nums.append(num_xml)
            num_map[old] = new_id
        return f'<w:numId w:val="{num_map[old]}"/>'

    rid_map = {}

    def map_rid(m):
        attr, old = m.group(1), m.group(2)
        if old not in rid_map:
            target = rel_targets[old]
            ext = os.path.splitext(target)[1]
            name = f'media/patch_{len(rid_map) + 1:02d}{ext}'
            new = f'rIdPatch{len(rid_map) + 1}'
            add_media['word/' + name] = zn.read('word/' + target)
            add_rels.append(f'<Relationship Id="{new}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="{name}"/>')
            rid_map[old] = new
        return f'{attr}="{rid_map[old]}"'

    def map_docpr(m):
        nonlocal next_doc_pr
        next_doc_pr += 1
        return f'<wp:docPr id="{next_doc_pr}"'

    def map_style(m):
        return f'<w:pStyle w:val="{style_map.get(m.group(1), m.group(1))}"/>'

    def remap(xml):
        xml = re.sub(r'<w:numId w:val="(\d+)"/>', map_num, xml)
        xml = re.sub(r'(r:embed|r:id|r:link)="([^"]+)"', map_rid, xml)
        xml = re.sub(r'<wp:docPr id="\d+"', map_docpr, xml)
        return re.sub(r'<w:pStyle w:val="([^"]+)"/>', map_style, xml)

    # 뒤 장부터 바꿔야 앞 장의 자리가 흔들리지 않는다
    for k in sorted((c for c in want if c in br), key=lambda c: br[c][0], reverse=True):
        bs, be, bnext = br[k]
        ns, ne, _ = nr[k]
        new_xml = ''.join(nels[ns:ne])
        if '<w:sectPr' in new_xml or '<w:sectPr' in ''.join(bels[bs:be]):
            raise SystemExit(f'장 {k} 안에 구역 나누기가 있다 — 이 스크립트로 바꾸지 않는다')
        new_xml = remap(new_xml)
        old_text = [text_of(e).strip() for e in bels[bs:be] if text_of(e).strip()]
        new_text = [text_of(e).strip() for e in nels[ns:ne] if text_of(e).strip()]
        print(f'장 {k}: 기존 요소 {be - bs}개(글 {len(old_text)}줄) → 새 요소 {ne - ns}개(글 {len(new_text)}줄)')
        # 다음 장 제목 앞의 페이지 나누기는 Word 가 빈 쪽이라 지웠을 수 있다(앞 장이 쪽 끝까지 찼을 때) — 장 길이가 바뀌므로 다시 둔다
        if bnext < len(bels) and chapter_key(bels[bnext], b_h1) and not any('w:type="page"' in e for e in bels[be:bnext]):
            new_xml += PAGE_BREAK
            print(f'장 {k}: 다음 장 앞 페이지 나누기를 다시 넣음')
        bels[bs:be] = [new_xml]

    # 새 장 — 마지막 구역 설정(sectPr) 앞에 페이지 나누기와 함께 붙인다. 기존 장을 다 바꾼 뒤에 붙여야 마지막 장 뒤 페이지 나누기가 두 번 들어가지 않는다
    sect = max(i for i, e in enumerate(bels) if e.startswith('<w:sectPr'))
    for k in reversed(added):
        ns, ne, _ = nr[k]
        new_xml = remap(''.join(nels[ns:ne]))
        print(f'장 {k}: 새로 덧붙임 — 요소 {ne - ns}개')
        bels[sect:sect] = [PAGE_BREAK + new_xml]

    doc = bhead + ''.join(bels) + btail
    # 바꾼 장에만 있던 책갈피 한쪽(시작 또는 끝)을 지운다 — 목차 책갈피는 Word 가 목차를 갱신할 때 다시 단다
    starts = set(re.findall(r'<w:bookmarkStart w:id="(\d+)"', doc))
    ends = set(re.findall(r'<w:bookmarkEnd w:id="(\d+)"/>', doc))
    for i in starts - ends:
        doc = re.sub(r'<w:bookmarkStart w:id="%s"[^>]*/>' % i, '', doc)
    for i in ends - starts:
        doc = doc.replace(f'<w:bookmarkEnd w:id="{i}"/>', '')

    first_num = bnum.find('<w:num ')
    if first_num < 0:
        first_num = bnum.index('</w:numbering>')
    bnum = bnum[:first_num] + ''.join(add_abs) + bnum[first_num:]
    bnum = bnum.replace('</w:numbering>', ''.join(add_nums) + '</w:numbering>')
    brels = brels.replace('</Relationships>', ''.join(add_rels) + '</Relationships>')
    for ext, typ in (('png', 'image/png'), ('jpg', 'image/jpeg'), ('jpeg', 'image/jpeg')):
        if any(n.endswith('.' + ext) for n in add_media) and f'Extension="{ext}"' not in ct:
            ct = ct.replace('<Default ', f'<Default Extension="{ext}" ContentType="{typ}"/><Default ', 1)

    replaced = {'word/document.xml': doc, 'word/numbering.xml': bnum, 'word/_rels/document.xml.rels': brels, '[Content_Types].xml': ct}
    # 쓰기 전에 모든 내용을 메모리에 둔다 — 출력이 기존 파일과 같은 경로여도 된다
    items = [(item, replaced[item.filename].encode('utf-8') if item.filename in replaced else zb.read(item.filename))
             for item in zb.infolist() if not item.filename.endswith('/')]
    zb.close()
    zn.close()

    if os.path.exists(a.out) and not a.no_backup:
        bdir = a.backup_dir or os.path.join(os.path.dirname(os.path.abspath(a.out)), 'backup')
        print(f'백업: {backup(a.out, bdir)}')
    with zipfile.ZipFile(a.out, 'w', zipfile.ZIP_DEFLATED) as zo:
        for item, data in items:
            zo.writestr(item, data)
        for name, data in add_media.items():
            zo.writestr(name, data)
    print(f'그림 {len(add_media)}개 · 번호 정의 {len(add_nums)}개(새 abstractNum {len(add_abs)}개) 더함 → {a.out}')

    # 장 밖의 글은 한 글자도 바뀌지 않아야 한다
    before = outside_text(bdoc, b_h1, want)
    after = outside_text(doc, b_h1, want)
    if before != after:
        diff = next((i for i, (x, y) in enumerate(zip(before, after)) if x != y), min(len(before), len(after)))
        print(f'경고: 바꾼 장 밖의 글이 달라졌다 — {diff + 1}번째 줄부터 (기존 {len(before)}줄, 출력 {len(after)}줄)', file=sys.stderr)
        sys.exit(1)
    print(f'확인: 바꾼 장 밖의 글 {len(before)}줄이 기존 파일과 같다')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    main()
