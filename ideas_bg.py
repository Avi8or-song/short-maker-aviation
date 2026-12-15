"""참고 사진 없이 새로 낸 배경 아이디어 10개 (1080x1920, cairo)."""
import math
import random

import cairocffi as cairo

W, H = 1080, 1920
NAMES = ["1 Runway Lights", "2 Wing Window", "3 Radar Scope", "4 Chart Contours", "5 Route Network",
         "6 Blueprint", "7 Golden Clouds", "8 Tower Dusk", "9 Star Trails", "10 HUD Ladder"]


def lin(x0, y0, x1, y1, stops):
    g = cairo.LinearGradient(x0, y0, x1, y1)
    for o, col in stops:
        g.add_color_stop_rgba(o, *col)
    return g


def glow(c, x, y, r, col, a):
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    g.add_color_stop_rgba(0, *col, a); g.add_color_stop_rgba(1, *col, 0)
    c.set_source(g); c.arc(x, y, r, 0, 6.2832); c.fill()


def stars(c, n, ymax, t, seed=5, a=0.8):
    r = random.Random(seed)
    for k in range(n):
        x, y = r.randrange(W), r.randrange(ymax)
        al = a * (0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 1.4 + k)))
        c.set_source_rgba(1, 1, 0.95, al); c.arc(x, y, 1 + (k % 3) * 0.7, 0, 6.2832); c.fill()


def blob(c, x, y, sx, sy, r):
    c.save(); c.translate(x, y); c.scale(sx, sy); c.arc(0, 0, r, 0, 6.2832); c.restore(); c.fill()


def d1(c, t):  # 활주로 야간
    c.set_source(lin(0, 0, 0, 900, [(0, (0.01, 0.02, 0.08, 1)), (1, (0.12, 0.14, 0.30, 1))])); c.rectangle(0, 0, W, 900); c.fill()
    stars(c, 60, 700, t)
    glow(c, 540, 900, 420, (1, 0.6, 0.3), 0.35)
    c.set_source(lin(0, 900, 0, H, [(0, (0.02, 0.02, 0.04, 1)), (1, (0.0, 0.0, 0.01, 1))])); c.rectangle(0, 900, W, H - 900); c.fill()
    c.set_source_rgba(0.08, 0.08, 0.10, 1)
    c.move_to(530, 900); c.line_to(550, 900); c.line_to(1010, H); c.line_to(70, H); c.close_path(); c.fill()
    for k in range(18):
        d = ((k + t * 0.8) % 18) / 18; f = d ** 2.1
        y = 900 + (H - 900) * f; half = 10 + 470 * f
        for side, col in ((-1, (1, 0.95, 0.8)), (1, (1, 0.95, 0.8))):
            x = 540 + side * half; r = 2 + 9 * f
            glow(c, x, y, r * 4, col, 0.55); c.set_source_rgba(*col, 1); c.arc(x, y, r, 0, 6.2832); c.fill()
        w = 3 + 22 * f; h = 8 + 90 * f
        c.set_source_rgba(1, 1, 1, 0.75); c.rectangle(540 - w / 2, y, w, h); c.fill()


