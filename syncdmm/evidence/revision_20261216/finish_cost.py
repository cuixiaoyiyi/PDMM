"""Replay RQ4 from the exported observations. No JVM or external files are needed."""
import argparse
import csv
import hashlib
import io
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


GEN_SHA = '22b99e387cd61da9c6cdb033da6279b13bcd4931b8f1411bfff44d2fd7bff1bc'
POLICY = ('perarg', 'pertype', 'rules')
STAGES = {'timed': 'schedule', 'count': 'counters'}
PLAN_SHA = 'd12f708be04e3e186ad9c7688f02f07afc99a2775080fdbd59280d8619a72ec7'
FP_SHA = 'a2c4ea4d160bcf904d63a8ddead6b1fb22a7ad9d95edf03db0cf83a41023484b'
CONFIGS = ('fixed/perarg', 'fixed/pertype', 'fixed/rules', 'hsm/perarg', 'hsm/rules')
BASE = CONFIGS[0]
WALL, VISIT, HEAP = 'external_wall_seconds', 'visited_units_sum', 'forced_gc_after_heap_bytes'
METRICS = (WALL, HEAP, 'forced_gc_call_seconds', 'forced_gc_notification_wait_seconds',
           'forced_gc_total_overhead_seconds', 'forced_major_gc_confirmed_count', 'formals',
           'generation_solve_gc_notification_count', 'generation_solve_major_gc_notification_count',
           'generation_solve_peak_after_any_gc_bytes', 'java_analysis_seconds',
           'reported_live_any_mib', 'reported_live_major_or_final_mib', 'reported_major_gc_count',
           'root_working_set_bytes', VISIT, 'tree_sampled_working_set_bytes')
OUTCOMES = ('root_returns', 'exceptions', 'length_limits', 'other_leaves')
COUNTERS = OUTCOMES + ('skipped_budget_edges', 'rejected_if_tests', 'admitted_work_items')
MAJOR = 'generation_solve_peak_after_major_gc_bytes'
MED = statistics.median
PROTOCOL = {'xmx': '12g', 'timeout': 1800, 'maxpaths': 500, 'sample_interval': .5, 'serial': True}


def check(ok, name):
    if not ok:
        raise ValueError(name)


def read(path):
    return json.loads(path.read_bytes())


def digest(b):
    return hashlib.sha256(b).hexdigest()


def js(x):
    return (json.dumps(x, indent=2, sort_keys=True, allow_nan=False) + '\n').encode()


def decode(b):
    with io.StringIO(b.decode('utf-8-sig'), newline='') as f:
        rows = csv.DictReader(f, strict=True)
        check(rows.fieldnames and len(set(rows.fieldnames)) == len(rows.fieldnames), 'CSV header')
        data = list(rows)
    check(all(None not in r and None not in r.values() for r in data), 'CSV shape')
    return data


def rows(path):
    return decode(path.read_bytes())


def encode(data):
    f = io.StringIO(newline='')
    w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator='\n')
    w.writeheader()
    w.writerows(data)
    return f.getvalue().encode()


def index(data, *cols):
    out = {}
    for r in data:
        k = tuple(str(r[x]) for x in cols)
        check(k not in out, 'duplicate ' + repr(k))
        out[k] = r
    return out


def number(v):
    x = float(v)
    check(math.isfinite(x) and x >= 0, 'invalid measurement')
    return x


def nat(v):
    n = int(v)
    check(n == number(v), 'integer count')
    return n


def agrees(a, b, where):
    if a in ('', None) or b in ('', None):
        check(a in ('', None) and b in ('', None), where)
    else:
        check(math.isclose(float(a), float(b), rel_tol=1e-13, abs_tol=1e-14), where)


