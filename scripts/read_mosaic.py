#!/usr/bin/env python3
"""Local inverse rendering for pixelated red character tiles. No network or image writes."""

import argparse
import glob
import json
import string
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFont, ImageOps
from scipy.optimize import least_squares

# Template dimensions in units of one mosaic block, independent of screenshot size.
PITCH = 7.263
CJK_EM = 3.88
LATIN_EM = 3.83
LATIN = string.ascii_letters + string.digits + string.punctuation
HAN = (
    "".join(map(chr, range(0x4E00, 0xA000)))
    + "。，“”！？、：；（）《》【】"
    + "".join(map(chr, range(0xFF01, 0xFF5F)))
)


def spans(mask):
    return np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2)


def lattice(energy, estimate, search=True):
    """Transitions concentrate at block boundaries even after image resampling."""
    freq = (
        np.linspace(0.95, 1.05, 161) / estimate if search else np.array([1 / estimate])
    )
    loc = np.arange(1, energy.size + 1)
    mass = np.maximum(0.0, energy - np.median(energy) * 0.65)
    wave = (np.exp(2j * np.pi * freq[:, None] * loc) * mass).sum(1)
    k = np.argmax(abs(wave))
    p = 1 / freq[k]
    return p, np.angle(wave[k]) * p / (2 * np.pi), abs(wave[k]) / (mass.sum() + 1e-6)


def rows(rgb):
    red, g, blue = rgb.transpose(2, 0, 1)
    mask = (red > 203) & (blue - g > 17) & (blue - g < 98) & (g < 150)
    projection = mask.sum(1)
    out = []
    for y0, y1 in spans(projection > max(10, 0.30 * projection.max())):
        if y1 - y0 < 14:
            continue
        bands = spans(mask[y0:y1].mean(0) > 0.45)
        bands = [(a, b) for a, b in bands if b - a > (y1 - y0) * 0.47]
        if not bands:
            continue
        left, right = bands[0][0], bands[-1][1]
        mid = (left + right) / 2
        # Median width is less sensitive to merged tiles than the outer span.
        if len(bands) > 1:
            d = np.diff(np.mean(bands, axis=1))
            pitch0 = np.median(d)
        else:
            pitch0 = (right - left) * 1.21
        if not 0.85 < pitch0 / (y1 - y0) < 1.6:
            continue
        strip = g[y0:y1, max(0, left - 4) : right + 4]
        power = np.abs(np.diff(strip, axis=1)).mean(0)
        p, phase, quality = lattice(power, pitch0 / PITCH)
        if p < 3 or quality < 0.30 or not 4.6 < (y1 - y0) / p < 7.6:
            continue
        phase += max(0, left - 4)
        n = round(((right - left) / p + 1.25) / PITCH)
        if n < 1 or n > 24 or abs(n - len(bands)) > 1:
            continue
        if abs((right - left) / p - (PITCH * (n - 1) + 6)) > 1.35:
            continue
        # Only accept the repeated, aligned tile template.
        cx = phase + p * (round((mid - phase) / p - 0.5) + 0.5)
        if abs(cx - mid) > 0.25 * p:
            cx = mid
        start, end = max(0, y0 - round(1.2 * p)), min(len(g), y1 + round(1.2 * p))
        region = g[start:end, left:right]
        _, yp, qy = lattice(np.abs(np.diff(region, axis=0)).mean(1), p, False)
        if qy < 0.25:
            continue
        yp += start
        # Infer vertical extent by integrating tile coverage in the clean side margins.
        yy = np.arange(start, end) + 0.5
        profile = np.percentile(region, 9, axis=1)
        cov = np.clip(1 - profile / 255, 0, 1)
        near = np.abs(yy - (y0 + y1) / 2) < 3.55 * p
        cy = np.average(yy[near], weights=cov[near])
        out.append((cx, cy, p, yp, n, quality))
    return out


def observe(rgb, row):
    cx, cy, p, yp, n, _quality = row
    g = rgb[:, :, 1]
    # Four blocks covering the glyph. The two outer samples estimate tile background.
    y = yp + p * (np.floor((cy - yp) / p + 0.5) + np.arange(-3, 3) + 0.5)
    if y[0] < 0 or y[-1] >= len(g):
        raise ValueError("字格上下边缘被截断，请用保留边缘的截图")
    for k in range(n):
        col = k - (n - 1) / 2
        x = cx + p * (round(col * PITCH) + np.arange(-2, 3))
        if x[0] < 0 or x[-1] >= g.shape[1]:
            raise ValueError("字格左右边缘被截断")
        block = g[np.ix_(np.floor(y).astype(int), np.floor(x).astype(int))]
        bg = np.minimum(block[0], block[-1])
        bg = np.maximum(0, bg - np.percentile(bg, 10))
        obs = np.maximum(0, block[1:5] - bg)
        xb = np.arange(6) - 2.5 + round(col * PITCH) - col * PITCH
        yb = np.arange(5) - 0.5 + (y[1] - cy) / p - 1.54
        yield obs, xb, yb


