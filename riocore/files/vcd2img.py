#!/usr/bin/env python3
"""vcd2img.py – Render a Value Change Dump (VCD) file as a waveform image.

Features
  * Parses standard IEEE 1364 VCD (scalars, vectors, reals, hierarchy, aliases)
  * Output: PNG (requires Pillow) or SVG (no dependencies) – chosen by extension
  * Single‑bit signals drawn as digital traces (0/1/X/Z coloured)
  * Multi‑bit signals drawn as buses with hex/bin/dec labels
  * Signal filtering (glob patterns), time window, zoom, time axis with grid

Usage
  python vcd2img.py dump.vcd out.png
  python vcd2img.py dump.vcd out.svg --signals "top.cpu.*" "*clk*"
  python vcd2img.py dump.vcd out.png --start 100 --end 500 --radix bin
  python vcd2img.py dump.vcd --list
"""

import argparse
import fnmatch
import math
import sys

# ----------------------------------------------------------------------------
# VCD parsing
# ----------------------------------------------------------------------------


class Signal:
    __slots__ = ("name", "width", "kind", "changes")

    def __init__(self, name, width, kind, changes):
        self.name = name  # hierarchical name, e.g. top.cpu.clk
        self.width = width  # bit width (1 = scalar)
        self.kind = kind  # 'wire', 'reg', 'real', ...
        self.changes = changes  # list of (time, value_str) – shared by aliases


class VCD:
    def __init__(self):
        self.timescale_num = 1
        self.timescale_unit = "ns"
        self.signals = []  # ordered list of Signal
        self.end_time = 0


def parse_timescale(body):
    """Body like ['1ns'] or ['1', 'ns'] -> (1, 'ns')."""
    s = "".join(body)
    num = ""
    i = 0
    while i < len(s) and s[i].isdigit():
        num += s[i]
        i += 1
    unit = s[i:].strip() or "s"
    return int(num or "1"), unit


def parse_vcd(path):
    vcd = VCD()
    with open(path, "r", errors="replace") as f:
        tokens = f.read().split()

    n = len(tokens)
    i = 0
    scope = []
    by_id = {}  # id code -> list of changes (shared)
    cur_time = 0

    def read_body(j):
        """Return (list_of_tokens_until_$end, index_after_$end)."""
        body = []
        while j < n and tokens[j] != "$end":
            body.append(tokens[j])
            j += 1
        return body, j + 1

    while i < n:
        tok = tokens[i]

        if tok == "$timescale":
            body, i = read_body(i + 1)
            vcd.timescale_num, vcd.timescale_unit = parse_timescale(body)

        elif tok == "$scope":
            body, i = read_body(i + 1)
            if len(body) >= 2:
                scope.append(body[1])

        elif tok == "$upscope":
            _, i = read_body(i + 1)
            if scope:
                scope.pop()

        elif tok == "$var":
            body, i = read_body(i + 1)
            # $var <type> <width> <id> <name> [range] $end
            if len(body) >= 4:
                kind, width, code = body[0], int(body[1]), body[2]
                name = body[3]
                if len(body) > 4 and body[4].startswith("["):
                    name += body[4]
                full = ".".join([*scope, name])
                changes = by_id.setdefault(code, [])
                vcd.signals.append(Signal(full, width, kind, changes))

        elif tok in ("$enddefinitions", "$dumpvars", "$dumpall", "$dumpon", "$dumpoff"):
            i += 1  # value changes follow as normal tokens

        elif tok == "$end":
            i += 1

        elif tok.startswith("$"):  # $comment, $date, $version, ...
            _, i = read_body(i + 1)

        elif tok[0] == "#":
            cur_time = int(tok[1:])
            vcd.end_time = max(vcd.end_time, cur_time)
            i += 1

        elif tok[0] in "bBrR":  # vector / real: "b1010 <id>"
            value = tok[1:]
            if tok[0] in "bB":
                value = value.lower()
            if i + 1 < n:
                code = tokens[i + 1]
                by_id.setdefault(code, []).append((cur_time, value))
            i += 2

        elif tok[0] in "01xXzZ":  # scalar: "1<id>"
            value, code = tok[0].lower(), tok[1:]
            by_id.setdefault(code, []).append((cur_time, value))
            i += 1

        else:
            i += 1  # unknown garbage, skip

    return vcd


# ----------------------------------------------------------------------------
# Value helpers
# ----------------------------------------------------------------------------


def value_class(v):
    """Classify a value string: '0','1','x','z','real', or 'vec'."""
    if v in ("0", "1", "x", "z"):
        return v
    if any(c in v for c in ".eE") and all(c in "0123456789.eE+-" for c in v):
        return "real"
    if all(c == "x" for c in v):
        return "x"
    if all(c == "z" for c in v):
        return "z"
    return "vec"


