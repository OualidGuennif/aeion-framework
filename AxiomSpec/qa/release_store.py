#!/usr/bin/env python3
"""A release store: any set of release and approval files, verified without shared state (AX-L-010, AX-L-011).

A store is a set of immutable files named by content: a release by the digest of its canonical form, an
approval file by the release it approves. There is no index, no log, no ordering service and no clock.
Any two stores merge by taking the union of their files, and the verdict below is a function of the set
alone: the order in which files arrived, or which replica supplied them, cannot change it.

What a missing file causes is an `unknown`, never a wrong answer. What two conflicting files cause is a
reported fork with a deterministic preferred head, never a corrupted store. Every release carries its own
status, so one failed or unreadable file does not withhold the verdict on the others.

A genesis is governed by the keys it declares itself, so the files alone cannot say which genesis of a
project to trust. That comes from outside the store: a pin of the genesis digest, per project.
"""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sys

import approvals as approval_check
from check_package import (BOUNDS, canonical, digest, make_validator, reference_errors, strict_json,
                           version_tuple)
import release_diff
import spec_parts

ROOT = Path(__file__).resolve().parents[1]
LEVELS = release_diff.LEVELS
# A file that cannot be read as a store file and still says it is one is reported, never dropped in silence.
CLAIM = re.compile(rb'"format"\s*:\s*"axiomspec(?:-approvals|-parts)?/')
PROJECT_ID = re.compile(r'[A-Z][A-Z0-9_]*-[0-9]{3,6}')  # as the specification schema
SHA256 = re.compile(r'[0-9a-f]{64}')


class Store:
    def __init__(self):
        self.releases = {}   # canonical digest -> specification
        self.paths = {}      # canonical digest -> sorted list of file names that held it
        self.dependencies = {}  # source file name -> files needed to read it, including specification parts
        self.approvals = {}  # (release digest, project id, version) -> merged approvals document
        self.approval_paths = {}  # the same key -> names of the files that held approvals under it
        self.rejected = []   # files that claim a store format and are not valid
        self.problems, self.comparisons = {}, {}  # by digest: a release never changes, so neither does what these say of it

    def add_release(self, spec, name, dependencies=()):
        key = digest(canonical(spec))
        self.releases[key] = spec
        self.paths.setdefault(key, []).append(name)
        self.dependencies[name] = [name, *dependencies]

    def add_approvals(self, document, name=None):
        # Keyed by the whole header: a file that names a release under another project or version is kept
        # apart, so it can neither block the true approvals nor depend on the order in which files are read.
        key = (document['spec_sha256'], document['project_id'], document['version'])
        held = self.approvals.get(key)
        self.approvals[key] = approval_check.merge(held, document) if held else approval_check.merge(document, document)
        self.approval_paths.setdefault(key, []).append(name)

    def approvals_of(self, key):
        """The merged approvals of the release held under `key`, or None."""
        spec = self.releases[key]
        return self.approvals.get((key, spec['project']['id'], spec['release']['version']))

    def misnamed_approvals(self):
        """Approval files that name a held release under another project or version: reported, never counted."""
        found = []
        for (key, project_id, version), names in self.approval_paths.items():
            spec = self.releases.get(key)
            if spec is not None and (project_id, version) != (spec['project']['id'], spec['release']['version']):
                found += [dict(path=name, reason=f'Approvals of {key} name {project_id} {version}, which that release is not')
                          for name in names]
        return found


@lru_cache(maxsize=1)
def validators():
    """The specification and approvals validators, compiled once."""
    return tuple(make_validator(json.loads((ROOT / f'schemas/{name}.schema.json').read_text()))
                 for name in ('spec', 'approvals'))


