// Real video and clock, no game client. Run locally or against a published URL.
const {chromium}=require(process.env.DEMO_TEST_PW || "playwright");
const assert=require("node:assert/strict");
const {pathToFileURL}=require("node:url");
const path=require("node:path");
const url=process.argv[2] || pathToFileURL(path.resolve(__dirname,"../index.html")).href;

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.DEMO_CHROMIUM});
  try {
    const page=await browser.newPage({viewport:{width:1340,height:1060},offline:url.startsWith("file:")});
    const errors=[];
    page.on("request",r=>{if(!r.url().startsWith(new URL(".",url).href))errors.push(r.url());});
    page.on("pageerror",e=>errors.push(e.message));
    page.on("console",m=>{if(m.type()==="error")errors.push(m.text());});
    page.setDefaultTimeout(15000);
    await page.goto(url);
    await page.waitForFunction(()=>video.readyState>=2 && !video.seeking);
    const click=s=>page.locator(s).first().click();
    const display=()=>page.evaluate(()=>[turn+1,index,request,video.paused,cover.hidden,!!document.querySelector("[data-pick]")]);
    const size=[1280,720];
    assert.equal(await page.evaluate(()=>Math.round(video.duration*film.fps)),3698);
    assert.equal(await page.locator("tbody tr").count(),6);
    assert.deepEqual(await page.evaluate(()=>[video.videoWidth,video.videoHeight]),size);
    assert.deepEqual(await display(),[7,-1,0,true,false,true]);
    await click("#log");
    assert.doesNotMatch(await page.innerText("#history"),/Agility|used Psychic|won the battle/);
    await click("#close");
    await click('[data-pick="move:sleeppowder"]');
    assert.match(await page.innerText("#panel h2"),/Psychic/);
    await click("#outcome");
    await page.waitForFunction(()=>index===0 && cover.hidden);
    await click("#play");
    assert.match(await page.innerText("#observed"),/Agility/);
    const paused=await page.evaluate(()=>video.currentTime);
    await page.waitForTimeout(230);
    assert.equal(await page.evaluate(()=>video.currentTime),paused);
    await page.selectOption("#speed","4");
    await click("#play");
    await page.waitForFunction(()=>finished && !video.seeking);
    assert.equal(await page.innerText("#far"),"Dragonite · 40%");
    assert.match(await page.innerText("#message"),/Special Attack.*Special Defense/);
    assert.deepEqual(await display(),[7,5,0,true,true,false]);
    await click("#another");
    assert.deepEqual(await display(),[13,-1,0,true,false,true]);
    for(let i=0;i<32;i++){
      await click('.timeline [data-turn="'+i+'"]');
      await page.waitForFunction(()=>cover.complete && !video.seeking && Math.abs(video.currentTime-cue().start/film.fps)<.02);
      assert.deepEqual(await display(),[i+1,-1,0,true,false,true]);
      assert.equal(await page.evaluate(()=>cover.naturalWidth),size[0]);
    }
    console.log("32 blind openings, seek, pause and turn 7 outcome passed.");
    await page.check("#prompts");
    await click("#restart");
    for (const n of [1,2,7,13]) {
      await page.waitForFunction(n=>turn===n-1 && !playing && !video.seeking,n,{timeout:11000});
      assert.deepEqual(await display(),[n,-1,0,true,false,true]);
      if(n!==13) {await click("[data-pick]");await click("#outcome");}
    }
    await page.uncheck("#prompts");
    console.log("Guided stops on turns 1, 2, 7 and 13 passed.");
    await page.evaluate(()=>{
      window.seen=new Map();
      window.events=new Set();
      window.issues=[];
      const observe=()=>{
        const f=data().choices[request];
        const pick=document.querySelector("#panel h2").lastChild.textContent.trim();
        if(playing && label(f.choice)!==pick)issues.push({turn,request,pick});
        if(playing)seen.set(turn+":"+request,pick);
        if(index>=0 && playing){
          const message=document.querySelector("#message").textContent;
          cue().events.forEach((frame,i)=>{
            if(frame===cue().events[index] && message.includes(data().events[i].message))events.add(turn+":"+i);
          });
        }
      };
      new MutationObserver(observe).observe(document.querySelector("#message"),{childList:true});
    });
    await click("#restart");
    await page.waitForFunction(()=>finished && turn===31,null,{timeout:55000});
    const counts=await page.evaluate(()=>[seen.size,events.size,issues]);
    console.log("Continuous playback",counts);
    assert.deepEqual(counts,[37,128,[]]);
    assert.match(await page.innerText("#message"),/Pressure won/);
    const embed=new URL(url);
    embed.searchParams.set("embed","1");
    await page.goto(embed.href);
    await page.setViewportSize({width:350,height:940});
    await click('[data-pick="move:psychic"]');
    assert.match(await page.innerText(".compare"),/matched/);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    console.log("Mobile embed, isolation and playback passed.");
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
