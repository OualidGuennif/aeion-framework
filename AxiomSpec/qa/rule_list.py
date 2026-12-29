"""A first specification from a plain list of rules, one requirement for each. It starts `spec.json` and is never read again:
the specification is the only source from then on. Nothing is interpreted: each sentence is kept as it was written."""
import re

from check_package import digest

ITEM = re.compile(r'(?:(\d{1,6})[.)]|[-*+])\s+(\S.*)')
HEADING = re.compile(r'(#{1,6})\s+(\S.*)')
BREAK = re.compile(r'([-*_])(\s*\1){2,}')
# What looks like the start of a rule, a table, a quote or a block of code, and is none of the forms above.
UNCLEAR = re.compile(r'[-+=|>•‣◦▪·–—]|\*(\s|\Z)|```|~~~|[^\W\d_][.)]\s|\(\w{1,3}\)\s|\d{1,6}[.)]')
# A sentence ends before a capital, so "e.g. this" and "No. 5" stay whole.
SENTENCE = re.compile(r'(?<=[.!?])(?<!\.\w\.)\s+(?=["“«(]?[^\W\d_a-z])')
TITLE = 256
OWNER, SOURCE, GOAL = 'ACTOR-001', 'SRC-001', 'GOAL-001'
CORE = 90  # points of 100: the critical band. The author lowers the rules that others may change.


def parse(text):
    """The project's name, its description and its rules as (number, text), from Markdown. A line whose place is unclear is
    refused with its number, so no rule is lost or joined to another in silence. A later heading only groups the rules."""
    name, description, rules, open_item, margin = None, [], [], False, 0
    for line, raw in enumerate(text.splitlines(), 1):
        content = raw.strip()
        if not content or BREAK.fullmatch(content):
            open_item = False
            continue
        heading, item = HEADING.fullmatch(content), ITEM.fullmatch(content)
        indent = len(raw) - len(raw.lstrip())
        if heading:
            if name is None and not rules:
                name = heading[2]
            open_item = False
        elif item and rules and indent > margin:
            raise ValueError(f'line {line} is a point inside a rule: write each rule whole, on a line of its own')
        elif item:
            rules.append((item[1], item[2], line))
            open_item, margin = True, indent
        elif UNCLEAR.match(content):
            raise ValueError(f'line {line} is unclear: start a rule with "- " or a number, as in "4. ", and write no table or code')
        elif open_item or (rules and raw[:1].isspace()):
            number, held, first = rules[-1]
            rules[-1] = (number, f'{held} {content}', first)
        elif not rules:
            description.append(content)
        else:
            raise ValueError(f'line {line} is neither a rule nor the rest of one: start it with "- " or a number, or indent it')
    if name is None:
        raise ValueError('the list needs a first line with the name of the project: "# Shop"')
    if not rules:
        raise ValueError('the list holds no rule: write each one on a line that starts with "- " or a number')
    return name, ' '.join(description), numbered(rules)


def numbered(rules):
    """The number of a rule is its ID, so it stays the same when the list is reordered; without numbers, its place is."""
    given = [number is not None for number, _, _ in rules]
    if any(given) and not all(given):
        raise ValueError(f'line {rules[given.index(not given[0])][2]}: number every rule, or none')
    seen, kept = {}, []
    for place, (number, text, line) in enumerate(rules, 1):
        number = int(number) if number else place
        if number in seen:
            raise ValueError(f'lines {seen[number]} and {line} are both rule {number}')
        seen[number] = line
        kept.append((number, text))
    return kept


def title(text):
    """The first sentence, without its full stop."""
    first = SENTENCE.split(text, maxsplit=1)[0]
    first = first.rstrip('.') or first
    return first if len(first) <= TITLE else first[:TITLE - 1].rstrip() + '…'


def specification(source, locator, project='PROJECT-001', owner='Owner'):
    """A specification that holds each rule of the list, given as the bytes of its file: active, critical and verified by a
    test that is still to be written."""
    name, description, rules = parse(source.decode('utf-8-sig'))

    def node(node_id, kind, heading, data):
        return dict(id=node_id, kind=kind, revision=1, status='active', title=heading, owner=OWNER, created_by=OWNER,
                    source_ids=[SOURCE], data=data)

    requirements = [node(f'REQ-{number:03}', 'Requirement', title(rule), dict(
        category='functional', priority='must', risk='critical', weight_minor=CORE, verification_mode='executable',
        pattern='ubiquitous', conditions=[], trigger=None, feature=None, subject=name,
        response=f'always keep this rule: {rule.rstrip(".")}', flag_id=None)) for number, rule in rules]
    goal = node(GOAL, 'Goal', f'{name} keeps its rules', dict(
        description=description or f'The rules that {name} keeps, whatever changes in it.',
        success_measure='Every requirement holds and has a test that proves it.'))
    return dict(
        format='axiomspec/0.3', profile='AX-CORE-0.3', release=dict(version='1.0.0', previous=None, compatibility=[]),
        project=dict(id=project, name=name, description=description or f'The rules of {name}.', owner=OWNER, mode='product',
                     weight_minor_units=1),
        actors=[dict(id=OWNER, name=owner, type='human_role', binding_status='asserted')],
        approval=dict(policy={band: dict(approvers=0, methods=[]) for band in ('low', 'medium', 'high', 'critical')}, keys=[]),
        imports=[], exports=[],
        sources=[dict(id=SOURCE, type='document', locator=locator, capture_sha256=digest(source), review_state='reviewed')],
        environments=[], flags=[], nodes=[goal, *requirements],
        edges=[dict(id=f'EDGE-{number:03}', relation='satisfies', origin='declared', rationale='A rule of the list.',
                    **{'from': f'REQ-{number:03}', 'to': GOAL}) for number, _ in rules],
        bindings=[], context_assets=[])
