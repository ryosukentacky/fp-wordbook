#!/usr/bin/env python3
# Build GitHub Pages HTML for all FP3級 word files in words/ into docs/,
# plus README.md and fp-wordbook.zip.
#
# Quiz blocks recorded in the word files are converted into interactive
# quizzes (click a choice -> verdict + correct choice + explanation, a
# score counter and a reset button) ONLY when the correct answer is
# stated explicitly and unambiguously in the file itself: a recorded
# answer line, a per-click verdict record, a check/cross mark record,
# or a section-level answer summary.  When several signals are present
# they must all agree; any question whose answer cannot be determined
# that way is rendered as faithful static text and reported on stdout.
# No answer is ever guessed.
#
# Simulators are NOT reimplemented: their recorded initial values and
# operation records are rendered as static text exactly as filed.
import html, json, os, re, sys, zipfile
from urllib.parse import quote

BASE = os.path.dirname(os.path.abspath(__file__))
WORDS = os.path.join(BASE, "words")
DOCS = os.path.join(BASE, "docs")
IMG_SRC = os.path.join(BASE, "images", "space")
IMG_DST = os.path.join(DOCS, "img")

LETTERS = "ABCD"

CHAPTERS = {
    1: "第1章 ライフプランニングと資金計画",
    2: "第2章 リスク管理",
    3: "第3章 金融資産運用",
    4: "第4章 タックスプランニング",
}

CSS = """
body{font-family:system-ui,-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;max-width:760px;margin:0 auto;padding:20px;line-height:1.85;color:#222;background:#fff}
h1{font-size:25px;line-height:1.4}
h2{font-size:19px;border-left:5px solid #4a6fa5;padding-left:8px;margin-top:30px}
h3{font-size:16px;margin-top:22px}
h4{font-size:15px;margin-top:18px}
blockquote{background:#f0f4fb;border-radius:8px;padding:10px 14px;margin:14px 0;font-size:14px}
blockquote p{margin:4px 0}
pre{background:#f6f6f6;border:1px solid #ddd;border-radius:8px;padding:10px 12px;overflow-x:auto;font-size:13.5px;line-height:1.6}
code{background:#f0f0f0;padding:1px 5px;border-radius:4px;font-size:.92em}
pre code{background:none;padding:0}
table{border-collapse:collapse;margin:12px 0}
td,th{border:1px solid #ccc;padding:5px 10px;font-size:14px}
th{background:#eef4ff}
img{max-width:100%}
.nav{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:14px;margin:10px 0}
a{color:#2f5aa8}
.srcnote{background:#f7f7f7;border:1px solid #ddd;border-radius:8px;padding:8px 14px;font-size:13px;color:#444;margin:12px 0}
.srcnote p{margin:4px 0}
.q{border:1px solid #ddd;border-radius:10px;padding:12px 14px;margin:12px 0}
.q .qt{font-weight:bold}
.q button{display:block;width:100%;text-align:left;margin:6px 0;padding:10px;border:1px solid #bbb;border-radius:8px;background:#f7f7f7;font-size:15px;cursor:pointer}
.q button.ok{background:#e2f2e2;border-color:#4a8a4a}
.q button.ng{background:#fbe3e3;border-color:#c0504a}
.exp{display:none;background:#f0f4fb;border-radius:8px;padding:8px 12px;margin-top:8px;font-size:14px}
.qscore{font-weight:bold}
.qreset{padding:9px 16px;border:1px solid #bbb;border-radius:8px;background:#f7f7f7;cursor:pointer;font-size:15px;margin:4px 0 14px}
details{border:1px solid #ddd;border-radius:10px;padding:10px 14px;margin:12px 0}
summary{cursor:pointer;font-weight:bold}
.itemimg{margin:14px 0}
"""

QUIZ_JS = """
const QUIZ = __QUIZ_JSON__;
const LETTERS = 'ABCD';
document.querySelectorAll('.qgroup').forEach(group => {
  const boxes = group.querySelectorAll('.q');
  const scoreEl = group.querySelector('.qscore');
  let correct = 0;
  function updateScore(){ scoreEl.textContent = '正解数：' + correct + ' / ' + boxes.length + '問'; }
  function build(){
    correct = 0;
    boxes.forEach(box => {
      const item = QUIZ[parseInt(box.dataset.i, 10)];
      box.innerHTML = '';
      delete box.dataset.done;
      const t = document.createElement('div'); t.className = 'qt';
      t.innerHTML = item.q.replace(/\\n/g, '<br>');
      box.appendChild(t);
      const exp = document.createElement('div'); exp.className = 'exp';
      item.choices.forEach((c, ci) => {
        const b = document.createElement('button');
        b.textContent = LETTERS[ci] + '. ' + c;
        b.onclick = () => {
          if (box.dataset.done) return; box.dataset.done = '1';
          const ok = ci === item.answer;
          if (ok) { b.classList.add('ok'); correct++; }
          else { b.classList.add('ng'); box.querySelectorAll('button')[item.answer].classList.add('ok'); }
          if (ok) {
            exp.innerHTML = '<strong>正解です！</strong><br>正解：' + LETTERS[item.answer] + '<br>' + item.exp;
          } else {
            exp.innerHTML = '<strong>不正解です。</strong><br>正解：' + LETTERS[item.answer] + '<br>' + item.exp;
          }
          exp.style.display = 'block'; updateScore();
        };
        box.appendChild(b);
      });
      box.appendChild(exp);
    });
    updateScore();
  }
  group.querySelector('.qreset').onclick = build;
  build();
});
"""

