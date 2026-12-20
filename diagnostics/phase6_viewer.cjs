// Optional read-only browser check. Requires Playwright and an installed Chromium browser.
// Run against scripts/start-phase6.ps1. No player, engine socket, or state-changing route.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

async function check(out) {
  fs.mkdirSync(out, { recursive: false });
  const base = 'http://127.0.0.1:8766';
  const bytes = fs.readFileSync(path.join(__dirname, '..', 'docs', 'phase6', 'spotlight.json'));
  const expected = JSON.parse(bytes);
  const audit = { completed: false, errors: [], external: [], bad: [], viewports: [], sockets: [] };
  const browser = await chromium.launch({headless: true, executablePath: process.env.BM_BROWSER});
  audit.browser = browser.version();
  const page = await browser.newPage({viewport:{width:1440,height:1130}, serviceWorkers:'block'});
  page.setDefaultTimeout(6000);
  const capture = async (name,fullPage=false) => page.screenshot({path:path.join(out,name+'.png'),fullPage});
  try {
    page.on('pageerror', e => audit.errors.push(e.message));
    page.on('response', r => { if (r.status()>=400) audit.bad.push([r.status(), r.url()]); });
    page.on('websocket', ws => audit.sockets.push(ws.url()));
    await page.route('**/*', async r => {
      if (!r.request().url().startsWith(base+'/') || r.request().method()!=='GET') {
        audit.external.push(r.request().url());
        return r.abort();
      }
      return r.continue();
    });
    await page.goto(base+'/',{waitUntil:'domcontentloaded'});
    const wait = turn => page.waitForFunction(t =>
      document.querySelector('#turn').textContent==='Turn '+t &&
      document.querySelector('.reasoning .eyebrow')?.textContent.endsWith('TURN '+t) &&
      Number(document.querySelector('.timeline [aria-current]')?.textContent)===t,turn);
    await wait(1);
    const state = await (await page.request.get(base+'/api/state')).json();
    assert.equal(state.analysis.sha256,crypto.createHash('sha256').update(bytes).digest('hex'));
    assert.equal(state.ledger.maximum_games,0);
    assert.equal(await page.locator('#launch').isDisabled(),true);
    assert.equal(await page.locator('#launch').isVisible(),false);
    assert.equal(await page.locator('.match-title').textContent(),expected.replay.title);
    assert.equal(await page.locator('.timeline button').count(),state.analysis.timeline.length);
    const changed = state.analysis.timeline.filter(x=>x.changed);
    assert.ok(changed.length);
    audit.changed = changed.map(x=>x.turn);
    await capture('start');
    await page.locator('#speed').selectOption('hyperfast');
    await page.locator('#play').click();
    await page.waitForFunction(()=>Number(document.querySelector('#turn').textContent.split(' ')[1])>1);
    await page.locator('#pause').click();
    await page.locator('#seek').fill('1');
    await page.locator('#go').click();
    await wait(1);
    const next = page.getByRole('button',{name:'Next changed choice',exact:false});
    await next.click();
    await wait(changed.find(v=>v.turn>1)?.turn ?? changed[0].turn);
    // Inspect every recorded request, including replacements on the same turn.
    audit.requests = 0;
    for (const row of state.analysis.timeline) {
      await page.locator('.timeline button').filter({hasText:new RegExp('^'+row.turn+'$')}).click();
      await wait(row.turn);
      const items = expected.frames.filter(t=>t.turn===row.turn);
      const select = page.locator('.reasoning select');
      assert.equal(await select.isVisible(),items.length>1);
      assert.equal(await select.locator('option').count(),items.length);
      for (const [i,d] of items.entries()) {
        if (items.length>1) await select.selectOption(String(i));
        const expectedName = await page.evaluate(id=>{
          const [kind,value] = id.split(':');
          if (kind==='move') return window.Dex.moves.get(value).name;
          if (kind==='switch') return 'Switch · slot '+value;
          return 'Engine · '+value;
        },d.choice);
        assert.equal(await page.locator('.reasoning h2').textContent(),expectedName);
        assert.equal(await page.locator('.reasoning .chosen td').first().textContent(),expectedName);
        assert.equal(await page.locator('.reasoning tbody tr').count(),d.ranking.length);
        assert.equal(await page.locator('.figures strong').nth(1).textContent(),String(d.nodes));
        assert.equal(await page.locator('.forecast-row').count(),d.gate ? 0 : 12);
        if (d.choice!==d.direct) {
          const switchMass = d.replies['new-switch']+d.replies['known-switch'];
          assert.equal(await page.locator('.forecast-row.used strong').textContent(),(switchMass*100).toFixed(1)+'%');
          assert.ok((await page.locator('.explain-note').textContent()).includes('changed'));
        }
        audit.requests++;
      }
    }
    assert.equal(audit.requests,expected.frames.length);
    await page.locator('#seek').fill('999');
    await page.locator('#go').click();
    await page.waitForFunction(()=>document.querySelector('.official-log')?.textContent?.includes('won the battle')
      || document.querySelector('.official-log')?.textContent?.includes('tied'));
    await page.locator('#reset').click();
    await page.waitForFunction(()=>!document.querySelector('.reasoning h2'));
    const example = expected.frames.find(r=>r.choice!==r.direct && r.support>0) || expected.frames.find(r=>r.choice!==r.direct);
    await page.locator('#seek').fill(String(example.turn));
    await page.locator('#go').click();
    await wait(example.turn);
    audit.matchup = await page.locator('#mode').textContent();
    assert.ok(audit.matchup.includes(' vs '));
    await page.locator('.explain-math summary').click();
    await page.evaluate(()=>window.scrollTo(0,0));
    for (const [width,height] of [[1440,1130],[1024,810],[390,844]]) {
      await page.setViewportSize({width,height});
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
      const view = await page.evaluate(()=>{
        const stage = document.querySelector('.stage').getBoundingClientRect();
        const area = document.querySelector('.battle').getBoundingClientRect();
        return {width:innerWidth,scroll:document.documentElement.scrollWidth,stage:stage.width,area:area.width,
          height:stage.height,scene:area.height};
      });
      audit.viewports.push(view);
      await capture('turn-'+example.turn+'-'+width,true);
      assert.ok(view.scroll<=width && Math.abs(view.stage-view.area)<2 && Math.abs(view.height-view.scene)<2);
      if (width<1000) {
        await page.locator('.strip .quick-link').click();
        assert.ok(await page.locator('.reasoning').evaluate(e=>e.getBoundingClientRect().top<40));
        await page.locator('.reasoning .quick-link').click();
        assert.ok(await page.locator('.viewer').evaluate(e=>e.getBoundingClientRect().top<40));
      }
    }
    // Rapid seeking must not leave an older explanation visible after the final frame arrives.
    const target = changed.at(-1).turn;
    await page.evaluate(t=>{
      for (const n of [1,3,2,1,t]) {
        Array.from(document.querySelectorAll('.timeline button')).find(b=>Number(b.textContent)===n)?.click();
      }
    },target);
    await wait(target);
    audit.diagnostics = await page.evaluate(()=>window.viewerDiagnostics);
    for (const uri of ['/privileged/labels.jsonl','/assets/source/LICENSE','/checkpoint.json','/api/demo','/api/replay/other'])
      assert.equal((await page.request.get(base+uri)).status(),404);
    assert.deepEqual(audit.sockets,['ws://127.0.0.1:8766/api/turns']);
    assert.deepEqual(audit.diagnostics,{errors:[],remoteRequests:[]});
    assert.deepEqual([audit.errors,audit.bad,audit.external],[[],[],[]]);
    await page.goto('about:blank');
    audit.metrics = await (await page.request.get(base+'/api/metrics')).json();
    assert.equal(audit.metrics.games_requested,0);
    assert.equal(audit.metrics.open_streams,0);
    audit.sha256 = state.analysis.sha256;
    audit.completed = true;
  } catch(e) {
    audit.failure = String(e);
    audit.display = await page.locator('body').innerText({timeout:1000}).catch(()=>null);
    await capture('failure',true).catch(()=>{});
    throw e;
  } finally {
    fs.writeFileSync(path.join(out,'browser.json'),JSON.stringify(audit,null,2),{flag:'wx'});
    await browser.close();
  }
  console.log(JSON.stringify(audit));
}

if (process.argv.length!==3) throw Error('Pass one fresh verification directory');
check(process.argv[2]).catch(e=>{ console.error(e);process.exitCode = 1; });
