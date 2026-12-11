"""Assemble the manuscript figures from the panels saved by the notebooks.

usage: python compose_figures.py PANEL_DIR OUT_DIR [--dpi 600] [--only figure1 supp_figure3 ...]

Needs <name>.png (and .svg, if there is one) for every panel in PANEL_DIR, plus fig1ab.png for Fig. 1A/B.
Writes one PNG and one SVG per figure to OUT_DIR, plus the upload files: Fig1.tif ... for the main figures and
S1_Fig.pdf ... for the supporting figures, with their captions from supp_captions.txt (next to this script).
"""
import argparse
import base64
import io
import re
from pathlib import Path
from lxml import etree
from PIL import Image

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('panels', type=Path, help='folder with the panel PNG and SVG files')
ap.add_argument('out', type=Path, help='folder for the assembled figures')
ap.add_argument('--dpi', type=int, default=600)
ap.add_argument('--only', nargs='+', metavar='FIGURE', help='build only these, e.g. figure3 supp_figure1')
args = ap.parse_args()
PANELS, OUT, DPI = args.panels, args.out, args.dpi
OUT.mkdir(parents=True, exist_ok=True)
TEXT_W = 6.27                      # inches, A4 with 1-inch margins
# captions of the supporting figures, one per line, starting with "S1 Fig"; missing file: PDFs without caption
_cap = Path(__file__).with_name('supp_captions.txt')
CAPTIONS = {' '.join(re.sub(r'<[^>]+>', '', l).split()[:2]): l.strip()
            for l in (_cap.read_text().splitlines() if _cap.exists() else []) if l.strip()}
GAP = 0.12                         # inches between panels
SVG_NS, XLINK_NS = 'http://www.w3.org/2000/svg', 'http://www.w3.org/1999/xlink'
Image.MAX_IMAGE_PIXELS = None


class Missing(Exception):
    """A panel file is not in PANEL_DIR."""


# ---------------------------------------------------------------- layout (sizes in inches)
class Panel:
    def __init__(self, name, image=None, dpi=None):
        """Panel from PANEL_DIR/<name>.png (+ .svg if there), or from an image passed in."""
        self.name, self.svg = name, None
        if image is None:
            png = PANELS / f'{name}.png'
            if not png.exists():
                raise Missing(name)
            image = Image.open(png)
            dpi = image.info.get('dpi', (DPI, DPI))[0]
            svg = PANELS / f'{name}.svg'
            self.svg = svg if svg.exists() else None
        rgba = image.convert('RGBA')
        bg = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
        bg.alpha_composite(rgba)
        self.image, self.dpi = bg.convert('RGB'), float(dpi)
        self.w, self.h = self.image.width / self.dpi, self.image.height / self.dpi

    def place(self, x, y, f):
        return [(self, x, y, f)]


class Row:
    def __init__(self, *items, gap=GAP, width=TEXT_W):
        """Side by side, top-aligned; shrunk to the text width if too wide."""
        self.items, self.gap = items, gap
        raw = sum(i.w for i in items) + gap * (len(items) - 1)
        self.f = min(1.0, width / raw)
        if self.f < 1:
            print(f'  row scaled to {100 * self.f:.0f}%')
        self.w, self.h = raw * self.f, max(i.h for i in items) * self.f

    def place(self, x, y, f):
        out, f = [], f * self.f
        for i in self.items:
            out += i.place(x, y, f)
            x += (i.w + self.gap) * f
        return out


class Stack:
    def __init__(self, *items, gap=GAP):
        """Stacked vertically, left-aligned."""
        self.items, self.gap = items, gap
        self.w = max(i.w for i in items)
        self.h = sum(i.h for i in items) + gap * (len(items) - 1)

    def place(self, x, y, f):
        out = []
        for i in self.items:
            out += i.place(x, y, f)
            y += (i.h + self.gap) * f
        return out


class Centred:
    def __init__(self, item, width):
        """Centre an item within a given width."""
        self.item, self.w, self.h = item, max(width, item.w), item.h

    def place(self, x, y, f):
        return self.item.place(x + (self.w - self.item.w) / 2 * f, y, f)


class Scaled:
    def __init__(self, item, width):
        """Scale an item to a given width (text scales with it)."""
        self.item, self.f = item, width / item.w
        self.w, self.h = width, item.h * self.f
        if abs(self.f - 1) > 0.05:
            print(f'  {getattr(item, "name", "item")} scaled to {100 * self.f:.0f}%')

    def place(self, x, y, f):
        return self.item.place(x, y, f * self.f)


# ---------------------------------------------------------------- output
def upload_path(name):
    """Journal file names: Fig1.tif for main figures, S1_Fig.pdf for supporting figures."""
    return OUT / (f'Fig{name[6:]}.tif' if name.startswith('figure') else f'S{name[11:]}_Fig.pdf')


