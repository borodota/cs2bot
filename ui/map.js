import {WIDTH,HEIGHT} from './world.js';
import {HZ} from './arena.js';

const mint='#bafb53', red='#ff777a';
function rect(c,x,y,w,h,colour){
  c.fillStyle=colour;c.fillRect(x,y,w,h);
}
function segment(c,x,y,x1,y1,color,weight=0.03){
  c.beginPath();c.moveTo(x,y);c.lineTo(x1,y1);c.lineWidth=weight;c.strokeStyle=color;c.stroke();
}
function circle(c,x,y,r,fill,line=null,w=0.04){
  c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fillStyle=fill;c.fill();
  if(line){c.lineWidth=w;c.strokeStyle=line;c.stroke()}
}
function label(c,txt,x,y,size,color){
  c.font=`bold ${size}px "JetBrains", monospace`;c.fillStyle=color;c.textAlign='center';c.textBaseline='middle';
  c.fillText(txt,x,y);
}

function background(c,world) {
  rect(c,0,0,WIDTH,HEIGHT,'#191f25');
  for(let i=0;i<WIDTH;i++)for(let j=0;j<HEIGHT;j++){
    const t=(i*17+j*243)%5;
    rect(c,i+0.013,j+0.013,0.974,0.974,`rgb(${26+t} ${33+t} ${39+t})`);
    if((i%4+j%4)===0){
      rect(c,i-0.09,j-0.015,0.18,0.03,'#46515b');
      rect(c,i-0.015,j-0.09,0.03,0.18,'#46515b');
    }
  }
  for(const [x,y] of [[2.3,12],[37.75,12],[20,2],[20,22]]) {
    c.save();c.translate(x,y);
    c.rotate(x===20?Math.PI/2:0);
    for(let n=0;n<3;n++){
      segment(c,n*0.28-0.5,-0.26,n*0.28-0.25,0,'#556068',0.085);
      segment(c,n*0.28-0.5,0.26,n*0.28-0.25,0,'#556068',0.085);
    }
    c.restore();
  }
  c.save();
  c.setLineDash([0.3,0.22]);
  c.strokeStyle='#4b555f';c.lineWidth=0.04;
  c.strokeRect(2.5,2.5,35,19);
  c.beginPath();c.arc(20,12,3,0,Math.PI*2);c.stroke();
  c.restore();
  label(c,world.index?'12':'07',20,12,1.4,'#58636e');
  label(c,'A',6.6,15.95,1.6,'#424d58');
  label(c,'B',33.4,8.15,1.6,'#424d58');
  // Small offset shadow under the raised walls and cargo stacks.
  for(const {x,y,w,h} of world.walls) {
    rect(c,x+0.22,y+0.37,w,h,'#0f1318');
    rect(c,x,y+0.21,w,h,'#11161b');
  }
  for(const {x,y,w,h,type,edge} of world.walls) {
    const top=edge?'#323b45':type===1?'#675341':type===3?'#3c5262':'#414b56';
    const line=edge?'#485360':type===1?'#af895f':type===3?'#6892aa':'#687783';
    rect(c,x,y,w,h,top);
    c.lineWidth=0.045;c.strokeStyle=line;c.strokeRect(x+0.025,y+0.025,w-0.05,h-0.05);
    if(edge) {
      for(let d=0.55;d<Math.max(w,h);d+=1.5){
        if(w>h)segment(c,x+d,y+0.2,x+d-0.24,y+0.75,'#49525c',0.1);
        else segment(c,x+0.2,y+d,x+0.75,y+d-0.24,'#49525c',0.1);
      }
      continue;
    }
    const vertical=h>w;
    c.save();c.translate(x+w/2,y+h/2);if(vertical)c.rotate(Math.PI/2);
    const l=vertical?h:w,z=vertical?w:h;
    c.strokeStyle='#151a2266';c.lineWidth=0.065;c.strokeRect(-l/2+0.16,-z/2+0.16,l-0.32,z-0.32);
    if(type===1||type===3){
      for(let t=-l/2+0.4;t<l/2-0.3;t+=0.24) {
        rect(c,t,-z/2+0.26,0.066,z-0.52,'#0d141944');
        rect(c,t+0.07,-z/2+0.26,0.034,z-0.52,'#ffffff11');
      }
    }else{
      segment(c,-l/2+0.19,-z/2+0.19,l/2-0.19,z/2-0.19,'#4c5864',0.082);
      segment(c,-l/2+0.19,z/2-0.19,l/2-0.19,-z/2+0.19,'#4c5864',0.082);
    }
    for(const side of [-1,1]){
      rect(c,side*l/2-(side>0?0.34:-0.07),-z/2+0.05,0.27,0.12,line);
      rect(c,side*l/2-(side>0?0.34:-0.07),z/2-0.17,0.27,0.12,line);
    }
    c.restore();
  }
}