def signed_rank(diff):
    """Conditional signed-rank distribution by subset sums of doubled tied ranks."""
    freq = Counter(abs(x) for x in diff if x)
    ways = [1]
    ranks = {}
    n = 0
    for magnitude, size in sorted(freq.items()):
        step = 2*n + size + 1
        ranks[magnitude] = step
        for _ in range(size):
            ways.extend([0] * step)
            for k in range(len(ways) - 1, step - 1, -1):
                ways[k] += ways[k-step]
        n += size
    positive = sum(ranks[x] for x in diff if x > 0)
    total = n * (n+1)
    check(len(ways) == total + 1 and sum(ways) == 2**n, 'signed ranks')
    tail = abs(2*positive - total)
    return n, sum(w for k, w in enumerate(ways) if abs(2*k - total) >= tail) / 2**n


def paired(timing):
    g = defaultdict(list)
    for r in timing:
        g[r['label'], r['config']].append(r)
    apps = sorted({a for a, c in g})
    check(len(apps) == 20 and len(timing) == 500 and len(g) == 100, 'paired coverage')
    med = {}
    for a in apps:
        for c in CONFIGS:
            runs = g[a, c]
            check(sorted(nat(r['rep']) for r in runs) == list(range(1, 6)), 'repeat coverage')
            med[a, c] = {m: MED(number(r[m]) for r in runs) for m in METRICS}
    results = []
    for m in METRICS:
        for c in CONFIGS[1:]:
            x, y = ([med[a, key][m] for a in apps] for key in (BASE, c))
            diff = [v-u for u, v in zip(x, y)]
            nz, p = signed_rank(diff)
            results.append(dict(metric=m, candidate=c, pairs=len(x), nonzero=nz, base=MED(x),
                                alternative=MED(y), lower=sum(d < 0 for d in diff),
                                higher=sum(d > 0 for d in diff), median_difference=MED(diff),
                                median_paired_ratio=MED(v/u for u, v in zip(x, y)) if all(x) else None,
                                p=p, holm=None))
    check(len(results) == 68, 'comparison family')
    last = 0
    for k, r in enumerate(sorted(results, key=lambda q: q['p'])):
        last = max(last, min(1.0, (len(results) - k)*r['p']))
        r['holm'] = last
    app_medians = [dict(label=a, config=c, **v) for (a, c), v in med.items()]
    within = {m: MED(med[a, CONFIGS[4]][m]/med[a, CONFIGS[3]][m] for a in apps)
              for m in (WALL, VISIT, HEAP)}
    return results, app_medians, within


def components(inv):
    by = defaultdict(dict)
    check(len(index(inv, 'label', 'lifecycle', 'policy', 'component')) == 2748, 'structural entries')
    for r in inv:
        check(r['validation'] == 'ok', 'invalid Jimple body')
        c = r['lifecycle'] + '/' + r['policy']
        by[r['label'], c][r['component']] = (r['kind'], nat(r['formals']))
    apps = {a for a, c in by}
    check(len(apps) == 20 and len(by) == 120, 'all six exports')
    for lc, expected in [('fixed', 469), ('hsm', 447)]:
        for pol in POLICY:
            c = lc + '/' + pol
            check(sum(len(by[a, c]) for a in apps) == expected, 'structural denominator')
            for a in apps:
                check(by[a, c] and by[a, c].keys() == by[a, lc+'/rules'].keys(), (a, c))
                check(by[a, c].keys() <= by[a, BASE].keys(), 'hosted component set')
    check(sum(len(by[a, c]) for a in apps for c in CONFIGS) == 2301, 'five cost configurations')
    return by


def component_counts(r):
    v = {k: nat(r[k]) for k in COUNTERS}
    n = v['admitted_work_items']
    check(0 < n <= 500 and n == sum(v[k] for k in OUTCOMES), 'counter partition or budget')
    check(not v['skipped_budget_edges'] or n == 500, 'skipped edge below budget')
    return v


def intervals(jobs):
    last = None
    for r in jobs:
        start, stop, sealed = (datetime.fromisoformat(r[k]) for k in ('started_at', 'ended_at', 'seal_time'))
        check(start.tzinfo and stop.tzinfo and start < stop <= sealed and (not last or last <= start),
              'overlapping or out-of-order slots at ' + r['slot'])
        last = sealed