def listing(paths):
    """Every JSON file under the given files and directories: path -> (size, modification time).

    Symbolic links are not followed, and nothing is read below a name that starts with a dot: that is where
    a writer stages a file before it moves it into place. One pass over each directory, so a large store is
    listed at about one system call per file. A named file that is absent maps to None.
    """
    found = {}

    def walk(directory):
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.name.startswith('.') or entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    walk(entry.path)
                elif entry.name.endswith('.json') and entry.is_file(follow_symlinks=False):
                    status = entry.stat(follow_symlinks=False)
                    found[Path(entry.path)] = (status.st_size, status.st_mtime_ns)

    for path in map(Path, paths):
        if path.is_dir():
            walk(path)
        else:
            try:
                status = path.stat()
                found[path] = (status.st_size, status.st_mtime_ns)
            except OSError:
                found[path] = None
    return found


def files(paths):
    """Every JSON file under the given files and directories, sorted."""
    return sorted(listing(paths))


def add_file(store, file):
    """Read one file into the store. A file of another format is ignored; a broken store file is rejected."""
    spec_validator, approvals_validator = validators()
    name = Path(file).as_posix()
    with Path(file).open('rb') as source:
        raw = source.read(BOUNDS['max_input_bytes'] + 1)
    try:
        document = strict_json(raw)
    except (ValueError, RecursionError) as exc:  # a deeply nested file overflows the parser's stack
        if CLAIM.search(raw):
            store.rejected.append(dict(path=name, reason=f'{type(exc).__name__}: {str(exc)[:200]}'))
        return  # otherwise not strict JSON within bounds: not a store file
    kind = document.get('format') if isinstance(document, dict) else None
    try:
        if kind == release_diff.FORMAT:
            spec_validator.validate(document)
            store.add_release(document, name)
        elif kind == spec_parts.MANIFEST:
            dependencies = []
            try:
                spec = spec_parts.read(file, dependencies)
            finally:
                # Also retain safe attempted paths of a rejected manifest, so a service can notice a
                # repaired or newly arrived part when its store was configured by manifest filename.
                store.dependencies[name] = [name, *dependencies]
            spec_validator.validate(spec)
            store.add_release(spec, name, dependencies)
        elif kind == approval_check.FORMAT:
            approvals_validator.validate(document)
            store.add_approvals(document, name)
    except Exception as exc:
        store.rejected.append(dict(path=name, reason=f'{type(exc).__name__}: {str(exc)[:200]}'))


def load(paths):
    """Read every JSON file under the given files and directories. Files of other formats are ignored."""
    store = Store()
    for file in files(paths):
        add_file(store, file)
    return store


def head_order(item):
    """Greatest version first; between equal versions the smaller digest, so every replica prefers the same one."""
    key, spec = item
    return tuple(-part for part in version_tuple(spec['release']['version'])), key


def trusted_pins(trusted):
    """Validate genesis pins, project id -> genesis digest. A malformed pin is a ValueError, never ignored."""
    pins = dict(trusted or {})
    for project_id, key in pins.items():
        if not isinstance(project_id, str) or PROJECT_ID.fullmatch(project_id) is None:
            raise ValueError(f'A genesis pin names a project id, not {str(project_id)[:80]!r}')
        if not isinstance(key, str) or SHA256.fullmatch(key) is None:
            raise ValueError(f'The genesis pin of {project_id} is a SHA-256 digest: 64 lowercase hexadecimal characters')
    return pins


def parse_pins(texts):
    """Pins from PROJECT=DIGEST texts, as given on a command line. The same project twice must name the same digest."""
    pins = {}
    for text in texts:
        project_id, separator, key = text.partition('=')
        if not separator:
            raise ValueError(f'A genesis pin is PROJECT=DIGEST, not {text[:80]!r}')
        if pins.setdefault(project_id, key) != key:
            raise ValueError(f'{project_id} is pinned to two different geneses')
    return trusted_pins(pins)


