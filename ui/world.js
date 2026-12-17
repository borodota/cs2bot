// Distances in metres. The same geometry drives path finding, visibility,
// hit tests and both renderers. Each cell has one metre of clearance.
export const WIDTH = 40, HEIGHT = 24, RADIUS = 0.37;
export const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
export const dist2 = (a,b) => (a.x-b.x)**2 + (a.y-b.y)**2;
export const bearing = (a,b) => Math.atan2(b.y-a.y,b.x-a.x);
export const delta = angle => Math.atan2(Math.sin(angle),Math.cos(angle));

const border = [[0,0,40,1],[0,23,40,1],[0,1,1,22],[39,1,1,22]];
const layouts = [
  // Freight yard, the open side of each group faces another approach.
  [[4,4,5,2],[4,6,2,3],[12,1,2,5],[17,4,5,2],[26,3,3,5],[33,4,4,2],
   [9,9,3,4],[1,13,5,2],[15,9,4,2],[15,11,2,4],[21,13,4,2],[23,9,2,4],
   [28,11,3,4],[34,9,5,2],[3,18,4,2],[11,16,3,5],[18,18,5,2],[26,18,2,5],
   [31,18,5,2],[34,15,2,3]],
  // An enclosed warehouse with a staggered central corridor.
  [[1,6,4,2],[8,3,2,7],[13,4,4,2],[20,1,2,6],[25,4,5,2],[33,3,2,5],
   [5,11,2,3],[10,13,4,2],[13,9,5,2],[19,12,2,3],[23,10,5,2],[27,14,2,3],
   [31,11,5,2],[4,17,5,3],[12,18,2,5],[17,18,7,2],[27,20,6,2],[34,16,5,2]]
];
export const names = ['Терминал 07','Склад 12'];

export class World {
  constructor(index=0) {
    this.index = index;
    this.walls = [...border,...layouts[index]].map(([x,y,w,h],i)=>({x,y,w,h,
      edge: i<4, type: i<4 ? 0 : (i*7+index)%5, height:i<4 ? 5 : 2.45 + (i%3)*0.45
    }));
    this.blocked = new Uint8Array(WIDTH*HEIGHT);
    this.free = [];
    for(let i=0;i<WIDTH*HEIGHT;++i) {
      const x=i%WIDTH+0.5,y=Math.floor(i/WIDTH)+0.5;
      if(this.fits(x,y)) this.free.push({x,y});
      else this.blocked[i]=1;
    }
  }

  fits(x,y,r=RADIUS) {
    if(x<r||y<r||x>WIDTH-r||y>HEIGHT-r)return false;
    for(const b of this.walls) {
      const dx=x-clamp(x,b.x,b.x+b.w),dy=y-clamp(y,b.y,b.y+b.h);
      if(dx*dx+dy*dy<r*r) return false;
    }
    return true;
  }

  // Ray vs. expanded axis-aligned boxes, slab intersection. dx,dy can
  // be a segment vector (limit = 1) or a unit vector (limit in metres).
  trace(p,dx,dy,limit=60,pad=0) {
    const ix=1/(Math.abs(dx)<1e-10?1e-10:dx);
    const iy=1/(Math.abs(dy)<1e-10?1e-10:dy);
    let first=limit;
    for(const b of this.walls) {
      const x1=(b.x-pad-p.x)*ix,x2=(b.x+b.w+pad-p.x)*ix;
      const y1=(b.y-pad-p.y)*iy,y2=(b.y+b.h+pad-p.y)*iy;
      const lo=Math.max(Math.min(x1,x2),Math.min(y1,y2));
      if(lo>first)continue;
      const hi=Math.min(Math.max(x1,x2),Math.max(y1,y2));
      if(hi>=0&&hi>=lo)first=Math.min(first,Math.max(0,lo));
    }
    return first;
  }
  clear(a,b,padding=0) {
    return this.trace(a,b.x-a.x,b.y-a.y,1,padding)>=1;
  }
  // Breadth-first search on a uniform grid gives the shortest cardinal
  // path. String pulling skips visible waypoints with body clearance.
  route(a,b) {
    const key=p=>Math.floor(p.x)+WIDTH*Math.floor(p.y);
    const start=key(a),end=key(b);
    if(this.blocked[start]!==0||this.blocked[end]!==0)return [];
    if(this.clear(a,b,RADIUS))return [{x:b.x,y:b.y}];
    const prev=new Int16Array(WIDTH*HEIGHT).fill(-1);
    const queue=new Int16Array(WIDTH*HEIGHT);
    let head=0,tail=0;
    queue[tail++]=start;
    prev[start]=start;
    while(head!==tail&&prev[end]===-1){
      const v=queue[head++];
      for(const u of [v+1,v-1,v+WIDTH,v-WIDTH]){
        if(this.blocked[u]||prev[u]!==-1)continue;
        queue[tail++]=u;
        prev[u]=v;
      }
    }
    if(prev[end]===-1)return [];
    const reverse=[];
    for(let i=end;i!==start;i=prev[i]){
      reverse.push({x:i%WIDTH+0.5,y:Math.floor(i/WIDTH)+0.5});
    }
    reverse.push({x:start%WIDTH+0.5,y:Math.floor(start/WIDTH)+0.5});
    const result=[];
    let current=a;
    for(let i=reverse.length-1;i>=0;){
      let j=0;
      while(j<i&&!this.clear(current,reverse[j],RADIUS))j++;
      current=reverse[j];
      result.push(current);
      i=j-1;
    }
    return result;
  }
}