def inline(text):
    text = html.escape(text)
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img src="\2" alt="\1">', text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return text

# ---------------------------------------------------------------- quizzes

CUT_MARKERS = ["最終選択", "クリック結果", "判定は", "→正解", "」→", "。正解", "）正解", "\n→", "\nボタン", "\n解答", "\nテスト結果"]

def norm_choice(c):
    c = c.strip()
    c = re.sub(r"^[A-D][.．]\s*", "", c)
    c = c.rstrip("。").strip()
    return c

def clean_choice(c):
    c = c.strip()
    c = re.sub(r"→.*$", "", c).strip()
    c = re.split(r"\n\s*※", c)[0].strip()
    c = re.split(r"\n\s*\n", c)[0].strip()
    c = c.rstrip("／").strip()
    c = re.sub(r"（(正解です！|もう一度確認しましょう|不正解です[^）]*|正解です|最終選択[^）]*)）$", "", c).strip()
    c = re.sub(r"（最終選択）$", "", c).strip()
    c = re.sub(r"\s—\s正解[\s\S]*$", "", c).strip()
    c = re.sub(r"（正解[A-D]。[\s\S]*$", "", c).strip()
    c = re.sub(r"（[A-D]：[\s\S]*$", "", c).strip()
    c = re.sub(r"[）)]?\s*[—―]\s*(?:[A-D]：?(?:不正解|正解)[、・／]?\s*){2,}[\s\S]*$", "", c).strip()
    c = c.rstrip("／").strip()
    c = re.sub(r"（[✓✕][^）]*）$", "", c).strip()
    c = re.sub(r"（(正解|不正解)[^）]*）$", "", c).strip()
    c = re.sub(r"（(正解|不正解)[^）]*$", "", c).strip()
    c = re.sub(r"（[^）]*正解：[A-D]）$", "", c).strip()
    if c.endswith("）") and c.count("（") < c.count("）"):
        c = c[:-1].strip()
    c = c.rstrip("。").strip()
    return c

def split_inline_choices(zone):
    """Find A./B./C.(/D.) markers inside a text zone and split choices.
    Returns list of (letter, raw_text) or None."""
    marks = []
    for m in re.finditer(r"(?:^|／|（|[\s。：])([A-D])[.．]\s?", zone):
        marks.append((m.group(1), m.start(1), m.end()))
    seq = []
    expect = 0
    for letter, start, endmark in marks:
        if expect < 4 and letter == LETTERS[expect]:
            seq.append((letter, start, endmark))
            expect += 1
    if len(seq) < 2:
        return None
    out = []
    for k, (letter, start, endmark) in enumerate(seq):
        end = seq[k + 1][1] if k + 1 < len(seq) else len(zone)
        out.append((letter, zone[endmark:end]))
    return out

def extract_choices(block_lines, text):
    """Try the recorded choice formats. Returns list of choice strings
    (index 0 == A) or None."""
    zone_lines = []
    for ln in block_lines:
        s = ln.strip()
        if re.match(r"^[・\-]?\s*[A-D]をクリック", s):
            continue
        if s.startswith("解説") or s.startswith("正解") or s.startswith("最終選択"):
            continue
        if s.startswith("判定"):
            continue
        if s.startswith("ボタン"):
            continue
        if s.startswith("（") and "クリック" in s:
            continue
        zone_lines.append(ln)
    own = []
    for ln in zone_lines:
        m = re.match(r"^([A-D])[.．]\s*(.+)$", ln.strip())
        if m:
            own.append((m.group(1), m.group(2)))
    if len(own) >= 2 and [l for l, _ in own] == list(LETTERS[:len(own)]):
        return [clean_choice(t) for _, t in own]
    for ln in zone_lines:
        s = ln.strip()
        if s.startswith("選択肢："):
            parts = split_inline_choices(s[len("選択肢："):])
            if parts:
                return [clean_choice(t) for _, t in parts]
    zone = "\n".join(zone_lines)
    first = re.search(r"(?:^|／|（|[\s。：])[A-D][.．]\s?", zone)
    if not first:
        return None
    cut = len(zone)
    for mk in CUT_MARKERS:
        p = zone.find(mk, first.start())
        if p != -1:
            cut = min(cut, p)
    zone = zone[:cut]
    parts = split_inline_choices(zone)
    if not parts:
        return None
    return [clean_choice(t) for _, t in parts]