@lru_cache(maxsize=8)
def font(latin, size):
    if latin:
        return ImageFont.truetype(
            "/System/Library/Fonts/Supplemental/Times New Roman.ttf", size
        )
    paths = glob.glob("/System/Library/AssetsV2/*Font*/*/AssetData/PingFang.ttc")
    paths += glob.glob("/System/Library/Fonts/PingFang.ttc")
    if not paths:
        raise OSError("找不到苹方字体 PingFang.ttc")
    for i in (3, 0, 1, 2, 4, 5, 6, 7):
        f = ImageFont.truetype(paths[0], size, index=i)
        if f.getname() == ("PingFang SC", "Regular"):
            return f
    raise OSError("缺少 PingFang SC Regular")


def glyph(f, c):
    mask, (x, y) = f.getmask2(c, mode="L", anchor="ls")
    return (
        np.asarray(mask, dtype=np.float32).reshape(mask.size[::-1]),
        x - f.getlength(c) / 2,
        y,
    )


class Index:
    """Low resolution summed-area tables for pruning, held in process memory only."""

    def __init__(self):
        self.chars = LATIN + HAN
        self.size = 40
        w = self.size + 10
        self.tables = np.zeros((len(self.chars), w, w), dtype=np.float32)
        self.em = np.full(len(self.chars), CJK_EM)
        self.em[: len(LATIN)] = LATIN_EM
        for i, c in enumerate(self.chars):
            m, x, y = glyph(font(c in LATIN, self.size), c)
            x, y = round(x + 25), y + 39
            h, b = m.shape
            if not h or x < 1 or y < 1 or x + b > w or y + h > w:
                continue
            z = self.tables[i]
            z[y : y + h, x : x + b] = m
            np.cumsum(z, axis=0, out=z)
            np.cumsum(z, axis=1, out=z)
        self.mass = self.tables[:, -1, -1] * (self.em / self.size) ** 2

    def shortlist(self, sample):
        obs, xb, yb = sample
        ids = np.flatnonzero(
            (abs(self.mass - obs.sum()) < max(220, obs.sum() * 0.25))
            | (np.arange(len(self.chars)) < len(LATIN))
        )
        s = self.size / self.em[ids, None]
        x = np.clip((xb + 0.032) * s + 24, 0, 48.99)
        y = np.clip((yb + 0.008) * s + 38, 0, 48.99)
        a, b = x.astype(int), y.astype(int)
        u, v = x - a, y - b
        result = np.zeros((len(ids), 5, 6))
        for i, wx in enumerate([1 - u, u]):
            for j, wy in enumerate([1 - v, v]):
                result += (
                    self.tables[
                        ids[:, None, None], b[:, :, None] + j, a[:, None, :] + i
                    ]
                    * wy[:, :, None]
                    * wx[:, None, :]
                )
        pred = np.diff(np.diff(result, axis=1), axis=2) / (s[:, :, None] ** 2)
        err = np.linalg.norm(pred - obs, axis=(1, 2))
        return [self.chars[ids[i]] for i in err.argsort()[:7]]


def refine(sample, c):
    obs, xb, yb = sample
    latin = c in LATIN
    m, x, y = fine_glyph(c)
    em = LATIN_EM if latin else CJK_EM

    def residual(v):
        dx, dy, size = v
        scale = 128 / size

        def weights(edges, n):
            return np.diff(np.clip(edges[:, None] - np.arange(n), 0, 1), axis=0)

        wx = weights((xb - dx) * scale - x, m.shape[1])
        wy = weights((yb - dy) * scale - y, m.shape[0])
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            pred = wy @ m @ wx.T / scale**2
        return (pred - obs).ravel()

    sol = least_squares(
        residual,
        [-0.03, 0, em],
        bounds=([-0.15, -0.14, em - 0.07], [0.08, 0.14, em + 0.07]),
        max_nfev=14,
    )
    return float(np.linalg.norm(sol.fun)), c, sol.x[1], sol.x[2] - em


