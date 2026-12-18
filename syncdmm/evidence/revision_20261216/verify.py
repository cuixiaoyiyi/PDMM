"""Verify RQ3 data parameters, join the 20-app inventory to RQ4, and replay RQ4."""
import gzip
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import finish_cost as cost
from finish_cost import POLICY, check, decode, digest, index, nat, read, rows

PANEL = HERE / 'results'
COST = HERE / 'cost_verified'
LIFE = ('fixed', 'hsm')
CELLS = [(lc, policy) for lc in LIFE for policy in POLICY]
# Attempted, previous, current, common, and current without input diagnostics.
SAMPLES = {'Main': (211, 210, 206, 206, 203), 'Expanded': (94, 64, 85, 63, 15)}


def bodies(records):
    by = defaultdict(dict)
    for r in records:
        key = r['label'], r['lifecycle'], r['policy']
        component = r['component']
        check(r['validation'] == 'ok' and component not in by[key], ('body', key, component))
        formals, arrays, units = (nat(r[k]) for k in ('formals', 'epoch_arrays', 'units'))
        check(arrays <= formals and units, ('invalid body', key, component))
        by[key][component] = r['kind'], formals, arrays, units
    return dict(by)


def total(group, column=1):
    return sum(v[column] for v in group.values())


def reductions(panel, version, group, hashes, data):
    for lc in LIFE:
        base = [data[h][lc, 'perarg'] for h in hashes]
        for pol in ('rules', 'pertype'):
            alt = [data[h][lc, pol] for h in hashes]
            pairs = list(zip(base, alt))
            pct = [100 * (b - a) / b for b, a in pairs if b > 0]
            yield dict(panel=panel, version=version, cohort=group,
                       scope='resolved', lifecycle=lc, policy=pol,
                       n=len(base), positive=len(pct),
                       perarg=sum(base) if pairs else None, alternative=sum(alt) if pairs else None,
                       aggregate_pct=100 * (sum(base) - sum(alt)) / sum(base) if sum(base) else None,
                       mean_pct=statistics.mean(pct) if pct else None,
                       median_pct=statistics.median(pct) if pct else None,
                       lower=sum(a < b for b, a in pairs), equal=sum(a == b for b, a in pairs),
                       higher=sum(a > b for b, a in pairs))


def reduce_panel(panel, matches, current, flagged):
    disposition = {(True, True): 'common', (False, True): 'new_only',
                   (True, False): 'old_only', (False, False): 'neither'}
    previous = {}
    for r in matches:
        h = r['apk_sha256']
        if nat(r['old_trusted_cells']) == 6:
            previous[h] = {(lc, p): nat(r[f'old_{lc}_{p}']) for lc, p in CELLS}
        check(r['match'] == disposition[h in previous, h in current], 'cohort attribution')
    common = previous.keys() & current.keys()
    clean = current.keys() - flagged
    counts = len(matches), len(previous), len(current), len(common), len(clean)
    check(counts == SAMPLES[panel], (panel, counts))

    for version, data in [('old', previous), ('new', current)]:
        for name, group in [('all', data.keys()), ('common', common), (version + '_only', data.keys() - common)]:
            for r in reductions(panel, version, name, sorted(group), data):
                if version == 'new' and name == 'all' and r['policy'] == 'rules':
                    print(f"{panel} {r['lifecycle']} ({r['n']} APKs): "
                          f"{r['perarg']:,} PerArg -> {r['alternative']:,} Rules. "
                          f"Reduction {r['aggregate_pct']:.2f}% pooled, {r['mean_pct']:.2f}% mean, "
                          f"{r['median_pct']:.2f}% median. {r['lower']} apps reduced.")
                yield r

    clean_hsm = next(r for r in reductions(panel, 'new', 'clean', clean, current)
                     if r['lifecycle'] == 'hsm' and r['policy'] == 'rules')
    print(f"  HSM without input diagnostics ({len(clean)} APKs): {clean_hsm['aggregate_pct']:.2f}% pooled.")
    if panel == 'Expanded':
        top = sorted(current.values(), key=lambda x: x['hsm', 'perarg'], reverse=True)
        base = [x['hsm', 'perarg'] for x in top]
        print(f"  HSM top three share {100 * sum(base[:3]) / sum(base):.2f}%, "
              f"largest {100 * base[0] / sum(base):.2f}%, "
              f"largest reduction {100 * (1 - top[0]['hsm', 'rules'] / base[0]):.2f}%.")


