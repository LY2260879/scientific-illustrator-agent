"""Original decorative Pen Mode fixture. Coordinates are design choices, not data."""
import argparse
import json
from math import cos, pi, sin
from pathlib import Path


GOLD = ['#B76026', '#FFD071', '#FFF4BA', '#E79C3D', '#FFF0A1']
PINE = ['#27AA90', '#076863', '#053745']
CREAM = '#FFF3C6'


def gradient(colors, **geometry):
    return dict(stops=[dict(offset=100*i/(len(colors)-1), color=c)
                       for i, c in enumerate(colors)], **geometry)


def build_tree():
    items = []
    scene = dict(width=800, height=1000, items=items)

    def add(name, kind, fill=None, stroke=None, pen_width=1, **kwargs):
        item = dict(id=group+'_'+name, kind=kind, layer=layer, group=group, **kwargs)
        if fill:
            item['fill'] = fill
        if stroke:
            item.update(stroke=stroke, stroke_width=pen_width)
        items.append(item)
        return item

    def path(name, nodes, fill=None, stroke=None, width=1, closed=True):
        # A six-coordinate node specifies the incoming cubic from the prior node.
        points, handles = [], []
        for node in nodes:
            if len(node) == 6:
                handles[-1]['right'] = node[:2]
            handles.append(dict(left=node[2:4]) if len(node) == 6 else {})
            points.append(node[-2:])
        item = add(name, 'path', fill, stroke, width, points=points, closed=closed)
        if any(handles):
            item['handles'] = handles
        return item

    def wash(item, colors, angle=0):
        item['gradient'] = gradient(colors, start=[0, 0], end=[100*cos(angle), 100*sin(angle)])

    def dot(name, x, y, r, fill, stroke=None, width=1):
        return add(name, 'ellipse', fill, stroke, width, x=x-r, y=y-r, width=2*r, height=2*r)

    def spark(name, x, y, r, color):
        path(name, [(x, y-r), (x+.14*r, y-.17*r), (x+.7*r, y), (x+.14*r, y+.17*r),
                    (x, y+r), (x-.14*r, y+.17*r), (x-.7*r, y), (x-.14*r, y-.17*r)], color)

    layer, group = '01  Midnight', 'Sky'
    wash(add('velvet', 'rect', '#092635', x=0, y=0, width=800, height=1000),
         ['#06192E', '#113C4A', '#071828'], pi/2)
    for i, r in enumerate((347, 338)):
        dot('orbit'+str(i), 400, 483, r, None, '#C89B56', (1.5, .6)[i])
    for i, (x, y, r) in enumerate([(115, 581, 6), (80, 462, 15), (145, 373, 7), (159, 269, 17),
                                    (240, 186, 8), (289, 111, 12), (514, 96, 7), (564, 196, 16),
                                    (640, 256, 8), (681, 372, 15), (720, 500, 7), (668, 559, 12)]):
        spark('north'+str(i), x, y, r, CREAM)
        dot('dust'+str(i), x+17, y-24, 2.4, '#F0BC64')
    layer, group = '02  Stand', 'Planter'
    add('shadow', 'ellipse', '#031627', x=216, y=907, width=368, height=28)
    wash(path('pot', [(309, 810), (491, 810), (464, 916), (336, 916)], '#922235'),
         ['#661B34', '#F04942', '#B51D37', '#54102B'])
    for i, (x, y, w, h) in enumerate([(300, 813, 200, 20), (325, 902, 150, 14)]):
        wash(add('rim'+str(i), 'rect', '#F8BB61', x=x, y=y, width=w, height=h, radius=5), GOLD)
    for i in range(-2, 3):
        spark('inlay'+str(i), 400+26*i, 867, 16-4*abs(i), CREAM)
    path('trunk', [(378, 710), (422, 710), (429, 813), (371, 813)], '#7C4435')

    layer = '03  Evergreen'
    for tier, (w, y, h) in enumerate([(308, 763, 281), (253, 640, 256), (199, 523, 235),
                                       (145, 411, 211), (94, 310, 167)]):
        group = 'Bough'+str(tier+1)

        def pt(u, v):
            return (400+u*w, y+v*h)

        # Swept bough tips and a scalloped skirt, from the apex round the right side.
        half = [pt(0, -1), pt(.26, -.7)+pt(.57, -.19)+pt(1, -.07),
                pt(.94, -.01)+pt(.85, .02)+pt(.78, .025), pt(.86, .065),
                pt(.72, .09)+pt(.59, .075)+pt(.51, .045), pt(.59, .127),
                pt(.43, .128)+pt(.29, .09)+pt(.20, .066), pt(.27, .153),
                pt(.16, .134)+pt(.04, .089)+pt(0, .05)]
        skirt = half[:]
        for j in range(len(half)-1, 1, -1):
            x, v = half[j-1][-2:]
            controls = half[j][:-2]
            reflected = (800-controls[2], controls[3], 800-controls[0], controls[1]) if controls else ()
            skirt.append(reflected+(800-x, v))
        branch = path('crown', skirt, PINE[1], '#052F38', 1.4)
        branch['handles'][-1]['right'] = pt(-.57, -.19)
        branch['handles'][0]['left'] = pt(-.26, -.7)
        wash(branch, PINE if tier%2 else ['#27BC94', '#08796B', '#024052'], 1.26)
        for j, side in enumerate((-1, 1)):
            path('glaze'+str(j), [pt(.03*side, -.82),
                                  pt(.18*side, -.46)+pt(.56*side, -.12)+pt(.77*side, -.05),
                                  pt(.39*side, -.09)+pt(.14*side, -.36)+pt(.055*side, -.53)],
                 '#63D5A0')['opacity'] = 24
        # Each spray is one closed, comb-like silhouette with a fine curved spine.
        for j, u in enumerate((-.85, -.52, -.19, .19, .52, .85)):
            side = 1 if u > 0 else -1
            x, v = pt(u, -.052 if abs(u) > .8 else .039)
            dx, dy = side*w*(.11+.20*abs(u)), h*(.235 if abs(u) > .8 else .30)

            def local(t, across):
                return (x-dx*(1-t)-dy*across*side, v-dy*(1-t)+dx*across*side)

            spray = [local(0, 0)]
            for k in range(5):
                t = .14*k
                spray.extend([local(t+.26, -.20+.017*k), local(t+.13, -.037)])
            spray.append(local(1.05, 0))
            for k in reversed(range(5)):
                t = .14*k
                spray.extend([local(t+.13, .032), local(t+.27, .18-.014*k)])
            path('needles'+str(j), spray, '#53CEA3' if j%2 else '#369E87')['opacity'] = 76
            path('spine'+str(j), [local(.04, 0), local(.4, -.02)+local(.6, 0)+local(.96, 0)],
                 stroke='#9DE2AF', width=1.3, closed=False)

    layer = '04  Silk'
    for i, (a, b, c, d, depth) in enumerate([
            ((187, 602), (221, 737), (521, 753), (591, 655), 28),
            ((549, 477), (516, 594), (307, 608), (253, 530), 23),
            ((288, 383), (341, 472), (461, 477), (509, 421), 18),
            ((465, 282), (434, 353), (376, 344), (332, 310), 14)]):
        group = 'Satin'+str(i+1)

        def shift(p, t):
            return (p[0], p[1]+t*depth)

        def band(offset):
            return [shift(a, offset), shift(b, offset)+shift(c, offset)+shift(d, offset),
                    shift(d, offset+1), shift(c, offset+1)+shift(b, offset+1)+shift(a, offset+1)]

        for j, end in enumerate((a, d)):
            x, y = end
            sign = 1 if x < 400 else -1
            fold = [(x+sign*depth, y-.44*depth),
                    (x-sign*depth*.5, y-.16*depth, x-sign*depth*.33, y+.45*depth, x, y+depth),
                    (x+sign*.8*depth, y+.57*depth)]
            wash(path('turn'+str(j), fold, '#B35E15'), ['#8D391D', '#ED9529', '#FFEB87'], -sign*.6)
        path('shade', band(.18), '#032C39')['opacity'] = 65
        wash(path('silk', band(0), '#F3BB60'), GOLD, .09)
        for j, t in enumerate((.15, .85)):
            path('selvedge'+str(j), band(t)[:2], stroke=CREAM, width=1.4, closed=False)

    layer = '05  Glass'
    palettes = [['#FFB39B', '#FE4640', '#C50937', '#680E33'],
                ['#FEFFCD', '#FFD779', '#FFA62F', '#A14722'],
                ['#EEFFEE', '#85F1DB', '#0BB1AE', '#035468']]
    for i, (x, y, r, tint) in enumerate([
            (184, 755, 24, 1), (280, 758, 34, 0), (433, 773, 19, 2), (555, 747, 28, 1), (619, 739, 25, 0),
            (538, 620, 33, 0), (417, 644, 25, 1), (294, 626, 22, 2), (328, 507, 27, 0),
            (457, 501, 20, 2), (447, 388, 24, 0), (368, 383, 16, 1), (391, 275, 21, 0)]):
        group = 'Bauble'+str(i+1)
        thread = [25, 25, 24, 18, 24, 31, 23, 14, 31, 25, 14, 22, 29][i]
        path('thread', [(x, y-r-thread), (x, y-r)], stroke='#EAB659', width=1.6, closed=False)
        wash(add('cap', 'rect', '#F9CD7C', x=x-r*.26, y=y-r-7, width=.52*r, height=11, radius=2), GOLD)
        orb = dot('globe', x, y, r, palettes[tint][1], '#FADC87', 1)
        orb['gradient'] = gradient(palettes[tint], type='radial', center=[x-.25*r, y-.32*r])
        path('gleam', [(x-.72*r, y-.18*r), (x-.68*r, y-.5*r, x-.48*r, y-.68*r, x-.2*r, y-.73*r)],
             stroke='#FFF9E6', width=r*.105, closed=False)
        dot('glint', x-.13*r, y-.47*r, r*.07, '#FFFFFF')
        if r > 25:
            spark('engraving', x+.2*r, y+.24*r, r*.30, CREAM)

    group = 'FairyLights'
    for i, (x, y) in enumerate([(240, 723), (353, 751), (500, 767), (581, 717),
                                (478, 616), (356, 626), (257, 598), (380, 524),
                                (506, 486), (403, 413), (339, 353), (426, 301), (394, 209)]):
        spark('shine'+str(i), x, y, 7+i%3*2, CREAM)
        dot('seed'+str(i), x+10, y+7, 1.8, '#FFC668')
    layer, group = '06  Crown', 'Star'
    tips = []
    for j in range(10):
        a, r = j*pi/5, (76 if j%2 == 0 else 34)
        tips.append((400+r*sin(a), 126-r*cos(a)))
    path('edge', tips, '#FFC04C', CREAM, 3)
    for j in range(10):
        path('facet'+str(j), [(400, 126), tips[j], tips[(j+1)%10]],
             ['#FFD260', '#FFF4A5', '#D7761B', '#F9AD32', '#C96320',
              '#FFE778', '#E58B25', '#FFCE56', '#FFE590', '#FFFADE'][j])
    spark('light', 400, 126, 18, '#FFFFFF')
    return scene


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    output = parser.parse_args().output
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf8') as stream:
        json.dump(build_tree(), stream, indent=2)
