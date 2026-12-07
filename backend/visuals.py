"""Original, illustrative imaging schematics (NOT real patient scans) + links to real example images."""
from urllib.parse import quote_plus

HEAD = '<svg viewBox="0 0 200 170" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{a}"><rect width="200" height="170" fill="#0e1116"/>'
T = '<text x="{x}" y="{y}" fill="{c}" font-size="7.5" font-family="system-ui,sans-serif" text-anchor="{an}">{t}</text>'


def _t(x, y, t, c="#dfe6ee", an="middle"): return T.format(x=x, y=y, t=t, c=c, an=an)


def _arrow(x1, y1, x2, y2, c="#ffb454"):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{c}" stroke-width="1.4"/><circle cx="{x2}" cy="{y2}" r="2" fill="{c}"/>'


def chest_xray(v):
    s = HEAD.format(a="Schematic chest X-ray") + (
        '<path d="M28 22 Q18 85 38 142 Q68 152 94 136 L97 28 Q60 12 28 22Z" fill="#434a55"/>'
        '<path d="M172 22 Q182 85 162 142 Q132 152 106 136 L103 28 Q140 12 172 22Z" fill="#434a55"/>'
        '<ellipse cx="116" cy="108" rx="25" ry="32" fill="#aab1bb" opacity=".92"/><rect x="96" y="18" width="8" height="128" rx="4" fill="#c9ced6" opacity=".75"/>'
        '<g stroke="#7d8793" fill="none" stroke-width="1.1"><path d="M36 40 Q64 52 95 50M34 62 Q64 74 95 72M34 84 Q64 96 95 94M36 106 Q64 116 95 114M164 40 Q136 52 105 50M166 62 Q136 74 105 72M166 84 Q136 96 105 94"/></g>'
        '<path d="M20 143 H180" stroke="#cfd5dc" stroke-width="2"/>' + _t(14, 20, "R") + _t(186, 20, "L"))
    if v == "consolidation":
        s += '<ellipse cx="62" cy="116" rx="21" ry="15" fill="#e9edf2" opacity=".85"/>' + _arrow(24, 158, 52, 124) + _t(28, 166, "White patch = consolidation (example)", "#ffb454", "start")
    elif v == "pneumothorax":
        s += '<path d="M34 40 Q26 85 40 128" stroke="#e9edf2" stroke-width="1.5" fill="none"/><path d="M33 40 Q18 85 33 128 L38 128 Q26 85 38 40Z" fill="#0b0d10"/>' + _arrow(8, 158, 28, 90) + _t(8, 166, "No lung markings beyond thin lung edge", "#ffb454", "start")
    elif v == "effusion":
        s += '<path d="M38 142 Q42 100 62 104 Q80 108 94 136 Q68 152 38 142Z" fill="#e9edf2" opacity=".85"/>' + _arrow(20, 158, 50, 126) + _t(20, 166, "White layer at lung base = fluid (example)", "#ffb454", "start")
    else:
        s += _t(100, 8, "Dark lung = air", "#8fa0b3") + _t(100, 166, "Normal chest X-ray (schematic)", "#8fa0b3")
    return s + "</svg>"


def chest_ct(v):
    s = HEAD.format(a="Schematic axial chest CT") + (
        '<ellipse cx="100" cy="85" rx="88" ry="68" fill="#2b3038" stroke="#59616c" stroke-width="3"/>'
        '<ellipse cx="62" cy="82" rx="30" ry="46" fill="#050607"/><ellipse cx="138" cy="82" rx="30" ry="46" fill="#050607"/>'
        '<g fill="#6c7480"><circle cx="52" cy="72" r="1.6"/><circle cx="70" cy="90" r="1.6"/><circle cx="60" cy="100" r="1.6"/><circle cx="146" cy="76" r="1.6"/><circle cx="130" cy="96" r="1.6"/></g>'
        '<ellipse cx="104" cy="96" rx="19" ry="22" fill="#a7aeb8"/><rect x="95" y="128" width="12" height="14" rx="3" fill="#d4d9e0"/>' + _t(100, 12, "Front", "#8fa0b3") + _t(100, 166, "Back", "#8fa0b3"))
    if v == "nodule":
        s += '<circle cx="54" cy="62" r="4.2" fill="#cfd5dc" opacity=".85"/>' + _arrow(20, 36, 49, 58) + _t(18, 30, "Small lung nodule (example)", "#ffb454", "start")
    else:
        s += _t(100, 162, "Normal axial chest CT (schematic)", "#8fa0b3")
    return s + "</svg>"


