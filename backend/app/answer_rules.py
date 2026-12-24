"""Local, deterministic extraction. Keep the source and the reason for every unscored item."""

import re
from collections import defaultdict

NUMBER = re.compile(
    r"^\s*(?:第\s*(\d+)\s*题[.、：:]?|(\d+)\s*[.、)）．](?!\d))\s*(.*)$"
)
OPTION = re.compile(r"^([A-H])[.、．)）:\s]\s*(.+)$", re.IGNORECASE)
LABEL = re.compile(
    r"^(?:参考答案|标准答案|答案|answers?)\s*[:：]\s*(.*)$", re.IGNORECASE
)
KEY = re.compile(
    r"^(?:参考答案|答案汇总|标准答案|答案|answer\s*key)\s*[:：]?\s*$", re.IGNORECASE
)
OBJECTIVE = {"choice", "reading", "listening", "multi_choice", "judge", "blank"}


def answer_known(atom, c):
    if c.get("answer_status", "verified") != "verified":
        return False
    if atom in {"choice", "reading", "listening", "multi_choice"}:
        options = c.get("options")
        if (
            not isinstance(options, list)
            or len(options) < 2
            or not all(isinstance(o, str) and o.strip() for o in options)
        ):
            return False
        keys = (
            c.get("correct_indices")
            if atom == "multi_choice"
            else [c.get("correct_index")]
        )
        return (
            isinstance(keys, list)
            and bool(keys)
            and all(type(i) is int and 0 <= i < len(options) for i in keys)
        )
    if atom == "judge":
        return type(c.get("correct_judge")) is bool
    if atom == "blank":
        return bool(str(c.get("blank_answer") or "").strip())
    return True


def set_answer(item, values):
    c = item["content"]
    for key in ("correct_index", "correct_indices", "correct_judge", "answer"):
        c.pop(key, None)
    keys = set()
    for raw in values:
        token = re.sub(r"[\s,，、]+", "", raw.upper()).strip(".。")
        if item["atomType"] == "judge":
            token = {
                "对": "正确",
                "√": "正确",
                "TRUE": "正确",
                "错": "错误",
                "×": "错误",
                "FALSE": "错误",
            }.get(token, token)
        elif re.fullmatch("[A-H]+", token):
            token = "".join(sorted(set(token)))
        if token:
            keys.add(token)
    c["answer_status"] = "pending"
    c["review_reason"] = (
        "原卷缺答案"
        if not keys
        else "答案冲突"
        if len(keys) > 1
        else "答案与题型或选项不符"
    )
    if len(keys) != 1:
        return
    token = next(iter(keys))
    if item["atomType"] == "judge" and token in {"正确", "错误"}:
        c["correct_judge"] = token == "正确"
    elif item["atomType"] in {"choice", "multi_choice"} and re.fullmatch(
        "[A-H]+", token
    ):
        ids = [ord(v) - 65 for v in token]
        if max(ids) >= len(c["options"]) or len(c["options"]) < 2:
            return
        if len(ids) == 1:
            item["atomType"] = "choice"
            c["correct_index"] = ids[0]
        else:
            item["atomType"] = "multi_choice"
            c["correct_indices"] = ids
    else:
        return
    c.update(answer=token, answer_status="verified", review_reason="")


def extract_questions(text):
    """Numbered questions with inline or end-of-paper keys. No model calls or item cap."""
    blocks, header, issues = [], [], []
    key_map = defaultdict(list)
    number = page = None
    in_keys = False
    for idx, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        mark = re.fullmatch(r"\[第\s*(\d+)\s*页\]", line)
        if mark:
            page = int(mark[1])
            continue
        if KEY.match(line) and blocks:
            in_keys = True
            continue
        if in_keys:
            pairs = re.findall(
                r"(\d+)\s*[.、:：)）．\s]\s*([A-Ha-h,，、]+|正确|错误|对|错|√|×)(?=\s|$|[;；])",
                line,
            )
            if not pairs:
                issues.append(f"第 {idx} 行答案表未识别，请核对")
            for n, key in pairs:
                key_map[int(n)].append(key)
            continue
        m = NUMBER.match(line)
        if m:
            number = int(m[1] or m[2])
            blocks.append((number, idx, page, [m[3]]))
        elif blocks:
            blocks[-1][3].append(line)
        else:
            header.append(line)
    if not blocks and header:
        blocks.append((1, 1, None, header))
    elif any(OPTION.match(x) or LABEL.match(x) for x in header):
        issues.append("首个题号前有未归类的内容")
    from collections import Counter

    counts = Counter(block[0] for block in blocks)
    out, seen = [], set()
    for n, line, p, lines in blocks:
        prompt, opts, labels, answers = [], [], [], []
        for part in lines:
            a, o = LABEL.match(part), OPTION.match(part)
            if a:
                answers.append(a[1])
            elif o:
                labels.append(o[1].upper())
                opts.append(o[2].strip())
            elif part:
                if opts and not answers:
                    opts[-1] += "\n" + part
                elif not answers:
                    prompt.append(part)
        stem = "\n".join(prompt)
        typ = "choice" if opts else "judge" if re.search("判断|对错", stem) else "essay"
        c = {
            "prompt": stem,
            "source_number": n,
            "source_line": line,
            "source_page": p,
            "origin": "import",
            "source_answers": answers + key_map.get(n, []),
        }
        if opts:
            c["options"] = opts
        if typ == "essay":
            c["sections"] = ["作答区"]
        item = {"atomType": typ, "content": c}
        set_answer(item, c["source_answers"])
        structural = ""
        if not stem:
            structural = "缺少题干"
        elif counts[n] > 1:
            structural = "题号重复"
        elif len(c.get("answer", "")) > 1 and "单选" in stem and opts:
            structural = "单选题有多个答案"
        elif len(c.get("answer", "")) == 1 and "多选" in stem and opts:
            structural = "多选题答案不完整"
        elif opts and len(set(opts)) != len(opts):
            structural = "选项内容重复"
        elif labels and labels != list("ABCDEFGH"[: len(labels)]):
            structural = "选项缺失或顺序异常"
        elif typ == "essay":
            structural = "主观题或题型待确认"
        if structural:
            c.update(
                answer_status="pending", review_reason=structural, structural_error=True
            )
        seen.add(n)
        out.append(item)
    if seen:
        missing = sorted(set(range(1, min(max(seen), 3000) + 1)) - seen)
        if missing:
            issues.append("请检查缺失题号：" + "、".join(map(str, missing[:20])))
    if key_map.keys() - seen:
        issues.append("答案表部分题号没有对应题干")
    return out, issues