def calibrate(samples, index):
    # Pixel alignment can shift across rows. Estimate one baseline from all glyphs.
    offsets = np.arange(-0.08, 0.251, 0.08)
    errors = []
    pools = [{} for _ in samples]
    for offset in offsets:
        costs = []
        for pool, (obs, x, y) in zip(pools, samples):
            adjusted = obs, x, y + offset
            choices = index.shortlist(adjusted)
            for c in choices[:4]:
                pool[c] = None
            costs.append(min(rough(adjusted, c) for c in choices[:3]))
        errors.append(np.mean(np.minimum(costs, 55)))
    best = offsets[np.argmin(errors)]
    for pool, (obs, x, y) in zip(pools, samples):
        adjusted = obs, x, y + best
        yield adjusted, sorted(pool, key=lambda c: rough(adjusted, c))[:12]


@lru_cache(maxsize=1024)
def fine_glyph(c):
    return glyph(font(c in LATIN, 128), c)


def rough(sample, c):
    obs, xb, yb = sample
    m, x, y = fine_glyph(c)
    scale = 128 / (LATIN_EM if c in LATIN else CJK_EM)

    def weights(edges, n):
        return np.diff(np.clip(edges[:, None] - np.arange(n), 0, 1), axis=0)

    wx = weights((xb + 0.032) * scale - x, m.shape[1])
    wy = weights(yb * scale - y, m.shape[0])
    return np.linalg.norm(
        np.einsum("ij,kj->ik", np.einsum("ij,jk->ik", wy, m), wx) / scale**2 - obs
    )


def decode(path, index, compare=None):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")
        rgb = np.array(im, dtype=np.float32)
        rgb = 255 - (255 - rgb[:, :, :3]) * (rgb[:, :, 3:] / 255)
    layout = rows(rgb)
    if not layout:
        raise ValueError("未识别出规则的红包马赛克字格，请检查原图和版式")
    results = []
    lengths = [r[4] for r in layout]
    if compare and len(compare) != sum(lengths):
        raise ValueError("待比对文本长度与检测到的字格数不符")
    if not index:
        index.append(Index())
    for row in layout:
        fitted = [
            (sample, sorted(refine(sample, c) for c in chars))
            for sample, chars in calibrate(list(observe(rgb, row)), index[0])
        ]
        # Shared typography: independently fitted glyphs should agree on the
        # vertical baseline and size. Avoid rewarding implausible shifts.
        dy, ds = np.median([r[0][2:] for _, r in fitted], axis=0)

        def score(candidate, dy=dy, ds=ds):
            e, c, y, s = candidate
            return round(
                float(np.linalg.norm([e, 180 * (y - dy), 70 * (s - ds)])), 2
            ), c

        for sample, options in fitted:
            pos = len(results) + 1
            ranked = sorted(score(candidate) for candidate in options)
            e, c = ranked[0]
            weak = e > 29 or ranked[1][0] - e < 8 or sample[0].sum() < 80
            item = {
                "position": pos,
                "char": c if e < 50 and sample[0].sum() >= 80 else "□",
                "uncertain": bool(weak),
                "candidates": [{"char": v, "error": u} for u, v in ranked[:4]],
            }
            if compare:
                q = compare[pos - 1]
                item["comparison"] = (
                    {"char": q, "error": score(refine(sample, q))[0]}
                    if q in LATIN + HAN
                    else None
                )
            results.append(item)
    if sum(i["char"] == "□" for i in results) > 0.3 * len(results):
        raise ValueError("过多字格与模板不匹配，无法可靠识别")
    return {
        "file": str(path),
        "rows": lengths,
        "text": "".join(i["char"] for i in results),
        "cells": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--json", action="store_true", help="输出每格候选及残差")
    parser.add_argument("--compare", help="逐字复核等长候选，不改变独立识别的排序")
    args = parser.parse_args()
    if args.compare and len(args.images) != 1:
        parser.error("--compare 只接受一张图")
    index, results = [], []
    for path in args.images:
        try:
            result = decode(path, index, args.compare)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            result = {"file": str(path), "error": str(exc)}
        results.append(result)
        if not args.json:
            print(path.name, result.get("text", result.get("error")))
            for i in result.get("cells", []):
                if i["uncertain"] or args.compare:
                    print(i["position"], i["candidates"][:3], i.get("comparison", ""))
    if args.json:
        print(json.dumps(results, ensure_ascii=False))
    return int(any("error" in r for r in results))


if __name__ == "__main__":
    sys.exit(main())