def answer_signals(block_lines, text, choices, qnum, summary):
    """Collect every explicitly recorded answer signal for this question.
    Returns a set of letters (empty when nothing explicit is recorded);
    a "!" entry marks an explicit statement that conflicts with the
    recorded choice text, which forces the static fallback."""
    sig = set()
    for m in re.finditer(r"正解：([A-D])([.．。\s）「]|$)", text):
        sig.add(m.group(1))
    for m in re.finditer(r"正解：([A-D])[.．]\s*([^。\n]+)", text):
        letter, atext = m.group(1), m.group(2).strip()
        if choices:
            idx = LETTERS.index(letter)
            if idx < len(choices):
                ct = norm_choice(choices[idx])
                at = norm_choice(atext)
                if at.startswith("解説"):
                    continue
                if at and ct and not (ct.startswith(at[:12]) or at.startswith(ct[:12])):
                    sig.add("!")
    for m in re.finditer(r"正解\s?([A-D])（", text):
        sig.add(m.group(1))
    for m in re.finditer(r"（正解([A-D])。", text):
        sig.add(m.group(1))
    for m in re.finditer(r"正解([A-D])「", text):
        sig.add(m.group(1))
    for m in re.finditer(r"正解は([A-D])(?:です|。)", text):
        sig.add(m.group(1))
    for m in re.finditer(r"→\s*Q?\d*の?正解は([A-D])", text):
        sig.add(m.group(1))
    for m in re.finditer(r"→正解([A-D])[、，]", text):
        sig.add(m.group(1))
    for m in re.finditer(r"[）\s]正解([A-D])[。．]", text):
        sig.add(m.group(1))
    if choices:
        for m in re.finditer(r"(?<![A-D])正解([A-D])\s+(\S[^。\n]*)", text):
            letter, atext = m.group(1), m.group(2).strip()
            idx = LETTERS.index(letter)
            if idx < len(choices):
                ct = norm_choice(choices[idx])
                at = norm_choice(atext)
                if at and ct and (ct.startswith(at[:12]) or at.startswith(ct[:12])):
                    sig.add(letter)
    for m in re.finditer(r"([A-D])をクリック[^。\n]*?正解です！", text):
        sig.add(m.group(1))
    for ln in block_lines:
        m = re.match(r"^([A-D])[.．]\s*.*→\s*正解です！", ln.strip())
        if m:
            sig.add(m.group(1))
    for m in re.finditer(r"([A-D])[.．][^／\n]*?（正解です！）", text):
        sig.add(m.group(1))
    marks = re.findall(r"([A-D])[✓✗]", text)
    oks = [m.group(1) for m in re.finditer(r"([A-D])✓", text)]
    if oks and len(set(oks)) == 1 and len(marks) >= 2:
        sig.add(oks[0])
    for m in re.finditer(r"判定は((?:[A-D](?:不正解|正解)[・]?\s*)+)", text):
        pairs = re.findall(r"([A-D])(不正解|正解)", m.group(1))
        good = [l for l, v in pairs if v == "正解"]
        if len(good) == 1 and len(pairs) >= 2:
            sig.add(good[0])
    for m in re.finditer(r"→\s*((?:[A-D](?:不正解|正解)[、・]?\s*)+)", text):
        pairs = re.findall(r"([A-D])(不正解|正解)", m.group(1))
        good = [l for l, v in pairs if v == "正解"]
        if len(good) == 1 and len(pairs) >= 2:
            sig.add(good[0])
    for m in re.finditer(r"((?:[A-D]：?(?:不正解|正解)[、・／]?\s*){2,})", text):
        pairs = re.findall(r"([A-D])：?(不正解|正解)", m.group(1))
        good = [l for l, v in pairs if v == "正解"]
        if len(good) == 1 and len(pairs) >= 2:
            sig.add(good[0])
    # poster-style answer record: Q1：B <explanation>
    for m in re.finditer(r"Q%d[：:]\s*([A-D])\s" % qnum, text):
        sig.add(m.group(1))
    if qnum in summary:
        sig.add(summary[qnum])
    return sig

def extract_exp(block_lines, text, answer_letter):
    """Explanation exactly as recorded; '' when none is recorded."""
    for ln in block_lines:
        s = ln.strip()
        if s.startswith("解説：") and "をクリック" not in s:
            return s[len("解説："):].strip()
    m = re.search(r"（正解[A-D]。解説：(.+?)）", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"正解\s?[A-D]（(.+)）", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"正解：?[A-D]「(.+?)」", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"解説[^：\n]*：「(.+?)」", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"解説は「(.+?)」", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"解説「(.+?)」", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"解説：(.+?)）\s*$", text, re.M)
    if m:
        return m.group(1).strip()
    m = re.search(r"／解説：(.+)$", text, re.M)
    if m:
        return m.group(1).strip()
    if answer_letter:
        m = re.search(r"正解：%s\s+([^」]+)」" % answer_letter, text)
        if m:
            return m.group(1).strip()
    return ""

def parse_summary(region_text):
    summary = {}
    m = re.search(r"正解の並び[は：:]?\s*((?:Q\d+=[A-D][、,，]?\s*)+)", region_text)
    if m:
        for q, a in re.findall(r"Q(\d+)=([A-D])", m.group(1)):
            summary[int(q)] = a
    for q, a in re.findall(r"Q(\d+)[：:]\s*([A-D])\s", region_text):
        summary.setdefault(int(q), a)
    m = re.search(r"(?:クイズの)?正解順は\s*([A-D](?:\s*[,，、]\s*[A-D])*)", region_text)
    if m:
        for i, a in enumerate(re.findall(r"[A-D]", m.group(1)), 1):
            summary.setdefault(i, a)
    return summary

QSTART = re.compile(r"^・?Q(\d+)(?:[.．]\s?|\s)")
QSTART_SPLIT = re.compile(r"(?<=[。」）])Q(\d+)[.．]")
MONDAI = re.compile(r"^・?問題(\d+)\s")

def split_region_blocks(region_lines):
    """Split a quiz region into (intro_lines, [(qnum, block_lines)]).
    Lines the question parser does not consume stay in the block and are
    rendered as static text when the question is not made interactive."""
    intro, blocks, cur = [], [], None
    for ln in region_lines:
        parts = []
        last = 0
        for m in QSTART_SPLIT.finditer(ln):
            parts.append(ln[last:m.start()])
            last = m.start()
        parts.append(ln[last:])
        for part in parts:
            ps = part.strip()
            m = QSTART.match(ps) or MONDAI.match(ps)
            if m:
                cur = (int(m.group(1)), [part])
                blocks.append(cur)
            elif cur is None:
                intro.append(part)
            else:
                cur[1].append(part)
    return intro, blocks

