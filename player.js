"use strict";
const $ = selector => document.querySelector(selector);
const turns = recording.turns;
const keys = turns.flatMap((t,i)=> t.choices[0].choice !== t.choices[0].direct ? [i] : []);
const draw = makeArena($("canvas"));
const motion = matchMedia("(prefers-reduced-motion: reduce)");
const embedded = new URLSearchParams(location.search).has("embed");
if (embedded) {
  document.body.classList.add("embed");
  // Only the height of this public widget is sent. No parent input controls playback.
  const report = () => parent.postMessage({type:"battlemind:height",height:Math.ceil($("#player").getBoundingClientRect().height)}, "*");
  new ResizeObserver(report).observe($("#player"));
  addEventListener("load", report);
}

const labels = {agility:"Agility", blizzard:"Blizzard", bodyslam:"Body Slam", clamp:"Clamp",
  doubleedge:"Double-Edge", drillpeck:"Drill Peck",earthquake:"Earthquake",explosion:"Explosion",
  psychic:"Psychic",recover:"Recover",reflect:"Reflect",rest:"Rest",rockslide:"Rock Slide",
  sleeppowder:"Sleep Powder",thunderbolt:"Thunderbolt",thunderwave:"Thunder Wave", fight:"Fight"};
function label(action) {
  const [kind,id] = action.split(":");
  return kind === "switch" ? "Switch · "+id : labels[id];
}
const reasons = {
  singleton:"Only one legal action was available.",
  forced:"A replacement was required after a knockout.",
  engine:"The engine supplied a restricted action menu.",
  "clear-tactical-margin":"The leading tactical score was far enough ahead to skip search.",
  "stages-or-volatile":"Stat changes or a temporary effect put this position outside the search rules.",
  "disabled-response":"A disabled response put this position outside the search rules."
};
const pct = n => (100*n).toFixed(2)+"%";
const score = n => n == null ? "—" : n.toFixed(4).replace("-","−");
const statusNames = {par:"PAR",slp:"SLP",fnt:"OUT"};
const hud = [$(".us"),$(".them")].map(node=>({
  name:node.querySelector("strong"), status:node.querySelector("em"),
  count:node.querySelector(".owner span"), bar:node.querySelector("meter"), hp:node.querySelector("b")
}));
let turn = 6, index = -1, elapsed = 0, mode = "pick", picked = "", request = 0;
let playing = false, continuous = false, finished = false, tick = 0, time = 0, previous = 0;
const data = ()=>turns[turn];
const current = ()=>data().events[index];
const sides = ()=>current()?.sides ?? data().opening;
const length = e=>!e?940:e.kind==="move"?1280:e.kind==="switch"?1070:e.kind==="win"?1840:930;
const revealed = ()=> mode==="watch" || !!picked;
function paint(force) {
  const state = sides(), e = current();
  const u = Math.min(1,elapsed/length(e));
  state.forEach((side,i)=>{
    const h = hud[i];
    if(force) {
      h.name.textContent=side.name;
      h.status.textContent=statusNames[side.status]||"";
      h.count.textContent=side.remaining+"/6";
    }
    let health=side.hp;
    if(!motion.matches && e?.side===i && ["-damage","-heal"].includes(e.kind)) {
      const last=data().events[index-1]?.sides[i] || data().opening[i];
      health=Math.round(last.hp+(side.hp-last.hp)*Math.min(1,u*1.8));
    }
    if(h.hp.textContent!==health+"%") {
      h.bar.value=health; h.hp.textContent=health+"%";
      h.bar.dataset.level=health<=20?"low":health<=50?"mid":"high";
    }
  });
  draw(state,e,u,time,motion.matches);
}
function updateControls() {
  $("#prev").disabled = turn===0;
  $("#next").disabled = turn===turns.length-1;
  const title = playing?"Pause":finished?(turn===31?"Replay match":"Play next"):index<0?(revealed()?"Play turn":"Reveal & play"):"Resume";
  $("#play").innerHTML='<span aria-hidden="true">'+(playing?"Ⅱ":"▶")+"</span> "+title;
  $("#play").title=title+" (Space)";
  $("#turn").textContent="Turn "+(turn+1)+" / "+turns.length;
  $("#message").textContent=current()?.message || (revealed()?"Ready to play the recorded turn.":"Choose an action or reveal the recorded move.");
  $("#analysis").setAttribute("aria-pressed",String(mode==="watch"));
  $("#challenge").setAttribute("aria-pressed",String(mode==="pick"));
  for (const b of document.querySelectorAll("[data-turn]")){
    const n=Number(b.dataset.turn);
    b.classList.toggle("past",n<turn);
    b.setAttribute("aria-current",n===turn?"step":"false");
  }
}
function forecast(r) {
  const groups=[["Attack",r.attack],["Switch",r["known-switch"]+r["new-switch"]],["Setup",r.setup],
    ["Other",r.trade+r.heal+r.status+r.other]];
  return '<h3>Predicted opponent reply</h3>'+groups.map(([name,p])=>
    '<div class="forecast" data-group="'+name+'"><span>'+name+'</span><meter min="0" max="1" value="'+p+'" aria-label="'+name+'"></meter><b>'+pct(p)+'</b></div>').join("")+'<div id="observed"></div>';
}
function observed() {
  if(!$("#observed"))return;
  const e=data().events.slice(0,index+1).find(e=>e.side===1&&["move","cant","switch"].includes(e.kind));
  if(!e)return;
  if(!e.move){$("#observed").textContent=e.message;return;}
  const group={"Agility":"Setup","Ice Beam":"Attack","Thunder Wave":"Other","Lovely Kiss":"Other","Soft-Boiled":"Other"}[e.move];
  if(!group)return;
  $('[data-group="'+group+'"]').classList.add("actual");
  $("#observed").textContent="Observed · "+e.move+" ("+group.toLowerCase()+")";
}
function ranks(f) {
  if(f.ranking.every(r=>r.before===null))return "";
  const ranked=[...f.ranking].sort((a,b)=>b.score-a.score);
  return '<div class="scores"><div><span>Action</span><span>Initial</span><span>Final</span></div>'+
    ranked.map(r=>'<div class="'+(r.action===f.choice?"winner":r.action===picked?"chosen":"")+'"><span>'+label(r.action)+
    '</span><span>'+score(r.before)+'</span><span>'+score(r.score)+'</span></div>').join("")+
    '</div><p class="fine">Higher scores rank first. These are ranking units, not probabilities.</p>';
}
function result() {
  if(!finished) return "";
  const next=keys.find(k=>k>turn)??keys[0];
  const summary = turn===6?"Dragonite used Agility, a setup move. Psychic brought it to 40% HP. The alternative was never played.":
    turn===4?"Golem chose Rock Slide but fainted before it could act.":turn===31?"Pressure won on turn 32.":"The recorded turn is complete.";
  return '<div class="result"><p>'+summary+'</p><button id="another">Next key decision · '+(next+1)+' →</button></div>';
}
function panel() {
  const f=data().choices[request], opening=data().opening;
  let html='<div class="eyebrow">Turn '+(turn+1)+(request?" · Replacement":" · "+opening[0].name)+'</div>';
  if(!revealed()) {
    const single=f.ranking.length===1;
    html+='<h2>'+(single?"One legal action":"Your move")+'</h2><p>'+
      (single?"The engine left BattleMind with a single option.":turn===6?
      "Your Exeggutor is paralyzed. Do you try to put Dragonite to sleep, attack or switch?":
      "You’re facing "+opening[1].name+". Pick an action to compare it with BattleMind’s choice.")+'</p>';
    for(const group of [false,true]){
      const rows=f.ranking.filter(r=>r.action.startsWith("switch:")===group);
      if(rows.length)html+='<h3>'+(group?"Switch to team slot":"Moves")+'</h3><div class="'+(group?"slots":"moves")+'">'+
        rows.map(r=>'<button data-pick="'+r.action+'">'+(group?"Slot "+r.action.slice(-1):label(r.action))+'</button>').join("")+'</div>';
    }
    html+='<p class="fine">Your pick is for comparison. The replay always follows the original battle.</p><button id="skip">Show the AI’s choice →</button>';
  }else{
    const changed=f.choice!==f.direct;
    const note=turn===6?"Sleep Powder led by 0.0040. Search tested the two leaders against the same reply in each of three possible positions. A 0.0342 bonus put Psychic ahead.":
      changed?"Search moved "+label(f.choice)+" ahead of the initial favorite, "+label(f.direct)+".":
      f.nodes?"Search kept the initial top choice after comparing possible replies.":reasons[f.gate];
    if(picked&&!request)html+='<div class="compare">'+(picked===f.choice?"You matched BattleMind.":"You picked "+label(picked)+".")+'</div>';
    html+='<h2><small>AI pick</small> '+label(f.choice)+'</h2><div class="mini">'+(f.nodes?f.nodes+" simulated steps":"Direct decision")+' · '+f.ms.toFixed(2)+' ms</div>';
    if(!request&&index===-1&&!playing) html+='<button class="primary" id="outcome">Watch outcome ▸</button>';
    html+=result()+'<p>'+note+'</p>';
    if(f.nodes)html+=forecast(f.replies);
    if(data().choices.length>1 && (index>=data().replacement || finished)){
      html+='<div class="requests">'+data().choices.map((_,i)=>'<button data-request="'+i+'" aria-pressed="'+(request===i)+'">'+(i?"Replacement":"First choice")+'</button>').join("")+'</div>';
    }
    const table=ranks(f);
    if(table)html+='<details><summary>Compare action scores</summary>'+table+'</details>';
    if(turn===6)html+='<details><summary>How search changed the pick</summary><p>Six first moves plus six follow-ups gave Psychic an estimated value advantage of 0.010542. Subtracting a downside penalty of 0.001995 and multiplying by four added 0.0342 to its initial score.</p><p>Setup covers all moves in that category. It is not the probability of a single move.</p></details>';
    if(!finished && mode==="pick"&&picked)html+='<button id="retry">Choose again ↺</button>';
  }
  $("#panel").innerHTML=html;
  observed();
}
function seek(n,automatic=false) {
  turn=n;index=-1;elapsed=0;request=0;picked="";finished=false;
  continuous=playing=automatic;
  if(automatic)mode="watch";
  updateControls();panel();paint(true);
}
function play() {
  if(finished) {seek((turn+1)%turns.length,true);return;}
  if(!revealed())mode="watch";
  playing=!playing;
  if(index<0 && playing)elapsed=length(null);
  updateControls();panel();
}
function advance(dt) {
  elapsed+=dt*Number($("#speed").value);
  if(elapsed<length(current()))return false;
  if(index===data().events.length-1){
    if(continuous && turn<31){seek(turn+1,true);return true;}
    playing=false;finished=true;updateControls();panel();return true;
  }
  index++;elapsed=0;
  if(index===data().replacement) {request=1;panel();}
  observed();updateControls();return true;
}
function clock(now) {
  const dt=Math.min(100,now-previous);previous=now;
  const changed=playing && advance(dt);
  if(!motion.matches && (playing||index<0))time+=dt;
  if(changed||(!motion.matches && (playing||index<0) && now-tick>=32)){
    paint(changed);tick=now;
  }
  requestAnimationFrame(clock);
}
function jump(n) {
  if(n>=0 && n<turns.length)seek(n);
}
turns.forEach((_,i)=>{
  const key=keys.includes(i);
  const b=document.createElement("button");
  b.dataset.turn=i;b.title="Turn "+(i+1)+(key?" · Key decision":"");
  b.setAttribute("aria-label",b.title);b.classList.toggle("key",key);
  if(key){
    const shortcut=b.cloneNode();shortcut.textContent=i+1;
    $("#keys").append(shortcut);
  }
  $(".timeline").append(b);
});
$("#player").addEventListener("click",e=>{
  const b=e.target.closest("button");
  if(!b)return;
  if(b.dataset.turn!==undefined)jump(+b.dataset.turn);
  else if(b.dataset.pick){
    picked=b.dataset.pick;panel();updateControls();$("#outcome").focus({preventScroll:true});
  }else if(b.dataset.request!==undefined){request=+b.dataset.request;playing=false;updateControls();panel();}
  else switch(b.id){
    case "prev":jump(turn-1);break;
    case "next":jump(turn+1);break;
    case "start":case "restart":seek(0,true);break;
    case "outcome":
      if(innerWidth<=800) $(".viewer").scrollIntoView({block:"start"});
      play();break;
    case "play":play();break;
    case "analysis":case "skip":mode="watch";panel();updateControls();break;
    case "challenge":case "retry":mode="pick";seek(turn);break;
    case "another":mode="pick";seek(keys.find(k=>k>turn)??keys[0]);break;
    case "log":showLog();break;
  }
});
function showLog(){
  if(playing)play();
  $("#history").innerHTML=turns.slice(0,turn+1).map((t,i)=>
    '<h3>Turn '+(i+1)+'</h3>'+t.events.slice(0,i===turn?index+1:undefined).map(e=>'<p>'+e.message+'</p>').join("")).join("");
  $("dialog").showModal(); $("#history").scrollTop=$("#history").scrollHeight;
}
$("#close").onclick=()=>$("dialog").close();
addEventListener("keydown",e=>{
  if(e.altKey||e.ctrlKey||e.metaKey||$("dialog").open||e.target.closest("select,summary"))return;
  if(e.key==="ArrowLeft")jump(turn-1);
  if(e.key==="ArrowRight")jump(turn+1);
  if(e.code==="Space"&&!e.target.closest("button,a")){e.preventDefault();play();}
});
document.addEventListener("visibilitychange",()=>{if(document.hidden&&playing)play();});
motion.addEventListener("change",()=>paint(true));
$("#speedup").textContent=recording.speed;
$("#interval").textContent=recording.interval;
$("tbody").innerHTML=recording.rows.map((r,i)=>'<tr class="'+(i===1?"winner":"")+'"><th scope="row">'+r[0]+
  '</th>'+r.slice(1).map((s,j)=>'<td>'+s+(j>=3?" ms":"")+'</td>').join("")+'</tr>').join("");
seek(6);requestAnimationFrame(clock);
