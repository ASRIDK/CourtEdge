"""Local, script-free report of the latest paper research cycle."""
from html import escape
from pathlib import Path
from string import Template


def usd(amount):
    if amount is None:return 'Unknown'
    sign='−' if amount<0 else '+' if amount>0 else ''
    return f'{sign}${abs(amount):.4f}'


def price(x):
    color='loss' if x<0 else 'gain' if x>0 else ''
    return f'<span class="{color}">{usd(x)}</span>'


def result(s):
    if not s['orders']:return '—'
    return price(s['floor'])+(' *' if s['unpriced'] else '')


def breakdown(candidate):
    if not candidate:return '<p>Waiting for enough matches to select a rule.</p>'
    a=candidate['regular']
    if not a['fills']:return '<p>No priced fills. There is no evidence of a return.</p>'
    parts=[('Paired spread',a['paired']),('Unmatched contracts',a['inventory']),('Fees',-a['fees'])]
    scale=max([abs(v) for _,v in parts]+[.0001])
    bars=''
    for label,v in parts:
        width=abs(v)/scale*49
        left=50-width if v<0 else 50
        bars+=f'''<div class="bar"><span>{label}</span><div class="track">
        <i class="{'loss' if v<0 else 'gain'}" style="width:{width:.2f}%;left:{left:.2f}%"></i>
        </div>{price(v)}</div>'''
    return f'''<h3>{escape(candidate['label'])}</h3>{bars}
    <div class="between total">Priced net {price(a['pricedNet'])}</div>
    <p>{a['exposed']} of {a['fills']} filled minutes left unmatched contracts.
    {a['unpriced']} unpriced. Full net is {usd(a['net']).lower()}.</p>'''


def forward(trial):
    if not trial:return '<p>No future matches registered yet.</p>'
    n=trial['registered']
    done=trial['evaluated']
    goal=trial['target']
    rule=escape(trial['label'])
    result=trial['result']
    status='Provisional' if not result else 'Passed' if result['passed'] else 'Rejected'
    progress=''.join(f'<i class="{"done" if i<done else "booked" if i<n else ""}"></i>' for i in range(goal))
    detail=''
    if done:
        a,b=trial['regular'],trial['stress']
        detail=f'''<p>{a['fills']} filled minutes, {a['exposed']} unmatched.
        Full net {usd(a['net'])} · Stress net {usd(b['net'])}.</p>'''
    if result and result['reasons']:detail+='<p>'+escape(' · '.join(result['reasons']))+'</p>'
    return f'''<h3>{rule}</h3><div class="between"><strong>{done} / {goal} scored</strong>
    <span>{n} registered</span></div><div class="strip" aria-hidden="true">{progress}</div>
    <p>Batch {trial['number']} · {status} · Rule locked</p>{detail}'''


def render(s):
    test={r['id']:r for r in s['comparisons']}
    selected=s['candidate']
    rows=''
    for r in s['ranking']:
        check=test.get(r['id'])
        a=check['regular'] if check else None
        label='Selected' if r==selected else 'Too few fills' if not r['evidence'] else 'Compared'
        if not r['regular']['orders']:label='Abstained'
        rows+=f'''<tr class="{'selected' if r==selected else ''}"><td>{escape(r['label'])}</td><td>{label}</td>
        <td>{result(r['regular'])}</td><td>{result(r['stress'])}</td>
        <td>{a['fills'] if a else '—'}</td><td>{a['unpriced'] if a else '—'}</td>
        <td>{result(a) if a else '—'}</td><td>{result(check['stress']) if check else '—'}</td></tr>'''
    note=' '.join(s['notes'][1:] if s['holdout'] and s['holdout']['regular']['fills'] else s['notes'])
    if not note:note='A historical comparison alone cannot establish a reliable return.'
    return Template(Path(__file__).with_name('lab.html').read_text()).substitute(
        cycle=s['cycle'],stamp=escape(s['timestamp'][:16].replace('T',' ')),mode='Offline' if s['offline'] else 'Public data',
        status='Paper checks passed' if s['passed'] else 'No validated edge',note=escape(note),action=escape(s['next']),
        batch=forward(s['trial']),bars=breakdown(s['holdout']),rows=rows,matches=s['matches'],minutes=f"{s['minutes']:,}",
        fit=s['fit'],selection=s['selection'],test=s['test'],purged=s['purged'],gaps=s['gaps'],contexts=len(s['model']))