def leaf_summary(parts, ranges):
    by = defaultdict(list)
    for r in parts:
        by[r['label'], r['config']].append(r)
    check(len(parts) == 2301 and len(by) == 100 and set(by) == set(ranges), 'counter coverage')
    totals = {}
    for key, group in by.items():
        check(len(index(group, 'component')) == len(group), 'repeated component')
        counts = [component_counts(r) for r in group]
        s = {k: sum(r[k] for r in counts) for k in COUNTERS}
        v = sum(nat(r['visited_units']) for r in group)
        lo, hi = min(ranges[key]), max(ranges[key])
        s.update(entries=len(group), formals=sum(nat(r['formals']) for r in group), visited_units_sum=v,
                 within_range=int(lo <= v <= hi), entries_without_return=sum(r['root_returns'] == 0 for r in counts),
                 entries_at_cap=sum(r['admitted_work_items'] == 500 for r in counts),
                 entries_skipping=sum(r['skipped_budget_edges'] > 0 for r in counts),
                 runs_with_exceptions=int(s['exceptions'] > 0), runs_skipping=int(s['skipped_budget_edges'] > 0))
        totals[key] = s
    return totals


def unit_ranges(timing):
    ranges = defaultdict(list)
    for r in timing:
        ranges[r['label'], r['config']].append(number(r[VISIT]))
    check(len(ranges) == 100 and all(len(v) == 5 for v in ranges.values()), 'timed ranges')
    return ranges


