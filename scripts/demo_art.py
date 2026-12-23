"""Draws the pixel art of the demo's made-up game: a lighthouse on an island, at several hours. No image comes from anywhere else."""
import math
import random
import struct
import zlib

W, H, SEA = 480, 300, 186
TOWER, BASE, TOP = 322, 168, 62  # the lighthouse: middle, foot and gallery


def png(path, px):
    raw = b"".join(b"\0" + bytes(v for c in row for v in c) for row in px)
    part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", len(px[0]), len(px), 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw, 9)) + part(b"IEND", b""))


rgb = lambda h: tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
mix = lambda a, b, k: tuple(round(x + (y - x) * k) for x, y in zip(a, b))
SCENES = {  # sky from top to horizon, sea, light on the land (0 dark, 1 full), lamp on, rain
    "night": (("0b1238", "1d2a66", "4a4a94"), ("16305e", "0d1f45"), .42, True, False),
    "day": (("3aa0e0", "78c8f0", "c9efff"), ("2a8fc4", "1a6ba0"), 1, False, False),
    "sunset": (("4a2a6e", "d9587a", "ffb45e"), ("7a4a86", "3a2c62"), .72, True, False),
    "storm": (("20283a", "3b475c", "66758a"), ("33485c", "1c2c3e"), .5, True, True),
}


def scene(name, seed=4):
    sky, sea, light, lamp, rain = SCENES[name]
    sky, sea, r = [rgb(c) for c in sky], [rgb(c) for c in sea], random.Random(seed)
    px = [[(0, 0, 0)] * W for _ in range(H)]
    tone = lambda h: mix(rgb("0c1030"), rgb(h), light)

    def put(x, y, c, k=1):
        x, y = int(x), int(y)
        if 0 <= x < W and 0 <= y < H:
            px[y][x] = c if k == 1 else mix(px[y][x], c, k)

    def box(x, y, w, h, c):
        for j in range(int(h)):
            for i in range(int(w)):
                put(x + i, y + j, c)

    for y in range(H):  # bands with a dithered edge
        for x in range(W):
            if y < SEA:
                t = min(1.999, 2 * y / SEA + ((x + y) % 2) * .05)
                px[y][x] = mix(sky[int(t)], sky[int(t) + 1], int((t % 1) * 6) / 6)
            else:
                t = min(1, (y - SEA) / (H - SEA) + ((x + y) % 2) * .06)
                px[y][x] = mix(*sea, int(t * 5) / 5)
    if name == "night":
        for _ in range(130):
            put(r.randrange(W), r.randrange(SEA - 30), (255, 250, 220), r.choice([.35, .6, 1]))
    disc = {"night": (92, 52, 17, "f6edc8"), "day": (92, 50, 19, "fff3b0"), "sunset": (150, 164, 30, "ffe08a")}.get(name)
    if disc:
        cx, cy, q, c = disc
        for y in range(cy - q, min(cy + q + 1, SEA)):
            for x in range(cx - q, cx + q + 1):
                if (x - cx) ** 2 + (y - cy) ** 2 <= q * q:
                    put(x, y, rgb(c))
        for y in range(SEA + 2, H, 3):  # its trail on the water
            k = 5 + (y - SEA) * .22
            box(cx - k * r.uniform(.4, 1), y, k * 1.4, 1, mix(rgb(c), sea[0], .35))
    for _ in range(9 if name != "storm" else 26):  # clouds
        x, y, w = r.randrange(-20, W), r.randrange(14, SEA - 60), r.randrange(24, 70)
        c = mix(sky[2], (255, 255, 255) if name in ("day", "sunset") else sky[1], .55)
        for i in range(4):
            box(x + i * w / 7, y - i * 3, w - i * w / 3.5, 4, c)
    for y in range(SEA + 3, H, 5):  # waves
        for _ in range(16):
            box(r.randrange(W), y + r.randrange(3), r.randrange(4, 15), 1, mix(sea[0], (255, 255, 255), .3))
    if lamp:  # two beams
        for x in range(W):
            d = abs(x - TOWER)
            for y in range(H):
                if d > 9 and abs(y - (TOP - 9) + (x - TOWER) * .16) < 3 + d * .11:
                    put(x, y, (255, 233, 160), max(.05, .42 - d / 900) if (x + y) % 2 else max(.03, .3 - d / 900))
    for x in range(196, 446):  # the island: grass, earth and rocks
        d = (x - 321) / 125
        top = SEA - 24 * max(0, 1 - d * d) ** .6 - 2 * math.sin(x / 7)
        deep = SEA + 15 * max(0, 1 - d * d) ** .5 + 2 * math.sin(x / 3)
        for y in range(int(top), int(deep)):
            k = y - top
            put(x, y, tone("9be070" if k < 2 else "5cb85a" if k < 7 + (x * 7 % 5) else "b98a5a" if y < SEA - 1 else "8a6a5c" if (x // 5 + y // 4) % 3 else "6d5450"))
        put(x, deep, (225, 245, 255), .8)
        put(x + 1, deep + 1, (225, 245, 255), .4)
    for x in range(228, 420, 15):  # bushes and pines
        if abs(x - TOWER) > 26 and not 246 < x < 286:
            y = SEA - 22 * max(0, 1 - ((x - 321) / 125) ** 2) ** .6
            for i in range(13):
                box(x - i / 2.6, y - 15 + i, i / 1.3 + 1, 1, tone("2f8a5a" if i % 4 else "49a86a"))
            box(x, y - 2, 2, 5, tone("6b4a3a"))
    box(250, 151, 32, 18, tone("f4e4c8"))  # the keeper's house
    for i in range(12):
        box(246 + i, 151 - i, 40 - 2 * i, 1, tone("d8584a" if i % 3 else "b8403c"))
    window = rgb("ffd76a") if lamp else tone("5aa0c8")
    box(256, 156, 6, 6, window)
    box(270, 156, 6, 13, tone("7a4a3a"))
    for y in range(TOP, BASE + 2):  # the tower, striped and lit from one side
        k = (y - TOP) / (BASE - TOP)
        w = 9 + 6 * k
        for x in range(int(TOWER - w), int(TOWER + w) + 1):
            c = "f7f1e4" if int((y - TOP) / 18) % 2 else "e2503f"
            put(x, y, mix(tone(c), rgb("0c1030"), .28 if x > TOWER + w * .35 else 0))
    for y in (88, 122):
        box(TOWER - 2, y, 4, 7, window)
    box(TOWER - 14, TOP - 3, 28, 3, tone("3a3550"))
    box(TOWER - 7, TOP - 16, 14, 13, rgb("fff0a8") if lamp else tone("a8dcf0"))
    for x in (-7, 0, 6):
        box(TOWER + x, TOP - 16, 1, 13, tone("3a3550"))
    for i in range(7):
        box(TOWER - 10 + i * 1.4, TOP - 17 - i, 20 - i * 2.8, 1, tone("e2503f"))
    box(118, SEA + 32, 34, 5, tone("e2503f"))  # the boat
    box(121, SEA + 37, 28, 3, tone("8a2f34"))
    box(128, SEA + 24, 13, 8, tone("f7f1e4"))
    box(130, SEA + 26, 4, 3, window)
    box(114, SEA + 40, 42, 1, (225, 245, 255))
    if rain:
        for _ in range(700):
            x, y = r.randrange(W), r.randrange(H)
            for i in range(5):
                put(x - i // 2, y + i, (200, 220, 240), .4)
    return px


def crop(px, x, y, w, h):
    return [row[x:x + w] for row in px[y:y + h]]