def d2(c, t):  # 비행기 창문 + 날개
    c.set_source(lin(0, 0, 0, H, [(0, (0.12, 0.17, 0.42, 1)), (0.5, (0.58, 0.50, 0.68, 1)), (0.78, (1.0, 0.62, 0.30, 1)), (1, (1.0, 0.82, 0.5, 1))])); c.paint()
    glow(c, 330, 1180, 430, (1, 0.8, 0.4), 0.6)
    for layer in range(3):
        c.set_source_rgba(1, 0.92 - 0.1 * layer, 0.85 - 0.1 * layer, 0.35 + 0.15 * layer)
        for k in range(8):
            x = ((k * 230 + t * (8 + 5 * layer) + layer * 90) % (W + 500)) - 250
            blob(c, x, 1230 + layer * 70, 2.4, 0.35, 100 + k % 3 * 20)
    c.set_source(lin(300, 1250, 1080, 1550, [(0, (0.72, 0.74, 0.80, 1)), (1, (0.35, 0.38, 0.48, 1))]))
    c.move_to(1080, 1150); c.line_to(560, 1290); c.line_to(250, 1260); c.line_to(560, 1380); c.line_to(1080, 1560); c.close_path(); c.fill()
    c.set_source_rgba(1, 1, 1, 0.25); c.set_line_width(3); c.move_to(1080, 1150); c.line_to(560, 1290); c.line_to(250, 1260); c.stroke()
    if int(t * 1.5) % 2 == 0:
        glow(c, 252, 1262, 60, (1, 0.2, 0.2), 0.9)
    c.set_source_rgba(0.03, 0.03, 0.04, 1); c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    c.rectangle(0, 0, W, H); c.new_sub_path()
    x, y, w, h, r = 100, 240, 880, 1440, 300
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0); c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi); c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); c.close_path(); c.fill()
    c.set_fill_rule(cairo.FILL_RULE_WINDING)
    c.set_source_rgba(1, 1, 1, 0.12); c.set_line_width(6)
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0); c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi); c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); c.close_path(); c.stroke()


def d3(c, t):  # 레이더 스코프
    c.set_source(lin(0, 0, 0, H, [(0, (0.0, 0.05, 0.04, 1)), (1, (0.0, 0.10, 0.07, 1))])); c.paint()
    cx, cy = 540, 960
    c.set_source_rgba(0.2, 1, 0.5, 0.35); c.set_line_width(2)
    for r in (140, 280, 420, 560, 700):
        c.arc(cx, cy, r, 0, 6.2832); c.stroke()
    for k in range(12):
        a = k * math.pi / 6; c.move_to(cx, cy); c.line_to(cx + 760 * math.cos(a), cy + 760 * math.sin(a)); c.stroke()
    sw = t * 1.1
    for k in range(60):
        a = sw - k * 0.018
        c.set_source_rgba(0.2, 1, 0.5, 0.22 * (1 - k / 60)); c.move_to(cx, cy); c.arc(cx, cy, 760, a - 0.02, a); c.close_path(); c.fill()
    rr = random.Random(2)
    for k in range(7):
        ang = rr.random() * 6.28; rad = 120 + rr.random() * 560
        diff = (sw - ang) % 6.2832; al = max(0.15, 1 - diff / 3)
        bx, by = cx + rad * math.cos(ang), cy + rad * math.sin(ang)
        glow(c, bx, by, 26, (0.3, 1, 0.6), al); c.set_source_rgba(0.6, 1, 0.75, al); c.arc(bx, by, 6, 0, 6.2832); c.fill()


def d4(c, t):  # 지형도 등고선 + 항로
    c.set_source(lin(0, 0, 0, H, [(0, (0.03, 0.07, 0.16, 1)), (1, (0.04, 0.12, 0.22, 1))])); c.paint()
    for j in range(48):
        y0 = 40 + j * 40; c.set_source_rgba(0.3, 0.8, 0.85, 0.10 + 0.10 * (j % 5 == 0)); c.set_line_width(2 if j % 5 == 0 else 1.2)
        c.move_to(0, y0)
        for x in range(0, W + 20, 20):
            c.line_to(x, y0 + 38 * math.sin(x * 0.006 + j * 0.3 + t * 0.2) + 24 * math.sin(x * 0.013 + j * 0.7))
        c.stroke()
    c.set_source_rgba(1, 0.4, 0.8, 0.85); c.set_line_width(5); c.set_dash([22, 16], (-t * 40) % 38)
    c.move_to(140, 1700); c.curve_to(300, 1100, 800, 1300, 930, 380); c.stroke(); c.set_dash([])
    for x, y in ((140, 1700), (930, 380)):
        c.set_source_rgba(1, 1, 1, 0.95); c.set_line_width(5); c.arc(x, y, 26, 0, 6.2832); c.stroke()
        c.move_to(x - 40, y); c.line_to(x + 40, y); c.move_to(x, y - 40); c.line_to(x, y + 40); c.stroke()
    c.set_source_rgba(0.5, 0.9, 1, 0.9); c.set_line_width(4)
    for k in range(6):
        a = math.pi / 3 * k; px, py = 520 + 30 * math.cos(a), 900 + 30 * math.sin(a)
        c.line_to(px, py) if k else c.move_to(px, py)
    c.close_path(); c.stroke()