def summarize(files):
    proof = json.loads(files['provenance.json'])
    plan = proof['plan']
    check(proof['plan_sha256'] == PLAN_SHA and proof['fingerprint_sha256'] == FP_SHA
          and proof['generator'] == plan['inputs']['Gen8.java'] == GEN_SHA, 'provenance')
    check(proof['protocol'] == PROTOCOL and len(proof['seal_files']) == 600, 'protocol and jobs')
    data = {f[:-4]: decode(b) for f,b in files.items() if f.endswith('.csv')}
    by = components(data['inventory'])
    jobs = data['jobs']
    intervals(jobs)
    check(datetime.fromisoformat(proof['panel_last_end']) <= datetime.fromisoformat(jobs[0]['started_at']),
          'panel time overlap')
    expected = [(s, '%03d'%i, a, c, str(n)) for s, slots in STAGES.items()
                for i, (a, c, n) in enumerate(plan[slots], 1)]
    check(len(jobs) == 600 and [(j['stage'], j['slot'], j['label'], j['config'], j['rep']) for j in jobs]
          == expected, 'job schedule')
    logfiles, eventsets = defaultdict(list), defaultdict(list)
    for r in data['logs']:
        check((r['state'] == 'absent' and r['bytes'] == r['sha256'] == '') or
              (r['state'] in ('empty', 'nonempty') and (nat(r['bytes']) > 0) == (r['state'] == 'nonempty')
               and len(r['sha256']) == 64 and (r['state'] != 'empty' or r['sha256'] == digest(b''))),
              'log state')
        logfiles[r['stage'], r['slot']].append(r)
    for r in data['gc_events']:
        eventsets[r['slot']].append(r)
    check(len(logfiles) == 600 and len(eventsets) == 500, 'event or log coverage')
    slots = {s: index(data[s], 'slot') for s in STAGES}
    check(len(slots['timed']) == 500 and len(slots['count']) == 100
          and all(nat(r['rep']) == 0 for r in data['count']), 'slot coverage')
    detail = defaultdict(list)
    for s, n in [('timed', 11505), ('count', 2301)]:
        r = data[s+'_entries']
        check(len(index(r, 'label', 'config', 'rep', 'component')) == n, 'entry coverage')
        for x in r:
            detail[s, x['label'], x['config'], x['rep']].append(x)
    for j in jobs:
        stage, slot = j['stage'], j['slot']
        a, c = j['label'], j['config']
        m = slots[stage][slot,]
        check(j['apk_sha256'] == plan['apps'][a] == proof['inputs'][a]['apk_sha256']
              and nat(j['target']) == plan['targets'][a] == proof['inputs'][a]['target']
              and j['state'] == 'sealed_ok' and j['status'] == 'ok'
              and all(j[k] == m[k] for k in ('label', 'config', 'rep')), 'job attribution')
        seals = proof['seal_files'][stage + '/' + slot]
        check(seals['result.json'] == j['run_sha256'] and seals['resource.json'] == j['resource_sha256']
              and seals['inputs.json'] == j['inputs_sha256'], 'job hashes')
        check(number(j['sample_interval_s']) == PROTOCOL['sample_interval']
              and nat(j['timeout_s']) == PROTOCOL['timeout'], 'sampling protocol')
        group = detail[stage, a, c, j['rep']]
        expected_set = by[a, c]
        check(len(group) == len(expected_set) == nat(m['entries']) and
              {r['component']: nat(r['formals']) for r in group} == {k:v[1] for k,v in expected_set.items()}
              and nat(m['formals']) == sum(nat(r['formals']) for r in group)
              and nat(m[VISIT]) == sum(nat(r['visited_units']) for r in group), 'replay component joins')
        logs = logfiles[stage, slot]
        check(all(r['label'] == a for r in logs) and sum(r['kind'] == 'process' and r['state'] != 'absent'
              for r in logs) == 1, 'process log')
        err = [r for r in logs if r['kind'] == 'error']
        present = [r for r in err if r['state'] != 'absent']
        total_bytes = str(sum(nat(r['bytes']) for r in present)) if present else ''
        status = 'absent' if not present else ('empty' if total_bytes == '0' else 'nonempty')
        check(len(err) == max(1, len(present)) and nat(j['error_files']) == len(present)
              and j['error_bytes'] == total_bytes and j['error_state'] == m['error_state'] == status, 'error logs')
        if stage == 'timed':
            check(nat(m['error_log']) == int(status == 'nonempty') and
                  all(r['kind'] == expected_set[r['component']][0] for r in group), 'timed entry metadata')
            ev = eventsets[slot]
            stage_gc = [r for r in ev if r['in_generation_solve_window'] == 'true']
            majors = [r for r in stage_gc if r['major_action'] == 'true']
            forced = [r for r in ev if r['matches_probe_gc_request'] == 'true' and r['major_action'] == 'true']
            check(len(ev) == nat(m['gc_events']) and len(stage_gc) == nat(m['generation_solve_gc_notification_count'])
                  and len(majors) == nat(m['generation_solve_major_gc_notification_count'])
                  and nat(m['forced_major_gc_confirmed_count']) == 1 and forced
                  and nat(forced[-1]['heap_used_after_gc_bytes']) == nat(m[HEAP]), 'GC confirmation')
            for subset, name in [(stage_gc, METRICS[9]), (majors, MAJOR)]:
                check(max((nat(x['heap_used_after_gc_bytes']) for x in subset), default=None) ==
                      (nat(m[name]) if m[name] else None), 'GC peaks')
            check(bool(majors) != bool(m['generation_major_gc_missing_reason']), 'major GC missingness')
            check(abs(number(m[METRICS[2]]) + number(m[METRICS[3]]) - number(m[METRICS[4]])) < 1e-8,
                  'GC overhead')
    timing = data['timed']
    results, medians, within = paired(timing)
    count = leaf_summary(data['count_entries'], unit_ranges(timing))
    for r in data['count']:
        totals = count[r['label'], r['config']]
        check(all(nat(r[k]) == totals[k] for k in (*COUNTERS, VISIT, 'entries', 'formals')), 'counter totals')
    def summed(sub):
        return {k:sum(r[k] for r in sub) for k in sub[0]}
    configs = []
    for c in CONFIGS:
        group = [v for (a, key), v in count.items() if key == c]
        check(len(group) == 20, c)
        stats = summed(group)
        app = [r for r in medians if r['config'] == c]
        stats.update({'median_'+m: MED(r[m] for r in app) for m in METRICS})
        configs.append(dict(config=c, **stats))
    log_summary = {}
    for s in STAGES:
        sub = data[s]
        log_summary[s] = {k:sum(r['error_state'] == k for r in sub) for k in ('nonempty', 'empty', 'absent')}
        log_summary[s]['apps_nonempty'] = len({r['label'] for r in sub if r['error_state'] == 'nonempty'})
    xlog = Counter(('exception' if nat(r['exceptions']) else 'none') + '_' + r['error_state'] for r in data['count'])
    units = [nat(r['visited_units']) for r in data['timed_entries']]
    summary = dict(apps=len(plan['apps']), timings=len(timing), counts=len(count), all_six_entries=len(data['inventory']),
                   variable_cells=sum(min(v) != max(v) for v in unit_ranges(timing).values()),
                   timed_entries=len(units), above_500=sum(v > 500 for v in units), largest=max(units),
                   comparisons=len(results), holm_rejections=sum(r['holm'] <= .05 for r in results),
                   confirmed_final_major=sum(nat(r['forced_major_gc_confirmed_count']) for r in timing),
                   absent_stage_major=sum(not r[MAJOR] for r in timing), notifications=len(data['gc_events']),
                   counter_totals=summed(list(count.values())), logs=log_summary, count_log_cross_tab=dict(xlog),
                   count_log_agreement=xlog['exception_nonempty']+xlog['none_empty']+xlog['none_absent'],
                   within_hsm_rules_to_perarg=within, first_start=jobs[0]['started_at'], last_end=jobs[-1]['ended_at'],
                   overlaps=0, paired_unit='median of five repetitions per APK and configuration',
                   tests='Exact two-sided signed ranks, zeros excluded, tied mean ranks. Holm over 17 x 4.',
                   event_scope='Observed generation and solve notifications. Final major GC occupancy is separate.')
    return summary, configs, results, medians