def genesis_of(store):
    """Where the chain of each held release starts, as far as the store shows: digest -> digest, or None.

    The start is the held genesis of the chain, or else the digest of its first ancestor that is not held,
    named by its child. A chain is linked by digest, so a release that names an absent genesis descends from it.
    A link is followed only to the held release it describes, by project, version and digest: a chain with
    another link, or with a cycle, has no start that the store can show, and gives None. Iterative, and each
    release is walked once, so a long chain costs neither recursion nor repeated walks.
    """
    found = {}
    for start in store.releases:
        chain, key = [], start
        while key not in found:
            spec = store.releases.get(key)
            if spec is None:
                root = key
                break
            if key in chain:
                root = None
                break
            chain.append(key)
            previous = spec['release']['previous']
            if previous is None:
                root = key
                break
            key = previous['spec_sha256']
            baseline = store.releases.get(key)
            if baseline is not None and (baseline['project']['id'], baseline['release']['version']) != (spec['project']['id'], previous['version']):
                root = None  # as release_diff.compare, which refuses such a link
                break
        else:
            root = found[key]
        for key in chain:
            found[key] = root
    return found


def verify(store, trusted=None):
    """Return the deterministic verdict on a store: pass, fail or incomplete.

    `trusted` pins the genesis of a project: project id -> genesis digest, received through a trusted channel.
    """
    pins = trusted_pins(trusted)
    releases, errors = [], []

    def error(code, subject, message):
        errors.append(dict(code=code, subject=subject, message=message))

    # Reference failures are known before comparing either end of a link. Comparison and risk traversal
    # require valid typed relations; a bad release must not make the entire store unverifiable.
    reference_problems = store.problems
    for key, spec in store.releases.items():
        if key not in reference_problems:
            reference_problems[key] = sorted(set(reference_errors(spec)))
    successors = {}
    for key, spec in store.releases.items():
        previous = spec['release']['previous']
        if previous is not None:
            successors.setdefault(previous['spec_sha256'], []).append(key)
    for key in sorted(store.releases):
        spec = store.releases[key]
        previous = spec['release']['previous']
        entry = dict(project_id=spec['project']['id'], version=spec['release']['version'], spec_sha256=key,
                     status='pass', files=sorted(store.paths[key]), link='genesis' if previous is None else 'unknown',
                     comparison=None, approvals='unknown', imports=[])
        known = len(errors)
        pin = pins.get(spec['project']['id'])
        if previous is None and pin is not None and key != pin:
            # Before the chain is resolved below, so every descendant fails with BASELINE_NOT_ACCEPTED.
            error('UNTRUSTED_GENESIS', key, f"{spec['project']['id']} is pinned to the genesis {pin}; this genesis is another.")
        found = reference_problems[key]
        if found:
            error('REFERENCE_ERRORS', key, ', '.join(found))
        baseline = store.releases.get(previous['spec_sha256']) if previous is not None else None
        comparison = None
        if previous is not None and baseline is not None:
            entry['link'] = 'present'
            if reference_problems[previous['spec_sha256']]:
                error('INVALID_BASELINE', key, 'The named baseline has invalid references; it cannot govern this release.')
            elif not found:
                comparison = store.comparisons.get(key) or store.comparisons.setdefault(key, release_diff.compare(baseline, spec))
                entry['comparison'] = comparison['status']
                for problem in comparison['errors']:
                    error(problem['code'], key, problem['message'])
        if not found and (previous is None or (baseline is not None and comparison is not None)):
            document = store.approvals_of(key) or approval_check.empty(spec)
            check = approval_check.verify(spec, document, baseline, comparison, validated=True)
            entry['approvals'] = check['status']
            entry['approvals_set_aside'] = len(check['rejected'])
            for problem in check['errors']:
                error(problem['code'], key, problem['message'])
        for item in spec['imports']:
            provider = store.releases.get(item['spec_sha256'])
            state = 'unresolved'
            if provider is not None:
                state = 'resolved'
                if (provider['project']['id'], provider['release']['version']) != (item['project_id'], item['version']):
                    state = 'mismatch'
                    error('IMPORT_PIN_MISMATCH', key, f"{item['id']}: the pinned digest is another project or version.")
                missing = sorted({use['external_id'] for use in item['uses']} - set(provider['exports']))
                if missing:
                    state = 'not_exported'
                    error('NOT_EXPORTED', key, f"{item['id']}: the pinned release does not export {', '.join(missing)}.")
            entry['imports'].append(dict(id=item['id'], project_id=item['project_id'], version=item['version'], state=state))
        if len(errors) > known:
            entry['status'] = 'fail'
        elif entry['link'] == 'unknown' or entry['approvals'] == 'unknown' or any(i['state'] == 'unresolved' for i in entry['imports']):
            entry['status'] = 'unknown'
        releases.append(entry)

    # A valid successor always has a numerically smaller baseline version. Resolve authority in that
    # order, without recursion or dependence on file arrival. Local approval details stay visible.
    by_digest = {entry['spec_sha256']: entry for entry in releases}
    for entry in sorted(releases, key=lambda r: (version_tuple(r['version']), r['spec_sha256'])):
        previous = store.releases[entry['spec_sha256']]['release']['previous']
        baseline_entry = by_digest.get(previous['spec_sha256']) if previous is not None else None
        if entry['status'] == 'fail' or baseline_entry is None:
            continue
        if baseline_entry['status'] == 'fail':
            entry['status'] = 'fail'
            error('BASELINE_NOT_ACCEPTED', entry['spec_sha256'],
                  f"The baseline {previous['spec_sha256']} does not pass its release chain.")
        elif baseline_entry['status'] == 'unknown':
            entry['status'] = 'unknown'

    passed = {entry['spec_sha256'] for entry in releases if entry['status'] == 'pass'}
    roots = genesis_of(store)
    projects = []
    for project_id in sorted({spec['project']['id'] for spec in store.releases.values()}):
        members = {key: spec for key, spec in store.releases.items() if spec['project']['id'] == project_id}
        accepted = sorted(((key, spec) for key, spec in members.items() if key in passed), key=head_order)
        geneses = sorted(key for key, spec in members.items() if spec['release']['previous'] is None)
        pin = pins.get(project_id)
        if pin is not None:
            genesis = dict(spec_sha256=pin, pinned=True)
            named = store.releases.get(pin)
            if named is not None and (named['project']['id'] != project_id or named['release']['previous'] is not None):
                error('INVALID_GENESIS_PIN', project_id, f'The pinned digest {pin} is held, and it is not a genesis of {project_id}.')
            # Only the pinned chain supplies the accepted head. A pin that names nothing held leaves that chain
            # open, as any absent baseline does: nothing is accepted, and nothing is wrong.
            accepted = [(key, spec) for key, spec in accepted if roots[key] == pin]
        elif len(geneses) > 1:
            genesis = dict(spec_sha256=None, pinned=False)
            error('MULTIPLE_GENESIS', project_id,
                  f'{len(geneses)} geneses of {project_id} are held and none is pinned. Each is governed by its own keys; '
                  'pin the trusted one to settle which chain supplies the accepted head.')
            accepted = []
        else:
            genesis = dict(spec_sha256=geneses[0] if geneses else None, pinned=False)
        heads = sorted(((key, spec) for key, spec in members.items()
                        if not any(successor in members for successor in successors.get(key, []))), key=head_order)
        top = heads[0][1]['release']['version']
        tied = [key for key, spec in heads if spec['release']['version'] == top]
        if len(tied) > 1:
            error('FORKED_HEAD', project_id,
                  f'{len(tied)} different releases claim version {top}. Each stays verifiable by its digest; '
                  'a later release that names one of them settles the fork.')
        projects.append(dict(project_id=project_id, releases=len(members),
                             head=dict(version=top, spec_sha256=heads[0][0]),
                             accepted_head=dict(version=accepted[0][1]['release']['version'], spec_sha256=accepted[0][0]) if accepted else None,
                             genesis=genesis, tied_heads=tied if len(tied) > 1 else [],
                             orphaned_heads=[key for key, spec in heads if spec['release']['version'] != top]))
    # A pinned project with no held release is expected and absent: nothing is wrong, and nothing was verified.
    held = {project['project_id'] for project in projects}
    missing = [dict(project_id=project_id, pinned_genesis=pin) for project_id, pin in sorted(pins.items()) if project_id not in held]
    rejected = store.rejected + store.misnamed_approvals()
    # A store with no release verified nothing: a wrong folder must not read as a pass.
    open_ends = bool(rejected) or bool(missing) or not releases or any(r['status'] == 'unknown' for r in releases)
    return dict(format='axiomspec-store-check/0.2', status='fail' if errors else 'incomplete' if open_ends else 'pass',
                releases=releases, projects=projects, missing_projects=missing, errors=sorted(errors, key=lambda e: (e['code'], e['subject'], e['message'])),
                rejected_files=sorted(rejected, key=lambda r: r['path']),
                limitations=['The verdict covers the files supplied. An absent baseline, ancestor or provider leaves a release unknown, not accepted.',
                             'A release passes only when its own checks and its baseline chain pass.',
                             'A genesis is governed by its own keys, so only a pin received through a trusted channel makes it trusted. '
                             'With a pin, every other genesis of the project fails and the accepted head descends from the pinned genesis; '
                             'a pin of a project with no held release leaves the store incomplete. '
                             'Without one, the genesis of a project is reported as unpinned, and two geneses of one project leave it without an accepted head.',
                             'A fork is reported when two releases hold the highest version of a project. Settling it is a decision; the store never deletes a file.',
                             'The head of a project is its highest version, whatever its status. The accepted head is its highest release that passes; it is null when none does.',
                             'Nothing here says a store is complete or current: an absent newer release cannot be detected from the files present.'])