def d5(c, t):  # 항로 네트워크
    c.set_source(lin(0, 0, 0, H, [(0, (0.02, 0.03, 0.10, 1)), (1, (0.04, 0.08, 0.22, 1))])); c.paint()
    r = random.Random(7); pts = [(130 + gx * 205 + r.randrange(-60, 60), 260 + gy * 250 + r.randrange(-70, 70)) for gx in range(5) for gy in range(6)]
    c.set_source_rgba(0.4, 0.6, 1, 0.07); c.set_line_width(1.5)
    for k in range(1, 8):
        c.arc(540, 960, k * 120, 0, 6.2832); c.stroke()
    for i, (x0, y0) in enumerate(pts):
        for j in range(i + 1, len(pts)):
            x1, y1 = pts[j]
            if (x0 - x1) ** 2 + (y0 - y1) ** 2 < 420 ** 2:
                c.set_source_rgba(0.4, 0.85, 1, 0.2); c.set_line_width(1.8)
                mx, my = (x0 + x1) / 2, (y0 + y1) / 2 - 90
                c.move_to(x0, y0); c.curve_to(mx, my, mx, my, x1, y1); c.stroke()
                p = (t * 0.25 + i * 0.13 + j * 0.07) % 1
                bx = (1 - p) ** 2 * x0 + 2 * (1 - p) * p * mx + p * p * x1; by = (1 - p) ** 2 * y0 + 2 * (1 - p) * p * my + p * p * y1
                glow(c, bx, by, 18, (1, 0.85, 0.3), 0.9)
    for x, y in pts:
        glow(c, x, y, 26, (0.4, 0.9, 1), 0.5); c.set_source_rgba(1, 1, 1, 0.95); c.arc(x, y, 5, 0, 6.2832); c.fill()


def d6(c, t):  # 청사진
    c.set_source(lin(0, 0, 0, H, [(0, (0.05, 0.16, 0.38, 1)), (1, (0.03, 0.10, 0.28, 1))])); c.paint()
    for x in range(0, W + 1, 60):
        c.set_source_rgba(1, 1, 1, 0.14 if x % 300 == 0 else 0.06); c.set_line_width(1.5); c.move_to(x, 0); c.line_to(x, H); c.stroke()
    for y in range(0, H + 1, 60):
        c.set_source_rgba(1, 1, 1, 0.14 if y % 300 == 0 else 0.06); c.move_to(0, y); c.line_to(W, y); c.stroke()
    c.set_source_rgba(1, 1, 1, 0.7); c.set_line_width(3)
    cx, cy = 540, 960
    c.save(); c.translate(cx, cy)
    c.move_to(0, -420); c.curve_to(42, -380, 46, -200, 40, 160); c.line_to(18, 380); c.line_to(150, 420); c.line_to(150, 450); c.line_to(0, 430)
    c.line_to(-150, 450); c.line_to(-150, 420); c.line_to(-18, 380); c.line_to(-40, 160); c.curve_to(-46, -200, -42, -380, 0, -420); c.stroke()
    c.move_to(40, -40); c.line_to(440, 190); c.line_to(440, 260); c.line_to(40, 150); c.move_to(-40, -40); c.line_to(-440, 190); c.line_to(-440, 260); c.line_to(-40, 150); c.stroke()
    c.set_dash([10, 8]); c.set_source_rgba(1, 1, 1, 0.4); c.move_to(0, -520); c.line_to(0, 520); c.move_to(-520, 0); c.line_to(520, 0); c.stroke(); c.set_dash([])
    c.set_source_rgba(1, 0.85, 0.3, 0.85); c.set_line_width(2.5); c.move_to(-440, 330); c.line_to(440, 330); c.stroke()
    for sx in (-440, 440):
        c.move_to(sx, 315); c.line_to(sx, 345); c.stroke()
    c.restore()


