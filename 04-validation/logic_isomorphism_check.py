"""Check that the logic of two HomeServer record dumps is the same circuit, independent of instance numbering.

Usage: python logic_isomorphism_check.py reference_records.txt export_stamm.txt

Both inputs are pipe-separated record lines (for example a decoded program download and the
stamm.dat of an Expert HST export). Comment lines and trailing ` #...` comments are ignored.
Records used:
  6001|instance|module|key|0              logic block instance
  6003|instance|input|x|type|value[|port] input: type 1 constant, 2 communication object, 3 output of another instance (value = source instance, port = source output)
  6004|instance|output|object             output to a communication object
  6005|instance|output|a|b|object|flag    output to an object with a send flag
Instances are matched by colour refinement over module, inputs, outputs and inter-instance links;
the result is verified as an exact bijection of all records. Read-only.
"""
import sys,collections,re,itertools
def load(f):
    L=[re.sub(r'\s+#.*$','',l).rstrip() for l in open(f,encoding='utf-8',errors='replace').read().splitlines()]
    return [l.split('|') for l in L if l[:4] in('6001','6003','6004','6005')]
def graph(rows):
    mod={};imp={};attr=collections.defaultdict(list);edges=[]
    for r in rows:
        t=r[0];i=r[1]
        if t=='6001':mod[i]=r[2];imp[i]=r[3]
        elif t=='6003':
            if r[4]=='3':edges.append((r[5],r[6],i,r[2],r[3]))  # src,srcport,dst,dstport,f3
            else:attr[i].append(('in',)+tuple(r[2:]))
        elif t=='6004':attr[i].append(('out',)+tuple(r[2:]))
        elif t=='6005':attr[i].append(('outm',)+tuple(r[2:]))
    return mod,imp,attr,edges
def refine(mod,attr,edges,rounds=12):
    col={i:(mod[i],tuple(sorted(attr[i]))) for i in mod}
    for _ in range(rounds):
        new={}
        for i in mod:
            ins=tuple(sorted((col[s],sp,dp,f) for s,sp,d,dp,f in edges if d==i))
            outs=tuple(sorted((col[d],sp,dp,f) for s,sp,d,dp,f in edges if s==i))
            new[i]=hash((col[i],ins,outs))
        col=new
    return col
P=graph(load(sys.argv[1]));H=graph(load(sys.argv[2]))
cp=refine(P[0],P[2],P[3]);ch=refine(H[0],H[2],H[3])
print('instances',len(P[0]),len(H[0]),'edges',len(P[3]),len(H[3]))
bp=collections.defaultdict(list);bh=collections.defaultdict(list)
for i,c in cp.items():bp[c].append(i)
for i,c in ch.items():bh[c].append(i)
print('colour classes equal:',sorted(map(len,bp.values()))==sorted(map(len,bh.values())) and set(bp)==set(bh))
# build mapping (classes of size>1 are automorphic; try permutations to verify exactness)
classes=[(bp[c],bh.get(c,[])) for c in bp]
def check(m):
    ok=all(P[0][a]==H[0][m[a]] and sorted(P[2][a])==sorted(H[2][m[a]]) for a in m)
    ep=collections.Counter((m[s],sp,m[d],dp,f) for s,sp,d,dp,f in P[3]);eh=collections.Counter(H[3])
    return ok and ep==eh
import random
best=None
amb=[c for c in classes if len(c[0])>1]
print('ambiguous classes (symmetrical blocks):',[(len(a),P[0][a[0]]) for a,b in amb])
base={a[0]:b[0] for a,b in classes if len(a)==1 and len(b)==1}
def search(idx,m):
    if idx==len(amb):return dict(m) if check(m) else None
    a,b=amb[idx]
    for perm in itertools.permutations(b):
        m2=dict(m);m2.update(zip(a,perm))
        r=search(idx+1,m2)
        if r:return r
    return None
m=search(0,base)
print('EXACT ISOMORPHISM:',bool(m))
if m:
    print('prg->hst mapping:',' '.join(f'{a}->{m[a]}' for a in sorted(m,key=int)))
    print('6001 field3 (import ref) prg vs hst:',[(a,P[1][a],m[a],H[1][m[a]]) for a in sorted(m,key=int) if P[1][a]!=H[1][m[a]]])
else:
    for c in set(bp)^set(bh):print('unmatched',bp.get(c),bh.get(c))
