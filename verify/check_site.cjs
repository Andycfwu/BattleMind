// Run against the local static files or the production Pages URL.
// Chromium and Playwright are test tools only.
const {chromium} = require(process.env.DEMO_TEST_PW || "playwright");
const assert = require("node:assert/strict");
const {pathToFileURL} = require("node:url");
const {readFileSync} = require("node:fs");
const path = require("node:path");
const file = name => path.join(__dirname,"site",name);
const url = process.argv[2] || pathToFileURL(file("index.html")).href;
const source = JSON.parse(readFileSync(file("record.js"), "utf8").slice("const recording = ".length,-2));

async function check(browser) {
  const errors=[], loads=[];
  const page=await browser.newPage({viewport:{width:1280,height:950},offline:url.startsWith("file:")});
  page.setDefaultTimeout(6000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("console",e=>{if(e.type()==="error") errors.push(e.text());});
  page.on("request",r=>loads.push(r.url()));
  // Drive the viewer's animation clock, never the simulator.
  await page.addInitScript(()=>{
    const callbacks=[];
    window.requestAnimationFrame=fn=>callbacks.push(fn);
    let now=0;
    window.step=(ms)=>{
      for(let t=0;t<ms;t+=100){
        now+=100;
        callbacks.splice(0).forEach(fn=>fn(now));
      }
    };
  });
  await page.goto(url);
  const click=s=>page.locator(s).dispatchEvent("click");
  const text=s=>page.locator(s).innerText();
  const step=ms=>page.evaluate(m=>window.step(m),ms);
  assert.equal(await text("#turn"),"TURN 7 / 32");
  assert.equal(await page.locator("[data-pick]").count(),7);
  assert.equal(await page.locator(".forecast,.scores,.compare").count(),0);
  await click("#log");
  assert.doesNotMatch(await text("#history"), /used Agility|used Psychic|won the battle/);
  await click("#close");
  await click('[data-pick="move:sleeppowder"]');
  assert.match(await text("#panel"),/You picked Sleep Powder/);
  assert.match(await text("#panel h2"),/Psychic/);
  assert.match(await text("#panel"),/2.06%/);
  await click("#outcome");await step(200);
  assert.match(await text("#observed"),/Agility/);
  await click("#play");
  const paused=await text("#message");await step(2600);
  assert.equal(await text("#message"),paused);
  await click("#play");await step(10000);
  assert.equal(await text(".them .health b"),"40%");
  assert.match(await text("#panel"),/40% HP/);
  await click("#another");
  assert.equal(await text("#turn"),"TURN 13 / 32");
  await click("#challenge");
  await click('[data-pick="move:thunderwave"]');
  assert.match(await text("#panel"),/matched/);
  await click("#restart");
  const events=await page.evaluate(()=>{
    const events=[], choices=[], seen=new Set();
    let last="";
    for(let i=0;i<2400;i++){
      window.step(100);
      const turn=Number(document.querySelector("#turn").textContent.split(" ")[1]);
      const tag=document.querySelector("#panel .eyebrow").textContent;
      if(!seen.has(tag)){
        choices.push([turn,document.querySelector("#panel h2").lastChild.textContent.trim()]);
        seen.add(tag);
      }
      const msg=document.querySelector("#message").textContent;
      if(msg!==last && !msg.startsWith("Ready to")) events.push([turn,msg]);
      last=msg;
      if(document.querySelector("#play").textContent.includes("Replay match"))break;
    }
    return {events,choices};
  });
  assert.deepEqual(events.events,source.turns.flatMap((t,i)=>t.events.map(e=>[i+1,e.message])));
  const slug = label=>label.toLowerCase().replace(/[^a-z0-9]/g,"");
  assert.deepEqual(events.choices.map(([t,label])=>[t,slug(label)]),
    source.turns.flatMap((t,i)=>t.choices.map(f=>[i+1,slug(f.choice.replace(/^(move|engine):/,""))])));
  assert.equal(await text(".us .health b"),"0%");
  assert.equal(await text(".them .health b"),"47%");
  assert.equal(await page.locator("tbody tr").count(),6);
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.goto(url.split("?")[0]+"?embed=1");
  assert.equal(await page.locator("header").isVisible(),false);
  for(const width of [320,360,390,575,800,810,960,1160]){
    await page.setViewportSize({width,height:850});
    for(const selector of ["#challenge","#analysis","#panel summary"]){
      await page.locator(selector).first().dispatchEvent("click");
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),String(width));
    }
  }
  assert.ok(loads.every(x=>x.startsWith(new URL(".",url).href)), "Unexpected dependency");
  assert.deepEqual(errors,[]);
  console.log("Verified 128 events, 37 choices, 32 turns, both modes, pause, spoiler boundary, six policies and eight widths.");
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.DEMO_CHROMIUM||undefined});
  try {await check(browser);}finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
