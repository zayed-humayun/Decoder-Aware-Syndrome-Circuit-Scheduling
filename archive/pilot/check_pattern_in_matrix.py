import re, sys, collections, itertools
t = open(sys.argv[1]).read()
def arr1(name):
    m = re.search(name + r'\[\d+\]\s*=\s*\{([^}]*)\}', t)
    return [int(x) for x in m.group(1).split(',')]
def arr2(name):
    m = re.search(name + r'\[\d+\]\[\d+\]\s*=\s*\{(.*?)\};', t, re.S)
    return [[int(x) for x in row.split(',') if x.strip()] for row in re.findall(r'\{([^{}]*)\}', m.group(1))]
hl = arr1('h_lengths'); hi = arr2('h_indices')
M, N, R, C = 936, 8784, 13, 72
cols = collections.defaultdict(set)
for i in range(M):
    for j in hi[i][:hl[i]]:
        cols[j].add(i)
assert len(cols) == N
supp = collections.Counter(frozenset(s) for s in cols.values())
print('distinct column supports:', len(supp), 'of', N, '| max multiplicity', max(supp.values()))
print('row weights by round:', [sorted(set(hl[r*C:(r+1)*C])) for r in range(R)])
span = collections.Counter(max(s)//C - min(s)//C for s in cols.values())
print('rounds spanned by a column (0 = within one round):', sorted(span.items()))

def invariant(perm):  # perm: row -> row
    img = collections.Counter(frozenset(perm[r] for r in s) for s in cols.values())
    return sum(min(img[k], supp[k]) for k in img) / N

def space_perm(l, m, da, db, order):
    p = {}
    for tt in range(R):
        for a in range(l):
            for b in range(m):
                if order == 'a*m+b': c, c2 = a*m+b, ((a+da) % l)*m + (b+db) % m
                else:                c, c2 = b*l+a, ((b+db) % m)*l + (a+da) % l
                p[tt*C+c] = tt*C+c2
    return p
print('\n-- spatial shift symmetry (fraction of columns mapped onto an existing column) --')
best = None
for (l, m) in [(12, 6), (6, 12)]:
    for order in ['a*m+b', 'b*l+a']:
        for (da, db) in [(1, 0), (0, 1)]:
            f = invariant(space_perm(l, m, da, db, order))
            print(f'Z{l}xZ{m} index={order:6s} shift=({da},{db}): {f:.4f}')
            if f == 1.0 and best is None: best = (l, m, order)
print('\n-- time shift symmetry (columns living in rounds 1..10 shifted by one round) --')
bulk = [s for s in cols.values() if min(s)//C >= 1 and max(s)//C <= 10]
ok = sum(1 for s in bulk if frozenset(r + C for r in s) in supp)
print(f'{ok}/{len(bulk)} bulk columns map onto a column one round later')
if best:
    l, m, order = best
    gens = [space_perm(l, m, 1, 0, order), space_perm(l, m, 0, 1, order)]
    seen, orbits, sizes = set(), 0, collections.Counter()
    for s in supp:
        if s in seen: continue
        orb, stack = {s}, [s]
        while stack:
            x = stack.pop()
            for g in gens:
                y = frozenset(g[r] for r in x)
                if y not in orb: orb.add(y); stack.append(y)
        seen |= orb; orbits += 1; sizes[len(orb)] += 1
    print(f'\ncolumn orbits under Z{l}xZ{m}: {orbits} | orbit sizes: {sorted(sizes.items())}')
    tb = collections.Counter()
    for s in supp:
        tb[(min(s)//C, max(s)//C)] += supp[s]
    print('columns per (first round, last round):', sorted(tb.items()))