def trusted_heads(store, report):
    """The releases that stand for each project, and the projects left out: (project id -> digests, excluded).

    It is the accepted head alone. When none passes, an unpinned project is represented by its preferred head,
    and a pinned project by every head of its trusted chain: the releases that descend from the pinned genesis,
    held or named by digest, and that no other release of that chain names as its baseline. None is preferred
    over another, so a higher release on one branch cannot hide another branch. A release with invalid
    references, or whose chain reaches a link that does not name its baseline by version and digest, is never
    examined and does not hide its baseline; nor does a refused release hide one that is not refused. A project
    with two unpinned geneses, with no held release under its pin or none at all, or whose candidates are all
    invalid, is left out with the reason.
    """
    refused = {(e['code'], e['subject']) for e in report['errors']}
    failed = {entry['spec_sha256'] for entry in report['releases'] if entry['status'] == 'fail'}
    roots = genesis_of(store)
    # Its links cannot be followed, or its chain reaches a link that names another release than it describes:
    # it can neither stand for its project nor stand in front of its baseline.
    invalid = {e['subject'] for e in report['errors'] if e['code'] == 'REFERENCE_ERRORS'}
    invalid |= {key for key, root in roots.items() if root is None}

    def heads_of(members):
        usable = {key: spec for key, spec in members.items() if key not in invalid}
        # A refused release stands only when every usable one is refused, as when none is approved yet.
        if any(key not in failed for key in usable):
            usable = {key: spec for key, spec in usable.items() if key not in failed}
        named = {spec['release']['previous']['spec_sha256'] for spec in usable.values() if spec['release']['previous']}
        return [key for key, _ in sorted(((key, spec) for key, spec in usable.items() if key not in named), key=head_order)]

    chosen, excluded = {}, []
    for project in report['projects']:
        project_id = project['project_id']
        if project['accepted_head'] is not None:
            chosen[project_id] = [project['accepted_head']['spec_sha256']]
        elif ('MULTIPLE_GENESIS', project_id) in refused:
            excluded.append(dict(project_id=project_id, reason='MULTIPLE_GENESIS'))
        elif not project['genesis']['pinned']:
            heads = heads_of({key: spec for key, spec in store.releases.items() if spec['project']['id'] == project_id})
            preferred = project['head']['spec_sha256']
            if heads:
                chosen[project_id] = [preferred if preferred in heads else heads[0]]
            else:
                excluded.append(dict(project_id=project_id, reason='ALL_RELEASES_INVALID'))
        elif ('INVALID_GENESIS_PIN', project_id) in refused:
            excluded.append(dict(project_id=project_id, reason='INVALID_GENESIS_PIN'))
        else:
            pin = project['genesis']['spec_sha256']
            chain = {key: spec for key, spec in store.releases.items()
                     if spec['project']['id'] == project_id and roots[key] == pin}
            heads = heads_of(chain)
            if heads:
                chosen[project_id] = heads
            else:
                excluded.append(dict(project_id=project_id, reason='ALL_RELEASES_INVALID' if chain else 'TRUSTED_GENESIS_NOT_HELD'))
    excluded += [dict(project_id=m['project_id'], reason='TRUSTED_GENESIS_NOT_HELD') for m in report['missing_projects']]
    return chosen, sorted(excluded, key=lambda e: e['project_id'])


