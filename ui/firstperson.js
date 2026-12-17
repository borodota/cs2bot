// Optional WebGL view of the same simulation. Geometry and textures are all
// procedural. The simulation owns movement, collision and hit detection.
import * as T from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import {prng} from './arena.js';

const dark='#25323b',steel='#495967', light='#dee5e3', lime='#c4fc53', red='#fc5d45';
function box(parent,x,y,z,w,h,d,color,emissive=false){
  const m=emissive?new T.MeshBasicMaterial({color}):new T.MeshStandardMaterial({color,roughness:.72});
  const obj=new T.Mesh(new T.BoxGeometry(w,h,d),m);
  obj.position.set(x,y,z);
  parent.add(obj);
  return obj;
}

// Combine static colored meshes to limit draw calls for integrated GPUs.
function batch(parent) {
  parent.updateMatrixWorld(true);
  for(const basic of [true,false]){
    const meshes=parent.children.filter(m=>m.isMesh&&!!m.material.isMeshBasicMaterial===basic&&!m.material.map);
    if(meshes.length<2)continue;
    const geos=[];
    for(const mesh of meshes){
      const g=mesh.geometry;
      g.applyMatrix4(mesh.matrix);
      const n=g.attributes.position.count,colors=new Float32Array(n*3);
      for(let i=0;i<n;i++)mesh.material.color.toArray(colors,i*3);
      g.setAttribute('color',new T.BufferAttribute(colors,3));
      geos.push(g);mesh.removeFromParent();mesh.material.dispose();
    }
    const joined=mergeGeometries(geos,false);
    const mat=basic?new T.MeshBasicMaterial({vertexColors:true}):new T.MeshStandardMaterial({vertexColors:true,roughness:.77});
    const result=new T.Mesh(joined,mat);
    parent.add(result);
    for(const g of geos)g.dispose();
  }
}

