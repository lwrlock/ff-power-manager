from __future__ import annotations

import math
import random
import time

import cairo
import gi

gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('Graphene', '1.0')
from gi.repository import Gdk, GLib, Graphene, Gtk


def _surface_to_texture(surf: cairo.ImageSurface) -> Gdk.Texture:
    """Convert a Cairo ARGB32 surface into a GPU-resident Gdk.MemoryTexture."""
    surf.flush()
    fmt = getattr(Gdk.MemoryFormat, 'B8G8R8A8_PREMULTIPLIED', Gdk.MemoryFormat.B8G8R8A8)
    raw = GLib.Bytes.new(bytes(surf.get_data()))
    return Gdk.MemoryTexture.new(surf.get_width(), surf.get_height(), fmt, raw, surf.get_stride())


def _rect(x: float, y: float, w: float, h: float) -> Graphene.Rect:
    r = Graphene.Rect()
    r.init(float(x), float(y), float(w), float(h))
    return r


class _ParallaxStarLayer(Gtk.Widget):
    """GPU-composited parallax moving starfield (0 per-frame Cairo CPU work)."""

    TILE = 720

    def __init__(self, layers: list[tuple[Gdk.Texture, float, float, float]]) -> None:
        super().__init__()
        self._layers = layers  # (texture, vx_px_s, vy_px_s, twinkle_freq)
        self._t = 0.0
        self.set_can_target(False)
        self.set_hexpand(True)
        self.set_vexpand(True)

    def advance(self, dt: float) -> None:
        self._t += dt
        self.queue_draw()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        w = float(self.get_width())
        h = float(self.get_height())
        if w <= 0 or h <= 0:
            return
        tile = float(self.TILE)
        t = self._t
        for tex, vx, vy, tw_f in self._layers:
            ox = (t * vx) % tile
            oy = (t * vy) % tile
            if tw_f > 0.0:
                op = 0.78 + 0.22 * math.sin(t * tw_f)
                snapshot.push_opacity(op)
            x0 = -tile + ox
            while x0 < w:
                y0 = -tile + oy
                while y0 < h:
                    snapshot.append_texture(tex, _rect(x0, y0, tile, tile))
                    y0 += tile
                x0 += tile
            if tw_f > 0.0:
                snapshot.pop()


