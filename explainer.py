"""항공 교육용 모션그래픽 설명 영상 렌더러 (cairo로 장면을 그려 FFmpeg로 합침).

장면(scene) 하나 = 내레이션 문장 묶음 + 화면 구성(visual).
visual 종류: title, formula, list, stat, turn
"""
import asyncio
import math
import re
import subprocess
from pathlib import Path

import cairocffi as cairo

W, H, FPS = 1080, 1920, 30
NAVY_TOP, NAVY_BOT = (0.043, 0.082, 0.19), (0.035, 0.055, 0.12)
YELLOW, CYAN, WHITE = (1.0, 0.82, 0.25), (0.44, 0.83, 1.0), (1, 1, 1)
CARD, MUTED = (0.07, 0.11, 0.23), (0.62, 0.69, 0.84)
FONT = "Inter"  # 환경변수 SHORTS_FONT_EN 으로 바꿀 수 있음
CAP_Y = 1560
# ---- 레이아웃 규칙 (8px 그리드) ----
GRID = 8
SAFE_T, SAFE_B, SAFE_X = 220, 320, 64          # 안전 영역: 위 220, 아래 320, 좌우 64
SAFE_L, SAFE_R, SAFE_BOT = SAFE_X, W - SAFE_X, H - SAFE_B   # 64, 1016, 1600
GAP_TITLE, GAP_IMG, GAP_MIN = 40, 64, 32       # 제목↔본문, 본문↔이미지, 요소 최소 간격
MIN_BODY, LINE_K = 48, 1.35                    # 본문 최소 크기, 줄간격 배수
KICKER_Y, BAR_Y, BAR_H = 272, 296, 8           # 상단 키커 기준선, 진행 바
HEAD_SIZE = 56
HEAD_Y = 392                                   # 제목 기준선: 바(288) + 40 + 대문자 높이
CONTENT_Y = 432                                # 본문 시작선 = 제목 아래 40
CAP_SIZE, CAP_PAD = 56, 24                     # 자막 기본 크기, 바 안쪽 여백
_REC = None                                    # 검증용 텍스트 박스 기록
CAP_TOP = 1400                                 # 자막 바가 쓰는 위쪽 한계(2줄 기준)


def g8(v):
    return int(round(v / GRID) * GRID)


def _rec_box(c, s, x0, y, a):
    if _REC is None or a < 0.05 or not s.strip():
        return
    xb, yb, w, h, _, _ = c.text_extents(s)
    _REC.append((x0 + xb, y + yb, x0 + xb + w, y + yb + h, s, c.get_font_matrix().xx))


# ------------------------------------------------------------ 음성 + 단어 타이밍
def _estimate_words(text):
    words = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    t, out = 0.0, []
    for pos, w in words:
        d = max(0.18, len(w) / 14.0)
        out.append((t, t + d, w, pos))
        t += d + (0.35 if w[-1] in ".!?" else 0.05)
    return out


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])
    return r


def duration(path):
    r = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)])
    return float(r.stdout.strip())


def _local_voice(text, out_mp3):
    """edge-tts를 못 쓸 때: 내려받아 둔 Kokoro 모델로 로컬 음성(문장별 길이로 단어 타이밍 추정)."""
    import os
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro
    base = os.environ.get("KOKORO_DIR") or next((p for p in ("/home/claude/tts", str(Path(__file__).parent / "tts")) if Path(p, "voices-v1.0.bin").exists()), None)
    if not base:
        raise RuntimeError("no local model")
    k = Kokoro(str(Path(base) / "kokoro-v1.0.int8.onnx"), str(Path(base) / "voices-v1.0.bin"))
    voice = os.environ.get("KOKORO_VOICE", "af_heart")
    sents = [(m.start(), m.group()) for m in re.finditer(r"[^.!?]+[.!?]?", text) if m.group().strip()]
    sr, pos, parts, words = 24000, 0.0, [], []
    for st, sent in sents:
        lead = len(sent) - len(sent.lstrip())
        clean = sent.strip()
        a, sr = k.create(clean, voice=voice, speed=1.0, lang="en-us")
        a = np.asarray(a, dtype="float32")
        nz = np.where(np.abs(a) > 0.01)[0]
        if len(nz):
            a = a[max(0, nz[0] - int(0.03 * sr)): nz[-1] + int(0.08 * sr)]
        dur = len(a) / sr
        toks = [(mm.start(), mm.group()) for mm in re.finditer(r"\S+", clean)]
        wts = [len(w) + 1 for _, w in toks]
        tot = float(sum(wts)) or 1.0
        t0 = pos
        for (off, w), wt in zip(toks, wts):
            t1 = t0 + dur * wt / tot
            words.append((t0, t1, w, st + lead + off))
            t0 = t1
        parts.append(a)
        gap = np.zeros(int(0.28 * sr), dtype="float32")
        parts.append(gap)
        pos += dur + 0.28
    sf.write(str(out_mp3) + ".wav", np.concatenate(parts), sr)
    _run(["ffmpeg", "-y", "-i", str(out_mp3) + ".wav", "-q:a", "3", str(out_mp3)])
    return duration(out_mp3), True, words


def timed_voice(text, out_mp3, voice):
    """(전체 길이, 실제 음성 여부, [(시작, 끝, 단어, 글자위치)])"""
    try:
        import edge_tts

        async def go():
            import os
            rate = os.environ.get("VOICE_RATE") or ("+20%" if str(voice).startswith("ko") else "+0%")
            try:
                comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
            except TypeError:  # 옛 버전은 기본이 단어 단위
                comm = edge_tts.Communicate(text, voice, rate=rate)
            raw = []
            with open(out_mp3, "wb") as f:
                async for ch in comm.stream():
                    if ch["type"] == "audio":
                        f.write(ch["data"])
                    elif ch["type"] == "WordBoundary":
                        raw.append((ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]))
            return raw
        raw = asyncio.run(go())
        if raw and Path(out_mp3).stat().st_size > 1000:
            words, ptr = [], 0
            for s, e, w in raw:
                k = text.find(w, ptr)
                if k < 0:
                    k = ptr
                words.append((s, e, w, k))
                ptr = k + len(w)
            return duration(out_mp3), True, words
    except Exception as e:
        print(f"[음성 대체] edge-tts 사용 불가 -> 로컬 음성 시도 ({type(e).__name__})")
        try:
            if str(voice).startswith("ko"):
                raise RuntimeError("한국어 로컬 음성 없음")
            return _local_voice(text, out_mp3)
        except Exception as e2:
            print(f"[음성 대체] 로컬 음성도 불가 -> 무음 ({type(e2).__name__}: {e2})")
    words = _estimate_words(text)
    secs = max(5.0, words[-1][1] + 0.3) if words else 5.0
    _run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{secs:.2f}", "-q:a", "9", str(out_mp3)])
    return secs, False, words


# ------------------------------------------------------------ 그리기 도구
def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def rrect(c, x, y, w, h, r):
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()


def _ensure_fonts():
    import os, shutil
    src = Path(__file__).resolve().parent / "assets" / "fonts"
    if not src.exists():
        return
    try:
        out = subprocess.run(["fc-list", ":family=Inter"], capture_output=True, text=True).stdout
    except Exception:
        out = "x"
    if out.strip():
        return
    dst = Path.home() / ".fonts"; dst.mkdir(exist_ok=True)
    for f in src.glob("*.otf"):
        shutil.copy(f, dst / f.name)
    subprocess.run(["fc-cache", "-f", str(dst)], capture_output=True)


_ensure_fonts()
_FO = cairo.FontOptions()
_FO.set_antialias(cairo.ANTIALIAS_GRAY); _FO.set_hint_style(cairo.HINT_STYLE_NONE); _FO.set_hint_metrics(cairo.HINT_METRICS_OFF)