def caption_pdf(im, path, caption, margin=0.5, size=9, leading=12.5):
    """One-page PDF: the figure, with its caption below. <b> and <i> in the caption set bold and italic."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Liberation Sans', 'DejaVu Sans'],
                         'pdf.fonttype': 42})
    w, h = im.width / DPI, im.height / DPI
    W = max(w, TEXT_W) + 2 * margin
    fig = plt.figure(figsize=(W, 1))
    rend = fig.canvas.get_renderer()
    words, bold, italic = [[]], False, False               # a word is a list of (text, bold, italic) pieces
    for tok in re.split(r'(</?[bi]>| )', caption):
        if tok == ' ':
            words.append([])
        elif tok in ('<b>', '</b>'):
            bold = tok == '<b>'
        elif tok in ('<i>', '</i>'):
            italic = tok == '<i>'
        elif tok:
            t = fig.text(0, 0, tok, fontsize=size, fontweight='bold' if bold else 'normal',
                         fontstyle='italic' if italic else 'normal')
            words[-1].append((t, t.get_window_extent(rend).width / fig.dpi))
    space = size * 0.28 / 72
    lines, x = 1, 0
    for word in filter(None, words):                       # greedy wrap; positions in inches from the top left
        ww = sum(tw for _, tw in word)
        if x and x + ww > W - 2 * margin:
            lines, x = lines + 1, 0
        for t, tw in word:
            t.set_position((margin + x, lines))            # y: line number for now
            x += tw
        x += space
    H = margin + h + 0.25 + lines * leading / 72 + margin
    fig.set_size_inches(W, H)
    for word in filter(None, words):
        for t, _ in word:
            tx, line = t.get_position()
            t.set_position((tx / W, 1 - (margin + h + 0.25 + line * leading / 72) / H))
    ax = fig.add_axes([margin / W, 1 - (margin + h) / H, w / W, h / H])
    ax.imshow(im, interpolation='none', aspect='auto')
    ax.axis('off')
    fig.savefig(path)
    plt.close(fig)


def write_png(layout, name):
    W, H = round(layout.w * DPI), round(layout.h * DPI)
    can = Image.new('RGB', (W, H), 'white')
    for p, x, y, f in layout.place(0, 0, 1):
        w, h = round(p.w * f * DPI), round(p.h * f * DPI)
        im = p.image if (w, h) == p.image.size else p.image.resize((w, h), Image.LANCZOS)
        can.paste(im, (round(x * DPI), round(y * DPI)))
    can.save(OUT / f'{name}.png', dpi=(DPI, DPI), optimize=True)
    up = upload_path(name)
    if name.startswith('figure'):   # main figures: flattened RGB TIFF with LZW
        can.save(up, compression='tiff_lzw', dpi=(DPI, DPI))
        if up.stat().st_size > 10e6 or layout.w > 7.5 or layout.h > 8.75:
            print(f'  {up.name}: over the journal limits (10 MB, 7.5 x 8.75 in): {up.stat().st_size / 1e6:.1f} MB')
    else:                           # supporting figures: PDF with the caption
        caption_pdf(can, up, CAPTIONS.get(up.stem.replace('_', ' '), ''))
    return W, H


def _length_pt(v):
    m = re.fullmatch(r'\s*([\d.]+)\s*(pt|px|in|mm|cm)?\s*', v or '')
    if not m:
        return None
    return float(m.group(1)) * {'pt': 1, None: 1, 'px': 0.75, 'in': 72, 'mm': 72 / 25.4, 'cm': 72 / 2.54}[m.group(2)]


def nested_svg(path, prefix, x, y, w, h):
    """Load a panel SVG as a nested <svg> at x, y, size w x h (pt). Ids get a prefix so panels don't clash."""
    root = etree.parse(str(path), etree.XMLParser(huge_tree=True, remove_comments=True)).getroot()
    ids = {e.get('id') for e in root.iter() if isinstance(e.tag, str) and e.get('id')}
    ref = lambda m: f'url(#{prefix}{m.group(1)})' if m.group(1) in ids else m.group(0)
    for e in root.iter():
        if not isinstance(e.tag, str):
            continue
        for k, v in list(e.attrib.items()):
            if k == 'id':
                e.set(k, prefix + v)
            elif k in (f'{{{XLINK_NS}}}href', 'href') and v.startswith('#') and v[1:] in ids:
                e.set(k, f'#{prefix}{v[1:]}')
            elif 'url(#' in v:
                e.set(k, re.sub(r'url\(#([^)]+)\)', ref, v))
        if etree.QName(e).localname == 'style' and e.text and 'url(#' in e.text:
            e.text = re.sub(r'url\(#([^)]+)\)', ref, e.text)
    if root.get('viewBox') is None:
        root.set('viewBox', f"0 0 {_length_pt(root.get('width'))} {_length_pt(root.get('height'))}")
    for k, v in dict(x=x, y=y, width=w, height=h).items():
        root.set(k, f'{v:.3f}')
    root.set('preserveAspectRatio', 'xMinYMin meet')
    root.attrib.pop('version', None)
    return root


def embedded_png(p, x, y, w, h):
    buf = io.BytesIO()
    p.image.save(buf, format='PNG', optimize=True)
    e = etree.Element(f'{{{SVG_NS}}}image', x=f'{x:.3f}', y=f'{y:.3f}', width=f'{w:.3f}', height=f'{h:.3f}',
                      preserveAspectRatio='none')
    e.set(f'{{{XLINK_NS}}}href', 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode())
    return e


