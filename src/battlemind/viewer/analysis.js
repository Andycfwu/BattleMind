// Loaded only by the recorded, read-only Phase 6 service.
function el(tag, text, className = '') {
  const node = document.createElement(tag);
  node.className = className;
  if (text != null) node.textContent = text;
  return node;
}
const pct = n => (100 * n).toFixed(1) + '%';
const score = n => n == null ? '—' : n.toFixed(3);
const name = id => {
  const [kind, value] = id.split(':');
  if (kind === 'switch') return 'Switch · slot ' + value;
  return kind === 'move' ? window.Dex.moves.get(value).name : 'Engine · ' + value;
};
const why = {
  'clear-tactical-margin': 'The tactical lead exceeds the maximum search adjustment.',
  'possible-lock': 'A possible move lock makes simulated alternatives unreliable.',
  'disabled-response': 'The opposing active is asleep or frozen.',
  'stages-or-volatile': 'A displayed boost or temporary effect falls outside the simulator setup.',
  'unsupported-condition': 'The state includes an unsupported health or status condition.',
  'unsupported-moves': 'At least one move falls outside the supported set.',
  'missing-state': 'The public position lacks enough detail for search.',
  'unsupported-own-menu': 'The available moves do not match the supported simulation menu.',
  'singleton': 'The engine offers just one choice.',
  'forced': 'A replacement is required. The tactical player ranks legal switches.',
  'engine': 'The simulator has restricted the available actions.',
  'uncertain': 'This request may be locked or disabled.'
};
function bar(label, fraction, tone = '') {
  const row = el('div', null, 'forecast-row ' + tone);
  const track = el('div', null, 'rail');
  const fill = el('span');
  fill.style.width = Math.min(100, fraction * 100) + '%';
  track.append(fill);
  row.append(el('span', label), track, el('strong', pct(fraction)));
  return row;
}
function render(frame, target) {
  const { choice, direct, nodes, ms, gate, ranking, replies } = frame;
  const changed = choice !== direct;
  const note = gate ? why[gate] : changed ? 'Search changed the tactical choice from ' + name(direct) + '.'
    : 'Search kept the tactical choice.';
  target.replaceChildren(el('p', 'PLAYER A   /   TURN ' + frame.turn, 'eyebrow'),
    el('h2', name(choice)), el('p', note, 'explain-note'));
  const figures = el('div', null, 'figures');
  for (const [title, value] of [['Search',frame.budget],['Transitions',nodes],['Decision',ms.toFixed(1)+' ms']]) {
    const item = el('div');
    item.append(el('small',title),el('strong',value));
    figures.append(item);
  }
  target.append(figures);
  if (!gate) {
    const mass = replies['known-switch'] + replies['new-switch'];
    target.append(el('h3', 'Opponent switch forecast'),bar('Phase 5',frame.prior),
      bar('Calibrated',frame.calibrated),bar('GRU',frame.gru),bar('Combined',mass,'used'));
    const breakdown = el('details');
    breakdown.append(el('summary','All eight replies'));
    Object.entries(replies).sort((a,b)=>b[1]-a[1]).forEach(([k,v]) => breakdown.append(bar(k,v)));
    breakdown.append(el('p','The GRU reads up to 12 earlier turns. Its weight falls when recent evidence is scarce or the models disagree. Search then masks unavailable replies in each simulated position.','muted'));
    target.append(el('p',frame.support+' public signals · '+pct(frame.blend)+' GRU weight','muted'),
      el('p','Entropy '+pct(frame.entropy)+' · Seed disagreement '+pct(frame.disagreement),'muted'),breakdown);
  }
  const table = el('table');
  const heading = table.createTHead().insertRow();
  for (const h of ['Legal option','Direct','Value','Final']) heading.append(el('th',h));
  const body = table.createTBody();
  for (const r of [...ranking].sort((a,b)=>b.score-a.score)) {
    const tr = body.insertRow();
    if (r.action === choice) tr.className = 'chosen';
    tr.append(el('td',name(r.action)),el('td',score(r.before)),el('td',score(r.value)),el('td',score(r.score)));
  }
  target.append(el('h3','Candidate scores'),table,el('p', gate
    ? 'The player chose directly from this legal menu. A dash means no estimate.'
    : 'Value estimates game score in sampled positions. Direct and final rank actions. A dash means no estimate.',
    'muted'));
  if (!gate) {
    const leader = ranking.find(r => r.action === direct);
    const targetAction = changed ? choice : ranking.filter(r => r.action !== direct && r.value != null)
      .sort((a,b) => b.score-a.score)[0].action;
    const other = ranking.find(r => r.action === targetAction);
    const calc = el('details',null,'explain-math');
    const cost = .10 + .25*frame.entropy;
    calc.append(el('summary','How '+name(targetAction)+' was scored'),
      el('p','The player compares both actions in the same sampled positions. It penalizes the average shortfall against '+name(direct)+'.'),
      el('p','Value gap  '+score(other.value)+' − '+score(leader.value)+' = '+score(other.value-leader.value)),
      el('p','Risk cost  '+score(cost)+' × '+score(other.downside)+' = '+score(cost*other.downside)),
      el('p','Multiply the remaining gap by 4, cap it at ±0.60 and add it to the direct score. Displayed numbers are rounded.'),
      el('strong',name(targetAction)+'  '+score(other.before)+' → '+score(other.score)));
    target.append(calc);
  }
}