def format_value(v, width, radix):
    cls = value_class(v)
    if cls == "real":
        try:
            return "%g" % float(v)
        except ValueError:
            return v
    if cls == "x":
        return "X"
    if cls == "z":
        return "Z"
    v = v.zfill(width) if width > 1 else v
    if all(c in "01" for c in v):
        num = int(v, 2)
        if radix == "hex":
            return "%0*X" % ((width + 3) // 4, num)
        if radix == "dec":
            return str(num)
        return v
    # mixed x/z: show binary, or hex with ? digits where unknown
    if radix == "bin" or width <= 8:
        return v
    out = ""
    pad = (-len(v)) % 4
    v = "0" * pad + v
    for k in range(0, len(v), 4):
        nib = v[k : k + 4]
        out += "%X" % int(nib, 2) if all(c in "01" for c in nib) else ("X" if "x" in nib else "Z")
    return out


def segments(changes, t0, t1, initial="x"):
    """Yield (t_from, t_to, value) covering [t0, t1] with constant values."""
    val = initial
    t = t0
    for ct, cv in changes:
        if ct <= t0:
            val = cv
            continue
        if ct > t1:
            break
        if ct > t:
            yield (t, ct, val)
        t, val = ct, cv
    if t < t1:
        yield (t, t1, val)


def nice_step(span, target_ticks=10):
    raw = span / max(target_ticks, 1)
    if raw <= 0:
        return 1
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        if m * mag >= raw:
            return m * mag
    return 10 * mag


# ----------------------------------------------------------------------------
# Drawing back-ends (same tiny API for PNG and SVG)
# ----------------------------------------------------------------------------


class SVGCanvas:
    def __init__(self, w, h, bg, font_size=12):
        self.w, self.h, self.fs = w, h, font_size
        self.parts = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="DejaVu Sans Mono, monospace" font-size="%d">' % (w, h, w, h, font_size),
            '<rect width="100%%" height="100%%" fill="%s"/>' % bg,
        ]

    def line(self, pts, color, width=1, dash=None):
        d = ' stroke-dasharray="%s"' % dash if dash else ""
        self.parts.append('<polyline fill="none" stroke="%s" stroke-width="%s"%s points="%s"/>' % (color, width, d, " ".join("%.1f,%.1f" % p for p in pts)))

    def polygon(self, pts, fill, outline=None, width=1):
        self.parts.append('<polygon fill="%s" stroke="%s" stroke-width="%s" points="%s"/>' % (fill, outline or "none", width, " ".join("%.1f,%.1f" % p for p in pts)))

    def rect(self, x0, y0, x1, y1, fill):
        self.parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x0, y0, x1 - x0, y1 - y0, fill))

    def text(self, x, y, s, color, anchor="start"):
        # anchor: start | middle | end ; y is vertical centre
        s = s.replace("&", "&amp;").replace("<", "&lt;")
        self.parts.append('<text x="%.1f" y="%.1f" fill="%s" text-anchor="%s" dominant-baseline="central">%s</text>' % (x, y, color, anchor, s))

    def text_width(self, s):
        return len(s) * self.fs * 0.6

    def save(self, path):
        self.parts.append("</svg>")
        with open(path, "w") as f:
            f.write("\n".join(self.parts))


class PNGCanvas:
    def __init__(self, w, h, bg, font_size=12):
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            sys.exit("PNG output requires Pillow:  pip install pillow (or choose an .svg output file)")
        self.img = Image.new("RGB", (w, h), bg)
        self.d = ImageDraw.Draw(self.img)
        self.font = None
        for name in ("DejaVuSansMono.ttf", "DejaVuSans.ttf", "consola.ttf", "Menlo.ttc", "Courier New.ttf", "arial.ttf"):
            try:
                self.font = ImageFont.truetype(name, font_size)
                break
            except OSError:
                continue
        if self.font is None:
            self.font = ImageFont.load_default()

    def line(self, pts, color, width=1, dash=None):
        if dash:  # crude dash emulation
            for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
                L = math.hypot(x1 - x0, y1 - y0)
                if L == 0:
                    continue
                seg = 4
                k = 0
                while k < L:
                    e = min(k + seg, L)
                    self.d.line([(x0 + (x1 - x0) * k / L, y0 + (y1 - y0) * k / L), (x0 + (x1 - x0) * e / L, y0 + (y1 - y0) * e / L)], fill=color, width=width)
                    k += 2 * seg
        else:
            self.d.line(pts, fill=color, width=width)

    def polygon(self, pts, fill, outline=None, width=1):
        self.d.polygon(pts, fill=fill, outline=outline)
        if outline and width > 1:
            self.d.line([*pts, pts[0]], fill=outline, width=width)

    def rect(self, x0, y0, x1, y1, fill):
        self.d.rectangle([x0, y0, x1, y1], fill=fill)

    def text_size(self, s):
        try:
            l, t, r, b = self.d.textbbox((0, 0), s, font=self.font)
            return r - l, b - t
        except AttributeError:  # very old Pillow
            return self.d.textsize(s, font=self.font)

    def text(self, x, y, s, color, anchor="start"):
        w, h = self.text_size(s)
        if anchor == "middle":
            x -= w / 2
        elif anchor == "end":
            x -= w
        self.d.text((x, y - h / 2 - 1), s, fill=color, font=self.font)

    def text_width(self, s):
        return self.text_size(s)[0]

    def save(self, path):
        self.img.save(path)


