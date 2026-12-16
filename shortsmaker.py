"""쇼츠 메이커 - 소재 라이브러리에서 골라 세로 쇼츠(mp4)를 만드는 개인용 도구.

흐름: 대본 -> 음성(TTS) -> 자막 -> 배경 영상 합성(FFmpeg) -> output/*.mp4
키 없이도 동작합니다.
  - 대본: 라이브러리에 적어둔 대본 사용 (비어 있고 ANTHROPIC_API_KEY가 있으면 Claude가 작성)
  - 음성: edge-tts (무료, 키 불필요). 설치/인터넷이 없으면 무음으로 대체해서 흐름은 끝까지 돌아감
  - 배경: clips/ 폴더의 내 영상(여러 개면 섞어서 사용). 없으면 단색 배경
"""
import asyncio
import json
import os
import platform
import random
import re
import shutil
import subprocess
import tempfile
import textwrap
import time
from pathlib import Path

BASE = Path(__file__).parent
LIB = BASE / "library.json"
OUT = BASE / "output"
CLIPS = BASE / "clips"
W, H = 1080, 1920
DEFAULT_VOICE = "ko-KR-SunHiNeural"  # 밝은 여성 톤. 남성: ko-KR-InJoonNeural
LANGS = {"en": "영어"}
VOICES = {"ko": "ko-KR-SunHiNeural", "ja": "ja-JP-NanamiNeural", "en": "en-US-AriaNeural"}
FIELD = {"ko": "script", "ja": "script_ja", "en": "script_en"}
WRAP = {"ko": 12, "ja": 12, "en": 20}
EDU_NOTE = "Educational content only. Not a substitute for instruction from a certified flight instructor. Always verify with current FAA publications."
LINK_LABEL = {"ko": "상품 보기", "ja": "商品はこちら", "en": "Get it here"}
DISCLOSURE = {
    "ko": "이 영상에는 제휴 링크가 포함되어 있으며, 구매 시 수수료를 받을 수 있습니다.",
    "ja": "この動画にはアフィリエイトリンクが含まれており、購入により手数料を受け取る場合があります。",
    "en": "As an Amazon Associate I earn from qualifying purchases. This video contains affiliate links.",
}


# ---------------------------------------------------------------- 라이브러리
def load_lib():
    if not LIB.exists():
        return []
    items = json.loads(LIB.read_text(encoding="utf-8"))
    for i in items:  # 예전 형식과 호환
        i.setdefault("points", "")
        i.setdefault("link", "")
        i.setdefault("script_ja", "")
        i.setdefault("script_en", "")
        i.setdefault("scenes", [])
        i.setdefault("kicker", "")
        i.setdefault("videos", {})
        if i.get("video") and not i["videos"]:
            i["videos"] = {"ko": i["video"]}
    return items


def save_lib(items):
    LIB.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def add_idea(topic, hook="", script="", tags="", points="", link="", script_ja="", script_en=""):
    items = load_lib()
    new_id = max([i["id"] for i in items], default=0) + 1
    items.append({"id": new_id, "topic": topic, "hook": hook, "script": script, "script_ja": script_ja, "script_en": script_en,
                  "points": points, "link": link, "tags": tags, "status": "new", "videos": {}})
    save_lib(items)
    return new_id


def get_idea(idea_id):
    for i in load_lib():
        if i["id"] == idea_id:
            return i
    raise KeyError(f"소재 {idea_id}번이 없어요")


def update_idea(idea_id, **fields):
    items = load_lib()
    for i in items:
        if i["id"] == idea_id:
            i.update(fields)
    save_lib(items)