def derived(raw):
    s, configs, comparisons, medians = summarize(raw)
    return {'summary.json': js(s), 'configurations.csv': encode(configs), 'app_medians.csv': encode(medians),
            'paired.csv': encode(comparisons)}


RAW = {'provenance.json'} | {k+'.csv' for k in
      ('timed', 'count', 'timed_entries', 'count_entries', 'inventory', 'gc_events', 'jobs', 'logs')}
DERIVED = {'summary.json', 'configurations.csv', 'app_medians.csv', 'paired.csv'}


def verify(path):
    manifest = read(path/'manifest.json')
    check(set(manifest['files']) == RAW | DERIVED | {'background.json'}, 'incomplete manifest')
    payload = {f:(path/f).read_bytes() for f in manifest['files']}
    check({f:digest(b) for f,b in payload.items()} == manifest['files'], 'file hashes')
    for f,b in derived({f:payload[f] for f in RAW}).items():
        check(payload[f] == b, 'replay mismatch: ' + f)
    summary = json.loads(payload['summary.json'])
    compare_runs(decode(payload['timed.csv']), decode(payload['count.csv']))
    no_returns(decode(payload['count_entries.csv']), decode(payload['inventory.csv']))
    check_load(json.loads(payload['background.json']), decode(payload['jobs.csv']), decode(payload['timed.csv']))
    report(summary, decode(payload['paired.csv']))
    return summary


def compare_runs(timing, counts):
    """Compare the count-only visit sum to the range and median of its five timed runs."""
    samples = unit_ranges(timing)
    observed = index(counts, 'label', 'config')
    check(samples.keys() == observed.keys(), 'incomplete count/timing pairs')
    buckets, differences = Counter(), []
    for key, row in observed.items():
        value, sample = nat(row[VISIT]), samples[key]
        buckets['below' if value < min(sample) else 'above' if value > max(sample) else 'inside'] += 1
        differences.append(value - MED(sample))
    mad = MED(map(abs, differences))
    check(buckets == {'below': 52, 'inside': 33, 'above': 15}, 'count/timing ranges')
    check((min(differences), max(differences), mad) == (-411, 408, 3.5), 'visit differences')
    print(f"Count visits vs timed range: {buckets['below']} below, {buckets['inside']} inside, "
          f"{buckets['above']} above. Median absolute difference from timed median {mad:g}, "
          f"signed range {min(differences):g} to {max(differences):+g}.")


