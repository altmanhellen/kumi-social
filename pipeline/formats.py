"""New Kumi formats (2026-12-05): carousel (gallery) slides 1080x1350 and reel frames 1080x1920.

Usage:
  python3 pipeline/formats.py carousel weeks/<w>/<slug>.json   -> <slug>-01.svg … next to the json
  python3 pipeline/formats.py reel     weeks/<w>/<slug>.json   -> <slug>-f1.svg … (1080x1920 frames)
Then PNG: node pipeline/svg2png.js <dir> [names] (pass HEIGHT=1920 for reel frames),
and for a reel: python3 pipeline/formats.py video weeks/<w>/<slug>.json -> <slug>.mp4 (ffmpeg crossfades).

Same visual language as svgcards.py (Rubik + Caveat Bold, cream cards, ink outlines, Kumi logo pill).
"""
import json, pathlib, subprocess, sys
import svgcards as S
from svgcards import T, hand, card, strike, logo, tag, lines, esc, INK, CREAM, RED, GREEN, MUTED, YELLOW


def wrap(body, w, h, slug, text):
    css = S.font_css(text + 'Kumi→✓✗')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<title>{esc(slug)}</title><style>{css}</style>{body}</svg>')


def counter(i, n, w=1080):
    return tag(f'{i}/{n}', w - 210, 62, 150, fill=CREAM, rot=0)


# ---------- carousel ----------
def slide_cover(c, n):
    s = S.lattice(c['bg'], c['line']) + logo() + counter(1, n)
    s += card(90, 300, 900, 760, rot=-2)
    s += f'<g transform="rotate(-2 540 680)">'
    # Elena 5.12: no subtitle; note + title centred vertically in the card
    n = len(c['cover_title']); top = 700 - (90 + 130 * n) // 2
    s += hand(150, top + 40, c['cover_note'], 66)
    s += lines(150, top + 40 + 130, c['cover_title'], 120, 130)
    if c.get('cover_sub'): s += T(150, top + 40 + 130 * (n + 1), c['cover_sub'], 46, wt=400, fill=MUTED)
    s += '</g>'
    s += hand(990, 1240, 'листайте →', 72, fill=INK, anchor='end')
    return s


def slide_item(c, it, i, n):
    bg = it.get('bg', c['bg_items'][(i - 2) % len(c['bg_items'])])
    s = f'<rect width="1080" height="1350" fill="{bg}"/>' + logo() + counter(i, n)
    s += hand(80, 300, it['note'], 60)
    s += T(70, 440, it['en'], it.get('size', 130))
    s += T(80, 530, it['ru'], 50, wt=400, fill=MUTED)
    if it.get('wrong'):
        s += T(80, 640, it['wrong'], 54, fill=RED) + strike(80, 623, it.get('wrong_w', 380), sw=7)
    s += card(70, 760, 940, 440, rot=-1.5)
    s += '<g transform="rotate(-1.5 540 980)">'
    s += lines(130, 870, it['ex'], 56, 70)
    s += lines(130, 870 + 70 * len(it['ex']) + 40, it['ex_ru'], 40, 52, wt=400, fill=MUTED) + '</g>'
    return s


def slide_final(c, n):
    s = S.dots(c['bg_final'], c['dot_final'], seed=11) + logo() + counter(n, n)
    s += card(90, 280, 900, 820, rot=2)
    s += '<g transform="rotate(2 540 690)">' + hand(150, 400, c['final_note'], 64)
    y = 495
    for en, ru in c['final_rows']:
        s += T(150, y, en, 64) + T(150, y + 56, ru, 38, wt=400, fill=MUTED); y += 120
    s += '</g>'
    s += f'<g transform="rotate(-4 540 1220)"><rect x="200" y="1160" width="680" height="120" rx="60" fill="{YELLOW}" stroke="{INK}" stroke-width="7"/>'
    s += T(540, 1238, c['final_cta'], 50, anchor='middle') + '</g>'
    return s


def carousel(spec, out):
    c = spec['card']; items = c['items']; n = len(items) + 2
    slides = [slide_cover(c, n)] + [slide_item(c, it, i + 2, n) for i, it in enumerate(items)] + [slide_final(c, n)]
    text = json.dumps(c, ensure_ascii=False)
    names = []
    for k, body in enumerate(slides, 1):
        name = f"{spec['slug']}-{k:02d}"; names.append(name)
        (out / f'{name}.svg').write_text(wrap(body, 1080, 1350, name, text)); print('svg', name)
    return names