def parse_mondai_question(qnum, block_lines, summary):
    """Snapshot-recovered format (ch2-056): one line per question,
    '・問題<n> <question>（A. ...／B. ...／C. ...／D. ...）正解X。解説「...」'.
    The line's explicit 正解X must be the only answer signal recorded
    in the block; any conflict or extra signal forces the static
    fallback, exactly as for the other formats."""
    line = MONDAI.sub("", block_lines[0].strip()).strip()
    m = re.match(r"^(.*?)（(.+)）正解([A-D])。", line)
    if not m:
        return None
    qtext, zone, letter = m.group(1).strip(), m.group(2), m.group(3)
    parts = split_inline_choices(zone)
    if not parts:
        return None
    choices = [clean_choice(t) for _, t in parts]
    if len(choices) < 2 or any(not c for c in choices):
        return None
    if letter not in LETTERS[:len(choices)]:
        return None
    text = "\n".join(block_lines)
    sig = answer_signals(block_lines, text, choices, qnum, summary)
    if sig != {letter}:
        return None
    exp = extract_exp(block_lines, text, letter)
    return {"q": html.escape("Q%d. %s" % (qnum, qtext)),
            "choices": choices,
            "answer": LETTERS.index(letter),
            "exp": html.escape(exp)}

def parse_question(qnum, block_lines, summary):
    """Returns a quiz dict, or None when the answer is not explicitly and
    unambiguously recorded in the file."""
    if MONDAI.match(block_lines[0].strip()):
        return parse_mondai_question(qnum, block_lines, summary)
    text = "\n".join(block_lines)
    bm = re.search(r"→\s*保険法：(✓ 正解|× 不正解)／保険業法：(✓ 正解|× 不正解)", text)
    if bm:
        ans = 0 if bm.group(1).startswith("✓") else 1
        exp = extract_exp(block_lines, text, LETTERS[ans])
        qline = QSTART.sub("", block_lines[0].strip()).strip()
        return {"q": html.escape("Q%d. %s" % (qnum, qline)),
                "choices": ["保険法", "保険業法"], "answer": ans,
                "exp": html.escape(exp)}
    choices = extract_choices(block_lines, text)
    if not choices or len(choices) < 2 or any(not c for c in choices):
        return None
    sig = answer_signals(block_lines, text, choices, qnum, summary)
    if len(sig) != 1:
        return None
    letter = next(iter(sig))
    if letter not in LETTERS[:len(choices)]:
        return None
    qline = QSTART.sub("", block_lines[0].strip()).strip()
    marks = list(re.finditer(r"(?:^|／|（|[\s。：・])([A-D])[.．]\s?", qline))
    seq, expect = [], 0
    for m in marks:
        if expect < 4 and m.group(1) == LETTERS[expect]:
            seq.append(m)
            expect += 1
    if len(seq) >= 2:
        qline = qline[:seq[0].start()].rstrip("（").rstrip("・").strip()
    qline = re.split(r"\s*[—―]\s*正解", qline)[0].strip()
    exp = extract_exp(block_lines, text, letter)
    return {"q": html.escape("Q%d. %s" % (qnum, qline)),
            "choices": choices,
            "answer": LETTERS.index(letter),
            "exp": html.escape(exp)}

def parse_dai_block(block_lines):
    """Appendix review-test format: question lines, numbered choice
    lines, an explicit answer line, explanation and caution lines."""
    choices, answer, exp_parts, qtext_parts = [], None, [], [block_lines[0].strip()]
    for ln in block_lines[1:]:
        s = ln.strip()
        am = re.match(r"^正解：([1-6])[．.]\s*(.*)$", s)
        if am:
            answer = int(am.group(1)) - 1
            continue
        cm = re.match(r"^([1-6])[．.]\s*(.+)$", s)
        if cm and answer is None:
            choices.append(cm.group(2).strip())
            continue
        if s.startswith("解説："):
            exp_parts.append(s[len("解説："):].strip())
            continue
        if s.startswith("注意点："):
            exp_parts.append("注意点：" + s[len("注意点："):].strip())
            continue
        if s and not choices:
            qtext_parts.append(s)
    if answer is None or len(choices) < 2 or answer >= len(choices):
        return None
    return {"q": html.escape(" ".join(qtext_parts)),
            "choices": choices, "answer": answer,
            "exp": "<br>".join(html.escape(p) for p in exp_parts)}

# ------------------------------------------------------------- rendering

META_START = re.compile(r"^(-\s*)?(出典|取得日|取得|取得方法|注記|ポスター|プロンプト)[：:]")
META_BULLET = re.compile(r"^-\s")

def split_meta(lines):
    """Leading production header lines -> (meta_lines, rest).  Nothing is
    dropped: meta lines are rendered as a small source note."""
    meta, i = [], 0
    n = len(lines)
    while i < n:
        s = lines[i].strip()
        if s == "" or s == "---":
            i += 1
            continue
        if META_START.match(s) or s.startswith("【クイズについて】") \
                or s.startswith("【重要な注記】") or s.startswith("【注記"):
            meta.append(lines[i])
            i += 1
            continue
        if META_BULLET.match(s) and not any(l.strip().startswith("##") for l in lines[:i]):
            meta.append(lines[i])
            i += 1
            continue
        break
    return meta, lines[i:]

