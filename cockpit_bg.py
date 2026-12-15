"""조종석(콕핏) 배경 생성기: 1080x1920 세로 장면의 배경을 cairo로 그린다.
시안 10개를 variants()로 정의하고, draw_cockpit(c, variant, t)로 한 프레임을 그린다."""
import math
import random

import cairocffi as cairo

W, H = 1080, 1920


def _lin(c, x0, y0, x1, y1, stops):
    g = cairo.LinearGradient(x0, y0, x1, y1)
    for o, col in stops:
        g.add_color_stop_rgba(o, *col)
    return g


def _rr(c, x, y, w, h, r):
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()


# 시안: 이름, 하늘 그라데이션, 지평선 글로우, 패널 조명색, 스타일 옵션
VARIANTS = [
    dict(name="1 Dusk Classic", sky=[(0, (0.05, 0.09, 0.28)), (0.55, (0.20, 0.26, 0.52)), (0.82, (0.93, 0.48, 0.20)), (1, (1.0, 0.72, 0.30))], glow=(1.0, 0.55, 0.2), lamp=(1.0, 0.72, 0.30), stars=0.2),
    dict(name="2 Golden Dawn", sky=[(0, (0.10, 0.16, 0.38)), (0.5, (0.55, 0.50, 0.65)), (0.85, (1.0, 0.70, 0.40)), (1, (1.0, 0.88, 0.55))], glow=(1.0, 0.78, 0.4), lamp=(1.0, 0.8, 0.4), stars=0.0),
    dict(name="3 Deep Night", sky=[(0, (0.01, 0.02, 0.08)), (0.7, (0.03, 0.06, 0.18)), (1, (0.08, 0.14, 0.32))], glow=(0.3, 0.45, 0.9), lamp=(0.45, 1.0, 0.7), stars=1.0),
    dict(name="4 Night City", sky=[(0, (0.02, 0.03, 0.10)), (0.8, (0.06, 0.09, 0.24)), (1, (0.16, 0.16, 0.30))], glow=(1.0, 0.7, 0.35), lamp=(1.0, 0.75, 0.35), stars=0.6, city=True),
    dict(name="5 Above Clouds", sky=[(0, (0.10, 0.30, 0.65)), (0.7, (0.38, 0.62, 0.90)), (1, (0.80, 0.90, 1.0))], glow=(1, 1, 1), lamp=(0.7, 0.9, 1.0), stars=0.0, clouds=True),
    dict(name="6 Twilight Pink", sky=[(0, (0.10, 0.06, 0.26)), (0.5, (0.36, 0.17, 0.46)), (0.85, (0.92, 0.38, 0.46)), (1, (1.0, 0.65, 0.5))], glow=(1.0, 0.45, 0.5), lamp=(1.0, 0.65, 0.55), stars=0.3),
    dict(name="7 Sunrise Deck", sky=[(0, (0.08, 0.13, 0.34)), (0.55, (0.32, 0.38, 0.62)), (0.85, (1.0, 0.55, 0.22)), (1, (1.0, 0.8, 0.35))], glow=(1.0, 0.6, 0.2), lamp=(1.0, 0.75, 0.3), stars=0.1, clouds=True, sun=True),
    dict(name="8 Aurora Teal", sky=[(0, (0.01, 0.05, 0.10)), (0.6, (0.02, 0.16, 0.24)), (1, (0.05, 0.30, 0.34))], glow=(0.2, 0.9, 0.7), lamp=(0.4, 1.0, 0.8), stars=0.9, aurora=True),
    dict(name="9 Clear Day", sky=[(0, (0.12, 0.40, 0.80)), (0.75, (0.50, 0.75, 0.96)), (1, (0.92, 0.96, 1.0))], glow=(1, 1, 1), lamp=(0.8, 0.95, 1.0), stars=0.0, day=True),
    dict(name="10 Minimal Frame", sky=[(0, (0.03, 0.05, 0.14)), (1, (0.10, 0.16, 0.36))], glow=(0.5, 0.6, 1.0), lamp=(0.9, 0.9, 1.0), stars=0.0, minimal=True),
]