def no_returns(entries, inventory):
    kinds = {(r['label'], r['component'], r['lifecycle'] + '/' + r['policy']): r['kind'] for r in inventory}
    groups = defaultdict(set)
    for row in entries:
        if not nat(row['root_returns']):
            check(nat(row['skipped_budget_edges']) == 0, 'skipped edge in zero-return entry')
            a, name, c = row['label'], row['component'], row['config']
            groups[a, name, kinds[a, name, c]].add(c)
    check(all(configs == set(CONFIGS) for configs in groups.values()), 'no-return configurations')
    check(len({a for a, _, _ in groups}) == 6 and
          Counter(k for _, _, k in groups) == {'RCV': 13, 'PRV': 8}, 'no-return component kinds')


def check_load(background, jobs, timing):
    intervals = [(datetime.fromisoformat(a), datetime.fromisoformat(b))
                 for a, b in background['intervals_utc']]
    excluded = []
    for j in jobs:
        if j['stage'] == 'timed':
            start, end = (datetime.fromisoformat(j[k]) for k in ('started_at', 'ended_at'))
            if any(start < b and a < end for a, b in intervals):
                excluded.append(j['slot'])
    check(excluded == background['excluded_slots'] and len(excluded) == 7, 'background overlap')
    cells = defaultdict(list)
    for r in timing:
        if r['slot'] not in excluded:
            cells[r['label'], r['config']].append(number(r[WALL]))
    check(len(cells) == 100 and min(map(len, cells.values())) == background['minimum_remaining'] == 4,
          'coverage after exclusions')
    apps = {a for a, _ in cells}
    ratios = {c: MED(MED(cells[a, c]) / MED(cells[a, BASE]) for a in apps) for c in CONFIGS}
    for c in CONFIGS:
        agrees(ratios[c], background['wall_ratios'][c], 'sensitivity ratio')
    print(f"Excluding {len(excluded)} background overlaps: HSM/Rules wall ratio {ratios['hsm/rules']:.3f}.")


def report(summary, paired_rows):
    tests = index(paired_rows, 'metric', 'candidate')
    rejected = Counter(r['metric'] for r in paired_rows if number(r['holm']) <= .05)
    check(rejected == {VISIT: 3, HEAP: 4, 'formals': 2}, 'Holm rejections')
    check(all(number(tests[WALL, c]['holm']) == 1 for c in CONFIGS[1:]), 'wall tests')
    print(f"RQ4: {summary['timings']} timed and {summary['counts']} counting runs. "
          f"{summary['holm_rejections']}/{summary['comparisons']} Holm rejections, none for wall time.")
    for c in CONFIGS[1:]:
        ratios = [number(tests[m, c]['median_paired_ratio']) for m in (WALL, VISIT, HEAP)]
        print(f"  {c} vs {BASE}: wall {ratios[0]:.3f}, visits {ratios[1]:.3f}, final heap {ratios[2]:.5f}")
    within = summary['within_hsm_rules_to_perarg']
    print(f"  Within HSM, Rules vs PerArg: wall {within[WALL]:.3f}, visits {within[VISIT]:.3f}.")
    t = summary['counter_totals']
    print(f"{t['root_returns']:,}/{t['admitted_work_items']:,} returns, {t['exceptions']:,} exceptions, "
          f"{t['length_limits']} length limits, {t['other_leaves']:,} other stops. "
          f"{t['skipped_budget_edges']:,} skipped edges and "
          f"{t['entries_without_return']}/{t['entries']:,} analyses without returns.")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', type=Path, default=Path(__file__).resolve().parent / 'cost_verified',
                        metavar='DIR', help='cost tables and manifest (default: adjacent cost_verified)')
    verify(parser.parse_args().verify)
