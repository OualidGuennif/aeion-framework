#!/usr/bin/env python3
"""Mermaid diagrams of one specification: text a reader's platform draws. Pure functions of the file, no model and no
network; the same specification gives the same text. A diagram is a view and shows declared links only.

    map          goals, the requirements that satisfy them, the components that implement those, and how many active tests each has
    requirement  one object and everything linked to it, by relation
    states       the state models, with the event and the guard of each transition
    data         the declared environments as classes
"""
import html

VIEWS = ('map', 'requirement', 'states', 'data')
STYLES = {'Goal': 'fill:#ede9fe,stroke:#6f42c1,color:#1e1b4b', 'Requirement': 'fill:#dbeafe,stroke:#1d4ed8,color:#0c1a3d',
          'Core': 'fill:#fee2e2,stroke:#b91c1c,color:#450a0a', 'Component': 'fill:#dcfce7,stroke:#15803d,color:#052e16',
          'Other': 'fill:#fef3c7,stroke:#b45309,color:#451a03'}


# In an unquoted label `;` ends the statement, so only the entity codes of Mermaid may hold one, and `:` is a separator.
UNQUOTED = str.maketrans({';': '#59;', '&': '#amp;', '<': '#lt;', '>': '#gt;', '"': '#quot;', '`': "'", ':': ' '})


def clip(text, width=60):
    """One line of at most `width` characters, cut before any escape so that no entity is cut in two."""
    text = ' '.join(str(text).split())
    return text if len(text) <= width else text[:width - 1].rstrip() + '…'


def label(text):
    """Text inside a Mermaid quoted label: one line, no markup, no quote, no %% that would open a comment."""
    return html.escape(clip(text), quote=True).replace('&quot;', '#quot;').replace('&#x27;', "'").replace('`', "'").replace('%%', '% %')


def event_label(text):
    """The same for the label of a transition, which Mermaid reads without quotes."""
    return clip(text).translate(UNQUOTED).replace('%%', '% %')


def name(object_id):
    """A Mermaid identifier for an ID: letters, digits and underscores only."""
    return ''.join(c if c.isalnum() and c.isascii() else '_' for c in str(object_id))


class Links:
    """The nodes of a specification that are not retired, drafts included, and the declared edges between them."""

    def __init__(self, spec):
        self.nodes = {n['id']: n for n in spec['nodes'] if n['status'] != 'retired'}
        self.edges = sorted({(e['from'], e['relation'], e['to']) for e in spec['edges']
                             if e['from'] in self.nodes and e['to'] in self.nodes})

    def of(self, kind):
        return sorted(i for i, n in self.nodes.items() if n['kind'] == kind)

    def style(self, object_id):
        node = self.nodes[object_id]
        if node['kind'] == 'Requirement' and node['data']['risk'] == 'critical':
            return 'Core'
        return node['kind'] if node['kind'] in STYLES else 'Other'

    def box(self, object_id, more=''):
        text = f"<b>{object_id}</b><br/>{label(self.nodes[object_id]['title'])}{more}"
        return f'  {name(object_id)}["{text}"]:::{self.style(object_id)}'


def flowchart(direction, lines, used):
    return [f'flowchart {direction}', *lines, *(f'  classDef {style} {STYLES[style]}' for style in STYLES if style in used)]


def overview(spec, only=None):
    """Goal <- Requirement <- Component. With `only`, the requirements linked to that goal, component or requirement."""
    links = Links(spec)
    kept = {(a, r, b) for a, r, b in links.edges if (r, links.nodes[b]['kind']) in (('satisfies', 'Goal'), ('implements', 'Requirement'))}
    chosen = {i for i in links.of('Requirement') if only in (None, i) or {(i, 'satisfies', only), (only, 'implements', i)} & kept}
    ends = {*links.of('Goal'), *links.of('Component')}
    if only and only not in chosen | ends:
        raise ValueError(f'{only} is not a goal, a requirement or a component of this specification')
    kept = sorted(e for e in kept if (e[0] if e[1] == 'satisfies' else e[2]) in chosen)
    shown = sorted(chosen | {end for a, _, b in kept for end in (a, b)} | ({only} if only else ends))
    lines = []
    for object_id in shown:
        tests = sum(1 for a, r, b in links.edges if r == 'verifies' and b == object_id and links.nodes[a]['status'] == 'active')
        lines.append(links.box(object_id, f"<br/><i>{tests} test{'' if tests == 1 else 's'}</i>" if object_id in chosen else ''))
    lines += [f"  {name(a)} --> {name(b)}" for a, _, b in kept]
    return flowchart('RL', lines, {links.style(i) for i in shown})