def _overhead(c, v, rnd, t):
    c.set_source(_lin(c, 0, 0, 0, 330, [(0, (0.03, 0.03, 0.04, 1)), (1, (0.01, 0.01, 0.02, 1))]))
    c.rectangle(0, 0, W, 330); c.fill()
    lamp = v["lamp"]
    rows = 4
    for r in range(rows):
        y = 38 + r * 68
        x = 24 + (r % 2) * 26
        while x < W - 60:
            w = rnd.choice((40, 40, 56, 40, 72))
            c.set_source_rgba(0.09, 0.09, 0.11, 1); _rr(c, x, y, w, 40, 6); c.fill()
            c.set_source_rgba(0.2, 0.2, 0.24, 1); c.set_line_width(1.5); _rr(c, x, y, w, 40, 6); c.stroke()
            if rnd.random() < 0.6:
                on = 0.55 + 0.35 * math.sin(t * 1.2 + x * 0.05 + r)
                c.set_source_rgba(*lamp, 0.55 + 0.4 * on if rnd.random() < 0.7 else 0.3)
                _rr(c, x + 6, y + 8, w - 12, 8, 3); c.fill()
                c.set_source_rgba(*lamp, 0.18 * on); _rr(c, x - 3, y - 3, w + 6, 24, 8); c.fill()
            if rnd.random() < 0.3:
                c.set_source_rgba(0.85, 0.85, 0.9, 0.9); _rr(c, x + 6, y + 26, w - 12, 5, 2); c.fill()
            x += w + 16
    # 회전 노브
    for k in range(7):
        cx, cy = 80 + k * 150, 300
        g = cairo.RadialGradient(cx - 6, cy - 6, 2, cx, cy, 26)
        g.add_color_stop_rgba(0, 0.55, 0.52, 0.5, 1); g.add_color_stop_rgba(1, 0.10, 0.09, 0.09, 1)
        c.set_source(g); c.arc(cx, cy, 24, 0, 6.2832); c.fill()
        c.set_source_rgba(*lamp, 0.9); c.set_line_width(3)
        a = -1.2 + k * 0.35
        c.move_to(cx, cy); c.line_to(cx + 20 * math.cos(a), cy + 20 * math.sin(a)); c.stroke()


def _sky_pane(c, v, rnd, t, pts):
    c.save()
    c.move_to(*pts[0])
    for p in pts[1:]:
        c.line_to(*p)
    c.close_path(); c.clip()
    top, bot = 330, 930
    hz = 740
    c.set_source(_lin(c, 0, top, 0, hz, v["sky"])); c.rectangle(0, top, W, hz - top + 4); c.fill()
    # 별
    if v.get("stars", 0) > 0:
        for k in range(int(70 * v["stars"] + 10)):
            x = rnd.randrange(40, W - 40); y = rnd.randrange(top, hz - 30)
            al = (0.3 + 0.6 * (0.5 + 0.5 * math.sin(t * 1.3 + k))) * min(1, v["stars"] + 0.2)
            c.set_source_rgba(1, 1, 0.95, al); c.arc(x, y, 1.2 + (k % 3) * 0.7, 0, 6.2832); c.fill()
    # 오로라
    if v.get("aurora"):
        for j, (hy, col) in enumerate(((560, (0.2, 1.0, 0.6)), (620, (0.3, 0.8, 1.0)))):
            c.set_source(_lin(c, 0, hy - 140, 0, hy + 60, [(0, (*col, 0)), (0.6, (*col, 0.28)), (1, (*col, 0))]))
            c.move_to(0, hy)
            for xx in range(0, W + 40, 40):
                c.line_to(xx, hy + 40 * math.sin(xx * 0.008 + t * 0.5 + j * 2))
            c.line_to(W, hy - 160); c.line_to(0, hy - 160); c.close_path(); c.fill()
    # 해
    if v.get("sun"):
        g = cairo.RadialGradient(540, hz, 5, 540, hz, 260)
        g.add_color_stop_rgba(0, 1, 0.9, 0.55, 1); g.add_color_stop_rgba(0.25, 1, 0.65, 0.25, 0.8); g.add_color_stop_rgba(1, 1, 0.5, 0.2, 0)
        c.set_source(g); c.rectangle(0, hz - 270, W, 300); c.fill()
    # 지평선 글로우
    g = cairo.RadialGradient(540, hz, 10, 540, hz, 520)
    g.add_color_stop_rgba(0, *v["glow"], 0.55); g.add_color_stop_rgba(1, *v["glow"], 0)
    c.set_source(g); c.save(); c.translate(0, hz); c.scale(1, 0.32); c.translate(0, -hz); c.rectangle(0, hz - 520, W, 1040); c.fill(); c.restore()
    # 구름
    if v.get("clouds"):
        for layer in range(3):
            c.set_source_rgba(1, 1, 1, 0.18 + 0.1 * layer)
            for k in range(9):
                x = ((k * 190 + t * (6 + layer * 4) + layer * 77) % (W + 400)) - 200
                y = hz - 20 + layer * 22
                for dx, r in ((0, 70), (80, 90), (170, 66)):
                    c.save(); c.translate(x + dx, y); c.scale(2.0, 0.3); c.arc(0, 0, r, 0, 6.2832); c.restore(); c.fill()
    # 지면
    if v.get("clouds") or v.get("day"):
        gcol = [(0, (0.85, 0.92, 1.0, 1)), (1, (0.55, 0.70, 0.92, 1))]
        if v.get("day"):
            gcol = [(0, (0.28, 0.42, 0.34, 1)), (1, (0.12, 0.22, 0.20, 1))]
    else:
        gcol = [(0, (0.02, 0.02, 0.04, 1)), (1, (0.0, 0.0, 0.01, 1))]
    c.set_source(_lin(c, 0, hz, 0, bot, gcol)); c.rectangle(0, hz, W, bot - hz); c.fill()
    # 도시 불빛
    if v.get("city"):
        for k in range(260):
            x = rnd.randrange(40, W - 40); y = hz + 4 + int(abs(rnd.gauss(0, 55)))
            if y > bot - 30:
                continue
            al = 0.4 + 0.5 * math.sin(t * 2 + k * 1.3) ** 2
            c.set_source_rgba(1, rnd.choice((0.75, 0.85, 0.6)), 0.4, al * 0.9)
            c.arc(x, y, 1.6 + rnd.random() * 1.6, 0, 6.2832); c.fill()
    c.restore()