# ---------------------------------------------------------------- 대본
def write_script(idea, lang="ko"):
    field = FIELD[lang]
    if idea.get(field, "").strip():
        return idea[field].strip()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(f"{LANGS[lang]} 대본이 비어 있어요. 직접 적거나 ANTHROPIC_API_KEY를 설정하면 Claude가 써줍니다.")
    import anthropic
    base = ""
    if lang != "ko" and idea.get("script", "").strip():
        base = (f"아래 한국어 대본을 자연스러운 {LANGS[lang]} 쇼츠 내레이션으로 옮겨줘"
                f"(직역 금지, {LANGS[lang]} 시청자에게 자연스럽게).\n" + idea["script"])
    prompt = (
        f"{LANGS[lang]} 유튜브 쇼츠 내레이션 대본을 써줘. 길이는 30~40초(한국어 약 180~240자, 일본어 약 200~280자, 영어 약 80~110단어).\n"
        f"상품/주제: {idea['topic']}\n특징: {idea.get('points', '')}\n훅(첫 문장 아이디어): {idea.get('hook', '')}\n{base}\n"
        "규칙: 첫 문장은 시청자를 붙잡는 훅. 문장은 짧게, 한 줄에 한 문장. "
        "위에 적힌 특징만 말할 것(없는 기능이나 효과, 과장 금지). "
        "마크다운, 제목, 설명 없이 읽을 대본만 출력."
    )
    msg = anthropic.Anthropic().messages.create(
        model=os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"),
        max_tokens=800, messages=[{"role": "user", "content": prompt}])
    return msg.content[0].text.strip()


# ---------------------------------------------------------------- 음성
def _run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("명령 실패: " + " ".join(map(str, cmd[:3])) + "\n" + r.stderr[-1500:])
    return r


def duration(path):
    r = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
              "-of", "default=nw=1:nk=1", str(path)])
    return float(r.stdout.strip())


def make_voice(text, out_mp3, voice=DEFAULT_VOICE):  # 영어는 글자 수 기준 대체 길이도 따로 계산
    """(길이(초), 실제 음성 사용 여부) 반환."""
    try:
        import edge_tts

        async def go():
            await edge_tts.Communicate(text, voice).save(str(out_mp3))
        asyncio.run(go())
        if Path(out_mp3).exists() and Path(out_mp3).stat().st_size > 1000:
            return duration(out_mp3), True
    except Exception as e:  # 미설치/오프라인
        print(f"[음성 대체] edge-tts 사용 불가 -> 무음으로 진행 ({type(e).__name__})")
    ascii_ratio = sum(c.isascii() for c in text) / max(1, len(text))
    cps = 14.0 if ascii_ratio > 0.8 else 5.5  # 영어는 초당 약 14자(공백 포함), 한/일은 5.5자
    chars = len(text) if ascii_ratio > 0.8 else len(re.sub(r"\s", "", text))
    secs = max(5.0, chars / cps)
    _run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
          "-t", f"{secs:.2f}", "-q:a", "9", str(out_mp3)])
    return secs, False


