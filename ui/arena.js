// An original, deterministic free-for-all test bed. No desktop capture,
// key presses, Steam communication or connection to a game process.
import { World, WIDTH, HEIGHT, RADIUS, dist2, delta, clamp, bearing } from './world.js';

export const HZ=60, DT=1/HZ, MAG=20;
const names=['Scout','Vector','Iris','Granite','Pulse','Rook','Kite','Halo','Zenit','Echo'];
const styles=['Обход','Баланс','Натиск'];
export {styles};

export function prng(seed) {
  let s=seed>>>0;
  return () => {
    s=(s+0x6D2B79F5)|0;
    let x=Math.imul(s^(s>>>15),1|s);
    x^=x+Math.imul(x^(x>>>7),61|x);
    return ((x^(x>>>14))>>>0)/4294967296;
  };
}

function actor(id,skill) {
  return {
    id,name:names[id],skill,kills:0,deaths:0,shots:0,hits:0,damage:0,streak:0,
    best:0,metres:0,reloads:0,hp:0,respawn:0,flash:0,wound:0,hitMarker:0,
    x:0,y:0,angle:0,totalTime:0,aliveTime:0,ammo:MAG,
  };
}

export class Arena {
  constructor({seed=7123,count=6,skill=0.82,map=0,style=1,seconds=120}={}) {
    this.options={seed,count,skill,map,style,seconds};
    this.random=prng(seed);
    this.world=new World(map);
    this.frame=0;this.limit=seconds*HZ;
    this.players=Array.from({length:count},(_,id)=>actor(id,id===0?skill:0.36+0.29*this.random()));
    this.events=[]; this.lines=[]; this.particles=[];
    for(const a of this.players)this.spawn(a);
  }
  get hero(){return this.players[0];}
  get time(){return this.frame/HZ}
  get finished(){return this.frame>=this.limit}
  get rankings(){
    return this.players.slice().sort((a,b)=>b.kills-a.kills||a.deaths-b.deaths||b.damage-a.damage||a.id-b.id);
  }
  randomPoint() {
    const cells=this.world.free;
    return cells[Math.floor(this.random()*cells.length)];
  }
  // Favor concealed spawn points, far from the living. Only the respawn
  // system has this information. Individual agents see and hear locally.
  spawn(a) {
    let pick,top=-Infinity;
    for(let i=0;i<32;++i){
      const p=this.randomPoint();
      let nearest=500,exposure=0;
      for(const q of this.players)if(q!==a&&q.hp>0){
        nearest=Math.min(nearest,dist2(q,p));
        if(this.world.clear(p,q))exposure++;
      }
      const score=Math.sqrt(nearest)-exposure*2.2+this.random();
      if(score>top){top=score;pick=p}
    }
    Object.assign(a,{...pick,hp:100,ammo:MAG,shield:0.8,respawn:0,aliveTime:0,
      angle:bearing(pick,{x:WIDTH/2,y:HEIGHT/2}),vx:0,vy:0,
      state:'patrol',intent:null,path:[],hear:null,memory:null,target:-1,
      react:0,cool:0,reload:0,burst:0,heat:0,side:this.random()<0.5?-1:1,evade:0,
      flash:0,wound:0,hitMarker:0,patrolTime:0,blocked:0,scan:0,aimError:0});
    this.patrol(a);
  }