QUIZ_HEAD = re.compile(
    r"^(■\s*【?理解確認|【理解確認|■\s*理解確認|##\s*理解確認|理解確認｜|"
    r"【タスク[AB]】.*テスト|■\s*【理解確認|■\s*.*理解度テスト)")
SECTION_END = re.compile(
    r"^(■\s*【?(30秒復習|一文記憶|締め|その他|FP試験|暗記|チェックリスト|参考資料|最終整理|学習進捗)|"
    r"【(30秒復習|一文記憶|締め|その他|FP試験|暗記|チェックリスト)|"
    r"##\s|・?30秒復習|■30秒|【30秒)")

def find_quiz_regions(lines):
    """Return {start_line: end_line} for quiz regions."""
    regions = {}
    i, n = 0, len(lines)
    while i < n:
        s = lines[i].strip()
        if QUIZ_HEAD.match(s) or (s.startswith("第1問") and "テスト" in "".join(lines[max(0, i - 3):i + 1])):
            j = i + 1
            while j < n and not SECTION_END.match(lines[j].strip()):
                j += 1
            regions[i] = j
            i = j
        else:
            i += 1
    # Fallback: some files have no quiz heading line (the quiz starts
    # with a note line or directly with Q1).  Anchor at Q1 when a nearby
    # preceding line mentions the quiz/test.
    covered = set()
    for a, b in regions.items():
        covered.update(range(a, b))
    for i in range(n):
        if i in covered or not QSTART.match(lines[i].strip()):
            continue
        if not re.match(r"^・?Q1(?:[.．]\s?|\s)", lines[i].strip()):
            continue
        near = "\n".join(lines[i:i + 4])
        if not re.search(r"[A-D][．.]\s?\S", near) and "選択肢" not in near:
            continue
        start = i
        for j in range(i - 1, max(-1, i - 7), -1):
            if any(k in lines[j] for k in ("理解確認", "確認テスト", "理解度テスト", "クイズ")):
                start = j
                break
        end = i + 1
        while end < n and not SECTION_END.match(lines[end].strip()):
            end += 1
        regions[start] = end
        covered.update(range(start, end))
    return regions

def render_region(region_lines, quizzes, stats):
    """Render one quiz region: heading/intro as text, questions as
    interactive widgets when parseable, else faithful static text."""
    out = []
    state = {"open": False}

    def close_group():
        if state["open"]:
            out.append('<button class="qreset">もう一度</button></div>')
            state["open"] = False

    def open_group():
        if not state["open"]:
            out.append('<div class="qgroup"><p class="qscore"></p>')
            state["open"] = True

    def emit_text(line):
        s = line.strip()
        if not s:
            return
        close_group()
        if QUIZ_HEAD.match(s) or (s.startswith("【") and len(s) <= 60):
            out.append(f"<h2>{inline(s)}</h2>")
        else:
            out.append(f"<p>{inline(s)}</p>")

    summary = parse_summary("\n".join(region_lines))
    dai_idx = [k for k, l in enumerate(region_lines) if re.match(r"^第(\d+)問", l.strip())]
    if dai_idx:
        prev = 0
        for k, start in enumerate(dai_idx):
            end = dai_idx[k + 1] if k + 1 < len(dai_idx) else len(region_lines)
            for ln in region_lines[prev:start]:
                emit_text(ln)
            q = parse_dai_block(region_lines[start:end])
            if q is not None:
                quizzes.append(q)
                open_group()
                out.append(f'<div class="q" data-i="{len(quizzes) - 1}"></div>')
                stats["interactive"] += 1
            else:
                for ln in region_lines[start:end]:
                    emit_text(ln)
                stats["static"] += 1
            prev = end
        close_group()
        return "\n".join(out)
    intro, blocks = split_region_blocks(region_lines)
    for ln in intro:
        emit_text(ln)
    notes = []
    for qnum, blines in blocks:
        q = parse_question(qnum, blines, summary)
        if q is not None:
            quizzes.append(q)
            open_group()
            out.append(f'<div class="q" data-i="{len(quizzes) - 1}"></div>')
            stats["interactive"] += 1
            collecting = False
            for ln in blines:
                s = ln.strip()
                if s.startswith("【テスト結果】") or s.startswith("テスト結果"):
                    collecting = True
                    notes.append(ln)
                elif collecting and s:
                    notes.append(ln)
                elif s.startswith("※"):
                    notes.append(ln)
        else:
            for ln in blines:
                emit_text(ln)
            stats["static"] += 1
    close_group()
    for ln in notes:
        emit_text(ln)
    return "\n".join(out)

LIST_START = re.compile(r"^(- |・|[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]|\d+[．.]\s)")
LIST_ITEM = re.compile(r"^(?:- |・|[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]|\d+[．.]\s)(.*)$")