# ----------------------------------------------------------------------------
# Renderer
# ----------------------------------------------------------------------------

THEMES = {
    "dark": {"bg": "#1e1e1e", "fg": "#e0e0e0", "grid": "#3a3a3a", "axis": "#808080", "one": "#4cd964", "zero": "#4cd964", "x": "#ff3b30", "z": "#ffcc00", "bus": "#5ac8fa", "busfill": "#20323c", "label": "#e0e0e0", "sep": "#2a2a2a"},
    "light": {"bg": "#ffffff", "fg": "#000000", "grid": "#dddddd", "axis": "#555555", "one": "#007a1f", "zero": "#007a1f", "x": "#d00000", "z": "#c08000", "bus": "#0050a0", "busfill": "#eef4ff", "label": "#000000", "sep": "#f0f0f0"},
}


def render(vcd, signals, out_path, t0, t1, px_per_unit, row_h, radix, theme, font_size, max_width):
    th = THEMES[theme]
    span = max(t1 - t0, 1)

    # --- layout -----------------------------------------------------------
    pad = 8
    sig_h = int(row_h * 0.65)  # trace height inside a row
    axis_h = 28
    probe = (SVGCanvas if out_path.lower().endswith(".svg") else PNGCanvas)(10, 10, th["bg"], font_size)
    label_w = int(max([probe.text_width(s.name) for s in signals] + [60])) + 2 * pad
    wave_w = int(span * px_per_unit)
    wave_w = min(wave_w, max_width)
    wave_w = max(wave_w, 200)
    scale = wave_w / span
    W = label_w + wave_w + pad
    H = axis_h + len(signals) * row_h + pad

    cv = (SVGCanvas if out_path.lower().endswith(".svg") else PNGCanvas)(W, H, th["bg"], font_size)

    def X(t):
        return label_w + (t - t0) * scale

    # --- time axis + grid -------------------------------------------------
    step = nice_step(span, target_ticks=max(4, wave_w // 90))
    unit = "%s%s" % ("" if vcd.timescale_num == 1 else vcd.timescale_num, vcd.timescale_unit)
    cv.line([(label_w, axis_h - 1), (W - pad, axis_h - 1)], th["axis"])
    t = math.ceil(t0 / step) * step
    while t <= t1:
        x = X(t)
        cv.line([(x, axis_h - 6), (x, axis_h - 1)], th["axis"])
        cv.line([(x, axis_h), (x, H - pad)], th["grid"])
        lbl = ("%g" % t) + (" " + unit if t == math.ceil(t0 / step) * step else "")
        cv.text(x, axis_h - 15, lbl, th["fg"], anchor="middle")
        t += step
    cv.text(pad, axis_h / 2, "time [%s]" % unit, th["axis"])

    # --- signals ----------------------------------------------------------
    for idx, sig in enumerate(signals):
        ytop = axis_h + idx * row_h + (row_h - sig_h) // 2
        ybot = ytop + sig_h
        ymid = (ytop + ybot) / 2
        if idx % 2:
            cv.rect(0, axis_h + idx * row_h, W, axis_h + (idx + 1) * row_h, th["sep"])
        cv.text(pad, ymid, sig.name, th["label"])

        is_bus = sig.width > 1 or sig.kind == "real"
        prev_level = None

        for ta, tb, val in segments(sig.changes, t0, t1):
            xa, xb = X(ta), X(tb)
            cls = value_class(val)

            if not is_bus:
                # ---- single-bit digital trace ----
                if cls == "1":
                    lvl = ytop
                elif cls == "0":
                    lvl = ybot
                elif cls == "z":
                    lvl = ymid
                else:
                    lvl = None
                if cls == "x":
                    cv.rect(xa, ytop, xb, ybot, th["x"])
                else:
                    color = {"1": th["one"], "0": th["zero"], "z": th["z"]}.get(cls, th["x"])
                    cv.line([(xa, lvl), (xb, lvl)], color, 2, dash="4,3" if cls == "z" else None)
                    if prev_level is not None and prev_level != lvl:
                        cv.line([(xa, prev_level), (xa, lvl)], color, 2)
                    elif prev_level is None and ta > t0:
                        cv.line([(xa, ytop), (xa, ybot)], color, 1)
                prev_level = lvl
            else:
                # ---- bus / real as labelled hexagon ----
                d = min(4, (xb - xa) / 2)
                pts = [(xa, ymid), (xa + d, ytop), (xb - d, ytop), (xb, ymid), (xb - d, ybot), (xa + d, ybot)]
                if cls == "x":
                    cv.polygon(pts, th["x"], th["x"])
                elif cls == "z":
                    cv.polygon(pts, th["busfill"], th["z"])
                else:
                    cv.polygon(pts, th["busfill"], th["bus"])
                    txt = format_value(val, sig.width, radix)
                    tw = cv.text_width(txt)
                    if tw + 6 <= xb - xa:
                        cv.text((xa + xb) / 2, ymid, txt, th["fg"], anchor="middle")
                    elif xb - xa > 12:
                        # truncate with ellipsis
                        k = len(txt)
                        while k > 1 and cv.text_width(txt[:k] + "…") + 6 > xb - xa:
                            k -= 1
                        if k > 1:
                            cv.text((xa + xb) / 2, ymid, txt[:k] + "…", th["fg"], anchor="middle")

    cv.save(out_path)
    return W, H


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render a VCD (Value Change Dump) file to a PNG/SVG waveform image.")
    ap.add_argument("vcd", help="input .vcd file")
    ap.add_argument("output", nargs="?", help="output image (.png or .svg)")
    ap.add_argument("--list", action="store_true", help="list signals in the file and exit")
    ap.add_argument("-s", "--signals", nargs="+", metavar="PATTERN", help="glob pattern(s) selecting signals (hierarchical names)")
    ap.add_argument("--start", type=float, default=None, help="start time (in timescale units, default 0)")
    ap.add_argument("--end", type=float, default=None, help="end time (default: last change)")
    ap.add_argument("--scale", type=float, default=None, help="pixels per time unit (default: auto to fit ~1600px)")
    ap.add_argument("--max-width", type=int, default=4000, help="max waveform width in px when using --scale (default 4000)")
    ap.add_argument("--row-height", type=int, default=32, help="pixel height of each signal row (default 32)")
    ap.add_argument("--font-size", type=int, default=12)
    ap.add_argument("--radix", choices=("hex", "bin", "dec"), default="hex", help="bus value radix (default hex)")
    ap.add_argument("--theme", choices=THEMES.keys(), default="dark")
    args = ap.parse_args(argv)

    try:
        vcd = parse_vcd(args.vcd)
    except OSError as e:
        sys.exit("error: %s" % e)

    if args.list or not args.output:
        print("timescale: %d%s" % (vcd.timescale_num, vcd.timescale_unit))
        print("end time : %d" % vcd.end_time)
        for s in vcd.signals:
            print("  %-40s %-5s width=%d changes=%d" % (s.name, s.kind, s.width, len(s.changes)))
        if not args.output:
            print("\n(no output file given – nothing rendered)")
        return

    # select signals
    sigs = vcd.signals
    if args.signals:
        selected = []
        for pat in args.signals:
            for s in vcd.signals:
                if s not in selected and (fnmatch.fnmatch(s.name, pat) or fnmatch.fnmatch(s.name.split(".")[-1], pat)):
                    selected.append(s)
        sigs = selected
    if not sigs:
        sys.exit("error: no signals selected")

    t0 = args.start if args.start is not None else 0
    t1 = args.end if args.end is not None else max(vcd.end_time, t0 + 1)
    if t1 <= t0:
        sys.exit("error: --end must be greater than --start")

    if args.scale is None:
        px = 1600.0 / (t1 - t0)
        max_w = 1600
    else:
        px = args.scale
        max_w = args.max_width

    W, H = render(vcd, sigs, args.output, t0, t1, px, args.row_height, args.radix, args.theme, args.font_size, max_w)
    print("wrote %s (%dx%d, %d signals, t=%g..%g %s)" % (args.output, W, H, len(sigs), t0, t1, vcd.timescale_unit))


if __name__ == "__main__":
    main()