def requirement(spec, only):
    links = Links(spec)
    if only not in links.nodes:
        raise ValueError(f'{only or "--id"} is not a node of this specification, or it is retired' if only else 'this view needs --id')
    around, groups = [e for e in links.edges if only in (e[0], e[2])], {}
    for a, relation, b in around:
        other = b if a == only else a
        groups.setdefault((relation, a == only, links.nodes[other]['kind']), []).append(other)
    lines, used = [links.box(only)], {links.style(only)}
    for (relation, out, kind), others in sorted(groups.items()):
        # More than six of one kind say how many, not which: a reader opens the list, not a wall of boxes.
        if len(others) > 6:
            box = name(f'{relation}_{out}_{kind}')
            lines.append(f'  {box}["{len(others)} {kind}s"]:::Other')
            others, used = [box], used | {'Other'}
        else:
            lines += [links.box(other) for other in others]
            used |= {links.style(other) for other in others}
        lines += [f"  {name(only)} -->|{relation}| {name(o)}" if out else f"  {name(o)} -->|{relation}| {name(only)}" for o in others]
    return flowchart('LR', list(dict.fromkeys(lines)), used)


def states(spec, only=None):
    links = Links(spec)
    models = [i for i in links.of('StateModel') if only in (None, i)]
    if not models:
        raise ValueError('no state model to draw' + (f' under {only}' if only else ''))
    lines = ['stateDiagram-v2']
    for model in models:
        data = links.nodes[model]['data']
        key = {state['name']: f"{name(model)}_{n}" for n, state in enumerate(data['states'])}
        lines.append(f'  state "{model} {label(links.nodes[model]["title"])}" as {name(model)} {{')
        lines += [f'    state "{label(text)}" as {box}' for text, box in key.items()]
        lines.append(f"    [*] --> {key[data['initial']]}")
        for step in data['transitions']:
            guard = f" [{step['guard_id']}]" if step['guard_id'] else ''
            lines.append(f"    {key[step['from']]} --> {key[step['to']]}: {event_label(step['event'])}{guard}")
        lines += [f"    {key[state['name']]} --> [*]" for state in data['states'] if state['terminal']]
        lines.append('  }')
    return lines


def data(spec, only=None):
    """One class per object of each environment's schema; an object inside another is a composition."""
    chosen = [e for e in sorted(spec['environments'], key=lambda e: e['id']) if only in (None, e['id'])]
    if not chosen:
        raise ValueError(f'no environment to draw{f" under {only}" if only else ""}')
    lines, links, boxes = ['classDiagram'], [], set()

    def draw(box, title, schema):
        fields = []
        for field, shape in sorted(schema.get('properties', {}).items()):
            many = isinstance(shape.get('items'), dict)
            inner = shape['items'] if many else shape
            if inner.get('properties'):
                child = f'{box}_{name(field)}'
                while child in boxes:  # a-b and a_b are two fields with one Mermaid name
                    child += '_'
                boxes.add(child)
                links.append(f'  {box} *-- {chr(34) + "many" + chr(34) + " " if many else ""}{child}')
                draw(child, field, inner)
                continue
            kind = inner.get('type', 'enum' if 'enum' in inner else 'value')
            kind = '_or_'.join(map(str, kind)) if isinstance(kind, list) else str(kind)
            optional = '' if field in schema.get('required', []) else ' (optional)'
            fields.append(f"    {name(kind)}{'[]' if many else ''} {name(field)}{optional}")
        lines.extend([f'  class {box}["{label(title)}"] {{', *fields, '  }'] if fields else [f'  class {box}["{label(title)}"]'])

    for environment in chosen:
        draw(name(environment['id']), f"{environment['id']} {environment['title']}", environment['schema'])
    return lines + links


def diagram(spec, view, only=None):
    """The Mermaid text of one view of a specification that passed its check."""
    return '\n'.join({'map': overview, 'requirement': requirement, 'states': states, 'data': data}[view](spec, only)) + '\n'