# ---------------------------------------------------------------- 자막
def split_sentences(text):
    parts = re.split(r"(?<=[.!?…])\s+|(?<=[。！？])|\n+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _ass_time(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def default_font(lang="ko"):
    if os.environ.get("SHORTS_FONT"):
        return os.environ["SHORTS_FONT"]
    sysname = platform.system()
    if sysname == "Windows":
        return {"ko": "Malgun Gothic", "ja": "Yu Gothic", "en": "Arial"}[lang]
    if sysname == "Darwin":
        return {"ko": "Apple SD Gothic Neo", "ja": "Hiragino Sans", "en": "Helvetica Neue"}[lang]
    return "Noto Sans CJK KR" if lang in ("ko", "en") else "Noto Sans CJK JP"


def build_ass(sentences, total, path, font, wrap=12):
    weights = [max(len(s), 4) for s in sentences]
    scale = total / sum(weights)
    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding\n"
        f"Style: Main,{font},76,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
        "1,0,0,0,100,100,0,0,1,7,0,2,70,70,520,1\n\n"
        "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    lines, t = [], 0.0
    for s, w in zip(sentences, weights):
        d = w * scale
        wrapped = r"\N".join(textwrap.wrap(s, width=wrap, break_long_words=True))
        lines.append(f"Dialogue: 0,{_ass_time(t)},{_ass_time(t + d)},Main,,0,0,0,,{wrapped}")
        t += d
    Path(path).write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- 배경 영상
def build_background(total, out_mp4, clips_dir, work):
    clips_dir = Path(clips_dir)
    files = sorted(p for p in clips_dir.glob("*") if p.suffix.lower() in {".mp4", ".mov", ".m4v", ".mkv", ".webm"}) \
        if clips_dir.exists() else []
    if not files:
        _run(["ffmpeg", "-y", "-f", "lavfi", "-i",
              f"color=c=0x16213e:s={W}x{H}:r=30:d={total:.2f}",
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", str(out_mp4)])
        return False
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,format=yuv420p")
    segs, remaining, n = [], total, 0
    while remaining > 0.05:
        src = random.choice(files)
        clip_len = duration(src)
        seg = min(clip_len, remaining, 5.0)
        start = random.uniform(0, max(0.0, clip_len - seg))
        seg_path = Path(work) / f"seg{n}.mp4"
        _run(["ffmpeg", "-y", "-ss", f"{start:.2f}", "-t", f"{seg:.2f}", "-i", str(src), "-an",
              "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(seg_path)])
        segs.append(seg_path)
        remaining -= duration(seg_path)
        n += 1
    lst = Path(work) / "list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in segs), encoding="utf-8")
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", str(out_mp4)], cwd=work)
    return True


# ---------------------------------------------------------------- 업로드용 문구
def make_post_text(idea, lang, script):
    first = split_sentences(script)[0] if script.strip() else idea["topic"]
    tags = [t.strip().replace(" ", "") for t in re.split(r"[,#]", idea.get("tags", "")) if t.strip()]
    if lang == "en":
        tags = [t for t in tags if t.isascii()]
    tags = " ".join("#" + t for t in (tags if lang in ("ko", "en") else []) + ["Shorts"])
    first = idea.get("title_" + lang) or first
    lines = [f"[제목] {first}", "", "[설명]"]
    lines += list(idea.get("desc_" + lang) or [])
    pts = [p.strip("-• ").strip() for p in idea.get("points", "").splitlines() if p.strip()] if lang == "ko" else []
    lines += [f"- {p}" for p in pts]
    if idea.get("link"):
        lines += ["", f"{LINK_LABEL[lang]}: {idea['link']}"]
    if idea.get("link"):  # 제휴 링크가 있을 때만 제휴 고지
        lines += ["", DISCLOSURE[lang]]
    elif lang == "en":
        lines += ["", EDU_NOTE]
    lines += ["", tags]
    return "\n".join(lines)


# ---------------------------------------------------------------- 전체 조립
def clips_for(idea_id):
    d = CLIPS / str(idea_id)
    return d if d.exists() and any(d.iterdir()) else CLIPS


def make_video(idea_id, lang="en", voice=None, clips_dir=None, log=print):
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise RuntimeError(f"{tool}가 설치돼 있지 않아요. FFmpeg를 먼저 설치하세요.")
    import explainer
    idea = get_idea(idea_id)
    voice = voice or VOICES[lang if lang in VOICES else "en"]
    if lang == "ko":
        scenes = idea.get("scenes_ko") or []
        if not scenes:
            raise RuntimeError("scenes_ko(한국어 장면)가 비어 있어요.")
        script = " ".join(sc["text"].strip() for sc in scenes)
        update_idea(idea_id, script=script)
        idea = dict(get_idea(idea_id), scenes=scenes, kicker=idea.get("kicker_ko") or idea.get("kicker"))
        os.environ["SHORTS_FONT_EN"] = "Noto Sans CJK KR"
    else:
        scenes = idea.get("scenes") or []
        if scenes:  # 장면이 있으면 내레이션은 장면 글에서 만든다
            script = " ".join(sc["text"].strip() for sc in scenes)
            if script != idea.get("script_en", "").strip():
                update_idea(idea_id, script_en=script)
                idea = get_idea(idea_id)
        else:
            write_script(idea, "en")  # 대본이 비었으면 API로 작성(또는 안내 오류)
            idea = get_idea(idea_id)
            if not idea.get("script_en", "").strip():
                update_idea(idea_id, script_en=write_script(idea, "en"))
                idea = get_idea(idea_id)
    OUT.mkdir(exist_ok=True)
    stamp = time.strftime("%m%d_%H%M%S")
    out = OUT / f"{idea_id:03d}_{lang}_{stamp}.mp4"
    try:
        with tempfile.TemporaryDirectory() as work:
            real = explainer.render(idea, voice, out, work, log=log)
    finally:
        os.environ.pop("SHORTS_FONT_EN", None)
    fld = "script" if lang == "ko" else "script_en"
    out.with_suffix(".txt").write_text(make_post_text(get_idea(idea_id), lang, script if lang == "ko" else idea["script_en"]), encoding="utf-8")
    videos = get_idea(idea_id)["videos"]
    videos[lang] = str(out)
    update_idea(idea_id, status="made", videos=videos)
    notes = []
    if not real:
        notes.append("음성: edge-tts를 못 써서 무음으로 만들었어요 (pip install edge-tts + 인터넷 필요)")
    return out, notes


def auto_scenes(idea_id):
    """Claude로 내레이션에 맞는 화면 장면 구성을 만든다 (장면 글을 이어 붙이면 내레이션과 같아야 함)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY가 필요해요 (설정에서 Secrets에 넣으세요).")
    import anthropic
    idea = get_idea(idea_id)
    narr = idea.get("script_en", "").strip()
    if not narr:
        raise RuntimeError("영어 대본이 비어 있어요.")
    prompt = (
        "Turn this aviation-education narration into scenes for a motion-graphic explainer Short.\n"
        "Return ONLY a JSON list. Each item: {\"text\": <exact narration words for the scene>, \"visual\": {...}}.\n"
        "Joined with single spaces, all scene texts must equal the narration EXACTLY (do not reword, add or drop words).\n"
        "Visual types: "
        "{\"type\":\"title\",\"title\":\"SHORT TITLE\",\"subtitle\":\"one line\"}; "
        "{\"type\":\"formula\",\"heading\":\"NAME\",\"left\":\"X =\",\"top\":\"NUMERATOR\",\"bottom\":\"DENOMINATOR\"}; "
        "{\"type\":\"list\",\"heading\":\"NAME\",\"items\":[[\"I\",\"Illness\"],...]} (max 6 items); "
        "{\"type\":\"stat\",\"label\":\"SMALL LABEL\",\"value\":\"SHORT VALUE\"}; "
        "{\"type\":\"turn\",\"heading\":\"NAME\",\"rate\":\"3 DEG / SEC\",\"full\":\"360 DEG = 2 MIN\"}.\n"
        "Start with a title scene. Use only facts that appear in the narration. 3 to 5 scenes.\n\nNARRATION:\n" + narr)
    msg = anthropic.Anthropic().messages.create(
        model=os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"), max_tokens=1500,
        messages=[{"role": "user", "content": prompt}])
    raw = msg.content[0].text.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    scenes = json.loads(raw)
    norm = lambda x: re.sub(r"\s+", " ", x).strip()
    if norm(" ".join(sc["text"] for sc in scenes)) != norm(narr):
        raise RuntimeError("Claude가 대본 문장을 바꿨어요. 다시 눌러 주세요.")
    update_idea(idea_id, scenes=scenes)
    return scenes


def make_all(idea_id, langs, log=print, progress=None):
    """여러 언어를 차례로 만든다. progress(done, total)를 호출."""
    results, notes_all = {}, []
    for n, lang in enumerate(langs):
        if progress:
            progress(n, len(langs))
        try:
            path, notes = make_video(idea_id, lang, log=log)
            results[lang] = str(path)
            notes_all += notes
        except Exception as e:
            results[lang] = f"실패: {e}"
    if progress:
        progress(len(langs), len(langs))
    return results, sorted(set(notes_all))


if __name__ == "__main__":
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "list":
        for i in load_lib():
            print(f"{i['id']:>3} [{i['status']}] {i['topic']}")
    elif cmd == "add":
        print("추가됨:", add_idea(sys.argv[2], *(sys.argv[3:5])))
    elif cmd == "make":
        langs = sys.argv[3].split(",") if len(sys.argv) > 3 else ["ko"]
        res, notes = make_all(int(sys.argv[2]), langs)
        for k, v in res.items():
            print(k, "->", v)
        for n in notes:
            print(" -", n)
