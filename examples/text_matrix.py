"""Editable Artwork fixture for text composition in both renderers."""
import json


def matrix():
    items = []
    for i, angle in enumerate((0, 45, 90, -90, 180)):
        for j, align in enumerate(("left", "center", "right") * 2):
            box = dict(x=20+j*145, y=20+i*145, width=130, height=130)
            key = f"Cell{i}{j}"
            items.append(dict(box, kind="rect", layer="Grid", id="Grid"+key,
                              fill="#F1F7FA" if j < 3 else "#EDF7F5",
                              stroke="#AFCDD7", stroke_width=.6))
            label = f"{angle}°  {align}" + ("\nα + β" if j >= 3 else "")
            items.append(dict(box, kind="text", layer="Labels", id=key, text=label,
                              font="ArialMT", fill="#174056", size=16, leading=21,
                              align=align, paragraph_align=align, rotation=angle))
    for key, x, label, font, runs in [
        ("Formula", 20, "H2O   x2   Δλ", "ArialMT", [
            dict(start=1, length=1, shift=-5, size=14),
            dict(start=6, length=1, font="TimesNewRomanPS-ItalicMT", size=26, color="#AC3652"),
            dict(start=7, length=1, shift=9, size=14),
            dict(start=11, length=2, font="Arial-BoldMT", color="#067864")]),
        ("Mixed", 310, "光谱   αβ   25 °C", "MicrosoftYaHei", [
            dict(start=5, length=2, font="TimesNewRomanPS-BoldItalicMT", size=26, color="#3267A9")]),
        ("Fallback", 600, "Control   ± σ", "ArialMT", [
            dict(start=0, length=7, font="AbsentFixtureFace")]),
    ]:
        items.append(dict(id=key, kind="text", layer="Labels", x=x, y=750, width=275, height=60,
                          text=label, font=font, fill="#174056", size=22, runs=runs))
    return dict(width=895, height=830, items=items)


if __name__ == "__main__":
    print(json.dumps(matrix(), indent=2))