def _windshield(c, v, rnd, t):
    left = [(46, 400), (478, 346), (478, 900), (46, 930)]
    right = [(602, 346), (1034, 400), (1034, 930), (602, 900)]
    _sky_pane(c, v, random.Random(3), t, left)
    _sky_pane(c, v, random.Random(3), t, right)
    # 기둥과 프레임
    c.set_source_rgba(0.01, 0.01, 0.02, 1)
    c.rectangle(478, 330, 124, 620); c.fill()
    c.set_source_rgba(0.04, 0.04, 0.05, 1); c.set_line_width(26)
    for pts in (left, right):
        c.move_to(*pts[0])
        for p in pts[1:]:
            c.line_to(*p)
        c.close_path(); c.stroke()
    # 유리 반사
    for pts in (left, right):
        c.save(); c.move_to(*pts[0])
        for p in pts[1:]:
            c.line_to(*p)
        c.close_path(); c.clip()
        c.set_source(_lin(c, 0, 330, 0, 930, [(0, (1, 1, 1, 0.07)), (0.4, (1, 1, 1, 0)), (1, (0, 0, 0, 0.22))]))
        c.rectangle(0, 330, W, 600); c.fill(); c.restore()


def _glareshield(c, v, rnd, t):
    c.set_source(_lin(c, 0, 920, 0, 1060, [(0, (0.04, 0.04, 0.05, 1)), (1, (0.01, 0.01, 0.02, 1))]))
    c.rectangle(0, 930, W, 150); c.fill()
    lamp = v["lamp"]
    for k in range(9):
        cx = 90 + k * 112
        cy = 1010
        c.set_source_rgba(0.09, 0.09, 0.1, 1); c.arc(cx, cy, 30, 0, 6.2832); c.fill()
        c.set_source_rgba(*lamp, 0.85); c.set_line_width(3); c.arc(cx, cy, 30, 0, 6.2832); c.stroke()
        a = -1.6 + k * 0.4 + 0.1 * math.sin(t * 0.5 + k)
        c.move_to(cx, cy); c.line_to(cx + 22 * math.cos(a), cy + 22 * math.sin(a)); c.stroke()
    c.set_source_rgba(0.0, 0.0, 0.0, 0.8); _rr(c, 420, 950, 240, 36, 6); c.fill()
    c.set_source_rgba(0.45, 1, 0.55, 0.95); c.select_font_face("monospace", 0, 1); c.set_font_size(26)
    c.move_to(432, 977); c.show_text("250   35000   1800")