def d7(c, t):  # 황금빛 구름
    c.set_source(lin(0, 0, 0, H, [(0, (0.20, 0.25, 0.55, 1)), (0.45, (0.78, 0.55, 0.62, 1)), (0.7, (1.0, 0.70, 0.40, 1)), (1, (0.55, 0.30, 0.45, 1))])); c.paint()
    glow(c, 540, 1150, 520, (1, 0.8, 0.5), 0.5)
    layers = ((1050, (1.0, 0.85, 0.7), 0.55, 4), (1250, (0.95, 0.62, 0.55), 0.6, 7), (1450, (0.62, 0.38, 0.52), 0.7, 10), (1650, (0.38, 0.24, 0.42), 0.85, 14))
    for li, (y, col, a, sp) in enumerate(layers):
        c.set_source_rgba(*col, a)
        for k in range(8):
            x = ((k * 200 + t * sp + li * 70) % (W + 500)) - 250
            blob(c, x, y + (k % 3) * 18, 2.3, 0.42, 120 + (k % 4) * 18)


def d8(c, t):  # 관제탑 황혼
    c.set_source(lin(0, 0, 0, 1280, [(0, (0.10, 0.07, 0.28, 1)), (0.6, (0.50, 0.25, 0.50, 1)), (1, (1.0, 0.55, 0.45, 1))])); c.rectangle(0, 0, W, 1280); c.fill()
    stars(c, 40, 500, t, a=0.5)
    c.set_source(lin(0, 1280, 0, H, [(0, (0.05, 0.04, 0.09, 1)), (1, (0.01, 0.01, 0.03, 1))])); c.rectangle(0, 1280, W, H - 1280); c.fill()
    c.set_source_rgba(0.03, 0.03, 0.06, 1)
    c.rectangle(960, 820, 40, 460); c.fill()
    c.move_to(910, 800); c.line_to(1050, 800); c.line_to(1070, 700); c.line_to(890, 700); c.close_path(); c.fill()
    c.rectangle(975, 640, 10, 60); c.fill()
    c.set_source_rgba(1, 0.85, 0.4, 0.9); c.rectangle(910, 722, 150, 22); c.fill()
    glow(c, 980, 733, 120, (1, 0.8, 0.3), 0.35)
    ang = t * 1.5; c.set_source_rgba(1, 1, 0.8, 0.18)
    c.move_to(980, 640); c.line_to(980 + 900 * math.cos(ang), 640 + 140 * math.sin(ang) - 40); c.line_to(980 + 900 * math.cos(ang + 0.12), 640 + 140 * math.sin(ang + 0.12) - 40); c.close_path(); c.fill()
    for k in range(40):
        x = 20 + k * 27; col = (0.3, 0.6, 1) if k % 4 else (0.2, 1, 0.5)
        glow(c, x, 1310 + (k % 2) * 40, 14, col, 0.9); c.set_source_rgba(*col, 1); c.arc(x, 1310 + (k % 2) * 40, 3.5, 0, 6.2832); c.fill()
    px = ((t * 80) % (W + 300)) - 150; py = 420 + 0.1 * px
    c.set_source_rgba(0.05, 0.04, 0.08, 1); c.save(); c.translate(px, py); c.rectangle(-40, -4, 80, 8); c.fill(); c.rectangle(-8, -26, 16, 52); c.fill(); c.restore()
    if int(t * 2) % 2 == 0:
        glow(c, px + 40, py, 22, (1, 0.2, 0.2), 0.9)