function vision(c,world,a) {
  const gradient=c.createRadialGradient(a.x,a.y,0,a.x,a.y,11);
  gradient.addColorStop(0,'#bafb5345');gradient.addColorStop(1,'#bafb5300');
  c.beginPath();c.moveTo(a.x,a.y);
  const arc=0.70+0.55*a.skill;
  for(let i=-45;i<=45;i++){
    const th=a.angle+arc*i/45,dx=Math.cos(th),dy=Math.sin(th);
    const length=world.trace(a,dx,dy,11);
    c.lineTo(a.x+dx*length,a.y+dy*length);
  }
  c.closePath();c.fillStyle=gradient;c.fill();
}

function unit(c,a,time) {
  const col=a.id===0?mint:red;
  if(!a.hp){
    circle(c,a.x,a.y,0.4,'#080c0f55',col+'70');
    segment(c,a.x-0.14,a.y-0.14,a.x+0.14,a.y+0.14,col+'99',0.09);
    segment(c,a.x+0.14,a.y-0.14,a.x-0.14,a.y+0.14,col+'99',0.09);
    return;
  }
  c.save();c.translate(a.x,a.y);c.rotate(a.angle);
  circle(c,0,0,0.72,'#15191c66',col+'77',0.04);
  if(a.shield>0&&time>0)circle(c,0,0,0.80,'#8eb4ff16','#8eb4ff',0.043);
  if(a.wound>0)circle(c,0,0,0.75+a.wound*2,'transparent','#fff9',0.08);
  c.beginPath();c.moveTo(0.65,-0.235);c.lineTo(1.05,0);c.lineTo(0.65,0.235);c.fillStyle=col;c.fill();
  circle(c,0,0,0.49,'#12171c',col,0.105);
  circle(c,0,0,0.31,col);
  rect(c,0.05,-0.19,0.11,0.38,'#1b2126');
  c.restore();
  const tx=Math.max(1.95,Math.min(WIDTH-1.95,a.x));
  const top=a.y>2.65?a.y-1.30:a.y+1.32;
  c.fillStyle='#101419ea';c.beginPath();c.roundRect(tx-1.38,top-0.36,2.76,0.72,0.13);c.fill();
  label(c,a.name,tx,top+0.015,0.49,col);
  if(a.hp<100){
    rect(c,tx-0.93,top+0.41,1.86,0.085,'#101419');
    rect(c,tx-0.93,top+0.41,1.86*a.hp/100,0.085,col);
  }
}

export class Tactical {
  constructor(canvas){this.canvas=canvas;this.ctx=canvas.getContext('2d',{alpha:false})}
  draw(game,route=true){
    const c=this.ctx,canvas=this.canvas;
    const scale=Math.min(2,window.devicePixelRatio||1);
    const width=Math.round(canvas.clientWidth*scale),height=Math.round(canvas.clientHeight*scale);
    if(width<1||height<1)return;
    if(canvas.width!==width||canvas.height!==height||this.cached!==game.world.index){
      canvas.width=width;canvas.height=height;
      this.cached=game.world.index;
      this.bg=document.createElement('canvas');
      this.bg.width=width;this.bg.height=height;
      const b=this.bg.getContext('2d');
      b.scale(width/WIDTH,height/HEIGHT);background(b,game.world);
    }
    c.drawImage(this.bg,0,0);c.save();c.scale(width/WIDTH,height/HEIGHT);
    const a=game.hero;
    if(a.hp){
      vision(c,game.world,a);
      if(route&&a.target<0&&a.path.length){
        c.beginPath();c.moveTo(a.x,a.y);
        for(const p of a.path)c.lineTo(p.x,p.y);
        c.strokeStyle=mint+'b0';c.lineWidth=0.067;c.setLineDash([0.19,0.24]);c.stroke();c.setLineDash([]);
        const p=a.path.at(-1);
        circle(c,p.x,p.y,0.32,'#bafb5319',mint+'99');
        circle(c,p.x,p.y,0.11,mint);
      }
    }
    for(const l of game.lines){
      c.globalAlpha=1-(game.frame-l.at)/13;
      segment(c,l.x,l.y,l.ex,l.ey,l.id===0?'#d7ff70':'#ffb088',0.073);
      circle(c,l.ex,l.ey,l.hit===undefined?0.1:0.21,'#ffeabd');
    }
    c.globalAlpha=1;
    for(const player of game.players.slice(1))unit(c,player,game.time);
    unit(c,a,game.time);
    if(a.target>=0&&a.hp&&game.players[a.target].hp){
      const b=game.players[a.target];
      circle(c,b.x,b.y,1.01,'transparent','#ff7b71',0.051);
    }
    c.restore();
  }
}