def _panel(c, v, rnd, t):
    c.set_source(_lin(c, 0, 1080, 0, 1920, [(0, (0.03, 0.03, 0.04, 1)), (1, (0.0, 0.0, 0.01, 1))]))
    c.rectangle(0, 1080, W, 840); c.fill()
    lamp = v["lamp"]
    for x, w in ((40, 300), (390, 300), (740, 300)):
        y, h = 1130, 360
        c.set_source_rgba(0.0, 0.0, 0.0, 1); _rr(c, x, y, w, h, 14); c.fill()
        c.set_source_rgba(*lamp, 0.55); c.set_line_width(3); _rr(c, x, y, w, h, 14); c.stroke()
        if x == 40:  # PFD: 인공수평선
            c.save(); _rr(c, x + 14, y + 14, w - 28, h - 28, 8); c.clip()
            c.translate(x + w / 2, y + h / 2); c.rotate(0.05 * math.sin(t * 0.6))
            c.set_source_rgba(0.18, 0.42, 0.85, 1); c.rectangle(-w, -h, 2 * w, h); c.fill()
            c.set_source_rgba(0.45, 0.30, 0.15, 1); c.rectangle(-w, 0, 2 * w, h); c.fill()
            c.set_source_rgba(1, 1, 1, 0.9); c.set_line_width(3); c.move_to(-w, 0); c.line_to(w, 0); c.stroke()
            c.set_source_rgba(1, 0.9, 0.3, 1); c.set_line_width(6); c.move_to(-70, 0); c.line_to(-20, 0); c.line_to(-20, 14); c.move_to(70, 0); c.line_to(20, 0); c.line_to(20, 14); c.stroke()
            c.restore()
        elif x == 740:  # ND: 컴퍼스 호
            c.save(); c.translate(x + w / 2, y + h - 30)
            c.set_source_rgba(0.9, 0.95, 1, 0.9); c.set_line_width(3)
            for rr in (120, 220):
                c.arc(0, 0, rr, math.pi * 1.1, math.pi * 1.9); c.stroke()
            for k in range(11):
                a = math.pi * (1.1 + 0.08 * k)
                c.move_to(220 * math.cos(a), 220 * math.sin(a)); c.line_to(236 * math.cos(a), 236 * math.sin(a)); c.stroke()
            c.set_source_rgba(0.3, 1, 0.5, 0.9); c.move_to(0, 0); c.line_to(0, -200); c.stroke()
            c.restore()
        else:  # ECAM: 텍스트 줄
            for k in range(9):
                c.set_source_rgba(0.4 + 0.6 * (k % 3 == 0), 1 - 0.5 * (k % 4 == 0), 0.6, 0.85)
                _rr(c, x + 24, y + 28 + k * 36, 110 + (k * 37) % 120, 10, 4); c.fill()
    # 하단 스위치 열
    for k in range(14):
        c.set_source_rgba(0.1, 0.1, 0.12, 1); _rr(c, 40 + k * 72, 1560, 56, 40, 6); c.fill()
        c.set_source_rgba(*lamp, 0.5 + 0.4 * math.sin(t + k)); _rr(c, 48 + k * 72, 1570, 40, 7, 3); c.fill()


def _pedestal(c, v, rnd, t):
    lamp = v["lamp"]
    c.set_source(_lin(c, 0, 1620, 0, 1920, [(0, (0.05, 0.05, 0.06, 1)), (1, (0.02, 0.02, 0.03, 1))]))
    c.move_to(300, 1640); c.line_to(780, 1640); c.line_to(900, 1920); c.line_to(180, 1920); c.close_path(); c.fill()
    c.set_source_rgba(*lamp, 0.35); c.set_line_width(2)
    c.move_to(300, 1640); c.line_to(780, 1640); c.stroke()
    # 스로틀 레버 두 개
    for x in (470, 610):
        c.set_source_rgba(0.12, 0.12, 0.14, 1); _rr(c, x - 12, 1690, 24, 190, 10); c.fill()
        g = cairo.RadialGradient(x - 6, 1700, 2, x, 1710, 30)
        g.add_color_stop_rgba(0, 0.7, 0.68, 0.66, 1); g.add_color_stop_rgba(1, 0.12, 0.11, 0.11, 1)
        c.set_source(g); _rr(c, x - 26, 1672, 52, 64, 14); c.fill()
    # 좌우 CDU(FMS) 화면과 키패드
    for x in (70, 750):
        c.set_source_rgba(0, 0, 0, 1); _rr(c, x, 1660, 260, 200, 12); c.fill()
        c.set_source_rgba(*lamp, 0.5); c.set_line_width(2.5); _rr(c, x, 1660, 260, 200, 12); c.stroke()
        for k in range(5):
            c.set_source_rgba(0.4, 1, 0.55, 0.85 if k % 2 == 0 else 0.55)
            _rr(c, x + 20, 1684 + k * 28, 120 + (k * 53) % 90, 9, 4); c.fill()
        for r in range(2):
            for q in range(6):
                c.set_source_rgba(0.14, 0.14, 0.16, 1); _rr(c, x + 14 + q * 40, 1812 + r * 0, 32, 30, 5); c.fill()
                break