export function connect(state, seek, onError) {
  document.body.classList.add('recorded-analysis');
  document.title = 'BattleMind · Decision replay';
  document.querySelector('label[for=recording]').textContent = 'Recorded match';
  document.querySelector('#recording').disabled = true;
  document.querySelector('#launch').disabled = true;
  document.querySelector('.viewer').prepend(el('h2',state.replays[0].title,'match-title'));
  document.querySelector('.intro').replaceChildren(el('p','PHASE 06   /   DECISION REPLAY','eyebrow'),
    el('h1','Inside a search decision'),
    el('p','Select a turn to see the opponent forecast, the legal options and what changed after search.'));
  const aside = document.querySelector('aside');
  const target = el('section',null,'card reasoning');
  target.id = 'decision-panel';
  const panel = el('div');
  panel.setAttribute('aria-live','polite');
  const requests = el('select');
  requests.hidden = true;
  requests.setAttribute('aria-label','Decision in turn');
  target.append(requests,panel);
  aside.prepend(target);
  document.querySelector('.bottom section:nth-child(2)').hidden = true;
  const strip = el('section',null,'strip');
  const rail = el('div',null,'timeline');
  const highlight = el('button','Next changed choice →');
  const label = el('div',null,'strip-key');
  label.append(el('span','Turn by turn'),highlight);
  const key = el('div',null,'legend');
  for (const [item,kind] of [['Direct',''],['Searched','searched'],['Choice changed','changed']]) {
    key.append(el('small',item,kind));
  }
  strip.append(label,rail,key);
  const jump = el('button','See this decision ↓','quick-link');
  jump.onclick = () => target.scrollIntoView({block:'start'});
  const back = el('button','Back to the replay ↑','quick-link');
  back.onclick = () => document.querySelector('.viewer').scrollIntoView({block:'start'});
  target.append(back);
  strip.append(jump);
  document.querySelector('.controls').after(strip);
  const keys = new Map();
  let selected = null, last = null, pending = null;
  const { timeline } = state.analysis;
  for (const {turn,nodes,changed} of timeline) {
    const b = el('button',turn,changed ? 'changed' : nodes ? 'searched' : '');
    b.setAttribute('aria-label','Turn '+turn+(changed?' · changed choice':nodes?' · search':' · direct'));
    b.onclick = () => seek(turn);
    rail.append(b);
    keys.set(turn,b);
  }
  const changes = timeline.filter(row => row.changed);
  highlight.disabled = !changes.length;
  highlight.onclick = () => seek((changes.find(row => row.turn>selected)||changes[0]).turn);
  const socket = new WebSocket('ws://'+location.host+'/api/turns');
  function send() {
    if (socket.readyState === 1 && pending === null && selected !== last) {
      pending = selected;
      socket.send(String(selected));
    }
  }
  socket.onmessage = e => {
    const {turn, frames} = JSON.parse(e.data);
    if (pending !== turn) { socket.close(); onError('Out-of-order display frame'); return; }
    pending = null;
    if (turn === selected) {
      requests.replaceChildren(...frames.map((f,i)=>{
        const kind = f.gate === 'forced' ? 'Forced replacement' : 'Choice';
        return new Option((i+1)+' of '+frames.length+' · '+kind+' · '+name(f.choice),i);
      }));
      requests.hidden = frames.length < 2;
      requests.value = String(Math.max(0,frames.findIndex(f => f.direct!==f.choice)));
      requests.onchange = () => {
        const frame = frames[Number(requests.value)];
        render(frame,panel);
        jump.textContent = 'Turn '+turn+' · '+name(frame.choice)+' · See scores ↓';
        jump.disabled = false;
      };
      requests.onchange();
      last = turn;
    }
    send();
  };
  socket.onclose = () => onError('The local analysis connection closed. Reload to reconnect.');
  socket.onopen = send;
  return turn => {
    // Do not display an unrelated later decision on a turn with no request.
    const t = keys.has(turn) ? turn : null;
    if (selected===t) return;
    keys.get(selected)?.removeAttribute('aria-current');
    selected = t;
    last = null;
    jump.disabled = true;
    jump.textContent = 'See this decision ↓';
    requests.hidden = true;
    panel.replaceChildren(el('p', t === null ? 'Choose a recorded turn to see its decisions.' : 'Loading turn '+t+'…', 'muted'));
    if (t === null) return;
    keys.get(t).setAttribute('aria-current','true');
    send();
  };
}
