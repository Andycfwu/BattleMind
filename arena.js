// Original pixel art. The two crystals stand for the two players. Only the
// recorded Showdown event stream can change the public position.
function makeArena(canvas) {
  const W = canvas.width = 480, H = canvas.height = 264;
  let c = canvas.getContext("2d", {alpha:false});
  const field = document.createElement("canvas");
  field.width = W; field.height = H;
  const screen = c;
  c = field.getContext("2d");
  let seed = 742546;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const {round, sin, cos, PI, abs, max} = Math;
  function rect(x,y,w,h,color) {
    c.fillStyle = color; c.fillRect(round(x), round(y), round(w), round(h));
  }
  function stroke(color, ...coords) {
    c.beginPath(); c.strokeStyle = color;
    for (let i=0;i<coords.length;i+=2) c.lineTo(round(coords[i])+.5,round(coords[i+1])+.5);
    c.stroke();
  }
  function facet(color, ...coords) {
    c.beginPath(); c.fillStyle=color;
    for (let i=0;i<coords.length;i+=2) c.lineTo(round(coords[i]),round(coords[i+1]));
    c.closePath(); c.fill();
  }
  function oval(x,y,a,b,color,solid=false,from=0,to=2*PI) {
    c.beginPath(); c.ellipse(x,y,abs(a),abs(b),0,from,to);
    if(solid){c.fillStyle=color;c.fill();}else{c.strokeStyle=color;c.stroke();}
  }
  function glow(x,y,r,color) {
    const g=c.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,color);g.addColorStop(1,color.slice(0,7)+"00");rect(x-r,y-r,2*r,2*r,g);
  }
  function gradient(y,h,colors) {
    const g=c.createLinearGradient(0,y,0,y+h);
    colors.forEach((a,i)=>g.addColorStop(i/(colors.length-1),a));rect(0,y,W,h,g);
  }
  const palettes = [
    ["#54f6de","#129ba9","#0c5e7c","#142d58","#cffff6","#3399f6"],
    ["#ffb65e","#ed663c","#a43458","#4f2358","#fff6bc","#f04c86"]
  ];
  const points = [[128,207,1.12],[355,129,.76]];
  gradient(0,162,["#101936","#303465","#73558b","#ee8481","#ffcf95"]);
  for(let i=0;i<156;i++)rect(random()*W,random()*83,1,1,i%6?"#d0ccff66":"#fff4e5");
  glow(238,60,88,"#ffb3889a");
  for(let y=-27;y<=27;y++) {
    const a=round(Math.sqrt(729-y*y));
    if(y<6 || y%5!==0)rect(238-a,60+y,a*2,1,y<0?"#fff2c6":"#ffd2a3");
  }
  for(let i=0;i<38;i++) {
    const x=random()*W, y=9+random()*85;
    for(let j=0;j<6;j++)rect(x+random()*40,y+j*2,5+random()*45,2,j===5?"#ffb19744":"#43386440");
  }
  for(let k=0;k<3;k++) {
    let h=0;
    for(let x=0;x<W;x+=3) {
      h=h*.9+random()*5-2.5;
      const y=78+k*17+sin(x/24+k)*12+sin(x/56+3)*10+h;
      rect(x,y,3,163-y,["#574771","#39385e","#252e56"][k]);
    }
  }
  // Layers of windows, rooftop water towers, antennas and a distant railway.
  for(let k=0;k<3;k++) {
    const color=["#45385e","#252749","#111d39"][k];
    for(let x=-5;x<W;) {
      const w=5+round(random()*(8+7*k)), y=66+random()*48+k*18+34*sin(x/W*PI);
      rect(x,y,w,171-y,color);
      rect(x,y,2,171-y,"#ad6b8955");
      rect(x+2,y-3,w/2,3,color);
      if(random()<.39){rect(x+4,y-18,1,16,color);rect(x+4,y-18,1,1,"#ff925e");}
      for(let i=x+3;i<x+w-1;i+=4)for(let t=y+4;t<157;t+=5)
        if(random()<.32)rect(i,t,random()<.8?2:1,2,["#f7be86aa","#73f1fb88","#ec92899c","#8d94df55"][round(random()*3)]);
      x+=w+1;
    }
  }
  for(const x of [18,80,430,454]){
    const y=x===430?38:51;
    rect(x,y,10,113,"#101932");rect(x+4,y-24,2,27,"#121935");
    rect(x+5,y-24,1,2,"#fff6cb");glow(x+5,y-24,8,"#fe6763aa");
    for(let j=2;j<75;j+=5)rect(x+2,y+j,6,1,x<100?"#51c7dd80":"#ff935299");
  }
  for(const [x,s] of [[0,1],[480,-1]]) {
    for(let i=0;i<2;i++)for(let j=0;j<175;j++)
      rect(x+s*j,8+13*i+j*.38+28*sin(j/53),2,1,"#182039");
    for(let j=0;j<90;j+=4)rect(x+s*j,134-j*.45,5,33+j*.45,"#0d1832");
  }
  gradient(157,107,["#263759","#182845","#0b162f"]);
  for(let j=-14;j<=14;j++)stroke("#586d993d",240+j*12,157,240+j*79,264);
  for(const y of [161,168,178,194,219,255])rect(0,y,W,1,"#6c82bd44");
  for(let i=0;i<430;i++){
    const x=random()*W,y=158+random()*102;
    rect(x,y,random()*20,1,x<210?"#4c95ca22":"#c688ac19");
  }
  rect(0,151,W,5,"#0a152e");
  for(let i=0;i<W;i+=28)rect(i,152,13,1,i<240?"#69ddfa":"#ffb378");
  for(const [j,[x,y,s]] of points.entries()) {
    const [a,b,d,,light]=palettes[j];
    const r=87*s;
    glow(x,y,99*s,a+"39");
    for(let h=12;h>=0;h--)oval(x,y+h*s,r,23*s,h===6?b:"#09142a",true);
    oval(x,y,r,23*s,"#33425d",true);
    oval(x,y,r-2,22*s,"#152339",true);
    oval(x,y,r-6,20*s,d,true);oval(x,y,r-13,18*s,"#17283c",true);
    for(let i=0;i<30;i++)oval(x,y,r-8,19*s,i%5?b:light,false,i*.21,i*.21+.14);
    oval(x,y,r-17,17*s,a); oval(x,y,r-38,10*s,b);
    oval(x,y,r-20,16*s,a+"22",true);
    for(const side of [-1,1]){
      rect(x+side*(r-6)-4,y+8*s,9,2,a);
      glow(x+side*(r-6),y+9*s,11,a+"7f");
    }
  }
  c=screen;
  function gem(x,y,r,h,p,shift) {
    const [a,b,d,e,light]=p;
    const ridge=x+sin(shift)*r*.5;
    facet(e,x,y-h,x+r,y-4,x,y+h,x-r,y-4);
    facet(a,x,y-h,x-r,y-4,ridge,y+h*.18);
    facet(b,x,y-h,ridge,y+h*.18,x+r,y-4);
    facet(d,x-r,y-4,ridge,y+h*.18,x,y+h);
    facet(e,ridge,y+h*.18,x+r,y-4,x,y+h);
    facet(light,x,y-h,x-r,y-4,x-r*.34,y-h*.27);
    stroke(a,x-r,y-4,x,y+h,x+r,y-4);
    stroke(light,x,y-h,ridge,y+h*.18,x+r,y-4);
    stroke(b,ridge,y+h*.18,x,y+h);
  }
  function piece(j,state,t,scale,offset) {
    const [x,ground,s]=points[j], p=palettes[j];
    const y=ground-s*(57+3*sin(t*2+j));
    if(!scale)return;
    c.save(); c.translate(x+offset,ground);
    c.scale(s*scale,s*scale); c.translate(0,(y-ground)/s);
    glow(0,0,67,p[0]+"60");
    oval(0,49,28,6,p[0]+"77",true);
    for(let k=-1;k<=1;k+=2){
      for(let i=0;i<2;i++){
        c.save();c.translate(k*(29+i*14),i*11+sin(t*3+i+j)*3);c.rotate(k*(.35+i*.35));
        gem(0,0,8-i*2,28-i*11,p,t+i);c.restore();
      }
    }
    const profile=state.name.charCodeAt(0)%3;
    gem(0,-3,22+profile*2,42-profile*4,p,t);
    if(profile===1) gem(0,-42,6,10,p,t);
    if(profile===2) {
      for(const k of [-1,1]) gem(14*k,-31,7,16,p,t);
    }
    c.save(); c.rotate(j?-.24:.24);
    oval(0,1,49,10,p[0],false,-.32,PI+.32);
    oval(0,1,49,10,p[4],false,t%PI,t%PI+.5);
    c.restore();
    gem(0,1,6,11,[p[4],p[0],p[1],p[2],p[4]],t);
    for(let i=0;i<19;i++){
      const u=(i*.381+t*.12)%1, a=t+i*4.2;
      rect(cos(a)*(26+i%6*5),46-93*u,i%4?1:2,2,p[i%2?0:4]);
    }
    if(state.status==="slp"){c.fillStyle="#fff";c.font="bold 13px monospace";c.fillText("z Z",19,-32+4*sin(t*3));}
    if(state.status==="par")stroke("#ffe883",-35,-22,-29,-15,-36,-15,-28,-4);
    c.restore();
  }
  function effect(event,u,t) {
    const j=event.side, move=event.move;
    const [x,g,s]=points[j],y=g-s*57;
    const [a,b,h]=points[1-j],z=b-h*57;
    const intensity=sin(PI*u);
    c.save();c.globalAlpha=max(0,intensity);
    if(move==="Agility"||move==="Recover"||move==="Soft-Boiled"||event.kind==="-heal"){
      const color=move==="Agility"?"#ffde88":"#82ffcb";
      for(let i=0;i<4;i++){
        const f=(u+i/4)%1;
        oval(x,g-s*98*f,s*(32+23*f),9,color);
        rect(x+cos(f*8)*35,g-72*f,2,6,color);
      }
      glow(x,y,64,color+"83");
    }else if(move?.startsWith("Thunder")){
      for(let i=0;i<3;i++){
        const dx=sin(Math.floor(t*19)+i*99)*19;
        c.lineWidth=i===0?4:1;
        stroke(i===0?"#ffc93f":"#fffccb",x,y,x+(a-x)*.37,y+(z-y)*.37+dx,(x+a)/2+dx,(y+z)/2-18,x+(a-x)*.72,y+(z-y)*.72+dx,a,z);
      }
      glow(a,z,64,"#fff4a9b0");
    }else if(move){
      const ice=["Ice Beam","Blizzard","Surf"].includes(move);
      const color=move==="Psychic"?"#e9a7ff":ice?"#7feaff":move==="Sleep Powder"?"#cbff9e":move==="Lovely Kiss"?"#ffa3c7":"#ffb274";
      for(let i=0;i<14;i++){
        const v=Math.min(1,max(0,u*1.6-i*.035));
        const dx=x+(a-x)*v,dy=y+(z-y)*v;
        if(move==="Psychic")oval(dx,dy,7+i*1.6,10+i*1.6,i%2?color:"#fff3ff");
        else if(move==="Explosion")glow(dx,dy,49,"#ffbe534f");
        else rect(dx+12*sin(i*8+u*4),dy+18*cos(i*3+u*7),6,6,color);
        glow(dx,dy,23,color+"44");
      }
      if(u>.5){
        const radius=(u-.5)*130;
        glow(a,z,radius+19,color+"bb");
        for(let i=0;i<16;i++)stroke(color,a+radius*.6*cos(i*PI/8),z+radius*.6*sin(i*PI/8),a+radius*cos(i*PI/8),z+radius*sin(i*PI/8));
      }
    }else if(["-damage","-status","cant","-unboost","-boost"].includes(event.kind)){
      glow(x,y,65,event.kind==="-damage"?"#ff65579c":"#fff39b83");
      for(let i=0;i<7;i++)rect(x+33*cos(i*7),y+sin(i)*12+(event.kind==="-boost"?-u:u)*30,3,3,"#fff2c0");
    }else if(event.kind==="switch"||event.kind==="faint"){
      rect(x-13*intensity,0,26*intensity,g,palettes[j][0]+"55");
      oval(x,g,76*u,18*u,palettes[j][4]);
    }
    c.restore();
  }
  return (sides,event,u,time,reduced)=>{
    const t=reduced?0:time/1000;
    c.drawImage(field,0,0);
    if(!reduced)for(let i=0;i<88;i++){
      const v=(i*97+t*85)%H;
      stroke("#bfdfff30",(i*71)%W,v,(i*71)%W-1,v+3);
    }
    for(const j of [1,0]){
      const e=event?.side===j&&!reduced?event:null;
      const size=e?.kind==="faint"?1-u:e?.kind==="switch"?u:e?.kind==="-damage"?1:sides[j].status==="fnt"?0:1;
      piece(j,sides[j],t,size,e?.kind==="-damage"?sin(u*31)*4*(1-u):0);
    }
    if(event&&!reduced)effect(event,u,t);
  };
}