function texture(w,h,paint) {
  const canvas=document.createElement('canvas');
  canvas.width=w;canvas.height=h;
  paint(canvas.getContext('2d'));
  const t=new T.CanvasTexture(canvas);t.colorSpace=T.SRGBColorSpace;t.anisotropy=4;
  return t;
}
function tile(parent,x,y,z,w,h,map,rot=-Math.PI/2,flat=false) {
  const mat=new T.MeshBasicMaterial({map,transparent:true,depthWrite:false,side:T.DoubleSide});
  const m=new T.Mesh(new T.PlaneGeometry(w,h),mat);m.position.set(x,y,z);
  if(flat)m.rotation.x=rot;else m.rotation.y=rot;
  parent.add(m);return m;
}
function textPanel(str){
  return texture(512,160,c=>{
    c.fillStyle='#192e35';c.fillRect(0,0,512,160);
    c.fillStyle='#c4f364';c.fillRect(0,0,15,160);
    c.fillStyle='#edf6f2';c.font='bold 92px Arial';c.textAlign='center';c.fillText(str,265,114);
  });
}
function makeYard(world) {
  const yard=new T.Group();
  const random=prng(311);
  const surface=texture(512,512,c=>{
    c.fillStyle='#646e72';c.fillRect(0,0,512,512);
    for(let i=0;i<45000;i++){
      c.fillStyle=random()<.5?'#b8bfcc20':'#1f262c25';
      c.fillRect(random()*512,random()*512,random()*3,random()*4);
    }
    c.fillStyle='#313c44';c.fillRect(0,0,512,3);c.fillRect(0,0,3,512);
    c.fillStyle='#899596';c.fillRect(0,3,512,1);c.fillRect(3,0,1,512);
    for(let x of [18,494])for(let y of [18,494]){c.beginPath();c.arc(x,y,3,0,7);c.fillStyle='#41494b';c.fill()}
  });
  surface.wrapS=surface.wrapT=T.RepeatWrapping;surface.repeat.set(10,6);
  const floor=new T.Mesh(new T.PlaneGeometry(40,24),new T.MeshStandardMaterial({map:surface}));
  floor.rotation.x=-Math.PI/2;floor.position.set(20,0,12);yard.add(floor);
  const blank=new T.Group(),colour=['#627887','#b67142','#758a90','#3d6c86','#5b717c'];
  for(const b of world.walls) {
    const {x,y:z,w,h:d,height:H,edge}=b,mid=x+w/2,zc=z+d/2,vert=d>w;
    const wall=edge?'#97a7ae':colour[b.type],trim=edge?'#435566':'#3e4b54';
    box(blank,mid,H/2,zc,w,H,d,wall);
    box(blank,mid,H-.08,zc,w+.05,.16,d+.05,trim);
    box(blank,mid,.13,zc,w+.07,.26,d+.07,trim);
    const sep=edge?3:.32;
    const len=vert?d:w;
    for(let t=0.15;t<=len-0.1;t+=sep) {
      const col=edge?'#687c8b':wall;
      box(blank,vert?mid:x+t,H/2,vert?z+t:zc,vert?w+.055:edge?.15:.1,H-.25,vert?(edge?.15:.1):d+.055,col);
    }
    if(edge) {
      box(blank,mid,H-.63,zc,w+.045,.36,d+.045,'#2e4657');
      box(blank,mid,H-.92,zc,w+.05,.075,d+.05,'#e5bf53');
      for(let j=2;j<len-2;j+=7){
        box(blank,vert?mid:x+j,H-1.6,vert?z+j:zc,vert?w+.3:1.75,.14,vert?1.75:d+.3,'#e7fcff',true);
      }
    }else{
      for(const i of [-1,1])for(const j of [-1,1]){
        const a=mid+i*(w/2-.055),b=zc+j*(d/2-.055);
        box(blank,a,H/2,b,.16,H,.16,trim);
        box(blank,a,H-.35,b,.18,.33,.18,'#ffb545');
      }
      for(const sign of [-1,1]){
        const px=vert?mid+sign*(w/2+.033):mid-.6;
        const pz=vert?zc-.6:zc+sign*(d/2+.033);
        box(blank,px,H-.52,pz,vert?.02:.38,.32,vert?.38:.02,light);
      }
    }
    // Painted ambient shadows at the base.
    for(let s=1;s<=4;s++)box(blank,mid+.055*s,.004+s*.0006,zc+.065*s,w+.1*s,.001,d+.09*s,['','#26323b','#313c44','#424e56','#515e63'][s]);
  }
  for(const z of [2.4,21.6])for(let i=2;i<38;i+=1.2)box(blank,i,.014,z,.85,.009,.085,'#ffbe41');
  for(const x of [2.4,37.6])for(let i=3;i<21;i+=1.2)box(blank,x,.014,i,.085,.009,.85,'#ffbe41');
  for(let i=0;i<54;i++){
    const x=random()*54-7,z=random()*38-7;
    if(x>-2&&x<42&&z>-2&&z<26)continue;
    const h=5+random()*11;
    box(blank,x,h/2,z,4,h,4,'#768d9d');
    box(blank,x,h+.25,z,2.4,.5,2.4,'#596f82');
    for(let j=5;j<h;j+=1.3)box(blank,x,j,z,4.05,.55,4.05,'#536b7d');
  }
  for(const x of [5,35])for(const z of [-1,25]){
    box(blank,x,5,z,.22,10,.22,'#476073');
    box(blank,x,9.8,z,2.3,.85,.28,dark);
    box(blank,x,9.8,z,2,.55,.3,'#fffbee',true);
  }
  batch(blank);yard.add(blank);
  const n=world.index?'12':'07';
  for(const [x,z,r,s] of [[1.13,12,Math.PI/2,'A / '+n],[38.87,12,-Math.PI/2,'B / '+n],[20,1.12,0,'N / '+n],[20,22.88,Math.PI,'S / '+n]]){
    tile(yard,x,2.7,z,3.8,1.18,textPanel(s),r);
  }
  return yard;
}

