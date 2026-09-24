"""HP_Head.xml edits: register head shape names, and calm the lips down."""
import re

LIP_TEMPLATE = "Lips.Bones.SMP.Head"


def _read(path):
    raw = open(path, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    return text, bom, ("\r\n" if "\r\n" in text else "\n")


def patch(src, dst, shape_names, lip_tune=True):
    """Write a copy of HP_Head.xml with a per-vertex-shape entry (cloned from 'FemaleHead')
    for each shape name not already listed. Returns (names added, lips tuned)."""
    text, bom, nl = _read(src)
    m = re.search(r'([ \t]*)<per-vertex-shape name="FemaleHead">.*?</per-vertex-shape>', text, re.S)
    if not m:
        raise ValueError(f"{src}: no FemaleHead per-vertex-shape to clone")
    have = set(re.findall(r'<per-vertex-shape name="([^"]+)"', text))
    added = [n for n in sorted(set(shape_names)) if n not in have]
    blocks = "".join(m.group(0).replace('name="FemaleHead"', f'name="{n}"') + nl + nl for n in added)
    end = text.rindex("</system>")
    text = text[:end] + blocks + text[end:]
    tuned = False
    if lip_tune and LIP_TEMPLATE not in text:
        text, tuned = tune_lips(text, nl), True
    with open(dst, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    return added, tuned


def tune_lips(text, nl):
    """Less floppy lips: rest at the sculpted shape, tighter range, stiffer and better damped
    springs, and a heavier-damped bone template. Nose and cheeks keep Predator's settings."""
    lipdef = nl.join([
        f'\t<bone-default name="{LIP_TEMPLATE}">\t\t<!-- tuned: less floppy lips -->',
        '\t\t<mass>0.1</mass>',
        '\t\t<inertia x="2.0" y="2.0" z="2.0" />',
        '\t\t<linearDamping>0.7</linearDamping>',
        '\t\t<angularDamping>0.7</angularDamping>',
        '\t</bone-default>']) + nl
    i = text.find('\t<bone name="Nose Center"')
    if i < 0:
        raise ValueError("unexpected HP_Head.xml layout (no 'Nose Center' bone)")
    text = text[:i] + lipdef + text[i:]
    text = re.sub(r'(<bone name="[^"]*Lip[^"]*" template=")Custom\.Bones\.SMP\.Head', rf'\1{LIP_TEMPLATE}', text)

    def tune(block):
        block = re.sub(r'<linearEquilibrium [^/]*/>', '<linearEquilibrium x="0" y="0" z="0" />', block)
        block = block.replace('"0.1"', '"0.06"').replace('"-0.1"', '"-0.06"')
        block = re.sub(r'(<(?:linear|angular)Stiffness) x="150" y="150" z="150"', r'\1 x="450" y="450" z="450"', block)
        block = re.sub(r'(<(?:linear|angular)Damping) x="2.0" y="2.0" z="2.0"', r'\1 x="8.0" y="8.0" z="8.0"', block)
        return block

    for name in ("Lips.Bones.Constraint", "CornerLips.Bones.Constraint"):
        m = re.search(r'<generic-constraint-default name="%s">.*?</generic-constraint-default>' % re.escape(name),
                      text, re.S)
        if m:
            text = text[:m.start()] + tune(m.group(0)) + text[m.end():]
    return text
