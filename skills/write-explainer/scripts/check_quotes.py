"""검토 보고의 「인용」이 글 파일에 실제로 있는지 대조한다.

검토 에이전트가 인용한 문장이 원문에 없으면, 그 지적은 원문이 아니라 에이전트가 지어낸 문장에 대한 것일 수 있다.
대조할 때 줄바꿈·연속 공백과 마크다운 강조 기호(*, `)는 무시한다. 인용 안의 … 또는 ... 는 생략 표시로 보고,
나뉜 조각이 원문에 같은 순서로 나오면 찾은 것으로 친다.

사용: python check_quotes.py --report cold-reader-1.md --docs page.md [page2.md ...]
exit 0 = 모든 인용을 찾음, 1 = 못 찾은 인용 있음, 2 = 입력 오류
"""
import argparse
import re
import sys

_QUOTE = re.compile(r"「([^「」]*)」")
_ELLIPSIS = re.compile(r"…+|\.{3,}")


def extract_quotes(text):
    return [q.strip() for q in _QUOTE.findall(text) if q.strip()]


def _norm(s):
    s = re.sub(r"[*`]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def found(quote, doc):
    doc = _norm(doc)
    pos = 0
    for part in (_norm(p) for p in _ELLIPSIS.split(quote)):
        if not part:
            continue
        i = doc.find(part, pos)
        if i < 0:
            return False
        pos = i + len(part)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", required=True)
    ap.add_argument("--docs", nargs="+", required=True)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        with open(args.report, encoding="utf-8-sig") as f:
            report = f.read()
        docs = []
        for p in args.docs:
            with open(p, encoding="utf-8-sig") as f:
                docs.append(f.read())
    except OSError as exc:
        print(f"입력 오류: {exc}", file=sys.stderr)
        return 2
    whole = "\n".join(docs)
    quotes = extract_quotes(report)
    missing = [q for q in quotes if not found(q, whole)]
    print(f"인용 {len(quotes)}개, 원문에서 못 찾음 {len(missing)}개")
    for q in missing:
        print(f"- 못 찾음: 「{q}」")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
