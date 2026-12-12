from __future__ import annotations

import math
import random

import cairo
import gi

gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('Graphene', '1.0')
from gi.repository import Gdk, GLib, Gtk


def _surface_to_texture(surf: cairo.ImageSurface) -> Gdk.Texture:
    """Convert a Cairo ARGB32 surface into a GPU-resident Gdk.MemoryTexture."""
    surf.flush()
    fmt = getattr(Gdk.MemoryFormat, 'B8G8R8A8_PREMULTIPLIED', Gdk.MemoryFormat.B8G8R8A8)
    raw = GLib.Bytes.new(bytes(surf.get_data()))
    return Gdk.MemoryTexture.new(surf.get_width(), surf.get_height(), fmt, raw, surf.get_stride())


class CosmicBackdrop(Gtk.Overlay):
    """True-black OLED night-sky backdrop with restrained pinpoint stars (0% idle CPU)."""

    def __init__(self) -> None:
        super().__init__()
        self.set_hexpand(True)
        self.set_vexpand(True)
        self._enabled = True

        self._stars = self._init_stars(115, seed=20261212)
        bg_surf = self._bake_starfield_surface(1600, 1000)
        self._bg_pic = Gtk.Picture.new_for_paintable(_surface_to_texture(bg_surf))
        self._bg_pic.set_can_shrink(True)
        self._bg_pic.set_keep_aspect_ratio(False)
        self._bg_pic.set_can_target(False)
        self._bg_pic.set_hexpand(True)
        self._bg_pic.set_vexpand(True)
        self.set_child(self._bg_pic)

    def notify_scroll(self) -> None:
        # Static VRAM texture keeps scrolling 120Hz lock with zero CPU redraws.
        pass

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._bg_pic.set_visible(self._enabled)

    def is_enabled(self) -> bool:
        return self._enabled

    @staticmethod
    def _init_stars(count: int, seed: int = 20261212) -> list[dict]:
        rng = random.Random(seed)
        palette = [
            (0.97, 0.98, 1.00),  # crisp pure white
            (0.86, 0.92, 0.98),  # cool starlight
            (0.76, 0.88, 0.98),  # faint ice
            (0.94, 0.94, 0.90),  # soft warm ivory
        ]
        stars = []
        for _ in range(count):
            r_color, g_color, b_color = rng.choice(palette)
            is_accent = rng.random() < 0.10
            stars.append({
                'x': rng.random(),
                'y': rng.random(),
                'r': rng.uniform(0.95, 1.35) if is_accent else rng.uniform(0.50, 0.95),
                'alpha': rng.uniform(0.36, 0.56) if is_accent else rng.uniform(0.12, 0.34),
                'color': (r_color, g_color, b_color),
                'twinkle': is_accent,
            })
        return stars

    @classmethod
    def _draw_sky(cls, cr: cairo.Context, w: float, h: float) -> None:
        # True #000000 OLED floor with ultra-faint zenith depth only at top edge
        bg = cairo.LinearGradient(0, 0, 0, h)
        bg.add_color_stop_rgba(0.0, 0.008, 0.011, 0.020, 1.0)
        bg.add_color_stop_rgba(0.35, 0.002, 0.003, 0.006, 1.0)
        bg.add_color_stop_rgba(1.0, 0.000, 0.000, 0.000, 1.0)
        cr.set_source(bg)
        cr.rectangle(0, 0, w, h)
        cr.fill()

    def _bake_starfield_surface(self, w: int, h: int) -> cairo.ImageSurface:
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        self._draw_sky(cr, float(w), float(h))
        for s in self._stars:
            r, g, b = s['color']
            sx, sy = s['x'] * w, s['y'] * h
            if s['twinkle']:
                # Subtle 4-point pinpoint glint (no blurry halo)
                cr.set_source_rgba(r, g, b, s['alpha'] * 0.35)
                cr.set_line_width(0.8)
                arm = s['r'] * 3.0
                cr.move_to(sx - arm, sy)
                cr.line_to(sx + arm, sy)
                cr.move_to(sx, sy - arm)
                cr.line_to(sx, sy + arm)
                cr.stroke()
            cr.set_source_rgba(r, g, b, s['alpha'])
            cr.arc(sx, sy, s['r'], 0, math.tau)
            cr.fill()
        return surf