def md_to_html(lines, quizzes, stats):
    out = []
    regions = find_quiz_regions(lines)
    i, n = 0, len(lines)
    while i < n:
        if i in regions:
            out.append(render_region(lines[i:regions[i]], quizzes, stats))
            i = regions[i]
            continue
        line = lines[i]
        s = line.strip()
        if s == "" or s == "---":
            i += 1
            continue
        if re.fullmatch(r"＝+", s):
            out.append("<hr>")
            i += 1
            continue
        if s == "■":
            i += 1
            continue
        if s.startswith("```"):
            buf = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append("<pre><code>" + html.escape("\n".join(buf)) + "</code></pre>")
            continue
        m = re.match(r"(#{1,4}) (.*)$", s)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if s.startswith("■"):
            out.append(f"<h2>{inline(s.lstrip('■').strip())}</h2>")
            i += 1
            continue
        if s.startswith("【") and "】" in s[:42] and len(s) <= 60:
            out.append(f"<h2>{inline(s)}</h2>")
            i += 1
            continue
        if s.startswith("|"):
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
            if len(cells) > 1 and all(re.fullmatch(r":?-{2,}:?", c or "-") for c in cells[1]):
                head, body_rows = cells[0], cells[2:]
                t = ["<table><tr>"] + [f"<th>{inline(c)}</th>" for c in head] + ["</tr>"]
                for r in body_rows:
                    t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
                t.append("</table>")
                out.append("".join(t))
            else:
                for r in cells:
                    out.append("<p>" + "｜".join(inline(c) for c in r) + "</p>")
            continue
        if s.startswith("［表］"):
            rows = [s[len("［表］"):]]
            i += 1
            while i < n:
                ns = lines[i].strip()
                if ns and "｜" in ns and not ns.startswith(("■", "【", "#")):
                    rows.append(ns)
                    i += 1
                else:
                    break
            cells = [[c.strip() for c in r.split("｜")] for r in rows]
            if len(cells) >= 2 and len({len(c) for c in cells}) == 1 and len(cells[0]) >= 2:
                t = ["<table><tr>"] + [f"<th>{inline(c)}</th>" for c in cells[0]] + ["</tr>"]
                for r in cells[1:]:
                    t.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>")
                t.append("</table>")
                out.append("".join(t))
            else:
                for r in rows:
                    out.append(f"<p>{inline(r)}</p>")
            continue
        if s.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            out.append("<blockquote>" + "".join(f"<p>{inline(p)}</p>" if p else "" for p in buf) + "</blockquote>")
            continue
        if LIST_START.match(s):
            items = []
            while i < n:
                mm = LIST_ITEM.match(lines[i].strip())
                if not mm:
                    break
                items.append(mm.group(1))
                i += 1
            out.append("<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>")
            continue
        if s == "<details>":
            buf = [line]
            i += 1
            while i < n and lines[i].strip() != "</details>":
                buf.append(lines[i]); i += 1
            if i < n:
                buf.append(lines[i]); i += 1
            inner = []
            for b in buf:
                bs = b.strip()
                if bs.startswith("<summary>") or bs in ("<details>", "</details>"):
                    inner.append(bs)
                elif bs:
                    inner.append(f"<p>{inline(bs)}</p>")
            out.append("\n".join(inner))
            continue
        buf = [s]
        i += 1
        while i < n:
            ns = lines[i].strip()
            if ns == "" or ns == "---" or ns == "■" or re.fullmatch(r"＝+", ns or "x"):
                break
            if ns.startswith(("#", "|", ">", "```", "<details>", "■", "［表］")):
                break
            if LIST_START.match(ns):
                break
            if ns.startswith("【") and "】" in ns[:42] and len(ns) <= 60:
                break
            if i in regions:
                break
            buf.append(ns)
            i += 1
        out.append("<p>" + "<br>".join(inline(x) for x in buf) + "</p>")
    return "\n".join(out)

# ------------------------------------------------------------------ main

FNAME = re.compile(r"^ch(\d)-(\d{3})_(.+)\.md$")
FAPPX = re.compile(r"^ch(\d)-appendix_(.+)\.md$")

def convert_images(stems):
    """Convert Space PNGs (1920px wide) to 1280px WebP under docs/img/,
    the same treatment as the Muse Space version.  The destination
    directory is rebuilt from scratch on every run so that docs/img/
    (and therefore the ZIP) contains only the images the built pages
    actually reference — no leftovers from other work can leak in."""
    import shutil
    if os.path.isdir(IMG_DST):
        shutil.rmtree(IMG_DST)
    os.makedirs(IMG_DST, exist_ok=True)
    made = {}
    try:
        from PIL import Image
        have_pil = True
    except Exception:
        have_pil = False
    for stem in stems:
        src = os.path.join(IMG_SRC, stem + ".png")
        if not os.path.exists(src):
            continue
        if have_pil:
            dst = os.path.join(IMG_DST, stem + ".webp")
            im = Image.open(src).convert("RGB")
            if im.width > 1280:
                im = im.resize((1280, round(im.height * 1280 / im.width)))
            im.save(dst, "WEBP", quality=82)
            made[stem] = "img/" + stem + ".webp"
        else:
            dst = os.path.join(IMG_DST, stem + ".png")
            shutil.copyfile(src, dst)
            made[stem] = "img/" + stem + ".png"
    return made