def consumer_heads(store, report=None, trusted=None):
    """The releases of each project that others are measured against: digest -> specification.

    It is the accepted head, the highest release that passes. A refused or unapproved release never stands
    for its project while an accepted one exists. When none passes, an unpinned project gives its preferred
    head and a pinned project every head of its trusted chain (see trusted_heads). A release with invalid
    references or a mismatched link is never one of them, and it does not hide its baseline; nor does a refused
    release hide one that is not refused.
    """
    chosen, _ = trusted_heads(store, report or verify(store, trusted))
    return {key: store.releases[key] for keys in chosen.values() for key in keys}


def impact(store, baseline, candidate, report=None, trusted=None):
    """AX-L-011: which specifications in the store a provider's step from `baseline` to `candidate` reaches.

    `report` is the verdict on the store when the caller already holds it; otherwise it is computed with the
    genesis pins in `trusted`.

    A use is reached at the highest level of any change whose subject it is or whose declared links lead to it.
    A reached local requirement scores as a dependent does within one specification (AX-L-009): its weight
    times the smaller of the dependent cap and the factor of that level.
    """
    comparison = release_diff.compare(baseline, candidate)
    provider = candidate['project']['id']
    level = {}
    indexes = (release_diff.Index(baseline), release_diff.Index(candidate))
    for change in comparison['changes']:
        touched = {change['subject_id']}
        for index in indexes:
            touched |= index.requirements(change['subject_id']) or set()
        for subject in touched:
            if LEVELS[change['level']] > LEVELS[level.get(subject, 'none')]:
                level[subject] = change['level']
    withdrawn = set(baseline['exports']) - set(candidate['exports'])
    chosen, excluded = trusted_heads(store, report or verify(store, trusted))
    consumers = []
    # A pinned project with no accepted head gives one entry per examined release and import.
    for key, spec in sorted((key, store.releases[key]) for keys in chosen.values() for key in keys):
        if spec['project']['id'] == provider:
            continue
        index = release_diff.Index(spec)
        units = spec['project']['weight_minor_units']
        for item in spec['imports']:
            if item['project_id'] != provider:
                continue
            uses, factor = [], {}
            for use in item['uses']:
                reached = 'major' if use['external_id'] in withdrawn else level.get(use['external_id'])
                if reached is None:
                    continue
                uses.append(dict(external_id=use['external_id'], level=reached, local_ids=use['local_ids']))
                percent = min(release_diff.DEPENDENT_CAP_PERCENT, release_diff.FACTOR_PERCENT[reached])
                for local in use['local_ids']:
                    for rid in index.requirements(local) or set():
                        if index.nodes[rid]['status'] == 'active':
                            factor[rid] = max(factor.get(rid, 0), percent)
            score_minor = sum(index.nodes[rid]['data']['weight_minor'] * percent for rid, percent in factor.items())
            score_units = units * 100
            consumers.append(dict(
                project_id=spec['project']['id'], version=spec['release']['version'], spec_sha256=key,
                import_id=item['id'], pinned_version=item['version'],
                pinned_to_baseline=item['spec_sha256'] == digest(canonical(baseline)),
                uses=uses,
                requirements=[dict(id=rid, weight_minor=index.nodes[rid]['data']['weight_minor'], factor_percent=factor[rid])
                              for rid in sorted(factor)],
                score_minor=score_minor, score_minor_units=score_units,
                score=f'{score_minor // score_units}.{score_minor % score_units:0{len(str(score_units)) - 1}d}'))
    return dict(format='axiomspec-impact/0.1', provider=dict(project_id=provider, baseline=baseline['release']['version'],
                                                             candidate=candidate['release']['version']),
                comparison=comparison['status'], required_step=comparison['required_step'], consumers=consumers,
                # The provider is never its own consumer: its baseline and candidate are supplied apart from the store.
                excluded=[e for e in excluded if e['project_id'] != provider],
                limitations=['When a release of a project in the supplied store passes, only one release of it is examined: its accepted head.',
                             'When none passes, a pinned project is examined at every head of its trusted chain, and an unpinned project at its preferred head. '
                             'A release descends from a pinned genesis when it names it by digest, held or not.',
                             'A release with invalid references, or whose chain reaches a link that does not name its baseline by version and digest, is never examined and does not hide its baseline, '
                             'nor does a refused release hide one that is not refused: a project with no other release to examine is listed in excluded.',
                             'A project with two unpinned geneses, or with no held release that descends from its pinned genesis, '
                             'is left out and listed in excluded: none of its releases can stand for it.',
                             'A consumer pinned to a release other than this baseline is reached by this step and by every step before it; compare from its pin for the full effect.',
                             'Only declared uses are followed. An undeclared dependency on the provider is not found.'])