  patrol(a){
    let goal;
    const style=a.id===0?this.options.style:1;
    for(let i=0;i<14;++i){
      goal=this.randomPoint();
      const center=dist2(goal,{x:WIDTH/2,y:HEIGHT/2});
      if(dist2(goal,a)>42&&(style===1||style===2&&center<80||style===0&&center>92))break;
    }
    a.path=this.world.route(a,goal);
    a.intent='patrol';a.patrolTime=7+this.random()*4;a.blocked=0;
  }
  takeCover(a,threat){
    let best,d=Infinity;
    for(let i=0;i<70;++i){
      const p=this.randomPoint(),v=dist2(a,p);
      if(v<2||v>120||v>=d||this.world.clear(threat,p))continue;
      if(!this.world.clear(a,p,RADIUS))continue;
      best=p;d=v;
    }
    if(!best)return;
    a.path=[best];a.intent='cover';a.patrolTime=2.8;
  }
  perceive(a) {
    // Visibility is instantaneous, but reaction and turning take time.
    let target=null,score=Infinity;
    const fov=0.70+0.55*a.skill;
    for(const b of this.players){
      if(a===b||b.hp<=0||b.shield>0)continue;
      const d=dist2(a,b);
      const turn=Math.abs(delta(bearing(a,b)-a.angle));
      if(d>900||turn>fov||!this.world.clear(a,b))continue;
      const cost=Math.sqrt(d)+turn*5-(a.target===b.id?5:0);
      if(cost<score){score=cost;target=b}
    }
    if(target) {
      if(a.target!==target.id){
        a.target=target.id;
        a.react=0.075+0.43*(1-a.skill)+this.random()*0.10;
        a.aimError=(this.random()-0.5)*(1-a.skill)*0.4;
        a.burst=0;
      }
      a.memory={x:target.x,y:target.y,until:this.time+2.7};
    }else{
      if(a.target!==-1&&a.intent!=='cover'){a.path=[];a.intent=null}
      a.target=-1;
    }
    if(a.memory?.until<this.time)a.memory=null;
    if(a.hear?.until<this.time)a.hear=null;
    return target;
  }
  investigate(a) {
    const cue=a.memory||a.hear;
    if(!cue)return;
    if(dist2(a,cue)<1.1){a.hear=null;a.memory=null;return}
    if(a.intent!=='check'||!a.path.length||dist2(a.path.at(-1),cue)>6){
      a.path=this.world.route(a,cue);
      a.patrolTime=3;
      a.intent='check';
    }
  }
  move(a,dx,dy) {
    const speed=Math.hypot(dx,dy),max=3.3+0.65*a.skill;
    if(speed>max){dx*=max/speed;dy*=max/speed}
    const k=1-Math.exp(-14*DT);
    a.vx+=(dx-a.vx)*k;
    a.vy+=(dy-a.vy)*k;
    const ox=a.x,oy=a.y;
    // Slide along surfaces. Short-range separation is tactile, not vision.
    for(const b of this.players)if(b!==a&&b.hp>0) {
      const d=dist2(a,b);
      if(d<0.7){
        const push=3.5*(0.84-Math.sqrt(d))/Math.max(0.06,Math.sqrt(d));
        a.vx+=push*(a.x-b.x);a.vy+=push*(a.y-b.y);
      }
    }
    const nx=a.x+clamp(a.vx,-5,5)*DT,ny=a.y+clamp(a.vy,-5,5)*DT;
    if(this.world.fits(nx,a.y))a.x=nx;else a.vx=0;
    if(this.world.fits(a.x,ny))a.y=ny;else a.vy=0;
    const advanced=Math.hypot(a.x-ox,a.y-oy);
    a.metres+=advanced;
    a.blocked=advanced<DT*0.35&&speed>1.5?a.blocked+DT:0;
    if(a.blocked>0.42){a.path=[];a.intent=null;a.side*=-1;a.blocked=0}
  }
  decide(a) {
    if(a.hp<=0) return;
    const target=this.perceive(a);
    const skill=a.skill,profile=a.id===0?this.options.style:1;
    if(a.reload<=0&&a.ammo>=0&&(a.ammo===0||(!target&&a.ammo<7&&a.cool<=0))){
      a.reload=1.65;a.reloads++;a.burst=0;
      const danger=target||a.memory||a.hear;
      if(danger)this.takeCover(a,danger);
    }
    let heading=a.angle,vx=0,vy=0;
    const needCover=a.reload>0&&a.intent==='cover'&&a.path.length;
    if(target&&!needCover) {
      const range=Math.sqrt(dist2(a,target));
      const toward=bearing(a,target),lateralX=-Math.sin(toward),lateralY=Math.cos(toward);
      const extra=(1-skill)*0.045;
      if(a.evade<=0){a.side=-a.side;a.evade=0.40+this.random()*0.65}
      a.aimError*=Math.exp(-DT*(2+5*skill));
      heading=toward+a.aimError+Math.sin(this.time*9+a.id)*extra;
      const spacing=[10,7,4][profile];
      const approach=a.reload>0?-2.0:clamp((range-spacing)*0.55,-1.8,1.9);
      const strafe=(0.8+1.5*skill)*a.side;
      vx=Math.cos(toward)*approach+lateralX*strafe;
      vy=Math.sin(toward)*approach+lateralY*strafe;
      if(!this.world.fits(a.x+vx*0.14,a.y+vy*0.14))a.evade=0;
      a.state=a.react>0?'aim':'duel';
      if(a.reload<=0&&a.react<=0&&a.cool<=0&&Math.abs(delta(toward-a.angle))<0.025+0.26/Math.max(1,range)){
        this.shoot(a,range);
      }
    } else {
      if(!needCover)this.investigate(a);
      while(a.path.length&&dist2(a,a.path[0])<0.16)a.path.shift();
      if(!a.path.length||a.patrolTime<=0)this.patrol(a);
      const goal=a.path[0];
      if(goal){
        heading=bearing(a,goal);
        vx=Math.cos(heading)*4;vy=Math.sin(heading)*4;
        // Look along an audible bearing while closing on a last-known point.
        const cue=a.memory||a.hear;
        if(cue&&dist2(cue,a)>0.3&&a.intent==='check'&&this.world.clear(a,cue)){
          heading=bearing(a,cue);
        } else if(a.intent==='patrol'){heading+=Math.sin(a.aliveTime*2.6+a.id)*0.33}
      }
      a.state=needCover?'cover':a.intent||'patrol';
    }
    if(a.reload>0)a.state='reload';
    const turn=delta(heading-a.angle);
    const cap=(2.7+4.0*skill)*DT;
    a.angle=delta(a.angle+clamp(turn*(1-Math.exp(-DT*(8+20*skill))),-cap,cap));
    this.move(a,vx,vy);
  }
  shoot(a,range) {
    // Cast the actual shot up to the nearest wall. Only the first intersected
    // body can take damage, regardless of whom the bot intended to hit.
    if(a.ammo<=0||a.reload>0||a.hp<=0)return;
    const spread=0.010+0.078*(1-a.skill)+a.heat*0.021+Math.hypot(a.vx,a.vy)*0.004;
    const angle=a.angle+(this.random()+this.random()-1)*spread*2;
    const x=Math.cos(angle),y=Math.sin(angle);
    a.shots++;a.ammo--;a.shield=0;a.flash=0.065;
    a.heat+=0.36;a.burst++;
    const burstLimit=range>=11?3:5;
    a.cool=a.burst>=burstLimit?0.31:0.112;
    if(a.burst>=burstLimit)a.burst=0;
    let length=this.world.trace(a,x,y,55),hit=null;
    for(const b of this.players)if(b!==a&&b.hp>0){
      const vx=b.x-a.x,vy=b.y-a.y,d=vx*vx+vy*vy;
      if(d<15*15&&b.target!==a.id){
        // Noise has positional uncertainty and rapidly expires.
        const jitter=0.55*(1.3-b.skill);
        b.hear={x:a.x+(this.random()-0.5)*jitter,y:a.y+(this.random()-0.5)*jitter,until:this.time+1.6};
      }
      if(b.shield>0)continue;
      const projection=vx*x+vy*y;
      if(projection<0)continue;
      const q=RADIUS**2-(d-projection*projection);
      if(q<0)continue;
      const near=Math.max(0,projection-Math.sqrt(q));
      if(near<length){hit=b;length=near}
    }
    const ex=a.x+x*length,ey=a.y+y*length;
    this.lines.push({id:a.id,x:a.x,y:a.y,ex,ey,hit:hit?.id,at:this.frame});
    if(!hit)return;
    a.hits++;a.hitMarker=0.12;
    const damage=length>14?29:34;
    a.damage+=Math.min(hit.hp,damage);
    hit.hp=Math.max(0,hit.hp-damage);
    hit.wound=0.21;
    if(hit.target===-1)hit.hear={x:a.x,y:a.y,until:this.time+2.25};
    if(hit.hp===0){
      hit.respawn=2.15;hit.deaths++;hit.streak=0;hit.state='down';
      hit.vx=0;hit.vy=0;hit.path=[];
      a.kills++;a.streak++;a.best=Math.max(a.best,a.streak);
      a.memory=null;a.target=-1;
      this.events.unshift({at:this.frame,by:a.id,who:hit.id,metres:Math.round(length)});
      this.events.length=Math.min(12,this.events.length);
    }
  }
  step() {
    if(this.finished)return;
    this.frame++;
    this.lines=this.lines.filter(l=>this.frame-l.at<=12);
    for(const a of this.players){
      a.totalTime+=DT;
      if(a.hp===0){
        if((a.respawn-=DT)<=0)this.spawn(a);
        continue;
      }
      a.aliveTime+=DT;
      for(const field of ['react','cool','shield','flash','wound','evade','hitMarker','patrolTime'])a[field]=Math.max(0,a[field]-DT);
      if(a.reload>0&&(a.reload-=DT)<=0){a.ammo=MAG;a.reload=0}
      a.heat=Math.max(0,a.heat-DT*1.9);
    }
    // Rotate simulation order so the same player does not always fire first.
    for(let i=0;i<this.players.length;i++)this.decide(this.players[(this.frame+i)%this.players.length]);
  }
  advance(ticks){
    for(let i=0;i<ticks&&!this.finished;++i)this.step();
    return this;
  }
}

