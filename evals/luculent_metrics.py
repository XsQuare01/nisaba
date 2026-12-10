"""Count visible Claude Code messages locally. Print aggregates only."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys


# Keep these substitutions and thresholds in sync with the original lang_scan2.py.
OMIT = [re.compile(r"```.*?```", re.S), re.compile(r"`[^`]*`"),
        re.compile(r"https?://\S+"), re.compile(r"<[^>]+>")]
HANGUL = re.compile("[가-힣]")
LATIN = re.compile("[A-Za-z]")
FOLLOWUP = re.compile(r"뭐야|어디야|뭔\s*뜻")


def language(text, minimum=40):
    for pattern in OMIT:
        text = pattern.sub("", text)
    korean = len(HANGUL.findall(text))
    total = korean + len(LATIN.findall(text))
    if total < minimum:
        return None
    return "en" if korean / total < 0.15 else "ko"


def instant(value):
    if not isinstance(value, str):
        raise ValueError("ISO 형식의 시각이 필요합니다.")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("시각에 시차를 포함하세요. 예: 2026-01-01T00:00:00+09:00")
    return stamp.astimezone(timezone.utc)


def scan(path, counts, model, since, until, review):
    user_lang = None
    pending = []
    previous_reply = ""

    def close_turn():
        for i, (lang, matched, in_range) in enumerate(pending):
            if matched and in_range:
                kind = "final" if i == len(pending) - 1 else "progress"
                counts[kind, lang] += 1
        pending.clear()

    with path.open(encoding="utf-8") as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                counts["malformed"] += 1
                continue
            if not isinstance(event, dict):
                counts["malformed"] += 1
                continue
            msg = event.get("message") or {}
            if not isinstance(msg, dict):
                continue
            role = msg.get("role")
            if event.get("type") != role or role not in ("user", "assistant"):
                continue
            blocks = msg.get("content")
            if isinstance(blocks, str):
                texts = [blocks]
            elif isinstance(blocks, list):
                texts = [b["text"] for b in blocks if isinstance(b, dict) and b.get("type") == "text"
                         and isinstance(b.get("text"), str)]
            else:
                continue
            if not texts:
                continue
            try:
                stamp = instant(event["timestamp"])
            except (KeyError, TypeError, ValueError):
                counts["missing_time"] += 1
                continue
            if until is not None and stamp >= until:
                continue
            in_range = since is None or since <= stamp
            if role == "user" and event.get("type") == "user" and not event.get("isMeta"):
                text = " ".join(texts).strip()
                if text and not text.startswith("<"):
                    close_turn()
                    user_lang = language(text, 10)
                    if in_range:
                        counts["users"] += 1
                        counts["followups"] += bool(FOLLOWUP.search(text))
                        if review:
                            counts["reviewed_followups"] += review(previous_reply, text)
                    previous_reply = ""
            elif role == "assistant" and isinstance(blocks, list):
                current_model = msg.get("model")
                if current_model and current_model not in ("?", "<synthetic>"):
                    if review:
                        previous_reply = "\n".join(texts)
                    if user_lang == "en":
                        continue
                    for text in texts:
                        lang = language(text)
                        if lang:
                            pending.append((lang, current_model == model, in_range))
    close_turn()


def ratio(numerator, denominator):
    return {"count": numerator, "total": denominator,
            "per_100": round(100 * numerator / denominator, 1) if denominator else None}


def measure(source, model, since=None, until=None, review=None):
    if source.is_file():
        files = [source]
    elif source.is_dir():
        files = sorted(source.glob("*/*.jsonl"))
    else:
        raise ValueError("Claude projects 폴더 또는 세션 JSONL 파일을 지정하세요.")
    counts = Counter()
    for path in files:
        scan(path, counts, model, since, until, review)
    result = {kind: ratio(counts[kind, "en"], counts[kind, "en"] + counts[kind, "ko"])
              for kind in ("progress", "final")}
    result["followup_candidates"] = ratio(counts["followups"], counts["users"])
    if review:
        result["confirmed_followups"] = ratio(counts["reviewed_followups"], counts["users"])
    result.update(files=len(files), malformed_lines=counts["malformed"], missing_timestamps=counts["missing_time"])
    return result


def review_locally(reply, question):
    print("\n앞선 답변\n" + (reply or "(없음)") + "\n\n사용자 메시지\n" + question, file=sys.stderr)
    while True:
        print("앞선 답변의 뜻이나 위치를 다시 묻습니까? [y/n] ", end="", file=sys.stderr, flush=True)
        answer = input().strip().lower()
        if answer in ("y", "n"):
            return answer == "y"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Claude projects directory or one session JSONL")
    parser.add_argument("--model", default="claude-opus-5-5")
    parser.add_argument("--since", type=instant, help="inclusive ISO timestamp with UTC offset")
    parser.add_argument("--until", type=instant, help="exclusive ISO timestamp with UTC offset")
    parser.add_argument("--review-followups", action="store_true", help="review user messages in a local terminal")
    args = parser.parse_args()
    if args.review_followups and not (sys.stdin.isatty() and sys.stderr.isatty()):
        parser.error("--review-followups requires a local interactive terminal")
    if args.since and args.until and args.since >= args.until:
        parser.error("--until must be after --since")
    try:
        result = measure(args.source, args.model, args.since, args.until,
                         review=review_locally if args.review_followups else None)
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")
    print(json.dumps(result, indent=2))