def d9(c, t):  # 별 궤적
    c.set_source(lin(0, 0, 0, H, [(0, (0.0, 0.01, 0.05, 1)), (1, (0.04, 0.07, 0.18, 1))])); c.paint()
    r = random.Random(4); px, py = 720, 520
    for k in range(70):
        rad = 80 + r.random() * 1300; a0 = r.random() * 6.28; span = 0.4 + r.random() * 1.4
        c.set_source_rgba(0.8 + 0.2 * r.random(), 0.88, 1, 0.12 + 0.5 * r.random()); c.set_line_width(1.2 + r.random() * 2)
        c.arc(px, py, rad, a0 + t * 0.02, a0 + t * 0.02 + span); c.stroke()
    stars(c, 80, 1400, t, seed=9, a=0.7)
    c.set_source_rgba(0.0, 0.0, 0.01, 1); c.move_to(0, 1740)
    for x, y in ((120, 1660), (260, 1700), (420, 1600), (560, 1690), (720, 1560), (880, 1680), (1000, 1620), (1080, 1660)):
        c.line_to(x, y)
    c.line_to(W, H); c.line_to(0, H); c.close_path(); c.fill()


def d10(c, t):  # HUD 피치 래더
    c.set_source(lin(0, 0, 0, H, [(0, (0.0, 0.05, 0.08, 1)), (0.5, (0.0, 0.10, 0.12, 1)), (1, (0.01, 0.05, 0.05, 1))])); c.paint()
    g = (0.3, 1, 0.55)
    c.save(); c.translate(540, 960); c.rotate(0.07 * math.sin(t * 0.5))
    c.set_source_rgba(*g, 0.7); c.set_line_width(3)
    for k in range(-8, 9):
        y = k * 120
        if k == 0:
            c.move_to(-900, 0); c.line_to(-180, 0); c.move_to(180, 0); c.line_to(900, 0); c.stroke(); continue
        c.move_to(-170, y); c.line_to(-60, y); c.move_to(60, y); c.line_to(170, y); c.stroke()
        c.set_font_size(30); c.select_font_face("monospace", 0, 1); c.move_to(190, y + 10); c.show_text(str(abs(k) * 5))
        c.move_to(-170, y); c.line_to(-170, y + (14 if k < 0 else -14)); c.move_to(170, y); c.line_to(170, y + (14 if k < 0 else -14)); c.stroke()
    c.restore()
    c.set_line_width(5); c.set_source_rgba(*g, 0.95); c.arc(540, 960, 26, 0, 6.2832); c.stroke()
    c.move_to(470, 960); c.line_to(514, 960); c.move_to(566, 960); c.line_to(610, 960); c.stroke()
    c.set_line_width(2)
    for k in range(-20, 21):
        x = 540 + k * 40; c.set_source_rgba(*g, 0.55); c.move_to(x, 100); c.line_to(x, 100 + (36 if k % 5 == 0 else 20)); c.stroke()
    c.set_source_rgba(*g, 0.7); c.rectangle(60, 760, 120, 400); c.stroke(); c.rectangle(900, 760, 120, 400); c.stroke()


FUNCS = [d1, d2, d3, d4, d5, d6, d7, d8, d9, d10]


def draw(c, i, t=0.0):
    FUNCS[i](c, t)
    c.set_source(lin(0, 1000, 0, 1800, [(0, (0, 0, 0, 0)), (0.3, (0, 0, 0, 0.5)), (0.65, (0, 0, 0, 0.45)), (1, (0, 0, 0, 0))]))
    c.rectangle(0, 1000, W, 800); c.fill()


def make_sheet(path, cols=5, tw=300, t=1.0):
    th = int(tw * H / W); rows = 2; pad = 16
    sheet = cairo.ImageSurface(cairo.FORMAT_ARGB32, cols * tw + (cols + 1) * pad, rows * (th + 40) + (rows + 1) * pad)
    c = cairo.Context(sheet); c.set_source_rgb(0.07, 0.07, 0.09); c.paint()
    for i in range(10):
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); cc = cairo.Context(s); draw(cc, i, t)
        x = pad + (i % cols) * (tw + pad); y = pad + (i // cols) * (th + 40 + pad)
        c.save(); c.translate(x, y); c.scale(tw / W, th / H); c.set_source_surface(s, 0, 0); c.paint(); c.restore()
        c.set_source_rgb(1, 1, 1); c.select_font_face("sans", 0, 1); c.set_font_size(20); c.move_to(x, y + th + 28); c.show_text(NAMES[i])
    sheet.write_to_png(path)


if __name__ == "__main__":
    make_sheet("/tmp/ideas_sheet.png")