function weapon(fp) {
  const g=new T.Group(),body=new T.Group();
  box(body,0,0,-.02,.105,.122,.42,dark);
  box(body,0,.03,-.21,.088,.097,.22,fp?'#8a9b91':steel);
  box(body,0,-.005,-.38,.05,.05,.24,steel);
  box(body,0,-.006,-.485,.068,.07,.092,dark);
  box(body,0,-.1,-.068,.064,.18,.09,'#26313a').rotation.x=-.19;
  box(body,0,.078,.01,.095,.026,.29,steel);
  box(body,0,.017,.19,.09,.08,.019,steel);
  box(body,0,.047,.205,.07,.013,.008,fp?lime:red,true);
  box(body,0,.1,.047,.071,.02,.081,dark);
  for(let i=0;i<6;i++)box(body,0,.092,-.11-i*.032,.08,.012,.014,dark);
  for(const side of [-1,1]){
    box(body,.034*side,.128,.045,.009,.058,.052,dark);
    box(body,.056*side,.024,-.009,.008,.031,.13,fp?'#91b44d':'#bb4136');
  }
  box(body,0,.157,.045,.074,.009,.053,dark);
  box(body,0,.126,.04,.008,.008,.004,'#ff6c48',true);
  if(fp){
    // Robot forearms, built out of articulated metal segments.
    box(body,.015,-.129,.087,.09,.103,.119,steel);
    box(body,.05,-.18,.182,.145,.154,.222,dark).rotation.x=.26;
    box(body,-.064,-.048,-.208,.089,.111,.111,dark);
    box(body,-.165,-.122,-.16,.22,.114,.125,steel).rotation.z=.62;
    box(body,-.283,-.217,-.123,.205,.15,.142,dark).rotation.z=.53;
    box(body,-.321,-.265,-.04,.136,.146,.204,steel).rotation.x=.38;
    box(body,-.312,-.368,.102,.164,.16,.255,dark).rotation.x=.61;
    box(body,-.31,-.34,.056,.166,.16,.042,steel).rotation.x=.61;
    box(body,-.25,-.183,-.13,.027,.154,.154,'#abd55b').rotation.z=.58;
  }
  batch(body);g.add(body);
  const flash=box(g,0,-.006,-.565,.1,.10,.19,'#ff971a',true);
  flash.rotation.z=.72;
  flash.visible=false;g.userData.flash=flash;
  return g;
}

function robot(){
  const rig=new T.Group(),chest=new T.Group(),legs=[];
  // Body faces -Z. The eye level matches the camera of the observer.
  box(chest,0,1.08,0,.4,.46,.31,dark);
  box(chest,0,1.27,-.052,.5,.31,.36,red);
  box(chest,0,1.29,-.246,.32,.13,.039,dark);
  box(chest,0,1.52,0,.22,.21,.23,steel);
  box(chest,0,1.68,-.035,.36,.33,.32,red);
  box(chest,0,1.69,-.21,.38,.14,.08,dark);
  box(chest,0,1.69,-.258,.29,.042,.016,'#ffd56d',true);
  box(chest,0,.85,0,.44,.17,.33,steel);
  for(const s of [-1,1]){
    box(chest,.33*s,1.34,-.03,.22,.23,.33,'#f68856');
    box(chest,.32*s,1.19,-.08,.17,.25,.19,dark);
    box(chest,.225*s,1.2,-.26,.17,.16,.35,steel).rotation.y=.4*s;
    const leg=new T.Group();
    leg.position.set(.13*s,.79,0);
    box(leg,0,-.2,0,.19,.36,.21,dark);
    box(leg,0,-.51,0,.17,.34,.19,steel);
    box(leg,0,-.46,-.08,.19,.17,.086,red);
    box(leg,0,-.70,-.06,.21,.135,.32,dark);
    batch(leg);legs.push(leg);rig.add(leg);
  }
  batch(chest);
  const gun=weapon(false);gun.position.set(.103,1.315,-.39);gun.scale.setScalar(1.33);
  chest.add(gun);rig.add(chest);
  const shadow=tile(rig,0,.023,0,1.35,1.08,texture(128,128,c=>{
    const f=c.createRadialGradient(64,64,5,64,64,63);
    f.addColorStop(0,'#06101ad9');f.addColorStop(1,'#06101a00');c.fillStyle=f;c.fillRect(0,0,128,128);
  }),-Math.PI/2,true);
  rig.userData={legs,gun,chest,shadow};return rig;
}

