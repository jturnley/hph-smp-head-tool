"""HP_Head.xml edits: register head shape names, tune the lips for contact, or hand the mouth to DeepFit."""
import re

LIP_TEMPLATE = "Lips.Bones.SMP.Head"


def _read(path):
    raw = open(path, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    return text, bom, ("\r\n" if "\r\n" in text else "\n")


def patch(src, dst, shape_names, lip_tune=True, deepfit=False):
    """Write a copy of HP_Head.xml with a per-vertex-shape entry (cloned from 'FemaleHead')
    for each shape name not already listed. With deepfit, the mouth bones DeepFit drives are made
    kinematic (see DEEPFIT_BONES) and the lip tuning is skipped (it would make them physical again).
    Every lip constraint also stops at the teeth (see guard_teeth).
    Returns (names added, lips tuned, bones handed to DeepFit, lip constraints stopped at the teeth)."""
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
    handed = []
    if deepfit:
        text, handed = hand_to_deepfit(text, nl)
    elif lip_tune and LIP_TEMPLATE not in text:
        text = widen_head_margin(text)
        text, tuned = tune_lips(text, nl), True
    text, guarded = guard_teeth(text)
    with open(dst, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    return added, tuned, handed, guarded


# Lip constraints, in each lip bone's frame (y = forward, z = up, x = sideways). Predator allows
# only +-0.1 units of travel and rests every lip at z=+0.1, which pulls the upper lip open. These
# give contact room to move the lips, and rest the upper and bottom lips slightly towards each
# other so they close onto whatever is in the mouth. The "open" side of the z range must be as
# generous as the "closed" side, or contact can seal the lips but can't flare them open around
# something wide - it just pinches instead. But the springs still need to be stiff enough to grip;
# too soft and the lips go floppy again, just with more room to flop around in.
LIP_CONSTRAINTS = {
    #  name: (linear lower, linear upper, angular limit, equilibrium, stiffness, damping)
    # The upper lip needs a stronger pull than the bottom to close the same visual amount.
    "UpperLips.Bones.Constraint": ((0, -0.4, -0.8), (0, 0.4, 0.8), 0.15, (0, 0, -0.2), 110, 4.5),
    "BottomLips.Bones.Constraint": ((0, -0.4, -0.8), (0, 0.4, 0.8), 0.15, (0, 0, 0.08), 110, 4.5),
    "CornerLips.Bones.Constraint": ((-0.4, -0.4, -0.3), (0.4, 0.4, 0.3), 0.15, (0, 0, 0), 130, 4.5),
}

# On HPH+, vertices right where the nose meets the upper lip (the philtrum) blend weight between
# Nose Center and Upper Lip Center. Predator's own Nose.Bones.Constraint has only +-0.05 units of
# travel and no linear spring override, so that blend stayed almost rigid no matter how hard the
# lip side pulled. This widens and softens it to match, with a downward (toward the mouth) bias.
NOSE_CONSTRAINT = ((-0.3, -0.3, -0.5), (0.3, 0.3, 0.3), 0.15, (0, 0, -0.15), 90, 4.0)

# Predator's head shape has a 0.05-unit collision margin - the padding at which contact starts
# registering. That's tight enough that, combined with the small lip motion contact can actually
# produce, contact may not be engaging decisively before the constraint's own spring settles back
# toward its equilibrium. Widened for shapes tagged HighPolyHead (the head itself) so contact
# starts sooner and pushes harder before the spring wins the argument.
HEAD_MARGIN = "0.15"


# The teeth. Each lip bone's y axis points straight out of the mouth (checked on the FaceGen heads: the lip bones fan
# outward from the centre, y forward, z up), and each sits about 0.3 units in front of its "Pre" anchor. At rest the
# lips are only 0.05-0.3 units in front of the mouth mesh (teeth and gums), so any inward travel lets a lip swing
# behind the teeth when the head jerks: Predator allows 0.1, the contact retune of 1.0.0 allowed 0.4. The mouth mesh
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


def _constraint(name, lo, hi, ang, eq, k, d, nl):
    xyz = lambda v: 'x="%g" y="%g" z="%g"' % tuple(v)
    return nl.join([
        f'\t<generic-constraint-default name="{name}">\t\t<!-- tuned: lips follow contact -->',
        '\t\t<linearStiffnessLimited>false</linearStiffnessLimited>',
        '\t\t<angularStiffnessLimited>false</angularStiffnessLimited>',
        f'\t\t<linearLowerLimit {xyz(lo)} />',
        f'\t\t<linearUpperLimit {xyz(hi)} />',
        f'\t\t<angularLowerLimit {xyz((-ang, -ang, -ang))} />',
        f'\t\t<angularUpperLimit {xyz((ang, ang, ang))} />',
        f'\t\t<linearStiffness {xyz((k, k, k))} />',
        f'\t\t<angularStiffness {xyz((k, k, k))} />',
        f'\t\t<linearDamping {xyz((d, d, d))} />',
        f'\t\t<angularDamping {xyz((d, d, d))} />',
        f'\t\t<linearEquilibrium {xyz(eq)} />',
        '\t</generic-constraint-default>'])


def widen_head_margin(text):
    """Widen the collision margin on every HighPolyHead-tagged per-vertex-shape (see
    HEAD_MARGIN), so contact registers sooner and more decisively."""
    def widen(block):
        return re.sub(r'<margin>[^<]*</margin>', f'<margin>{HEAD_MARGIN}</margin>', block, count=1)
    return re.sub(r'<per-vertex-shape name="[^"]*">.*?</per-vertex-shape>',
                   lambda m: widen(m.group(0)) if '<tag>HighPolyHead</tag>' in m.group(0) else m.group(0),
                   text, flags=re.S)


def tune_lips(text, nl):
    """Lips that follow contact: wider travel, softer springs, and upper/bottom lips resting
    slightly closed (see LIP_CONSTRAINTS), on a better-damped bone template so they settle
    instead of wobbling. The nose tip is loosened too (see NOSE_CONSTRAINT), since on HPH+ the
    philtrum blends weight with the upper lip and stayed rigid otherwise. Cheeks and throat
    keep Predator's settings."""
    lipdef = nl.join([
        f'\t<bone-default name="{LIP_TEMPLATE}">\t\t<!-- tuned: lips follow contact -->',
        '\t\t<mass>0.1</mass>',
        '\t\t<inertia x="2.0" y="2.0" z="2.0" />',
        '\t\t<linearDamping>0.5</linearDamping>',
        '\t\t<angularDamping>0.5</angularDamping>',
        '\t</bone-default>']) + nl
    i = text.find('\t<bone name="Nose Center"')
    if i < 0:
        raise ValueError("unexpected HP_Head.xml layout (no 'Nose Center' bone)")
    text = text[:i] + lipdef + text[i:]
    text = re.sub(r'(<bone name="[^"]*Lip[^"]*" template=")Custom\.Bones\.SMP\.Head', rf'\1{LIP_TEMPLATE}', text)

    pat = r'[ \t]*<generic-constraint-default name="%s">.*?</generic-constraint-default>'
    m = re.search(pat % "Lips\\.Bones\\.Constraint", text, re.S)
    c = re.search(pat % "CornerLips\\.Bones\\.Constraint", text, re.S)
    if not (m and c):
        raise ValueError("unexpected HP_Head.xml layout (no lip constraint defaults)")
    new = nl.join(_constraint(n, *v, nl) for n, v in LIP_CONSTRAINTS.items())
    first, second = sorted((m, c), key=lambda x: x.start())
    text = text[:first.start()] + new + text[first.end():second.start()].rstrip() + text[second.end():]
    text = re.sub(r'(bodyB="Upper Lip [^"]*" template=")Lips\.Bones\.Constraint', r'\1UpperLips.Bones.Constraint', text)
    text = re.sub(r'(bodyB="Bottom Lip [^"]*" template=")Lips\.Bones\.Constraint', r'\1BottomLips.Bones.Constraint', text)

    n = re.search(pat % "Nose\\.Bones\\.Constraint", text, re.S)
    if not n:
        raise ValueError("unexpected HP_Head.xml layout (no Nose.Bones.Constraint default)")
    text = text[:n.start()] + _constraint("Nose.Bones.Constraint", *NOSE_CONSTRAINT, nl) + text[n.end():]
    return text