def verify_panel():
    certificate = read(PANEL / 'verified.json')
    files = {'matches.csv', 'components.csv.gz', 'fingerprint.json', 'resources.csv', 'reductions.csv'}
    check({k: digest((PANEL / k).read_bytes()) for k in files} == certificate['files'], 'panel hashes')
    proof = read(COST / 'provenance.json')
    check(read(PANEL / 'fingerprint.json') == proof['panel_fingerprint']
          and all(certificate['files'][k] == proof['cohort_files'][k] for k in ('matches.csv', 'reductions.csv')),
          'panel identity')
    matches = rows(PANEL / 'matches.csv')
    metadata = index(rows(PANEL / 'resources.csv'), 'label')
    labels = index(matches, 'label')
    check(len(index(matches, 'apk_sha256')) == certificate['attempts'] == 305
          and labels.keys() == metadata.keys(), 'first attempts')
    records = decode(gzip.decompress((PANEL / 'components.csv.gz').read_bytes()))
    by = bodies(records)
    accepted = {r['label'] for r in matches if r['reason'] == 'accepted'}
    check(len(records) == certificate['bodies'] == 38913 and len(accepted) == certificate['complete'] == 291
          and set(by) == {(a, lc, p) for a in accepted for lc, p in CELLS}, 'six nonempty exports')
    check(Counter(r['panel'] for r in matches if r['label'] in accepted) == certificate['accepted_by_panel'],
          'accepted counts')
    print(f"RQ3: {len(accepted)}/{len(matches)} first attempts, {len(records):,} validated bodies.")
    recomputed = []
    for panel in SAMPLES:
        subset = [r for r in matches if r['panel'] == panel]
        current, flagged = {}, set()
        for r in subset:
            a, h = r['label'], r['apk_sha256']
            check(not r['audit_error'], 'unresolved export')
            if a not in accepted:
                check(all(not r[f'new_{lc}_{p}'] for lc, p in CELLS), 'excluded totals')
                continue
            info = metadata[a,]
            check(r['status'] == info['status'] == 'ok' and r['exit'] == info['exit_code'] == '0'
                  and nat(info['n_other_errors']) == 0, 'accepted status')
            if nat(info['n_diagnostics']):
                flagged.add(h)
            current[h] = {}
            for lc, p in CELLS:
                group = by[a, lc, p]
                check(group.keys() == by[a, lc, 'perarg'].keys(), ('unpaired components', a, lc, p))
                current[h][lc, p] = total(group)
                check(current[h][lc, p] == nat(r[f'new_{lc}_{p}']), ('app total', a, lc, p))
        recomputed.extend(reduce_panel(panel, subset, current, flagged))
    reference = rows(PANEL / 'reductions.csv')
    keys = 'panel', 'version', 'cohort', 'lifecycle', 'policy'
    check(len(recomputed) == 48 and index(decode(cost.encode(recomputed)), *keys) == index(reference, *keys),
          '48 reduction rows')

    retries = read(PANEL / 'retries.json')
    check(set(retries) == {'large__antennapod', 'corpus__fr.neamar.kiss'}, 'retry sample')
    for a, retry in retries.items():
        original = labels[a,]
        check(a not in accepted and not retry['included_in_primary'] and retry['result'] == 'ok'
              and original['apk_sha256'] == retry['original_apk']
              and original['receipt_sha256'] == retry['first_receipt_sha256'], 'retry identity')
    verify_membership(by, labels, proof, certificate['overlap_checks'])


def verify_membership(panel, matches, proof, overlap):
    apps = proof['plan']['apps']
    check(len(apps) == 20, 'membership sample')
    for a, h in apps.items():
        first = matches['real__' + a,]
        check(first['panel'] == 'Main' and first['apk_sha256'] == h and
              all(first[k] == proof['inputs'][a][k] for k in ('receipt_sha256', 'raw_sha256')),
              '20-app input identity')

    def compare_exports(tag, schedules):
        root = HERE / 'membership'
        entries = bodies(rows(root / (tag + '_components.csv')))
        summary = index(rows(root / (tag + '_inventory.csv')), 'label', 'lifecycle', 'policy')
        check(entries.keys() == summary.keys() == {(a, lc, p) for a in apps for lc in schedules for p in POLICY},
              'membership cells')
        for key, group in entries.items():
            r = summary[key]
            a, lc, p = key
            check(r['apk'] == apps[a] and r['runtime'] == '29' and nat(r['target']) == proof['plan']['targets'][a]
                  and nat(r['entries']) == len(group) and nat(r['invalid']) == 0
                  and nat(r['formals']) == total(group) and nat(r['arrays']) == total(group, 2), key)
        return entries

    off = compare_exports('off', LIFE)
    on = compare_exports('on', ['hsm'])
    shared = {(a, lc, p): panel['real__' + a, lc, p] for a in apps for lc, p in CELLS}
    check(shared == bodies(rows(COST / 'inventory.csv')) and sum(map(len, shared.values())) == overlap == 2748,
          'structural and cost inventory')
    check(shared == {**off, **on} and sum(map(len, on.values())) == 1341, 'independent inventory')
    for name, source, lc in [('Fixed', off, 'fixed'), ('HSM off', off, 'hsm'), ('HSM on', on, 'hsm')]:
        perarg, pertype, rules = [sum(total(source[a, lc, p]) for a in apps) for p in POLICY]
        arrays = sum(total(source[a, lc, 'rules'], 2) for a in apps)
        reduced = sum(total(source[a, lc, 'rules']) < total(source[a, lc, 'perarg']) for a in apps)
        print(f"  {name}: PerArg {perarg:,}, PerType {pertype:,}, Rules {rules:,} "
              f"({arrays} state arrays), {reduced}/20 apps reduced.")

    added, changed = [], []
    for key, group in on.items():
        a, _, p = key
        check(group.keys() == off[key].keys(), 'HSM class sets')
        for component, (kind, formals, arrays, units) in group.items():
            old_kind, old_formals, old_arrays, old_units = off[key][component]
            check(kind == old_kind and arrays == old_arrays, 'component identity or arrays')
            if formals != old_formals:
                check(p == 'perarg' and kind == 'ACT' and formals == old_formals + 1, 'unexpected formal change')
                added.append(a)
            if p == 'rules' and units != old_units:
                changed.append(a)
    sizes = [sum(total(data[a, 'hsm', 'rules'], 3) for a in apps) for data in (off, on)]
    check((len(added), len(set(added)), len(changed), len(set(changed))) == (33, 5, 82, 15)
          and sizes == [98267, 101353], 'membership effects')


if __name__ == '__main__':
    verify_panel()
    cost.verify(COST)