def draw_cockpit(c, v, t=0.0, dim=0.55, panels=True, video=False):
    """v: VARIANTS의 한 항목. dim: 가운데 글자 영역을 어둡게 하는 정도(0~1)."""
    rnd = random.Random(11)
    c.set_source_rgb(0.01, 0.01, 0.02); c.paint()
    if v.get("minimal"):
        c.set_source(_lin(c, 0, 0, 0, H, [(0, (0.02, 0.03, 0.08, 1))] + [(o, (*col, 1)) for o, col in v["sky"][1:]])); c.paint()
        # 창틀만
        for pts in ([(80, 380), (500, 340), (500, 940), (80, 980)], [(580, 340), (1000, 380), (1000, 980), (580, 940)]):
            c.move_to(*pts[0])
            for p in pts[1:]:
                c.line_to(*p)
            c.close_path(); c.set_source_rgba(1, 1, 1, 0.06); c.fill_preserve()
            c.set_source_rgba(1, 1, 1, 0.25); c.set_line_width(3); c.stroke()
        g = cairo.RadialGradient(540, 960, 20, 540, 960, 700)
        g.add_color_stop_rgba(0, *v["glow"], 0.18); g.add_color_stop_rgba(1, *v["glow"], 0)
        c.set_source(g); c.paint()
        return
    _overhead(c, v, rnd, t)
    _windshield(c, v, rnd, t)
    _glareshield(c, v, rnd, t)
    if panels:
        _panel(c, v, rnd, t)
        if not video:
            _pedestal(c, v, rnd, t)
    # 글자가 읽히도록 가운데를 어둡게
    c.set_source(_lin(c, 0, 1020, 0, 1500, [(0, (0, 0, 0, 0)), (0.5, (0, 0, 0, dim)), (1, (0, 0, 0, dim * 0.8))]))
    c.rectangle(0, 1020, W, 500); c.fill()
    if video:  # 아래 자막 자리는 어둡게 비워둔다
        c.set_source(_lin(c, 0, 1440, 0, 1920, [(0, (0, 0, 0, 0)), (0.35, (0, 0, 0, 0.9)), (1, (0, 0, 0, 0.96))])); c.rectangle(0, 1440, W, 480); c.fill()
    # 위쪽 비네팅
    c.set_source(_lin(c, 0, 0, 0, 340, [(0, (0, 0, 0, 0.35)), (1, (0, 0, 0, 0))])); c.rectangle(0, 0, W, 340); c.fill()


def make_sheet(path, cols=5, tw=300, t=0.0):
    th = int(tw * H / W)
    rows = (len(VARIANTS) + cols - 1) // cols
    pad = 16
    sw = cols * tw + (cols + 1) * pad
    sh = rows * (th + 40) + (rows + 1) * pad
    sheet = cairo.ImageSurface(cairo.FORMAT_ARGB32, sw, sh)
    c = cairo.Context(sheet)
    c.set_source_rgb(0.07, 0.07, 0.09); c.paint()
    for i, v in enumerate(VARIANTS):
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        cc = cairo.Context(s); draw_cockpit(cc, v, t)
        x = pad + (i % cols) * (tw + pad); y = pad + (i // cols) * (th + 40 + pad)
        c.save(); c.translate(x, y); c.scale(tw / W, th / H); c.set_source_surface(s, 0, 0); c.paint(); c.restore()
        c.set_source_rgb(1, 1, 1); c.select_font_face("sans", 0, 1); c.set_font_size(20)
        c.move_to(x, y + th + 28); c.show_text(v["name"])
    sheet.write_to_png(path)


if __name__ == "__main__":
    make_sheet("/tmp/cockpit_sheet.png")