def spine_mri(v):
    s = HEAD.format(a="Schematic lumbar spine MRI") + '<path d="M118 8 V150" stroke="#8c96a3" stroke-width="5" opacity=".6"/>'
    for i in range(5):
        y = 14 + i * 28
        s += f'<rect x="72" y="{y}" width="38" height="20" rx="5" fill="#9aa3ae"/>'
        if i < 4:
            bulge = v == "disc" and i == 3
            s += f'<rect x="74" y="{y + 20}" width="{44 if bulge else 34}" height="8" rx="3" fill="{"#e9edf2" if bulge else "#c5cbd3"}"/>'
    s += _t(40, 14, "Front", "#8fa0b3") + _t(160, 14, "Back", "#8fa0b3") + _t(150, 70, "Spinal canal", "#8fa0b3")
    if v == "disc":
        s += _arrow(40, 150, 112, 112) + _t(8, 160, "Disc bulging toward the nerves (example)", "#ffb454", "start")
    else:
        s += _t(100, 164, "Normal lumbar MRI, side view (schematic)", "#8fa0b3")
    return s + "</svg>"


def brain_ct(v):
    s = HEAD.format(a="Schematic axial head CT") + (
        '<ellipse cx="100" cy="85" rx="64" ry="76" fill="#6a7079" stroke="#e5e9ee" stroke-width="5"/>'
        '<path d="M92 70 Q84 58 92 48 Q100 58 98 72Z M108 70 Q116 58 108 48 Q100 58 102 72Z M94 80 Q100 98 106 80Z" fill="#1b1e23"/>' + _t(100, 8, "Front", "#8fa0b3"))
    if v == "infarct":
        s += '<path d="M128 70 Q150 80 142 110 Q128 118 118 100Z" fill="#3c4048" opacity=".95"/>' + _arrow(176, 40, 138, 92) + _t(196, 34, "Darker area = possible stroke (example)", "#ffb454", "end") + _t(100, 166, "Early stroke may look normal on CT", "#8fa0b3")
    elif v == "bleed":
        s += '<ellipse cx="132" cy="92" rx="11" ry="9" fill="#f4f6f8"/>' + _arrow(176, 40, 140, 88) + _t(196, 34, "Bright area = bleeding (example)", "#ffb454", "end")
    else:
        s += _t(100, 166, "Normal axial head CT (schematic)", "#8fa0b3")
    return s + "</svg>"


def fracture(v):
    s = HEAD.format(a="Schematic bone fracture X-ray") + (
        '<rect x="20" y="60" width="160" height="50" rx="24" fill="#2b3038"/>'
        '<path d="M26 74 H92 L98 70 V104 L92 100 H26Z" fill="#cdd3da" transform="translate(0,-2)"/><path d="M104 78 H174 V98 H104Z" fill="#cdd3da" transform="translate(0,2)"/>'
        '<path d="M95 66 L101 108" stroke="#0e1116" stroke-width="2.2"/>' + _arrow(60, 140, 98, 94) + _t(30, 152, "Dark line / step in bone = fracture (example)", "#ffb454", "start") + _t(100, 20, "Long-bone X-ray (schematic)", "#8fa0b3"))
    return s + "</svg>"


def heart_echo(v):
    s = HEAD.format(a="Schematic echocardiogram four-chamber view") + (
        '<path d="M100 14 L18 150 Q100 170 182 150Z" fill="#222831" stroke="#59616c"/>'
        '<path d="M100 20 V150" stroke="#cdd3da" stroke-width="3"/><path d="M40 84 H160" stroke="#cdd3da" stroke-width="2" stroke-dasharray="3 3"/>'
        + _t(70, 60, "RV", "#9ed0ff") + _t(132, 60, "LV", "#9ed0ff") + _t(70, 120, "RA", "#9ed0ff") + _t(132, 120, "LA", "#9ed0ff")
        + _t(100, 164, "Apical four-chamber view (schematic)", "#8fa0b3"))
    return s + "</svg>"


BUILD = {"chest_xray": chest_xray, "chest_ct": chest_ct, "spine_mri": spine_mri, "brain_ct": brain_ct, "fracture": fracture, "heart_echo": heart_echo}
CAPTION = {"chest_xray": "Chest X-ray", "chest_ct": "Chest CT (axial slice)", "spine_mri": "Lumbar spine MRI (side view)",
           "brain_ct": "Head CT (axial slice)", "fracture": "Bone X-ray", "heart_echo": "Echocardiogram"}
ALLOWED = {"chest_xray": ["normal", "consolidation", "pneumothorax", "effusion"], "chest_ct": ["normal", "nodule"],
           "spine_mri": ["normal", "disc"], "brain_ct": ["normal", "infarct", "bleed"], "fracture": ["break"], "heart_echo": ["normal"]}


def make(key: str):
    kind, _, var = key.partition(":")
    if kind not in BUILD or var not in ALLOWED[kind]:
        return None
    return {"key": key, "title": CAPTION[kind], "svg": BUILD[kind](var),
            "caption": "Illustrative schematic drawn by RadGuide. It is not a real patient scan and cannot be used for diagnosis."}


def links(topic: str):
    q = quote_plus(topic.strip()[:80])
    return [{"label": "Real example scans (Radiopaedia)", "url": f"https://radiopaedia.org/search?q={q}"},
            {"label": "Image library (Wikimedia Commons)", "url": f"https://commons.wikimedia.org/w/index.php?search={q}+radiology&ns6=1"}]