def pinned(arguments):
    """Split leading --trusted-genesis PROJECT=DIGEST options from the rest: (pins, remaining arguments)."""
    texts, rest = [], list(arguments)
    while rest and (rest[0] == '--trusted-genesis' or rest[0].startswith('--trusted-genesis=')):
        option = rest.pop(0)
        if option == '--trusted-genesis':
            if not rest:
                raise ValueError('--trusted-genesis needs PROJECT=DIGEST')
            texts.append(rest.pop(0))
        else:
            texts.append(option.partition('=')[2])
    return parse_pins(texts), rest


def main(arguments):
    load_one = lambda name: strict_json(Path(name).read_bytes())
    command, (trusted, rest) = arguments[:1], pinned(arguments[1:])
    if command == ['verify'] and len(rest) >= 1:
        report = verify(load(rest), trusted)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return {'pass': 0, 'fail': 2, 'incomplete': 3}[report['status']]
    if command == ['impact'] and len(rest) >= 3:
        print(json.dumps(impact(load(rest[2:]), load_one(rest[0]), load_one(rest[1]), trusted=trusted), ensure_ascii=False, indent=2))
        return 0
    print('Usage: python3 qa/release_store.py verify [--trusted-genesis PROJECT=DIGEST]... <file-or-directory>...\n'
          '       python3 qa/release_store.py impact [--trusted-genesis PROJECT=DIGEST]... <provider-baseline.json> <provider-candidate.json> <file-or-directory>...',
          file=sys.stderr)
    return 4


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as exc:
        print(f'{type(exc).__name__}: {exc}', file=sys.stderr)
        sys.exit(4)
