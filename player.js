"use strict";
const $ = selector => document.querySelector(selector);
const turns = recording.turns;
const keys = turns.flatMap((t,i)=> t.choices[0].choice !== t.choices[0].direct ? [i] : []);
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

let turn=6, index=-1, mode="pick", picked="", request=0;
let playing=false, continuous=false, finished=false;
const data = ()=>turns[turn];
const current = ()=>data().events[index];
const sides = ()=>current()?.sides ?? data().opening;
const revealed = ()=> mode==="watch" || !!picked;
function updateControls() {
  $("#prev").disabled = turn===0;
  $("#next").disabled = turn===turns.length-1;
  const title = playing?"Pause":finished?(turn===31?"Replay match":"Play next"):index<0?(revealed()?"Play turn":"Reveal & play"):"Resume";
  $("#play").innerHTML='<span aria-hidden="true">'+(playing?"Ⅱ":"▶")+"</span> "+title;
  $("#play").title=title+" (Space)";
  $("#turn").textContent="Turn "+(turn+1)+" / "+turns.length;
  const messages = data().events.filter((_,i)=>i<=index && cue().events[i]===cue().events[index]);
  $("#message").textContent=messages.map(e=>e.message).join(" ") || (revealed()?"Ready to play the recorded turn.":"Choose an action or reveal the recorded move.");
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
// The timebase is the encoded video. No event timers or speculative outcomes.
const video = $("video");
const cover = $("#opening");
const speed = $("#speed");
const prompts = $("#prompts");
const cue = () => film.turns[turn];
let generation = 0;
let frameHandle = null;
let desired = 0;
let initialized = false;
let lastSecond = -1;
let guided = false;

function paint() {
  const state = sides();
  $("#near").textContent = state[0].name+" · "+state[0].hp+"%";
  $("#far").textContent = state[1].name+" · "+state[1].hp+"%";
  const whole = Math.floor(video.currentTime || 0);
  if (whole !== lastSecond) {
    const stamp = s => Math.floor(s/60)+":"+String(s%60).padStart(2,"0");
    $("#stamp").textContent = stamp(whole)+" / "+stamp(Math.round(film.frames/film.fps));
    lastSecond=whole;
  }
}
function scheduleFrame() {
  if (!playing || frameHandle !== null) return;
  if (video.requestVideoFrameCallback) {
    frameHandle=video.requestVideoFrameCallback((_,meta)=>{
      frameHandle=null;
      syncFrame(Math.round(meta.mediaTime*film.fps));
      scheduleFrame();
    });
  } else {
    frameHandle=requestAnimationFrame(()=>{
      frameHandle=null;
      syncFrame(Math.floor(video.currentTime*film.fps));
      scheduleFrame();
    });
  }
}
function cancelFrame() {
  if (frameHandle === null) return;
  if (video.cancelVideoFrameCallback) video.cancelVideoFrameCallback(frameHandle);
  else cancelAnimationFrame(frameHandle);
  frameHandle=null;
}
function syncFrame(frame) {
  if (!playing || video.seeking || frame < desired) return;
  if (frame >= (film.turns[turn+1]?.entry ?? film.frames) - 1 && !continuous) {
    finishTurn();
    return;
  }
  cover.hidden=true;
  let refresh=false;
  while (continuous && turn+1<turns.length && frame>=film.turns[turn+1].entry) {
    if(prompts.checked && keys.includes(turn+1)) {
      mode="pick";
      seek(turn+1);
      guided=true;
      return;
    }
    turn++; index=-1; request=0; picked=""; mode="watch"; refresh=true;
  }
  const prior=index;
  while(index+1<cue().events.length && cue().events[index+1]<=frame) {
    index++;
    if(index===data().replacement){request=1;refresh=true;}
  }
  if(refresh)panel();
  if(refresh || prior!==index){updateControls();observed();}
  paint();
}
function finishTurn() {
  playing=false;
  video.pause();
  cancelFrame();
  finished=true;
  cover.hidden=true;
  index=data().events.length-1;
  if(data().choices.length===2)request=1;
  if(turn+1<turns.length)video.currentTime=(film.turns[turn+1].entry-2)/film.fps;
  updateControls();panel();paint();
}
function failure() {
  playing=false;
  cancelFrame();
  updateControls();panel();
  $("#message").textContent="The video couldn’t load. Reload to retry, or use the timeline to explore the decisions.";
}
function resumeVideo() {
  if(!playing)return;
  if(video.error){failure();return;}
  if(!initialized){
    video.preload="auto";
    $("#message").textContent="Loading battle footage…";
    return;
  }
  const currentGeneration=generation;
  video.playbackRate=Number(speed.value);
  video.play().then(scheduleFrame).catch(error=>{
    if(currentGeneration===generation && playing && error.name!=="AbortError")failure();
  });
}
function seek(n,automatic=false) {
  generation++;
  video.pause();
  cancelFrame();
  guided=false;
  if (automatic && prompts.checked && keys.includes(n)){
    guided=true;
    automatic=false;
    mode="pick";
  }
  turn=n;index=-1;request=0;picked="";finished=false;
  continuous=playing=automatic;
  if(automatic)mode="watch";
  desired=cue().start;
  cover.src="stills/"+(turn+1)+".jpg";
  cover.alt="Start of turn "+(turn+1)+". "+sides().map(s=>s.name+" at "+s.hp+" percent HP").join(" facing ")+".";
  cover.hidden=false;
  if(initialized)video.currentTime=desired/film.fps;
  updateControls();panel();paint();resumeVideo();
}
function play() {
  if(finished){seek((turn+1)%turns.length,true);return;}
  if(!revealed())mode="watch";
  if(guided && prompts.checked)continuous=true;
  playing=!playing;
  if(playing)resumeVideo();
  else {video.pause();cancelFrame();}
  updateControls();panel();
}
function initVideo() {
  if(initialized)return;
  if(Math.abs(video.duration-film.frames/film.fps)>.05){failure();return;}
  initialized=true;
  video.currentTime=desired/film.fps;
  resumeVideo();
}
video.addEventListener("loadedmetadata",initVideo);
video.addEventListener("seeked",()=>{paint();scheduleFrame();});
video.addEventListener("waiting",()=>{if(playing)$("#message").textContent="Loading battle footage…";});
video.addEventListener("playing",()=>{if(playing)updateControls();});
video.addEventListener("error",failure);
video.addEventListener("ended",()=>{if(playing && turn===31)finishTurn();});
speed.onchange=()=>video.playbackRate=Number(speed.value);
prompts.onchange=()=>{
  if(prompts.checked && mode==="pick" && index<0)guided=true;
  if(playing && prompts.checked)continuous=true;
};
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
  }else if(b.dataset.request!==undefined){if(playing)play();request=+b.dataset.request;updateControls();panel();}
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

$("#speedup").textContent=recording.speed;
$("#interval").textContent=recording.interval;
$("tbody").innerHTML=recording.rows.map((r,i)=>'<tr class="'+(i===1?"winner":"")+'"><th scope="row">'+r[0]+
  '</th>'+r.slice(1).map((s,j)=>'<td>'+s+(j>=3?" ms":"")+'</td>').join("")+'</tr>').join("");
seek(6);if(video.readyState>=1)initVideo();if(video.error)failure();