def font(c, size, bold=True, name=None):
    c.set_font_options(_FO)
    c.select_font_face(name or FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    c.set_font_size(size)


def tw(c, s):
    return c.text_extents(s)[4]


def text(c, s, x, y, size, color, a=1.0, anchor="l", bold=True, track=0):
    if track and any("\uac00" <= ch <= "\ud7a3" for ch in s):
        track = 0  # 한글은 자간을 벌리면 어색해 보여서 그대로 둔다
    font(c, size, bold)
    if track:
        total = sum(tw(c, ch) + track for ch in s) - track
    else:
        total = tw(c, s)
    x0 = x - total / 2 if anchor == "c" else (x - total if anchor == "r" else x)
    if not track and (x0 < SAFE_L - 1 or x0 + total > SAFE_R + 1) and size > MIN_BODY:
        room = (SAFE_R - SAFE_L) if anchor == "c" else (SAFE_R - max(x, SAFE_L))
        while size > MIN_BODY and tw(c, s) > room:
            size -= 2; font(c, size, bold)
        total = tw(c, s)
        x0 = x - total / 2 if anchor == "c" else (x - total if anchor == "r" else x)
    _rec_box(c, s, x0, y, a) if not track else _rec_box(c, s, x0, y, a)
    c.set_source_rgba(*color, a)
    if track:
        for ch in s:
            c.move_to(x0, y)
            c.show_text(ch)
            x0 += tw(c, ch) + track
    else:
        c.move_to(x0, y)
        c.show_text(s)


def wrap(c, s, size, maxw):
    font(c, size)
    lines, cur = [], ""
    for w in s.split():
        t = (cur + " " + w).strip()
        if tw(c, t) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def background():
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(s)
    g = cairo.LinearGradient(0, 0, 0, H)
    g.add_color_stop_rgb(0, *NAVY_TOP)
    g.add_color_stop_rgb(1, *NAVY_BOT)
    c.set_source(g)
    c.paint()
    c.set_line_width(1)
    c.set_source_rgba(0.45, 0.6, 1.0, 0.06)
    for x in range(0, W, 60):
        c.move_to(x, 0); c.line_to(x, H)
    for y in range(0, H, 60):
        c.move_to(0, y); c.line_to(W, y)
    c.stroke()
    return s


_BG = {}


def background_theme(theme):
    if theme in _BG:
        return _BG[theme]
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(surf)
    g = cairo.LinearGradient(0, 0, 0, H)
    stops = {
        "dusk": ((0, (0.04, 0.07, 0.19)), (0.45, (0.10, 0.10, 0.28)), (0.78, (0.30, 0.16, 0.36)), (0.93, (0.62, 0.30, 0.34)), (1, (0.85, 0.45, 0.30))),
        "dawn": ((0, (0.04, 0.10, 0.28)), (0.55, (0.12, 0.25, 0.52)), (0.82, (0.55, 0.45, 0.60)), (0.94, (0.92, 0.62, 0.40)), (1, (0.99, 0.78, 0.42))),
        "night": ((0, NAVY_TOP), (1, NAVY_BOT)),
        "teal": ((0, (0.03, 0.10, 0.17)), (0.6, (0.05, 0.20, 0.27)), (1, (0.08, 0.30, 0.34))),
    }.get(theme) or ((0, NAVY_TOP), (1, NAVY_BOT))
    for off, col in stops:
        g.add_color_stop_rgb(off, *col)
    c.set_source(g); c.paint()
    _BG[theme] = surf
    return surf


def draw_horizon(c, t, kind, a):
    hy = 1760
    c.set_source_rgba(0.02, 0.03, 0.08, a)
    if kind in (None, "hills"):
        c.move_to(0, H); c.line_to(0, hy + 40)
        for x in range(0, W + 40, 40):
            c.line_to(x, hy + 28 * _m.sin(x * 0.011 + 1) + 14 * _m.sin(x * 0.027))
        c.line_to(W, H); c.close_path(); c.fill()
        for k in range(26):
            x = (k * 43 + 17) % W; y = hy + 36 + (k * 29) % 100
            c.set_source_rgba(1, 0.85, 0.4, a * (0.35 + 0.5 * (0.5 + 0.5 * _m.sin(t * 2 + k * 1.7)))); c.arc(x, y, 3, 0, 6.2832); c.fill()
    elif kind == "campus":
        c.rectangle(0, hy + 70, W, H)
        for x, w, h in ((20, 170, 110), (210, 130, 150), (350, 110, 90), (700, 140, 130), (860, 200, 105)):
            c.rectangle(x, hy + 70 - h, w, h)
        c.rectangle(500, hy - 120, 110, 190); c.fill()
        c.move_to(490, hy - 120); c.line_to(555, hy - 190); c.line_to(620, hy - 120); c.close_path(); c.fill()
        c.arc(555, hy - 70, 26, 0, 6.2832); c.set_source_rgba(0.95, 0.9, 0.7, a); c.fill()
        c.set_source_rgba(0.95, 0.9, 0.7, a * 0.9); c.set_line_width(4)
        c.move_to(555, hy - 70); c.line_to(555, hy - 88); c.move_to(555, hy - 70); c.line_to(567, hy - 66); c.stroke()
        for k in range(30):
            x = 30 + (k * 97) % 1000; y = hy + 30 + (k * 31) % 80
            c.set_source_rgba(1, 0.85, 0.45, a * (0.3 + 0.6 * ((_m.sin(t * 0.7 + k * 2.3) + 1) / 2))); c.rectangle(x, y, 14, 18); c.fill()
    elif kind == "airport":
        c.rectangle(0, hy + 90, W, H)
        c.arc(240, hy + 90, 170, _m.pi, 0); c.close_path()
        c.rectangle(780, hy - 30, 36, 120); c.fill()
        c.move_to(750, hy - 30); c.line_to(846, hy - 30); c.line_to(870, hy - 80); c.line_to(726, hy - 80); c.close_path(); c.fill()
        c.set_source_rgba(1, 0.85, 0.45, a * 0.9); c.rectangle(740, hy - 72, 116, 26); c.fill()
        if int(t * 1.5) % 2 == 0:
            c.set_source_rgba(1, 0.3, 0.3, a); c.arc(798, hy - 92, 6, 0, 6.2832); c.fill()
        for k in range(14):
            c.set_source_rgba(1, 0.85, 0.45, a * (0.4 + 0.5 * ((_m.sin(t * 3 - k * 0.6) + 1) / 2))); c.arc(40 + k * 76, hy + 120, 5, 0, 6.2832); c.fill()


def dyn_bg(c, t, theme, level="lively", horizon=None, spot=False):
    if isinstance(theme, str) and theme.startswith("art:"):
        _, kind, idx = theme.split(":")
        if kind == "cockpit":
            import cockpit_bg as _cb
            _cb.draw_cockpit(c, _cb.VARIANTS[int(idx)], t, video=True)
        else:
            import ideas_bg as _ib
            _ib.draw(c, int(idx), t)
        return
    c.set_source_surface(background_theme(theme), 0, 0); c.paint()
    if level == "clean":  # 그라데이션만: 별, 구름, 실루엣 없이 깔끔하게
        return
    n_star = 46 if level != "calm" else 18
    for k in range(n_star):
        x = (k * 389) % W; y = (k * 677) % 1500 + 60
        al = 0.15 + 0.55 * (0.5 + 0.5 * _m.sin(t * (0.8 + (k % 5) * 0.35) + k))
        c.set_source_rgba(1, 1, 0.95, al * (0.5 if theme in ("dusk", "dawn") else 0.9)); c.arc(x, y, 1.5 + (k % 3) * 0.8, 0, 6.2832); c.fill()
    if spot:
        for side in (-1, 1):
            ang = 0.25 * _m.sin(t * 0.7 + side) 
            c.save(); c.translate(W / 2 + side * 520, -40); c.rotate(ang * side)
            c.set_source_rgba(1, 1, 0.85, 0.07)
            c.move_to(0, 0); c.line_to(-150, 1300); c.line_to(150, 1300); c.close_path(); c.fill()
            c.restore()
    if level != "calm":
        for layer, (spd, alpha, ys) in enumerate(((14, 0.05, (330, 780, 1230)), (30, 0.08, (520, 1000, 1420)))):
            for j, y in enumerate(ys):
                x = ((j * 431 + t * spd * (1 + layer)) % (W + 700)) - 350
                c.set_source_rgba(1, 1, 1, alpha)
                for dx, r in ((0, 80), (120, 105), (250, 78), (-110, 62)):
                    c.save(); c.translate(x + dx, y + (r % 7) * 4); c.scale(1.9, 0.62); c.arc(0, 0, r, 0, 6.2832); c.restore(); c.fill()
    if level == "lively":
        for k in range(14):
            x = (k * 227 + 60) % W
            y = H - ((t * (30 + (k % 4) * 14) + k * 311) % (H + 100))
            c.set_source_rgba(*YELLOW, 0.10 + 0.08 * _m.sin(t + k)); c.arc(x + 25 * _m.sin(t * 0.6 + k), y, 9 + (k % 3) * 5, 0, 6.2832); c.fill()
    if horizon != "none":
        draw_horizon(c, t, horizon, 0.85 if level != "calm" else 0.55)
    if level == "lively" and horizon in (None, "hills"):
        px = ((t * 90) % (W + 400)) - 200
        py = 1712 - 0.03 * px
        c.save(); c.translate(px, py); c.scale(0.5, 0.5)
        c.set_source_rgba(0.85, 0.9, 1, 0.8)
        rrect(c, -90, -10, 180, 20, 10); c.fill()
        c.move_to(-80, -8); c.line_to(-105, -42); c.line_to(-72, -42); c.line_to(-52, -8); c.close_path(); c.fill()
        c.move_to(-10, 6); c.line_to(-55, 46); c.line_to(-28, 46); c.line_to(30, 6); c.close_path(); c.fill()
        c.restore()
        if int(t * 2) % 2 == 0:
            c.set_source_rgba(1, 0.3, 0.3, 0.95); c.arc(px - 52, py - 20, 5, 0, 6.2832); c.fill()


# ------------------------------------------------------------ 장면
def heading(c, v, lt):
    if v.get("heading"):
        al = v.get("_align", "l")
        text(c, v["heading"].upper(), SAFE_L if al == "l" else W / 2, HEAD_Y, HEAD_SIZE, YELLOW, ease(lt / 0.4), al)


def sc_title(c, v, lt, p, D):
    e = ease(lt / 0.5)
    y = 780 + (1 - e) * 60
    lines = wrap(c, v.get("title", "").upper(), 130, 900)
    for k, ln in enumerate(lines):
        text(c, ln, W / 2, y + k * 145, 130, YELLOW, e, "c")
    sub = v.get("subtitle", "")
    e2 = ease((lt - 0.35) / 0.5)
    for k, ln in enumerate(wrap(c, sub, 62, 880)):
        text(c, ln, W / 2, y + len(lines) * 145 + 40 + k * 80 + (1 - e2) * 30, 62, WHITE, e2, "c", bold=False)


def sc_formula(c, v, lt, p, D):
    heading(c, v, lt)
    e = ease((lt - 0.2) / 0.5)
    x, y, w, h = 50 + (1 - e) * 90, 560, 980, 300
    c.set_source_rgba(*CARD, e); rrect(c, x, y, w, h, 28); c.fill()
    c.set_source_rgba(*YELLOW, e); c.set_line_width(6); rrect(c, x, y, w, h, 28); c.stroke()
    text(c, v.get("left", ""), x + 50, y + 185, 100, YELLOW, e)
    lw = tw(c, v.get("left", "")) if v.get("left") else 0
    fx = x + 50 + lw + 50
    fw = x + w - 40 - fx
    cx = fx + fw / 2
    text(c, v.get("top", ""), cx, y + 125, 64, WHITE, e, "c")
    c.set_source_rgba(1, 1, 1, e * 0.9); c.set_line_width(4)
    c.move_to(fx, y + 155); c.line_to(fx + fw, y + 155); c.stroke()
    text(c, v.get("bottom", ""), cx, y + 238, 64, CYAN, e, "c")



def draw_flag(c, x, y, sz, e):
    w, h = sz, sz * 0.68
    y0 = y + (sz - h) / 2
    c.save(); rrect(c, x, y0, w, h, 10); c.clip()
    sh = h / 13
    for k in range(13):
        c.set_source_rgba(*((0.70, 0.13, 0.20) if k % 2 == 0 else (1, 1, 1)), e); c.rectangle(x, y0 + k * sh, w, sh + 0.5); c.fill()
    c.set_source_rgba(0.24, 0.23, 0.43, e); c.rectangle(x, y0, w * 0.42, sh * 7); c.fill()
    c.set_source_rgba(1, 1, 1, e)
    for r_ in range(4):
        for q in range(5):
            c.arc(x + w * 0.42 * (q + 0.5) / 5, y0 + sh * 7 * (r_ + 0.5) / 4, sz * 0.022, 0, 6.2832); c.fill()
    c.restore()
    c.set_source_rgba(1, 1, 1, e * 0.9); c.set_line_width(3); rrect(c, x, y0, w, h, 10); c.stroke()


def draw_globe(c, x, y, sz, e):
    cx, cy, r = x + sz / 2, y + sz / 2, sz * 0.42
    c.set_source_rgba(0.20, 0.52, 0.85, e); c.arc(cx, cy, r, 0, 6.2832); c.fill()
    c.set_source_rgba(0.45, 0.78, 0.45, e)
    c.arc(cx - r * 0.25, cy - r * 0.2, r * 0.32, 0, 6.2832); c.fill()
    c.arc(cx + r * 0.3, cy + r * 0.3, r * 0.26, 0, 6.2832); c.fill()
    c.set_source_rgba(1, 1, 1, e * 0.9); c.set_line_width(4)
    c.arc(cx, cy, r, 0, 6.2832); c.stroke()
    c.save(); c.translate(cx, cy); c.scale(0.45, 1); c.arc(0, 0, r, 0, 6.2832); c.restore(); c.stroke()


def deco_cap(c, v, lt, end_y, mood=None):
    e = ease((lt - 0.5) / 0.5)
    if e <= 0:
        return
    A = 1440 - (end_y + 30)
    sc = max(0.45, min(0.9, A / 688))
    cy = 1440 - 336 * sc
    mood = mood or v.get("mood") or ("stressed" if v.get("color") == "red" else "happy")
    c.save(); c.translate(W / 2, cy); c.scale(sc, sc); c.translate(-W / 2, -cy)
    c.push_group(); draw_cap(c, W / 2, cy + (1 - e) * 40, mood, lt); c.pop_group_to_source(); c.paint_with_alpha(e)
    c.restore()


def draw_art(c, name, lt, y0, y1, v=None):
    if not name:
        return
    e = ease((lt - 0.5) / 0.5)
    if e <= 0:
        return
    cx, cy = W / 2, (y0 + y1) / 2
    c.new_path()
    c.save(); c.translate(cx, cy + (1 - e) * 40)
    c.set_line_cap(1); c.set_line_join(1)
    if name == "clock":
        c.set_source_rgba(*CYAN, e); c.set_line_width(14); c.arc(0, 0, 150, 0, 6.2832); c.stroke()
        for k in range(12):
            a = k * 0.5236; c.move_to(125 * _m.sin(a), -125 * _m.cos(a)); c.line_to(140 * _m.sin(a), -140 * _m.cos(a)); c.set_line_width(8); c.stroke()
        c.set_source_rgba(*YELLOW, e); c.set_line_width(14)
        a = lt * 2.0; c.move_to(0, 0); c.line_to(100 * _m.sin(a), -100 * _m.cos(a)); c.stroke()
        a2 = lt * 0.4; c.move_to(0, 0); c.line_to(70 * _m.sin(a2), -70 * _m.cos(a2)); c.stroke()
    elif name == "school":
        c.set_source_rgba(*CYAN, e); c.set_line_width(12)
        c.move_to(-210, -40); c.line_to(0, -170); c.line_to(210, -40); c.close_path(); c.stroke()
        for k in range(4):
            x = -150 + k * 100
            c.rectangle(x - 18, -20, 36, 130); c.stroke()
        c.rectangle(-230, 125, 460, 24); c.stroke()
        c.set_source_rgba(*YELLOW, e); c.arc(0, -75, 20, 0, 6.2832); c.fill()
    elif name == "phone":
        c.set_source_rgba(*CYAN, e); c.set_line_width(12); rrect(c, -80, -150, 160, 300, 28); c.stroke()
        c.arc(0, 112, 10, 0, 6.2832); c.fill()
        c.set_source_rgba(*YELLOW, e); c.set_line_width(10)
        for k in range(3):
            r = 60 + k * 45; c.arc(110, -60, r, -1.0, 0.6); c.stroke()
    elif name == "phone_list":
        c.save(); c.translate(-390, 0); c.scale(0.95, 0.95)
        c.set_source_rgba(*CYAN, e); c.set_line_width(12); rrect(c, -80, -150, 160, 300, 28); c.stroke()
        c.arc(0, 112, 10, 0, 6.2832); c.fill()
        c.set_source_rgba(*YELLOW, e); c.set_line_width(10)
        for k in range(3):
            r = 40 + k * 28; c.arc(95, -60, r, -1.0, 0.6); c.stroke()
        c.restore()
        for k, lab in enumerate((v or {}).get("checks", [])):
            ek = ease((lt - 0.7 - k * 0.35) / 0.4)
            if ek <= 0:
                continue
            yy = -120 + k * 120
            c.set_source_rgba(*YELLOW, ek); c.set_line_width(12)
            c.move_to(-150, yy - 6); c.line_to(-120, yy + 24); c.line_to(-70, yy - 34); c.stroke()
            text(c, lab, -40, yy + 22, 62, WHITE, ek)
    elif name == "checklist":
        c.set_source_rgba(*CYAN, e); c.set_line_width(12); rrect(c, -130, -160, 260, 320, 22); c.stroke()
        for k in range(3):
            y = -90 + k * 90
            c.set_source_rgba(*YELLOW, e); c.move_to(-95, y); c.line_to(-70, y + 22); c.line_to(-35, y - 22); c.stroke()
            c.set_source_rgba(*CYAN, e); c.move_to(-10, y); c.line_to(95, y); c.stroke()
    c.restore()


def sc_list(c, v, lt, p, D):
    heading(c, v, lt)
    items = v.get("items", [])
    n = max(1, len(items))
    row = g8(min(240, 960 // n))
    sz = g8(min(160, row - 48))
    tx = SAFE_L + sz + 40
    maxw = SAFE_R - tx
    pairs = []
    for k, it in enumerate(items):
        badge, label = (it + [""])[:2] if isinstance(it, list) else (str(k + 1), str(it))
        l1, l2 = (label.split("|", 1) + [""])[:2]
        pairs.append((badge, l1, l2))
    def fit(strings, s, lo):
        font(c, s)
        while s > lo and any(tw(c, x) > maxw for x in strings if x):
            s -= 2; font(c, s)
        return s
    s1 = fit([p_[1] for p_ in pairs], 64, MIN_BODY)          # 모든 항목 첫 줄 같은 크기
    s2 = fit([p_[2] for p_ in pairs], max(MIN_BODY, round(s1 * 0.78)), MIN_BODY)
    lh2 = g8(s1 * LINE_K)   # 두 줄 항목: 기준선 간격 = 1.35배
    for k, (badge, l1, l2) in enumerate(pairs):
        t0 = 0.3 + k * (0.65 * D) / n
        e = ease((lt - t0) / 0.45)
        if e <= 0:
            continue
        y = CONTENT_Y + k * row + (1 - e) * 48
        if badge == "US":
            draw_flag(c, SAFE_L, y, sz, e)
        elif badge == "Non-US":
            draw_globe(c, SAFE_L, y, sz, e)
        else:
            c.set_source_rgba(*YELLOW, e); rrect(c, SAFE_L, y, sz, sz, 24); c.fill()
            bs = sz * 0.62
            font(c, bs)
            while tw(c, badge) > sz - 18 and bs > 20:
                bs -= 3; font(c, bs)
            text(c, badge, SAFE_L + sz / 2, y + sz / 2 + bs * 0.36, bs, NAVY_TOP, e, "c")
        mid = y + sz / 2
        cap1, cap2 = s1 * 0.72, s2 * 0.72          # 대문자 높이 근사
        if l2:
            block = cap1 + lh2
            b1 = mid - block / 2 + cap1
            text(c, l1, tx, b1, s1, WHITE, e)
            text(c, l2, tx, b1 + lh2, s2, CYAN, e)
        else:
            text(c, l1, tx, mid + cap1 / 2, s1, WHITE, e)
    if v.get("cap") or (n <= 2 and not v.get("nocap")):
        deco_cap(c, v, lt, CONTENT_Y + n * row)


def sc_stat(c, v, lt, p, D):
    heading(c, v, lt)
    e = ease((lt - 0.2) / 0.5)
    s = 0.9 + 0.1 * e
    x, y, w, h = SAFE_L, g8(max(CONTENT_Y + (0 if v.get("heading") else 0), v.get("y", 600))), SAFE_R - SAFE_L, 416
    c.save(); c.translate(W / 2, y + h / 2); c.scale(s, s); c.translate(-W / 2, -(y + h / 2))
    c.set_source_rgba(*CARD, e); rrect(c, x, y, w, h, 30); c.fill()
    c.set_source_rgba(1, 1, 1, e * 0.85); c.set_line_width(5); rrect(c, x, y, w, h, 30); c.stroke()
    _lb = v.get("label", "").upper(); _ls = 52; font(c, _ls)
    while tw(c, _lb) > w - 96 and _ls > MIN_BODY:
        _ls -= 2; font(c, _ls)
    text(c, _lb, x + 48, y + 104, _ls, MUTED, e)
    val = v.get("value", "")
    isurl = "." in val and " " not in val
    size = 170
    font(c, size)
    while size > 90 and tw(c, val if isurl else val.upper()) > w - 96:
        size -= 5; font(c, size)
    for k, ln in enumerate(wrap(c, val if isurl else val.upper(), size, w - 96)[:2]):
        text(c, ln, x + 48, y + 288 + k * size * LINE_K, size, {"cyan": CYAN, "red": (1.0, 0.45, 0.45)}.get(v.get("color"), YELLOW), e)
    c.restore()
    if v.get("cap"):
        deco_cap(c, v, lt, 600 + 420)
    draw_art(c, v.get("art"), lt, v.get("y", 600) + 480, 1480, v)


def sc_turn(c, v, lt, p, D):
    heading(c, v, lt)
    e = ease(lt / 0.5)
    cx, cy, r = W / 2, 760, 330
    c.set_source_rgba(*CARD, e); c.arc(cx, cy, r + 40, 0, 2 * math.pi); c.fill()
    c.set_source_rgba(1, 1, 1, 0.5 * e); c.set_line_width(5); c.arc(cx, cy, r, 0, 2 * math.pi); c.stroke()
    for k in range(36):
        a = math.radians(k * 10 - 90)
        L = 40 if k % 3 == 0 else 20
        c.set_line_width(5 if k % 3 == 0 else 3)
        c.move_to(cx + (r - L) * math.cos(a), cy + (r - L) * math.sin(a))
        c.line_to(cx + r * math.cos(a), cy + r * math.sin(a)); c.stroke()
    prog = min(1.0, max(0.0, (lt - 0.3) / max(0.5, D - 0.9)))
    ang = math.radians(360 * prog - 90)
    c.set_source_rgba(*YELLOW, 0.35); c.set_line_width(40)
    c.arc(cx, cy, r - 70, -math.pi / 2, ang); c.stroke()
    c.set_source_rgba(*YELLOW, 1); c.set_line_width(12)
    c.move_to(cx, cy); c.line_to(cx + (r - 30) * math.cos(ang), cy + (r - 30) * math.sin(ang)); c.stroke()
    c.arc(cx, cy, 18, 0, 2 * math.pi); c.fill()
    secs = int(120 * prog)
    text(c, f"{secs // 60}:{secs % 60:02d}", cx, 1230, 96, WHITE, e, "c")
    text(c, v.get("rate", ""), cx, 1340, 88, YELLOW, ease((lt - 0.3) / 0.5), "c")
    text(c, v.get("full", ""), cx, 1415, 60, WHITE, ease((lt - 0.6) / 0.5), "c", bold=False)


# ------------------------------------------------------------ 캐릭터 (오리지널 파일럿 캐릭터 "Cap")
SKIN, UNI = (1.0, 0.84, 0.70), (0.13, 0.22, 0.45)


def _circle(c, x, y, r, col, a=1.0):
    c.set_source_rgba(*col, a); c.arc(x, y, r, 0, 2 * math.pi); c.fill()


def _ellipse(c, x, y, rx, ry, col, a=1.0):
    c.save(); c.translate(x, y); c.scale(rx, ry); c.arc(0, 0, 1, 0, 2 * math.pi); c.restore()
    c.set_source_rgba(*col, a); c.fill()


CASUAL = False
HOODIE = (0.27, 0.58, 0.55)
HAIR = (0.22, 0.14, 0.10)


def draw_cap(c, cx, cy, mood, t):
    bob = 8 * math.sin(t * 3.0)
    c.save()
    if mood == "tipsy":
        c.translate(cx, cy + 370); c.rotate(0.06 * math.sin(t * 2.2)); c.translate(-cx, -(cy + 370))
    # 몸통
    if CASUAL:
        c.set_source_rgba(*HOODIE, 1); rrect(c, cx - 150, cy + 70 + bob, 300, 300, 60); c.fill()
        c.set_source_rgba(0.20, 0.46, 0.43, 1); rrect(c, cx - 90, cy + 250 + bob, 180, 90, 24); c.fill()
        c.set_source_rgba(0.94, 0.94, 0.94, 1); c.set_line_width(8); c.set_line_cap(1)
        c.move_to(cx - 28, cy + 100 + bob); c.line_to(cx - 32, cy + 190 + bob); c.move_to(cx + 28, cy + 100 + bob); c.line_to(cx + 32, cy + 190 + bob); c.stroke()
        c.set_source_rgba(0.20, 0.46, 0.43, 1); c.move_to(cx - 60, cy + 70 + bob); c.line_to(cx + 60, cy + 70 + bob); c.line_to(cx, cy + 130 + bob); c.close_path(); c.fill()
    else:
        c.set_source_rgba(*UNI, 1); rrect(c, cx - 150, cy + 70 + bob, 300, 300, 60); c.fill()
        c.set_source_rgba(1, 1, 1, 1); c.move_to(cx - 50, cy + 70 + bob); c.line_to(cx + 50, cy + 70 + bob); c.line_to(cx, cy + 180 + bob); c.close_path(); c.fill()
        c.set_source_rgba(0.1, 0.1, 0.15, 1); c.move_to(cx - 14, cy + 100 + bob); c.line_to(cx + 14, cy + 100 + bob); c.line_to(cx + 20, cy + 230 + bob); c.line_to(cx, cy + 250 + bob); c.line_to(cx - 20, cy + 230 + bob); c.close_path(); c.fill()
        for k in range(2):
            _circle(c, cx + (-70 if k == 0 else 70), cy + 270 + bob, 11, YELLOW)
        for k in (-1, 1):
            c.set_source_rgba(*YELLOW, 1); rrect(c, cx + k * 118 - 28, cy + 80 + bob, 56, 14, 4); c.fill()
            rrect(c, cx + k * 118 - 28, cy + 100 + bob, 56, 14, 4); c.fill()
    if mood == "pill":
        hx, hy2 = cx + 130, cy + 40 + bob + 10 * math.sin(t * 5)
        c.set_source_rgba(*(HOODIE if CASUAL else UNI), 1); c.set_line_width(46); c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.move_to(cx + 130, cy + 230 + bob); c.line_to(hx, hy2); c.stroke()
    else:
        _circle(c, cx + 165, cy + 300 + bob, 32, SKIN)
    _circle(c, cx - 165, cy + 300 + bob, 32, SKIN)
    hy = cy - 90 + bob
    _circle(c, cx - 172, hy + 10, 30, SKIN); _circle(c, cx + 172, hy + 10, 30, SKIN)
    _circle(c, cx, hy, 175, SKIN)
    c.set_source_rgba(0.85, 0.6, 0.45, 1); c.set_line_width(5); c.arc(cx, hy, 175, 0, 2 * math.pi); c.stroke()
    sick, tired, upset = mood == "sick", mood == "tired", mood == "upset"
    stressed, tipsy = mood == "stressed", mood == "tipsy"
    hot = sick or tipsy
    cheek = (0.95, 0.25, 0.25) if hot else (1, 0.55, 0.6)
    for k in (-1, 1):
        _ellipse(c, cx + k * 100, hy + 50, 38, 24, cheek, 0.75 if hot else 0.55)
    brow = (0.35, 0.2, 0.12)
    for k in (-1, 1):
        ex = cx + k * 65
        if tipsy:  # 소용돌이 눈
            c.set_source_rgba(0.1, 0.1, 0.15, 1); c.set_line_width(6)
            for r in range(6, 27, 10):
                c.arc(ex, hy - 5, r, t * 4 * k, t * 4 * k + 4.7); c.stroke()
        else:
            _circle(c, ex, hy - 5, 22, (0.1, 0.1, 0.15))
            _circle(c, ex + 7, hy - 12, 7, (1, 1, 1))
        if sick or tired:  # 반쯤 감은 눈꺼풀
            c.set_source_rgba(*SKIN, 1); c.rectangle(ex - 28, hy - 32, 56, 26 if sick else 30); c.fill()
            c.set_source_rgba(0.1, 0.1, 0.15, 1); c.set_line_width(8); c.move_to(ex - 22, hy - 6); c.line_to(ex + 22, hy - 6); c.stroke()
        if tired:  # 다크서클
            _ellipse(c, ex, hy + 28, 30, 11, (0.55, 0.45, 0.75), 0.6)
        c.set_source_rgba(*brow, 1); c.set_line_width(9); c.set_line_cap(cairo.LINE_CAP_ROUND)
        if sick or stressed or upset:  # 걱정 눈썹 (안쪽이 높게)
            c.move_to(ex - 25, hy - 40 - (16 if k > 0 else 0)); c.line_to(ex + 25, hy - 40 - (0 if k > 0 else 16)); c.stroke()
        elif tired:
            c.move_to(ex - 25, hy - 42); c.line_to(ex + 25, hy - 42); c.stroke()
        else:
            c.arc(ex, hy - 52, 26, math.pi * 1.15, math.pi * 1.85); c.stroke()
    # 코
    _circle(c, cx, hy + 28, 22 if sick else 12, (0.95, 0.3, 0.3) if sick else (0.9, 0.62, 0.5))
    # 입
    c.set_source_rgba(0.45, 0.2, 0.2, 1); c.set_line_width(8)
    if sick or tipsy:
        c.move_to(cx - 40, hy + 95)
        for k in range(1, 9):
            c.line_to(cx - 40 + k * 10, hy + 95 + (7 if k % 2 else -7))
        c.stroke()
    elif stressed or upset:
        c.arc(cx, hy + 118, 40, math.radians(205), math.radians(335)); c.stroke()
    elif tired:
        c.move_to(cx - 28, hy + 98); c.line_to(cx + 28, hy + 98); c.stroke()
    else:
        c.arc(cx, hy + 60, 45, math.radians(25), math.radians(155)); c.stroke()
    if sick:  # 체온계, 땀방울
        c.save(); c.translate(cx + 28, hy + 92); c.rotate(0.45)
        c.set_source_rgba(1, 1, 1, 1); rrect(c, 0, -10, 170, 20, 10); c.fill()
        c.set_source_rgba(0.9, 0.15, 0.15, 1); rrect(c, 80, -6, 86, 12, 6); c.fill()
        _circle(c, 170, 0, 15, (0.9, 0.15, 0.15)); c.restore()
    if sick or stressed:
        for j, off in enumerate((0.0, 0.5)):
            e = (t * 0.8 + off) % 1.0
            c.set_source_rgba(*CYAN, 1 - e); c.arc(cx + (150 if j == 0 else -150), hy - 80 + e * 90, 14, 0, 2 * math.pi); c.fill()
    if upset:  # 눈물
        e = (t * 0.7) % 1.0
        c.set_source_rgba(*CYAN, 1 - e * 0.6); c.arc(cx - 70, hy + 20 + e * 80, 13, 0, 2 * math.pi); c.fill()
    if CASUAL:
        c.set_source_rgba(*HAIR, 1)
        c.move_to(cx - 178, hy - 50); c.arc(cx, hy - 50, 178, math.pi, 2 * math.pi); c.close_path(); c.fill()
        c.arc(cx - 105, hy - 100, 56, 0, 2 * math.pi); c.fill(); c.arc(cx - 15, hy - 110, 58, 0, 2 * math.pi); c.fill(); c.arc(cx + 80, hy - 102, 54, 0, 2 * math.pi); c.fill()
        c.arc(cx + 150, hy - 60, 34, 0, 2 * math.pi); c.fill(); c.arc(cx - 150, hy - 60, 34, 0, 2 * math.pi); c.fill()
    else:
        c.set_source_rgba(*UNI, 1); c.move_to(cx - 170, hy - 90); c.arc(cx, hy - 90, 170, math.pi, 2 * math.pi); c.close_path(); c.fill()
        c.set_source_rgba(0.06, 0.08, 0.15, 1); rrect(c, cx - 195, hy - 100, 390, 34, 17); c.fill()
        c.set_source_rgba(1, 1, 1, 1); c.rectangle(cx - 168, hy - 135, 336, 20); c.fill()
        _circle(c, cx, hy - 170, 30, YELLOW)
        c.set_source_rgba(*UNI, 1); c.set_line_width(6); c.move_to(cx - 18, hy - 168); c.line_to(cx + 18, hy - 168); c.stroke()
    if mood == "pill":
        hx, hy2 = cx + 130, cy + 40 + bob + 10 * math.sin(t * 5)
        _circle(c, hx, hy2, 34, SKIN)
        c.save(); c.translate(hx - 8, hy2 - 34); c.rotate(-0.5)
        c.set_source_rgba(0.9, 0.2, 0.2, 1); rrect(c, -34, -14, 40, 28, 14); c.fill()
        c.set_source_rgba(1, 1, 1, 1); rrect(c, 0, -14, 40, 28, 14); c.fill(); c.restore()
        for k, (dx, dy) in enumerate([(-230, -230), (230, -200), (-250, 40)]):
            a = 0.5 + 0.5 * math.sin(t * 5 + k * 2)
            c.set_source_rgba(*YELLOW, a); c.set_line_width(7)
            c.move_to(cx + dx - 22, hy + dy); c.line_to(cx + dx + 22, hy + dy)
            c.move_to(cx + dx, hy + dy - 22); c.line_to(cx + dx, hy + dy + 22); c.stroke()
    if tired:  # Zzz
        for k in range(3):
            e = (t * 0.6 + k * 0.33) % 1.0
            text(c, "Z", cx + 190 + k * 30, hy - 120 - e * 110, 56 + k * 14, CYAN, 1 - e, bold=True)
    c.restore()


def sc_character(c, v, lt, p, D):
    e = ease(lt / 0.5)
    if v.get("badge"):
        label = v["badge"]
        font(c, 56)
        w = tw(c, label) + 90
        c.set_source_rgba(*YELLOW, e); rrect(c, W / 2 - w / 2, 320, w, 96, 48); c.fill()
        text(c, label, W / 2, 388, 56, NAVY_TOP, e, "c")
    c.save(); c.translate(W / 2, 1000); c.scale(1.25, 1.25); c.translate(-W / 2, -1000)
    c.push_group(); draw_cap(c, W / 2, 1000 - (1 - e) * 40, v.get("mood", "happy"), lt); c.pop_group_to_source(); c.paint_with_alpha(e)
    c.restore()
    if v.get("bubble_top"):
        eb = ease((lt - 0.15) / 0.3)
        font(c, 66)
        label = v["bubble_top"]
        w = tw(c, label) + 90
        x, y = W / 2 - w / 2, 328 + (1 - eb) * 20
        c.set_source_rgba(1, 1, 1, eb); rrect(c, x, y, w, 130, 48); c.fill()
        c.move_to(W / 2 - 40, y + 128); c.line_to(W / 2, y + 205); c.line_to(W / 2 + 40, y + 128); c.close_path(); c.fill()
        text(c, label, W / 2, y + 90, 66, NAVY_TOP, eb, "c")
    if v.get("bubble"):
        eb = ease((lt - 0.5) / 0.3)
        font(c, 64)
        w = tw(c, v["bubble"]) + 70
        x, y = min(616, SAFE_R - w), 448
        c.set_source_rgba(1, 1, 1, eb); rrect(c, x, y, w, 110, 40); c.fill()
        c.move_to(x + 40, y + 108); c.line_to(x + 20, y + 160); c.line_to(x + 90, y + 108); c.close_path(); c.fill()
        text(c, v["bubble"], x + w / 2, y + 76, 64, NAVY_TOP, eb, "c")


def sc_ear(c, v, lt, p, D):
    heading(c, v, lt)
    c.save(); c.translate(0, 110)
    e = ease(lt / 0.5)
    bl = ease((lt - 0.4 * D) / 0.5)  # 막힘 표시
    # 외이도 + 고막
    c.set_source_rgba(0.55, 0.65, 0.85, 0.35 * e); rrect(c, 90, 655, 330, 90, 30); c.fill()
    text(c, "Ear canal", 250, 625, 42, MUTED, e, "c", bold=False)
    c.set_source_rgba(*YELLOW, e); c.set_line_width(14); c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.move_to(420, 625); c.curve_to(445 + 18 * bl, 670, 445 + 18 * bl, 730, 420, 775); c.stroke()
    text(c, "Eardrum", 420, 580, 46, YELLOW, e, "c")
    # 중이
    _ellipse(c, 560, 700, 150, 125, CYAN, 0.28 * e)
    c.set_source_rgba(*CYAN, e); c.set_line_width(5); c.save(); c.translate(560, 700); c.scale(150, 125); c.arc(0, 0, 1, 0, 2 * math.pi); c.restore(); c.stroke()
    text(c, "Middle ear", 575, 712, 46, WHITE, e, "c")
    # 이관 -> 목
    c.set_source_rgba(0.55, 0.65, 0.85, 0.5 * e); c.set_line_width(46)
    c.move_to(580, 810); c.curve_to(620, 940, 720, 1000, 830, 1040); c.stroke()
    c.set_source_rgba(0.3, 0.4, 0.65, 0.5 * e); rrect(c, 800, 1000, 190, 110, 30); c.fill()
    text(c, "Throat", 895, 1068, 44, WHITE, e, "c")
    text(c, "Eustachian tube", 90, 960, 46, WHITE, e)
    c.set_source_rgba(1, 1, 1, 0.5 * e); c.set_line_width(3); c.move_to(340, 945); c.line_to(630, 905); c.stroke()
    # 막힘
    if bl > 0:
        _ellipse(c, 700, 960, 48 * bl, 36 * bl, (0.95, 0.25, 0.25), 0.9)
        text(c, "BLOCKED", 700, 1160, 56, (1.0, 0.45, 0.45), bl, "c", track=4)
    # 하강 시 압력 화살표
    ea = ease((lt - 0.65 * D) / 0.5)
    if ea > 0:
        c.set_source_rgba(1.0, 0.45, 0.45, ea); c.set_line_width(12)
        for yy in (655, 700, 745):
            c.move_to(70, yy); c.line_to(120 + 40 * ea, yy); c.stroke()
            c.move_to(120 + 40 * ea - 22, yy - 18); c.line_to(120 + 40 * ea, yy); c.line_to(120 + 40 * ea - 22, yy + 18); c.stroke()
        text(c, "Pressure rises on descent", W / 2, 480, 52, (1.0, 0.55, 0.55), ea, "c")
    c.restore()


import math as _m


def _runner(c, x, y, sc, ph, col, a):
    c.save(); c.translate(x, y); c.scale(sc, sc)
    bob = _m.sin(ph) * 6
    c.set_source_rgba(*col, a); c.set_line_cap(1); c.set_line_width(16)
    c.move_to(0, -20 + bob); c.line_to(0, 40 + bob); c.stroke()
    sw = _m.sin(ph) * 28
    for sgn in (1, -1):
        c.move_to(0, 38 + bob); c.line_to(sgn * sw * 0.8, 92); c.stroke()
        c.move_to(0, -4 + bob); c.line_to(-sgn * sw, 28 + bob); c.stroke()
    c.arc(0, -52 + bob, 22, 0, 6.2832); c.fill()
    c.restore()


def _track_modern(c, v, lt, p, D):
    names = v.get("stages") or ["Airline", "Commercial", "Instrument", "Private", "Student"]
    n = len(names); x0 = 170; y0, y1 = 470, 1270
    q = min(1, p * 1.05); q = q * q * (3 - 2 * q)
    py_ = 1340 - 900 * q
    # 세로 진행선
    c.set_line_cap(1); c.set_line_width(10); c.set_source_rgba(1, 1, 1, 0.14)
    c.move_to(x0, y0 - 40); c.line_to(x0, 1340); c.stroke()
    g = cairo.LinearGradient(0, 1340, 0, y0); g.add_color_stop_rgba(0, 0.30, 0.85, 1, 1); g.add_color_stop_rgba(1, 1, 0.80, 0.2, 1)
    c.set_source(g); c.set_line_width(10); c.move_to(x0, 1340); c.line_to(x0, py_); c.stroke()
    for k, nm in enumerate(names):
        y = y0 + k * (y1 - y0) / max(1, n - 1)
        hit = py_ < y + 20
        if hit:
            c.set_source_rgba(1, 0.8, 0.2, 0.18); c.arc(x0, y, 44, 0, 6.2832); c.fill()
        c.set_source_rgba(*(YELLOW if hit else (0.45, 0.5, 0.65)), 1); c.arc(x0, y, 24, 0, 6.2832); c.fill()
        c.set_source_rgba(0.05, 0.08, 0.2, 1); c.arc(x0, y, 11, 0, 6.2832); c.fill()
        c.set_source_rgba(*((1, 0.8, 0.2) if hit else (1, 1, 1)), 0.16 if hit else 0.06)
        rrect(c, x0 + 60, y - 46, 560, 92, 22); c.fill()
        c.set_source_rgba(*((1, 0.8, 0.2) if hit else (1, 1, 1)), 0.7 if hit else 0.2); c.set_line_width(3)
        rrect(c, x0 + 60, y - 46, 560, 92, 22); c.stroke()
        text(c, nm, x0 + 100, y + 20, 56, WHITE if hit else MUTED, 1)
    text(c, v.get("base", "General aviation"), x0 + 60, 1395, 40, MUTED, 1)
    # 캡 마커: 오른쪽에서 함께 올라간다
    c.set_source_rgba(1, 0.8, 0.2, 0.5); c.set_line_width(3); c.set_dash([10, 12])
    c.move_to(x0 + 30, py_); c.line_to(840, py_); c.stroke(); c.set_dash([])
    c.save(); c.translate(900, py_); c.scale(0.42, 0.42); c.translate(-900, -py_)
    draw_cap(c, 900, py_, "happy", lt)
    c.restore()


def sc_track(c, v, lt, p, D):
    heading(c, v, lt)
    if v.get("style") == "modern":
        return _track_modern(c, v, lt, p, D)
    cx = 380
    ytop, ybot = 380, 1490
    hw = lambda y: 110 + (y - ytop) / (ybot - ytop) * 190
    c.set_source_rgba(0.16, 0.19, 0.30, 1)
    c.move_to(cx - hw(ytop), ytop); c.line_to(cx + hw(ytop), ytop); c.line_to(cx + hw(ybot), ybot); c.line_to(cx - hw(ybot), ybot); c.close_path(); c.fill()
    c.set_source_rgba(1, 1, 1, 0.55); c.set_line_width(5)
    for side in (-1, 1):
        c.move_to(cx + side * hw(ytop), ytop); c.line_to(cx + side * hw(ybot), ybot); c.stroke()
    off = (lt * 160) % 120
    c.set_source_rgba(1, 1, 1, 0.45)
    yy = ybot + off - 120
    while yy > ytop:
        y1, y2 = max(ytop, yy - 60), yy
        w1, w2 = 4 + (y1 - ytop) / 160, 4 + (y2 - ytop) / 160
        c.move_to(cx - w1, y1); c.line_to(cx + w1, y1); c.line_to(cx + w2, y2); c.line_to(cx - w2, y2); c.close_path(); c.fill()
        yy -= 120
    q = min(1, p * 1.05); q = q * q * (3 - 2 * q)
    pipy = 1220 - 690 * q
    for k in range(8):
        for m in range(2):
            c.set_source_rgba(*(((0, 0, 0)) if (k + m) % 2 else (1, 1, 1)), 1)
            w = hw(ytop) * 2 / 8
            c.rectangle(cx - hw(ytop) + k * w, ytop - 20 + m * 20, w, 20); c.fill()
    names = v.get("stages") or ["Airline", "Commercial", "Instrument", "Private", "Student"]
    stages = [(nm, 450 + k * 800 / max(1, len(names) - 1)) for k, nm in enumerate(names)]
    for name, y in stages:
        hit = pipy < y + 20
        c.set_source_rgba(*(YELLOW if hit else (1, 1, 1)), 0.9 if hit else 0.35); c.set_line_width(6)
        c.move_to(cx - hw(y), y); c.line_to(cx + hw(y), y); c.stroke()
        text(c, name, cx + hw(y) + 36, y + 16, 54, YELLOW if hit else MUTED, 1)
    text(c, v.get("base", "General aviation"), cx + hw(1380) + 36, 1380, 40, MUTED, 1)
    cols = [(0.95, 0.55, 0.45), (0.45, 0.8, 0.65), (0.6, 0.6, 0.95), (0.95, 0.8, 0.4), (0.8, 0.5, 0.8)]
    runners = []
    for i in range(18):
        y = pipy + 110 + (i * 53) % 420 + (i % 3) * 20 - (1 - q) * 0
        y = min(y, 1330)
        w = hw(y) * 0.8
        x = cx + (((i * 37) % 100) / 100 * 2 - 1) * w
        runners.append((y, x, i))
    for y, x, i in sorted(runners):
        _runner(c, x, y, 0.45 + 0.5 * (y - ytop) / (ybot - ytop), lt * 9 + i, cols[i % 5], 0.95)
    sc = 0.42
    c.save(); c.translate(cx, pipy); c.scale(sc, sc); c.translate(-cx, -pipy)
    draw_cap(c, cx, pipy - 280 * sc * 0.0, "happy", lt)
    c.restore()


_IMGS = {}


def _img(rel):
    if rel not in _IMGS:
        _IMGS[rel] = cairo.ImageSurface.create_from_png(str(Path(__file__).resolve().parent / rel))
    return _IMGS[rel]


def sc_shot(c, v, lt, p, D):
    """실제 웹사이트 스크린샷 카드. 세로로 길면 천천히 스크롤, 짧으면 살짝 확대."""
    heading(c, v, lt)
    im = _img(v["img"]); iw, ih = im.get_width(), im.get_height()
    cw = v.get("w", 940); sc = cw / iw; full_h = ih * sc
    cw = min(cw, SAFE_R - SAFE_L); sc = cw / iw; full_h = ih * sc
    avail_top, avail_bot = CONTENT_Y + (0 if not v.get("heading") else 0), CAP_TOP - GAP_MIN
    pill_h = 96 if v.get("url") else 0
    ch = min(full_h, v.get("max_h", 1000), avail_bot - avail_top - (GAP_IMG + pill_h if pill_h else 0))
    block = ch + (GAP_IMG + pill_h if pill_h else 0)
    e = ease(lt / 0.45)
    x0 = (W - cw) / 2; top = g8(avail_top + (avail_bot - avail_top - block) / 2) + (1 - e) * 40
    c.save()
    c.set_source_rgba(0, 0, 0, 0.35 * e); rrect(c, x0 + 6, top + 14, cw, ch, 28); c.fill()
    c.push_group()
    rrect(c, x0, top, cw, ch, 28); c.clip()
    if full_h > ch + 2:
        off = (full_h - ch) * ease(min(1, max(0, (p - 0.12) / 0.76)))
        c.translate(x0, top - off); c.scale(sc, sc)
    else:
        z = 1 + 0.05 * p
        c.translate(x0 + cw / 2, top + ch / 2); c.scale(z, z); c.translate(-cw / 2, -ch / 2); c.scale(sc, sc)
    c.set_source_surface(im, 0, 0); c.get_source().set_filter(cairo.FILTER_BEST); c.paint()
    c.pop_group_to_source(); c.paint_with_alpha(e)
    c.set_source_rgba(1, 1, 1, 0.9 * e); c.set_line_width(5); rrect(c, x0, top, cw, ch, 28); c.stroke()
    c.restore()
    if v.get("url"):
        eu = ease((lt - 0.4) / 0.4)
        font(c, 52)
        w = tw(c, v["url"]) + 80; y = top + ch + GAP_IMG
        c.set_source_rgba(*CARD, eu); rrect(c, W / 2 - w / 2, y, w, 96, 48); c.fill()
        c.set_source_rgba(*CYAN, eu); c.set_line_width(4); rrect(c, W / 2 - w / 2, y, w, 96, 48); c.stroke()
        text(c, v["url"], W / 2, y + 66, 52, CYAN, eu, "c")


def sc_takeoff(c, v, lt, p, D):
    e = ease(lt / 0.5)
    text(c, v.get("question", "").upper(), W / 2, 330, 84, WHITE, e, "c")
    ea = ease((lt - 0.35 * D) / 0.5)
    if ea > 0:
        text(c, v.get("answer", "").upper(), W / 2, 500 - (1 - ea) * 30, 170, YELLOW, ea, "c")
    q = min(1, max(0, p)); q = q * q * (3 - 2 * q)
    for k in range(7):
        cy_ = (200 + k * 270 + lt * 260) % 1700 + 150
        cx_ = (k * 397) % 1000 + 40
        c.set_source_rgba(1, 1, 1, 0.07)
        for dx, r in ((0, 90), (110, 70), (-110, 60)):
            c.save(); c.translate(cx_ + dx, cy_); c.scale(1.7, 0.7); c.arc(0, 0, r, 0, 6.2832); c.restore(); c.fill()
    gy = 1500 + q * 700
    c.set_source_rgba(0.16, 0.19, 0.30, 1); c.rectangle(0, gy, W, 400); c.fill()
    c.set_source_rgba(1, 1, 1, 0.5)
    for k in range(6):
        c.rectangle(80 + k * 180, gy + 60, 100, 12); c.fill()
    px, py = 220 + 620 * q, 1380 - 800 * q
    c.set_source_rgba(1, 1, 1, 0.22); c.set_line_width(18); c.set_line_cap(1)
    c.move_to(220, 1380); c.line_to(px - 150, py + 100 * (1 - q) * 0 + (px - 150 - 220) * -0.0); c.stroke()
    c.save(); c.translate(px, py); c.rotate(-0.38 * min(1, q * 4))
    c.set_source_rgba(0.93, 0.95, 1.0, 1)
    rrect(c, -210, -30, 420, 60, 30); c.fill()
    c.move_to(-200, -25); c.line_to(-260, -120); c.line_to(-170, -120); c.line_to(-110, -25); c.close_path(); c.fill()
    c.set_source_rgba(0.78, 0.83, 0.95, 1)
    c.move_to(-20, 10); c.line_to(-170, 125); c.line_to(-95, 125); c.line_to(90, 10); c.close_path(); c.fill()
    c.set_source_rgba(0.17, 0.30, 0.55, 1)
    for k in range(7):
        c.arc(-130 + k * 38, -4, 9, 0, 6.2832); c.fill()
    c.arc(160, -6, 11, 0, 6.2832); c.fill()
    c.restore()


SCENES = {"shot": sc_shot, "takeoff": sc_takeoff, "track": sc_track, "character": sc_character, "ear": sc_ear, "title": sc_title, "formula": sc_formula, "list": sc_list, "stat": sc_stat, "turn": sc_turn}


# ------------------------------------------------------------ 자막(단어 강조)
CAP_MAXW = 952   # 자막 글자 최대 폭 (안전 영역 안)


def _cap_ctx():
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, 8, 8); c = cairo.Context(s); font(c, CAP_SIZE); return c


def build_chunks(words):
    """자막은 문장 단위. 한 줄에 들어가면 한 줄, 두 줄 안에 들어가면 그 문장 그대로,
    더 길면 쉼표에서, 그래도 길면 두 줄 분량씩 나눈다."""
    if not words:
        return []
    c = _cap_ctx(); gap = 14
    width = lambda ws: sum(tw(c, w[2]) for w in ws) + gap * (len(ws) - 1)
    two = CAP_MAXW * 2 * 0.92
    sents, cur = [], []
    for w in words:
        cur.append(w)
        if w[2][-1] in ".!?":
            sents.append(cur); cur = []
    if cur:
        sents.append(cur)
    merged = []
    for s in sents:   # "Which is." 처럼 짧은 토막은 다음 문장과 한 자막으로
        if merged and len(merged[-1]) <= 2 and merged[-1][-1][2][-1] not in "!?" and width(merged[-1] + s) <= two:
            merged[-1] = merged[-1] + s
        else:
            merged.append(s)
    sents = merged
    out = []
    def split(ws):
        if width(ws) <= two:
            out.append(ws); return
        cuts = [i + 1 for i, w in enumerate(ws[:-1]) if w[2][-1] in ",;:"]
        if cuts:
            mid = min(cuts, key=lambda i: abs(width(ws[:i]) - width(ws[i:])))
            split(ws[:mid]); split(ws[mid:]); return
        n = max(2, -(-int(width(ws)) // int(two)))
        size = -(-len(ws) // n)
        for k in range(0, len(ws), size):
            split(ws[k:k + size]) if width(ws[k:k + size]) > two and size > 1 else out.append(ws[k:k + size])
    for s in sents:
        split(s)
    return out


def _cap_lines(c, chunk, size, maxw):
    """한 줄에 들어가면 한 줄. 아니면 두 줄 길이가 최대한 같아지는 곳에서 나눈다."""
    font(c, size)
    gap = 14
    ws = [tw(c, w[2]) for w in chunk]
    tot = lambda a, b: sum(ws[a:b]) + gap * max(0, b - a - 1)
    items = list(enumerate(chunk))
    if tot(0, len(ws)) <= maxw or len(ws) < 2:
        return [items], gap
    best = min(range(1, len(ws)), key=lambda k: (max(tot(0, k), tot(k, len(ws))) > maxw, abs(tot(0, k) - tot(k, len(ws)))))
    return [items[:best], items[best:]], gap


def draw_caption(c, chunks, t):
    chunk = None
    for ch in chunks:
        if t >= ch[0][0] - 0.05:
            chunk = ch
    if not chunk:
        return
    cur = max(i for i, w in enumerate(chunk) if t >= w[0] - 0.02) if t >= chunk[0][0] else -1
    size = CAP_SIZE
    maxw = CAP_MAXW
    lines, gap = _cap_lines(c, chunk, size, maxw)
    lines = lines[:2]   # 글자 크기는 고정, 넘치면 같은 간격으로 2줄
    lh = g8(size * LINE_K)
    fe = font(c, size) or c.font_extents()
    asc, desc = fe[0] * 0.78, fe[1] * 0.6
    last = SAFE_BOT - CAP_PAD - desc
    y0 = last - (len(lines) - 1) * lh
    _wmax = max(sum(tw(c, w[2]) for _, w in ln) + gap * (len(ln) - 1) for ln in lines)
    c.set_source_rgba(0.02, 0.04, 0.12, 0.62)
    rrect(c, W / 2 - _wmax / 2 - 32, y0 - asc - CAP_PAD, _wmax + 64, (last + desc + CAP_PAD) - (y0 - asc - CAP_PAD), 24); c.fill()
    for li, ln in enumerate(lines):
        font(c, size)
        total = sum(tw(c, w[2]) for _, w in ln) + gap * (len(ln) - 1)
        x = W / 2 - total / 2
        for i, w in ln:
            yb = y0 + li * lh
            _rec_box(c, w[2], x, yb, 1)
            c.move_to(x, yb)
            c.text_path(w[2])
            c.set_source_rgba(0, 0, 0, 0.35); c.set_line_width(4); c.stroke_preserve()
            c.set_source_rgba(*(YELLOW if i == cur else WHITE), 1); c.fill()
            x += tw(c, w[2]) + gap


def write_srt(chunks, path):
    def ts(t):
        h, r = divmod(max(0, t), 3600); m, sec = divmod(r, 60)
        return "%02d:%02d:%02d,%03d" % (h, m, int(sec), int((sec % 1) * 1000))
    out = []
    for k, ch in enumerate(chunks, 1):
        end = chunks[k][0][0] if k < len(chunks) else ch[-1][1] + 0.4
        out.append("%d\n%s --> %s\n%s\n" % (k, ts(ch[0][0]), ts(min(end, ch[-1][1] + 1.2)), " ".join(w[2] for w in ch)))
    open(path, "w", encoding="utf-8").write("\n".join(out))


# ------------------------------------------------------------ 전체 렌더
def qc_check(boxes):
    """텍스트 박스 겹침과 안전 영역 이탈을 찾는다."""
    tol = 2
    out_safe, overl = [], []
    for b in boxes:
        l, t, r, bt, s, _ = b
        if l < SAFE_L - tol or r > SAFE_R + tol or t < SAFE_T - tol or bt > SAFE_BOT + tol:
            out_safe.append(s)
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if min(a[2], b[2]) - max(a[0], b[0]) > tol and min(a[3], b[3]) - max(a[1], b[1]) > tol:
                overl.append(f"{a[4]} / {b[4]}")
    sizes = [b[5] for b in boxes]
    return out_safe, overl, (min(sizes) if sizes else 0)


def make_bed(starts, end_all, path, sr=44100):
    """배경음(잔잔한 패드)과 장면 전환 효과음(whoosh)을 직접 합성한다. 저작권 걱정 없음."""
    import numpy as np, wave
    n = int(end_all * sr); t = np.arange(n) / sr
    chords = [(220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7), (164.8, 196.0, 246.9)]
    pad = np.zeros(n)
    seg = max(4.0, end_all / 4)
    for k, ch in enumerate(chords):
        a, b = k * seg, (k + 1) * seg + 1.5
        w = np.clip(np.minimum((t - a) / 1.5, (b - t) / 1.5), 0, 1)
        for f in ch:
            for d in (-0.6, 0.6):
                pad += w * np.sin(2 * np.pi * (f + d) * t) * 0.35 + w * np.sin(2 * np.pi * (f / 2 + d / 2) * t) * 0.2
    pad *= (0.8 + 0.2 * np.sin(2 * np.pi * t / 7.0))
    pad *= np.clip(np.minimum(t / 1.2, (end_all - t) / 1.5), 0, 1)
    pad = pad / (np.abs(pad).max() + 1e-9) * 0.085
    rng = np.random.default_rng(7)
    out = pad.copy()
    for s0 in starts[1:]:
        m = int(0.38 * sr); i0 = int(max(0, s0 - 0.12) * sr)
        if i0 + m > n: continue
        x = rng.standard_normal(m); x = np.cumsum(x); x -= np.convolve(x, np.ones(400) / 400, mode="same")  # 대역 통과 비슷하게
        env = np.sin(np.pi * np.linspace(0, 1, m)) ** 2
        x = x / (np.abs(x).max() + 1e-9) * env * 0.10
        out[i0:i0 + m] += x
    pcm = (np.clip(out, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr); wf.writeframes(pcm.tobytes())


def render(idea, voice, out_path, work, log=print):
    global FONT
    import os
    FONT = os.environ.get("SHORTS_FONT_EN", FONT)
    scenes = idea.get("scenes") or default_scenes(idea)
    texts = [s["text"].strip() for s in scenes]
    narration = " ".join(texts)
    log("음성과 단어 타이밍 만들기")
    voice_mp3 = Path(work) / "voice.mp3"
    total, real, words = timed_voice(narration, voice_mp3, voice)
    # 장면 시작 시각 (글자 위치 기준)
    starts, pos = [], 0
    for tx in texts:
        k = next((w[0] for w in words if w[3] >= pos), words[-1][0] if words else 0.0)
        starts.append(0.0 if not starts else k)
        pos += len(tx) + 1
    end_all = total + 0.7
    bounds = starts[1:] + [end_all]
    chunks = build_chunks(words)
    try:
        write_srt(chunks, str(out_path).rsplit('.', 1)[0] + '.srt')
    except Exception:
        pass
    bed_wav = Path(work) / "bed.wav"
    try:
        make_bed(starts, end_all, bed_wav)
        _bed = True
    except Exception as ex:
        log(f"배경음 생략: {ex}"); _bed = False
    bg = background()
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(surf)
    kicker = (idea.get("kicker") or "FLIGHT TRAINING").upper()
    nframes = int(end_all * FPS)
    log(f"영상 그리는 중 ({nframes}프레임)")
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-i", str(voice_mp3)] + (["-i", str(bed_wav), "-filter_complex", "[1:a]apad[v];[v][2:a]amix=inputs=2:duration=first:normalize=0[a]", "-map", "0:v", "-map", "[a]"] if _bed else ["-af", "apad"]) + ["-shortest", "-c:v", "libx264", "-preset", "medium", "-tune", "animation", "-crf", "17",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out_path)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    global _REC
    qc_frames, qc = {}, {}
    samples = {}
    for k0, s0 in enumerate(starts):
        D0 = max(0.8, bounds[k0] - s0)
        for tag, lt0 in (("start", min(0.9, 0.3 * D0)), ("mid", 0.5 * D0), ("end", max(0.5 * D0, D0 - 0.12))):
            samples[int((s0 + lt0) * FPS)] = (k0, tag)
    try:
        for i in range(nframes):
            t = i / FPS
            _smp = samples.get(i)
            _vis = scenes[max(j for j, s0 in enumerate(starts) if t >= s0 - 1e-6)].get('visual', {})
            _lvl = _vis.get('level') or {"character": "lively", "takeoff": "lively", "track": "lively", "title": "lively"}.get(_vis.get('type'), "calm")
            dyn_bg(c, t, _vis.get('bg') or idea.get('bg') or 'night', _lvl, _vis.get('horizon'), bool(_vis.get('spot')))
            _REC = [] if _smp else None
            text(c, kicker, SAFE_L, KICKER_Y, MIN_BODY, YELLOW, 1)
            c.set_source_rgba(1, 1, 1, 0.15); c.rectangle(SAFE_L, BAR_Y, SAFE_R - SAFE_L, BAR_H); c.fill()
            c.set_source_rgba(*YELLOW, 1); c.rectangle(SAFE_L, BAR_Y, (SAFE_R - SAFE_L) * min(1, t / end_all), BAR_H); c.fill()
            k = max(j for j, s0 in enumerate(starts) if t >= s0 - 1e-6) if starts else 0
            lt, D = t - starts[k], max(0.8, bounds[k] - starts[k])
            vis = scenes[k].get("visual", {})
            global CASUAL
            CASUAL = (vis.get("outfit", idea.get("outfit")) == "casual")
            _e = ease(lt / 0.3) if k > 0 else 1.0
            if _e < 1:
                c.push_group(); c.translate(0, (1 - _e) * 60)
            SCENES.get(vis.get("type"), sc_title)(c, vis, lt, lt / D, D)
            if _e < 1:
                c.pop_group_to_source(); c.paint_with_alpha(_e)
            draw_caption(c, chunks, t)
            surf.flush()
            if _smp:
                ks, tag = _smp
                o_s, o_v, mn = qc_check(_REC)
                q = qc.setdefault(ks, {"overlap": [], "safe": [], "min": 999})
                q["overlap"] += o_v; q["safe"] += o_s; q["min"] = min(q["min"], mn or 999)
                try:
                    from PIL import Image
                    im = Image.frombuffer("RGBA", (W, H), bytes(surf.get_data()), "raw", "BGRA", 0, 1).convert("RGB").resize((270, 480))
                    qc_frames[(ks, tag)] = im
                except Exception:
                    pass
                _REC = None
            ff.stdin.write(surf.get_data())
        ff.stdin.close()
        _write_qc(out_path, scenes, qc, qc_frames, log)
        err = ff.stderr.read().decode(errors="ignore")
        if ff.wait():
            raise RuntimeError("영상 합성 실패\n" + err[-1200:])
    finally:
        if ff.poll() is None:
            ff.kill()
    return real


def _write_qc(out_path, scenes, qc, frames, log=print):
    import json
    rows = []
    for k in range(len(scenes)):
        q = qc.get(k, {"overlap": [], "safe": [], "min": 0})
        rows.append({"scene": k + 1, "type": scenes[k].get("visual", {}).get("type"),
                     "overlap": sorted(set(q["overlap"])), "safe": sorted(set(q["safe"])), "min_size": round(q["min"]) if q["min"] != 999 else 0})
    base = str(out_path).rsplit(".", 1)[0]
    open(base + "_qc.json", "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
    bad = [r for r in rows if r["overlap"] or r["safe"]]
    log(f"레이아웃 검사: 장면 {len(rows)}개, 위반 {len(bad)}개")
    try:
        from PIL import Image
        n = len(scenes); cols = 2
        sheet = Image.new("RGB", (cols * (270 * 3 + 24), ((n + cols - 1) // cols) * 488), (20, 20, 28))
        for k in range(n):
            ox, oy = (k % cols) * (270 * 3 + 24), (k // cols) * 488
            for j, tag in enumerate(("start", "mid", "end")):
                if (k, tag) in frames:
                    sheet.paste(frames[(k, tag)], (ox + j * 270, oy))
        sheet.save(base + "_qc.png")
    except Exception as ex:
        log(f"검사 이미지 생략: {ex}")
    return rows


def default_scenes(idea):
    """장면 구성이 없을 때: 첫 문장은 제목 장면, 나머지는 문장별 카드."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", idea.get("script_en", "").strip()) if s.strip()]
    out = []
    for n, s in enumerate(sents):
        if n == 0:
            out.append({"text": s, "visual": {"type": "title", "title": idea["topic"].split("(")[0].strip(), "subtitle": s}})
        else:
            out.append({"text": s, "visual": {"type": "stat", "label": f"Point {n}", "value": s, "color": "cyan"}})
    return out
