"""HP_Head.xml edits: register head shape names, stop the lips at the teeth, or hand the mouth to DeepFit."""
import re


def _read(path):
    raw = open(path, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    return text, bom, ("\r\n" if "\r\n" in text else "\n")


def patch(src, dst, shape_names, deepfit=False):
    """Write a copy of HP_Head.xml with a per-vertex-shape entry (cloned from 'FemaleHead')
    for each shape name not already listed. With deepfit, the mouth bones DeepFit drives are made
    kinematic (see DEEPFIT_BONES). Every lip constraint also stops at the teeth (see guard_teeth).
    Returns (names added, bones handed to DeepFit, lip constraints stopped at the teeth)."""
    text, bom, nl = _read(src)
    m = re.search(r'([ \t]*)<per-vertex-shape name="FemaleHead">.*?</per-vertex-shape>', text, re.S)
    if not m:
        raise ValueError(f"{src}: no FemaleHead per-vertex-shape to clone")
    have = set(re.findall(r'<per-vertex-shape name="([^"]+)"', text))
    added = [n for n in sorted(set(shape_names)) if n not in have]
    blocks = "".join(m.group(0).replace('name="FemaleHead"', f'name="{n}"') + nl + nl for n in added)
    end = text.rindex("</system>")
    text = text[:end] + blocks + text[end:]
    handed = []
    if deepfit:
        text, handed = hand_to_deepfit(text, nl)
    text, guarded = guard_teeth(text)
    with open(dst, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    return added, handed, guarded


# The teeth. Each lip bone's y axis points straight out of the mouth (checked on the FaceGen heads: the lip bones fan
# outward from the centre, y forward, z up), and each sits about 0.3 units in front of its "Pre" anchor. At rest the
# lips are only 0.05-0.3 units in front of the mouth mesh (teeth and gums), so any inward travel lets a lip swing
# behind the teeth when the head jerks: Predator allows 0.1. The mouth mesh
# can't be used as a collider instead: the inner lip already touches it at rest, so SMP would push the lips all the
# time. So the lips get a hard stop at their rest depth: linearLowerLimit y = 0. They still move outward, up, down and
# sideways; contact from outside can't push them past their rest position, which is what a closed mouth does anyway.
LIP_CONSTRAINT_NAMES = re.compile(r"(?:Upper|Bottom|Corner)?Lips\.Bones\.Constraint")


def guard_teeth(text):
    """Stop every lip constraint's inward travel at the rest position (y lower limit 0). Returns (text, number of
    constraint defaults changed). Idempotent."""
    count = 0

    def stop(m):
        nonlocal count
        block = m.group(0)
        def clamp(lim):
            nonlocal count
            y = float(lim.group(2))
            if y >= 0:
                return lim.group(0)
            count += 1
            return f'{lim.group(1)}0{lim.group(3)}'
        return re.sub(r'(<linearLowerLimit x="[^"]*" y=")([^"]*)(")', clamp, block, count=1)

    text = re.sub(r'<generic-constraint-default name="([^"]*)">.*?</generic-constraint-default>',
                  lambda m: stop(m) if LIP_CONSTRAINT_NAMES.fullmatch(m.group(1)) else m.group(0), text, flags=re.S)
    return text, count


# DeepFit (an SKSE plugin: github.com/nicklo8382-sys/DeepFit) moves these bones itself, every frame of an oral scene,
# out to the partner's shaft. Simulated by SMP as well, physics overwrites what it set and the lips don't follow
# (DeepFit leaves women's heads to their own physics for that reason unless "Women's heads too" is on). Made
# kinematic (mass 0), they follow DeepFit and still push the shapes they collide with. Nose Center stays physical:
# DeepFit drives a "Nose Base" bone that this head doesn't have.
DEEPFIT_TEMPLATE = "DeepFit.Bones.SMP.Head"
DEEPFIT_BONES = re.compile(r"(?:Upper|Bottom) Lip (?:Center|Left|Right)|Corner Lip (?:Left|Right)|Throat Center [123]|Cheeck Side [LR]")


def hand_to_deepfit(text, nl):
    """Make the mouth bones DeepFit drives kinematic: a mass-0 bone template, and those bones moved onto it.
    Returns (text, names of the bones handed over)."""
    if DEEPFIT_TEMPLATE in text:
        return text, []
    handed = []

    def swap(m):
        if DEEPFIT_BONES.fullmatch(m.group(2)):
            handed.append(m.group(2))
            return f'{m.group(1)}{m.group(2)}" template="{DEEPFIT_TEMPLATE}"'
        return m.group(0)

    text = re.sub(r'(<bone name=")([^"]+)" template="[^"]*"', swap, text)
    if not handed:
        raise ValueError("unexpected HP_Head.xml layout (no lip or throat bones)")
    template = nl.join([
        f'\t<bone-default name="{DEEPFIT_TEMPLATE}">\t\t<!-- kinematic: DeepFit moves these bones -->',
        '\t\t<mass>0</mass>',
        '\t</bone-default>']) + nl + nl
    i = text.find("\t<bone name=")
    text = text[:i] + template + text[i:]
    return text, handed