# ---------- reel (vertical frames) ----------
def reel_frames(spec, out):
    c = spec['card']; W, H = 1080, 1920
    S.W, S.H = W, H
    bg = S.lattice(c['bg'], c['line']).replace('1370', '1940')
    text = json.dumps(c, ensure_ascii=False)
    f = []
    # 1 hook
    s = bg + logo(56, 120) + card(80, 620, 920, 620, rot=-2)
    s += '<g transform="rotate(-2 540 930)">' + hand(140, 760, c['hook_note'], 70) + lines(140, 900, c['hook'], 110, 120) + '</g>'
    f.append(s)
    # 2 wrong
    s = bg + logo(56, 120) + card(80, 620, 920, 620, rot=-2)
    s += '<g transform="rotate(-2 540 930)">' + hand(140, 760, c['wrong_note'], 70)
    s += T(140, 950, c['wrong'] + '?', c.get('wrong_size', 112))  # Elena 5.12: no strike here, a question mark
    s += (T(140, 1100, c['wrong_why'], 48, wt=400, fill=MUTED) if c.get('wrong_why') else '') + '</g>'
    f.append(s)
    # 3 right (Elena 5.12): right phrase big in green Caveat, the calque below at frame-2 size, red and struck
    s = bg + logo(56, 120) + card(80, 620, 920, 620, rot=-2)
    s += '<g transform="rotate(-2 540 930)">' + hand(140, 840, c['right'], c.get('right_size', 172), fill=GREEN)
    s += T(140, 1000, c['wrong'], c.get('wrong_size', 112), fill=RED) + strike(140, 1000 - int(c.get('wrong_size', 112) * .34), c['wrong_w_strike'], sw=11)
    s += T(140, 1110, c['right_ru'], 56, wt=400, fill=MUTED) + '</g>'
    f.append(s)
    # 4 example
    s = bg + logo(56, 120) + card(80, 560, 920, 760, rot=1.5)
    s += '<g transform="rotate(1.5 540 940)">' + hand(140, 690, 'пример', 70)
    s += lines(140, 820, c['ex'], 58, 76) + lines(140, 820 + 76 * len(c['ex']) + 40, c['ex_ru'], 46, 60, wt=400, fill=MUTED) + '</g>'
    f.append(s)
    # 5 outro
    s = S.dots(c['bg_out'], c['dot_out'], seed=4).replace(f'height="1350"', 'height="1920"')
    if c.get('outro_xmas'):
        # Elena 16.12 (Figma edits): white text, Caveat 100, Christmas tree + colourful garland
        deco = json.load(open(pathlib.Path(__file__).with_name('xmas_deco.json')))
        s += f'<g>{deco["garland"]}</g>'
        s += f'<g transform="translate(270 380) scale(2)">{logo(0, 0)}</g>'
        s += hand(540, 800, c['outro_note'], 100, fill='#FFFFFF', anchor='middle')
        s += T(540, 910, c['outro'], 56, fill='#FFFFFF', anchor='middle')
        s += f'<g transform="translate(240 960)">{deco["tree"]}</g>'
    else:
        s += f'<g transform="translate(270 640) scale(2)">{logo(0, 0)}</g>'
        s += hand(540, 1040, c['outro_note'], 80, fill=INK, anchor='middle')
        s += T(540, 1160, c['outro'], 56, anchor='middle')
    f.append(s)
    names = []
    for k, body in enumerate(f, 1):
        name = f"{spec['slug']}-f{k}"; names.append(name)
        (out / f'{name}.svg').write_text(wrap(body, W, H, name, text)); print('svg', name)
    return names


def video(spec, out):
    """Crossfade the PNG frames into an MP4 (1080x1920, 30 fps, silent AAC track so IG accepts it)."""
    durs = spec['card']['durations']; xf = 0.4
    names = [f"{spec['slug']}-f{k}" for k in range(1, len(durs) + 1)]
    args = ['ffmpeg', '-y']
    for n, d in zip(names, durs):
        args += ['-loop', '1', '-t', str(d + xf), '-i', str(out / f'{n}.png')]
    args += ['-f', 'lavfi', '-t', str(sum(durs) + xf), '-i', 'anullsrc=r=44100:cl=stereo']
    fl = []; prev = '0:v'; length = durs[0] + xf
    for k in range(1, len(names)):
        off = length - xf
        fl.append(f'[{prev}][{k}:v]xfade=transition=fade:duration={xf}:offset={off:.2f}[v{k}]')
        length = off + durs[k] + xf; prev = f'v{k}'
    fl.append(f'[{prev}]format=yuv420p[vout]')
    args += ['-filter_complex', ';'.join(fl), '-map', '[vout]', '-map', f'{len(names)}:a',
             '-r', '30', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-c:a', 'aac', '-shortest',
             '-movflags', '+faststart', str(out / f"{spec['slug']}.mp4")]
    subprocess.run(args, check=True, capture_output=True)
    print('mp4', spec['slug'])


if __name__ == '__main__':
    mode, path = sys.argv[1], pathlib.Path(sys.argv[2])
    spec = json.load(open(path)); out = path.parent
    {'carousel': carousel, 'reel': reel_frames, 'video': video}[mode](spec, out)