def main():
    os.makedirs(DOCS, exist_ok=True)
    files = sorted(f for f in os.listdir(WORDS) if f.endswith(".md"))
    entries = []
    for f in files:
        stem = f[:-3]
        m = FNAME.match(f)
        ma = FAPPX.match(f)
        if m:
            ch, num, name, kind = int(m.group(1)), int(m.group(2)), m.group(3), "item"
        elif ma:
            ch, num, name, kind = int(ma.group(1)), 0, ma.group(2), "appendix"
        else:
            print("SKIP unrecognized filename:", f)
            continue
        with open(os.path.join(WORDS, f), encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        title = next((l[2:].strip() for l in lines if l.startswith("# ")), stem)
        entries.append({"file": f, "stem": stem, "html": stem + ".html",
                        "ch": ch, "num": num, "kind": kind, "name": name,
                        "title": title, "lines": lines})
    entries.sort(key=lambda e: (e["ch"], 0 if e["kind"] == "item" else 1,
                                e["num"], e["stem"]))
    imgmap = convert_images([f"ch{e['ch']}-{e['num']:03d}" for e in entries if e["kind"] == "item"])
    total_i = total_s = 0
    per_ch = {}
    static_files = []
    for e in entries:
        quizzes = []
        stats = {"interactive": 0, "static": 0}
        body_lines = e["lines"][1:] if e["lines"] and e["lines"][0].startswith("# ") else e["lines"]
        meta, rest = split_meta(body_lines)
        body = md_to_html(rest, quizzes, stats)
        e["nquiz"], e["nstatic"] = stats["interactive"], stats["static"]
        total_i += stats["interactive"]
        total_s += stats["static"]
        c = per_ch.setdefault(e["ch"], {"i": 0, "s": 0})
        c["i"] += stats["interactive"]
        c["s"] += stats["static"]
        if stats["static"]:
            static_files.append((e["stem"], stats["static"]))
        sibs = [x for x in entries if x["ch"] == e["ch"]]
        pos = sibs.index(e)
        prev = sibs[pos - 1] if pos > 0 else None
        nxt = sibs[pos + 1] if pos + 1 < len(sibs) else None

        def nav(prev=prev, nxt=nxt):
            left = f'<a href="{quote(prev["html"])}">← 前：{html.escape(prev["title"])}</a>' if prev else "<span></span>"
            right = f'<a href="{quote(nxt["html"])}">次：{html.escape(nxt["title"])} →</a>' if nxt else "<span></span>"
            return f'<div class="nav">{left}<a href="index.html">目次に戻る</a>{right}</div>'

        srcnote = ""
        if meta:
            srcnote = '<div class="srcnote">' + "".join(
                f"<p>{inline(l.strip().lstrip('- ').strip())}</p>" for l in meta if l.strip()) + "</div>"
        img = ""
        ikey = f"ch{e['ch']}-{e['num']:03d}"
        if ikey in imgmap:
            img = f'<div class="itemimg"><img src="{imgmap[ikey]}" alt="{html.escape(e["title"])}"></div>'
        script = ""
        if quizzes:
            script = "<script>\n" + QUIZ_JS.replace(
                "__QUIZ_JSON__", json.dumps(quizzes, ensure_ascii=False)) + "\n</script>"
        page = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(e['title'])} ― FP3級単語帳</title>