function dispose(root){
  if(!root)return;
  root.removeFromParent();
  root.traverse(o=>{o.geometry?.dispose();o.material?.map?.dispose();o.material?.dispose()});
}
export class POV {
  constructor(canvas){
    this.canvas=canvas;
    this.renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'low-power'});
    this.renderer.setPixelRatio(Math.min(1.5,devicePixelRatio));
    this.scene=new T.Scene();
    this.scene.background=texture(16,256,c=>{
      const g=c.createLinearGradient(0,0,0,256);
      g.addColorStop(0,'#77b6da');g.addColorStop(.55,'#fffaef');g.addColorStop(1,'#acd5e7');
      c.fillStyle=g;c.fillRect(0,0,16,256);
    });
    this.scene.fog=new T.FogExp2('#ccdeea',.024);
    this.scene.add(new T.HemisphereLight('#f0f7ff','#b4c1ce',1.72));
    const key=new T.DirectionalLight('#fff0d2',2);
    key.position.set(-6,13,-8);this.scene.add(key);
    const cam=this.cam=new T.PerspectiveCamera(67,1,.02,100);
    this.scene.add(cam);
    this.models=[];
    const shot=this.shot=new T.LineSegments(new T.BufferGeometry(),new T.LineBasicMaterial({color:'#ffdc96',transparent:true,opacity:.8}));
    this.shotData=new Float32Array(6*64);
    shot.geometry.setAttribute('position',new T.BufferAttribute(this.shotData,3));
    shot.frustumCulled=false;this.scene.add(shot);
    this.gun=weapon(true);
    this.hands=new T.Scene();this.handsCam=new T.PerspectiveCamera(67,1,.02,3);
    this.hands.add(this.gun,key.clone(),new T.HemisphereLight('#f0f7ff','#b4c1ce',2.4));
    this.renderer.autoClear=false;
  }
  draw(game){
    const c=this.canvas,w=c.clientWidth,h=c.clientHeight;
    if(!w||!h)return;
    const a=game.hero,cam=this.cam;
    if(this.w!==w||this.h!==h){
      this.w=w;this.h=h;this.renderer.setSize(w,h,false);
      cam.aspect=w/h;
      cam.fov=2*Math.atan(Math.tan((.7+.55*a.skill))/cam.aspect)*180/Math.PI;
      cam.updateProjectionMatrix();
      this.handsCam.aspect=cam.aspect;
      this.handsCam.fov=2*Math.atan(Math.tan(Math.PI/6)*1.78/cam.aspect)*180/Math.PI;
      this.handsCam.updateProjectionMatrix();
    }
    if(this.world!==game.world){
      if(this.world?.index!==game.world.index){
        dispose(this.yard);this.yard=makeYard(game.world);this.scene.add(this.yard);
      }
      this.world=game.world;
      this.w=0;
      while(this.models.length<game.players.length-1){
        const m=robot();this.scene.add(m);this.models.push(m);
      }
    }
    const bob=Math.sin(a.metres*3.1)*.016;
    cam.position.set(a.x,a.hp?1.52+bob:.52,a.y);
    cam.rotation.set(0,-a.angle-Math.PI/2,0,'YXZ');
    const gun=this.gun;
    gun.visible=a.hp>0;
    gun.position.set(.18+Math.cos(a.metres*1.6)*.011,-.21+bob,-.473+a.flash*.73);
    gun.rotation.set(.04+a.flash*1.2, .14, a.reload>0?-.76*Math.sin(Math.PI*a.reload/1.65):0);
    gun.userData.flash.visible=a.flash>.017;
    for(let i=0;i<this.models.length;i++){
      const m=this.models[i],p=game.players[i+1];m.visible=!!p?.hp;
      if(!m.visible)continue;
      m.position.set(p.x,0,p.y);m.rotation.y=-p.angle-Math.PI/2;
      const {legs,chest,gun:g}=m.userData;
      const phase=Math.sin(p.metres*3.8)*Math.min(1,Math.hypot(p.vx,p.vy)/2);
      legs[0].rotation.x=phase*.58;legs[1].rotation.x=-phase*.58;
      chest.position.y=Math.abs(phase)*.047;
      chest.rotation.z=p.wound*.41;
      g.userData.flash.visible=p.flash>.012;
    }
    let off=0;
    for(const l of game.lines){
      if(off>=this.shotData.length||game.frame-l.at>4)continue;
      const near=l.id===0;
      this.shotData.set([near?a.x+Math.cos(a.angle)*.94-Math.sin(a.angle)*.085:l.x,
        near?1.41:1.35,near?a.y+Math.sin(a.angle)*.94+Math.cos(a.angle)*.085:l.y,l.ex,1.49,l.ey],off);
      off+=6;
    }
    this.shot.geometry.setDrawRange(0,off/3);this.shot.geometry.attributes.position.needsUpdate=true;
    this.renderer.clear();
    this.renderer.render(this.scene,cam);
    this.renderer.clearDepth();
    this.renderer.render(this.hands,this.handsCam);
  }
  destroy(){dispose(this.hands);this.scene.background.dispose();dispose(this.scene);this.renderer.dispose()}
}