class CosmicBackdrop(Gtk.Overlay):
    """Very dark OLED deep-space backdrop with crisp parallax drifting stars."""

    def __init__(self) -> None:
        super().__init__()
        self.set_hexpand(True)
        self.set_vexpand(True)
        self._enabled = True
        self._timer_id = 0
        self._last_ts = time.monotonic()

        bg_surf = self._bake_deep_sky_surface(1600, 1000)
        self._bg_pic = Gtk.Picture.new_for_paintable(_surface_to_texture(bg_surf))
        self._bg_pic.set_can_shrink(True)
        self._bg_pic.set_keep_aspect_ratio(False)
        self._bg_pic.set_can_target(False)
        self._bg_pic.set_hexpand(True)
        self._bg_pic.set_vexpand(True)
        self.set_child(self._bg_pic)

        tile = _ParallaxStarLayer.TILE
        far_tex = self._bake_star_tile(tile, count=95, r_range=(0.65, 1.05), a_range=(0.28, 0.52), glints=0, seed=101)
        mid_tex = self._bake_star_tile(tile, count=52, r_range=(1.05, 1.55), a_range=(0.55, 0.82), glints=4, seed=202)
        near_tex = self._bake_star_tile(tile, count=18, r_range=(1.35, 1.95), a_range=(0.76, 0.96), glints=8, seed=303)

        self._star_widget = _ParallaxStarLayer([
            (far_tex, 3.2, -1.2, 0.0),
            (mid_tex, 7.0, -2.6, 0.0),
            (near_tex, 12.5, -4.4, 1.8),
        ])
        self.add_overlay(self._star_widget)
        self.set_measure_overlay(self._star_widget, False)
        self.connect('map', self._on_map)
        self.connect('unmap', self._on_unmap)
        self._start_anim()

    def _on_map(self, *_args) -> None:
        self._start_anim()

    def _on_unmap(self, *_args) -> None:
        self._stop_anim()

    def _start_anim(self) -> None:
        if self._enabled and self._timer_id == 0:
            self._last_ts = time.monotonic()
            self._timer_id = GLib.timeout_add(42, self._tick)  # ~24fps silky drift, <0.3% CPU

    def _stop_anim(self) -> None:
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _tick(self) -> bool:
        if not self._enabled:
            self._timer_id = 0
            return False
        now = time.monotonic()
        dt = min(0.1, max(0.0, now - self._last_ts))
        self._last_ts = now
        self._star_widget.advance(dt)
        return True

    def notify_scroll(self) -> None:
        pass

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._bg_pic.set_visible(self._enabled)
        self._star_widget.set_visible(self._enabled)
        if self._enabled:
            self._start_anim()
        else:
            self._stop_anim()

    def is_enabled(self) -> bool:
        return self._enabled

    @staticmethod
    def _bake_deep_sky_surface(w: int, h: int) -> cairo.ImageSurface:
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(surf)
        # True OLED pitch-black edges with a very dark abyssal space gradient center
        cr.set_source_rgb(0.0, 0.0, 0.0)
        cr.paint()

        void_glow = cairo.RadialGradient(w * 0.52, h * 0.42, 20.0, w * 0.52, h * 0.42, w * 0.62)
        void_glow.add_color_stop_rgba(0.0, 0.022, 0.032, 0.078, 1.0)
        void_glow.add_color_stop_rgba(0.45, 0.010, 0.014, 0.038, 1.0)
        void_glow.add_color_stop_rgba(1.0, 0.000, 0.000, 0.000, 1.0)
        cr.set_source(void_glow)
        cr.rectangle(0, 0, w, h)
        cr.fill()

        # Subtle cool cosmic dust band (kept extremely dark for true OLED feel)
        neb = cairo.RadialGradient(w * 0.25, h * 0.22, 10.0, w * 0.25, h * 0.22, w * 0.35)
        neb.add_color_stop_rgba(0.0, 0.020, 0.045, 0.095, 0.35)
        neb.add_color_stop_rgba(1.0, 0.000, 0.000, 0.000, 0.00)
        cr.set_source(neb)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        return surf

    @staticmethod
    def _bake_star_tile(
        size: int,
        count: int,
        r_range: tuple[float, float],
        a_range: tuple[float, float],
        glints: int,
        seed: int,
    ) -> Gdk.Texture:
        rng = random.Random(seed)
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        cr = cairo.Context(surf)
        palette = [
            (0.98, 0.99, 1.00),  # pure crisp white
            (0.84, 0.93, 1.00),  # crisp starlight blue-white
            (0.96, 0.94, 0.88),  # warm starlight ivory
            (0.75, 0.88, 1.00),  # faint ice
        ]
        for idx in range(count):
            sx = rng.uniform(8.0, size - 8.0)
            sy = rng.uniform(8.0, size - 8.0)
            rad = rng.uniform(*r_range)
            alp = rng.uniform(*a_range)
            r, g, b = rng.choice(palette)
            if idx < glints:
                # Crisp subtle 4-point starlight cross + soft core
                glow = cairo.RadialGradient(sx, sy, 0.0, sx, sy, rad * 4.0)
                glow.add_color_stop_rgba(0.0, r, g, b, alp * 0.40)
                glow.add_color_stop_rgba(1.0, r, g, b, 0.0)
                cr.set_source(glow)
                cr.arc(sx, sy, rad * 4.0, 0, math.tau)
                cr.fill()

                cr.set_source_rgba(r, g, b, alp * 0.55)
                cr.set_line_width(0.85)
                arm = rad * 4.2
                cr.move_to(sx - arm, sy)
                cr.line_to(sx + arm, sy)
                cr.move_to(sx, sy - arm)
                cr.line_to(sx, sy + arm)
                cr.stroke()
            cr.set_source_rgba(r, g, b, alp)
            cr.arc(sx, sy, rad, 0, math.tau)
            cr.fill()
        return _surface_to_texture(surf)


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