<style>{CSS}</style>
</head>
<body>
{nav()}
<h1>{html.escape(e['title'])}</h1>
{srcnote}
{img}
{body}
{nav()}
{script}
</body>
</html>
"""
        with open(os.path.join(DOCS, e["html"]), "w", encoding="utf-8") as fh:
            fh.write(page)
    n_items = sum(1 for e in entries if e["kind"] == "item")
    n_appx = sum(1 for e in entries if e["kind"] == "appendix")

    def entry_li(e):
        q = f'（クイズ{("全" + str(e["nquiz"]) + "問") if e["nquiz"] else "なし"}'
        if e["nstatic"]:
            q += f'・うち{e["nstatic"]}問は記録どおり静的表示'
        q += "）"
        return f'<li><a href="{quote(e["html"])}">{html.escape(e["title"])}</a>{q}</li>'

    groups = []
    for ch in (1, 2, 3):
        items = [e for e in entries if e["ch"] == ch and e["kind"] == "item"]
        appx = [e for e in entries if e["ch"] == ch and e["kind"] == "appendix"]
        groups.append(f"<h2>{CHAPTERS[ch]}（{len(items)}項目）</h2>")
        if ch == 3:
            groups.append("<h3>主系列（001〜050）</h3><ol>")
            groups += [entry_li(e) for e in items if e["num"] <= 50]
            groups.append("</ol><h3>追加系列（051〜070）</h3><ol>")
            groups += [entry_li(e) for e in items if e["num"] > 50]
            groups.append("</ol>")
        else:
            groups.append("<ol>")
            groups += [entry_li(e) for e in items]
            groups.append("</ol>")
        if appx:
            groups.append(f"<h3>付録（{len(appx)}件）</h3><ul>")
            groups += [entry_li(e) for e in appx]
            groups.append("</ul>")
    index = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FP3級単語帳（第1章〜第4章）― 目次</title>
<style>{CSS}</style>
</head>
<body>
<h1>FP3級単語帳（第1章〜第4章・全{n_items}項目＋付録{n_appx}件）</h1>
<p>ChatGPTのプロジェクト「単語」の4つの会話（第1章「FPルール解説」、第2章「公的保険と私的保険解説」、第3章「日銀短観解説」、第4章「FP3級第4章確認」）に投稿されたFP3級の用語解説 全{n_items}項目と付録{n_appx}件を、ChatGPTで見える形のまま収めた単語帳です。各ページには理解確認クイズ（選択肢を押すとその場で合否・正解・解説が表示され、正解数カウンタと「もう一度」リセット付き）が付いています。クイズの正解は、各項目のファイルに明示された記録（実際に全選択肢をクリックして確認した判定・正解表示）からのみ収録しています。</p>
{''.join(groups)}
</body>
</html>
"""
    with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(index)

    def readme_rows(subset):
        rows = []
        for e in subset:
            label = f"{e['num']:03d}" if e["kind"] == "item" else "付録"
            rows.append(f"| {label} | [{e['name']}](words/{quote(e['file'])}) "
                        f"| [Pages版](docs/{quote(e['html'])}) |")
        return "\n".join(rows)

    readme = [f"""# FP3級単語帳（第1章〜第4章）

ChatGPTのプロジェクト「単語」の会話に投稿されたFP3級の用語解説 全{n_items}項目（第1章 ライフプランニングと資金計画 59項目＝会話「FPルール解説」、第2章 リスク管理 87項目＝会話「公的保険と私的保険解説」、第3章 金融資産運用 70項目＝会話「日銀短観解説」、第4章 タックスプランニング 3項目＝会話「FP3級第4章確認」）と付録{n_appx}件を、ChatGPTで見える形のまま収めた単語帳です。

## 収録内容

- `words/`：各項目の全文（Markdown）。ChatGPTの表示どおり、A｜要点、B｜詳しい解説、C｜イメージ理解、D｜具体例、理解確認（正解・解説はChatGPT側で実際に全選択肢をクリックして確認した記録）、30秒復習、一文記憶までを含みます。計算シミュレーション等の操作要素がある項目は、初期値と操作結果の記録をそのまま収めています（Pages版ではシミュレーション自体の再実装はせず、記録を静的に表示します）。ChatGPT生成のポスター画像がある項目は、画像の内容を文章で記録しています。
- `docs/`：GitHub Pages版（HTML）。全{len(entries)}ページ＋目次（`docs/index.html`）。理解確認クイズは、ファイルに正解が明示されている設問についてはChatGPTと同じく、選択肢を押すとその場で合否・正解・解説が表示され、正解数カウンタと「もう一度」リセットが付いています（インタラクティブ化した設問は全{total_i}問）。正解をファイルの記録から一意に特定できない設問（全{total_s}問）は、推測で補わず、記録どおりの静的表示にしています。
- `WORDLIST.md`：全項目の確定リスト。
- 各項目のイメージ画像は、Muse が各項目のイメージ理解の内容から生成したAI生成画像です（`docs/img/`）。

## 目次
"""]
    for ch in (1, 2, 3):
        items = [e for e in entries if e["ch"] == ch and e["kind"] == "item"]
        appx = [e for e in entries if e["ch"] == ch and e["kind"] == "appendix"]
        readme.append(f"\n### {CHAPTERS[ch]}（{len(items)}項目）\n")
        readme.append("| No. | 項目 | Pages版 |\n|---|---|---|")
        readme.append(readme_rows(items))
        if appx:
            readme.append(f"\n### {CHAPTERS[ch]} 付録（{len(appx)}件）\n")
            readme.append("| No. | 項目 | Pages版 |\n|---|---|---|")
            readme.append(readme_rows(appx))
    readme.append("""
## 形式についての注記

- クイズの正解は、各項目の取得時にChatGPT側で実際に全選択肢をクリックして確認した記録（判定文言・「正解：X」表示・✓/✗記録・正解の並びの要約）に基づきます。複数の記録がある場合はすべて一致した場合のみインタラクティブ化しています。
- 第2章061「利得禁止の原則」のクイズは、取得時にはChatGPT側で設問が表示されませんでしたが、ユーザーが保存したスナップショットに埋め込まれていた設問データを回収できたため、全12問をファイル・Pages版とも収録しています。
- 第2章073「傷害保険」は、ChatGPT側でクイズの設問自体が生成されなかったため（スナップショットでも設問が存在しないことを確認済み）、ファイル・Pages版とも設問は収録されていません（その旨がファイルに明記されています）。
- 第2章056「長期平準定期保険の経理処理」は取得中に表示が切り替わり2つの版が存在しましたが、ユーザーが保存したスナップショットから第二版（最新版）の全文が回収できたため、第二版を正本としています（詳細はファイル内の注記どおり）。
- シミュレーション（スライダー等）は原典で操作して初期値と操作結果を記録したもので、Pages版では記録を静的に表示します。操作可能なシミュレーションはMuseアプリ内のスペース版に収録されています。
""")
    with open(os.path.join(BASE, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(readme))
    zpath = os.path.join(BASE, "fp-wordbook.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(BASE, "README.md"), "README.md")
        for root, _dirs, fnames in os.walk(DOCS):
            for fn in fnames:
                full = os.path.join(root, fn)
                z.write(full, os.path.relpath(full, BASE))
        for fn in sorted(os.listdir(WORDS)):
            if fn.endswith(".md"):
                z.write(os.path.join(WORDS, fn), os.path.join("words", fn))
    print(f"built {len(entries)} pages + index; items={n_items} appendices={n_appx}")
    print(f"interactive quiz questions: {total_i}; static: {total_s}")
    for ch in (1, 2, 3):
        print(f"  ch{ch}: interactive={per_ch[ch]['i']} static={per_ch[ch]['s']}")
    if static_files:
        print("FILES WITH STATIC (unparseable) QUESTIONS:")
        for stem, cnt in static_files:
            print(f"  {stem}: {cnt}")
    print("zip:", zpath, os.path.getsize(zpath), "bytes")

if __name__ == "__main__":
    main()