class TelemetrySparklineChart(Gtk.DrawingArea):
    """Live Cairo sparkline rendering rolling Power Draw (W) and Package Temp (°C)."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(-1, 180)
        self.set_hexpand(True)
        self._samples: list[dict] = []
        self.set_draw_func(self._on_draw)

    def set_samples(self, samples: list[dict]) -> None:
        self._samples = samples[-90:] if samples else []
        self.queue_draw()

    def _on_draw(self, _area: Gtk.DrawingArea, cr: cairo.Context, w: int, h: int) -> None:
        if w <= 20 or h <= 20:
            return

        pad_l, pad_r, pad_t, pad_b = 42.0, 42.0, 16.0, 22.0
        plot_w = max(10.0, w - pad_l - pad_r)
        plot_h = max(10.0, h - pad_t - pad_b)

        cr.set_font_size(10.0)
        for frac in (0.0, 0.5, 1.0):
            y = pad_t + plot_h * (1.0 - frac)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.08)
            cr.set_line_width(1.0)
            cr.move_to(pad_l, y)
            cr.line_to(pad_l + plot_w, y)
            cr.stroke()

        if len(self._samples) < 2:
            cr.set_source_rgba(0.75, 0.80, 0.88, 0.65)
            cr.move_to(pad_l + 8, pad_t + plot_h * 0.5)
            cr.show_text('Collecting live wattage & thermal telemetry...')
            return

        watts_vals = [float(s.get('watts', 0.0) or 0.0) for s in self._samples]
        temp_vals = [float(s.get('temp_c', 0.0) or 0.0) for s in self._samples]
        max_w = max(12.0, math.ceil(max(watts_vals) / 10.0) * 10.0)

        cr.set_source_rgba(0.80, 0.90, 1.0, 0.70)
        for frac, val in ((0.0, 0.0), (0.5, max_w * 0.5), (1.0, max_w)):
            y = pad_t + plot_h * (1.0 - frac) + 3.0
            cr.move_to(6.0, y)
            cr.show_text(f'{val:.0f}W')

        cr.set_source_rgba(0.98, 0.76, 0.36, 0.72)
        for frac, deg in ((0.0, 30), (0.5, 65), (1.0, 100)):
            y = pad_t + plot_h * (1.0 - frac) + 3.0
            cr.move_to(w - 35.0, y)
            cr.show_text(f'{deg}°C')

        n = len(self._samples)
        pts_w = [
            (pad_l + (i / (n - 1)) * plot_w, pad_t + plot_h * (1.0 - min(1.0, watts_vals[i] / max_w)))
            for i in range(n)
        ]

        fill_grad = cairo.LinearGradient(0, pad_t, 0, pad_t + plot_h)
        fill_grad.add_color_stop_rgba(0.0, 0.49, 0.83, 0.99, 0.24)
        fill_grad.add_color_stop_rgba(0.7, 0.49, 0.83, 0.99, 0.06)
        fill_grad.add_color_stop_rgba(1.0, 0.00, 0.00, 0.00, 0.00)

        cr.move_to(pts_w[0][0], pad_t + plot_h)
        for px, py in pts_w:
            cr.line_to(px, py)
        cr.line_to(pts_w[-1][0], pad_t + plot_h)
        cr.close_path()
        cr.set_source(fill_grad)
        cr.fill()

        cr.set_source_rgba(0.49, 0.83, 0.99, 0.95)
        cr.set_line_width(2.2)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(*pts_w[0])
        for px, py in pts_w[1:]:
            cr.line_to(px, py)
        cr.stroke()

        if any(t > 0 for t in temp_vals):
            cr.save()
            cr.set_dash([5.0, 4.0])
            cr.set_source_rgba(0.98, 0.76, 0.36, 0.85)
            cr.set_line_width(1.6)
            pts_t = [
                (pad_l + (i / (n - 1)) * plot_w, pad_t + plot_h * (1.0 - max(0.0, min(1.0, (temp_vals[i] - 30.0) / 70.0))))
                for i in range(n)
            ]
            cr.move_to(*pts_t[0])
            for px, py in pts_t[1:]:
                cr.line_to(px, py)
            cr.stroke()
            cr.restore()

        cur_w = watts_vals[-1]
        cur_t = temp_vals[-1]
        cr.set_source_rgba(0.88, 0.92, 0.96, 0.85)
        cr.move_to(pad_l + 6, h - 5)
        cr.show_text(f'Power: {cur_w:.1f} W   •   CPU Temp: {cur_t:.0f}°C   •   Samples: {n}')