def write_svg(layout, name):
    W, H = layout.w * 72, layout.h * 72
    top = etree.Element(f'{{{SVG_NS}}}svg', nsmap={None: SVG_NS, 'xlink': XLINK_NS}, version='1.1',
                        width=f'{W:.3f}pt', height=f'{H:.3f}pt', viewBox=f'0 0 {W:.3f} {H:.3f}')
    etree.SubElement(top, f'{{{SVG_NS}}}rect', width='100%', height='100%', fill='white')
    raster = []
    for k, (p, x, y, f) in enumerate(layout.place(0, 0, 1)):
        args = (x * 72, y * 72, p.w * f * 72, p.h * f * 72)
        if p.svg is not None:
            top.append(nested_svg(p.svg, f'p{k}_', *args))
        else:
            top.append(embedded_png(p, *args))
            raster.append(p.name)
    etree.ElementTree(top).write(str(OUT / f'{name}.svg'), xml_declaration=True, encoding='UTF-8')
    return raster


def save(name, build, note=''):
    try:
        layout = build()
    except Missing as e:
        old = [f for f in (OUT / f'{name}.png', OUT / f'{name}.svg', upload_path(name)) if f.exists()]
        for f in old:                                      # don't leave an old version lying around
            f.unlink()
        print(f'{name}: skipped, panel {e} not in {PANELS}{note}' + ('; old file removed' if old else ''))
        return
    W, H = write_png(layout, name)
    raster = write_svg(layout, name)
    print(f'{name}: {layout.w:.2f} x {layout.h:.2f} in ({W} x {H} px){note}'
          + (f'; embedded as PNG in the SVG: {", ".join(raster)}' if raster else ''))


# ---------------------------------------------------------------- main figures
P = Panel


def figure1_ab():
    """fig1ab.png, always placed 3.5 in wide."""
    p = Panel('fig1ab')
    return Panel('fig1ab', image=p.image, dpi=p.image.width / 3.5)


def figure1():
    top = Row(figure1_ab(), Stack(Panel('fig1c_barcodes_artefacts'), Panel('fig1d_fragments')))
    bottom = Row(Panel('fig1e_bins_covered'), Panel('fig1f_bins_vs_fragments'))
    return Stack(top, bottom, Centred(Panel('fig1_legend_libraries'), bottom.w))   # legend centred under E and F


def figure3():
    return Stack(Row(P('fig3a_tpr_vs_fragments'), P('fig3b_distance_simulated_predicted')),
                 P('fig3c_classification_vs_telomere_distance'))


def figure5():
    """Scale B to the width of A so their edges line up."""
    a = P('fig5a_zin9_landscapes')
    return Stack(a, Scaled(P('fig5b_zin9_dotplot'), a.w))


MAIN = {
    'figure1': figure1,
    'figure2': lambda: Stack(Row(P('fig2a_crossovers_per_library'), P('fig2b_takara_genotypes')),
                             P('fig2c_takara_landscapes'), P('fig2d_landscapes_wt')),
    'figure3': figure3,
    'figure4': lambda: P('fig4_natural_variation'),
    'figure5': figure5,
}

# ---------------------------------------------------------------- supplementary figures, numbered by position
SUPPLEMENTARY = [
    ('coverage and artefact filtering',
     lambda: Stack(P('fig_supp1ab_vs_fragments'), P('fig_supp1cf_threshold_sweep'))),
    ('CellSelect vs coelsch, Takara scWGA',
     lambda: Stack(P('fig_supp2a_takara_states'), *[P(f'fig_supp2b_{k}') for k in
                   ['good_artefact', 'good_highquality', 'nocells_highquality', 'nocells_artefact']])),
    ('landscapes per modality',
     lambda: Stack(*[P(f'fig_supp3_landscapes_{m}') for m in ['10x_scATAC', '10x_scRNA', 'BD_scRNA', 'Takara_scWGA']])),
    ('reproducibility between libraries and modalities',
     lambda: Stack(P('fig_supp4a_replicate_scatter'), P('fig_supp4b_modality_scatter'))),
    ('sperm and vegetative nuclei', lambda: P('fig_supp5_cell_type')),
    ('simulations at fixed depth', lambda: P('fig_supp6_depth_curves')),
    ('robustness to settings, simulated doublets',
     lambda: Stack(P('fig_supp7a_parameter_robustness'), P('fig_supp7b_artefact_detection'))),
    ('diversity panel: nuclei per F1 and simulated detection', lambda: P('fig_supp8_diversity')),
    ('N13 hybrids', lambda: P('fig_supp9_n13_landscapes')),
]

if __name__ == '__main__':
    jobs = [(k, b, '') for k, b in MAIN.items()]
    jobs += [(f'supp_figure{n}', b, f' [{what}]') for n, (what, b) in enumerate(SUPPLEMENTARY, 1)]
    for name, build, note in jobs:
        if not args.only or name in args.only:
            save(name, build, note)