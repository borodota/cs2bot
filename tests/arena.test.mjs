import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { KeyValues3 } from 'easy-keyvalues';
import { World, RADIUS, dist2 } from '../ui/world.js';
import { Arena, HZ, MAG } from '../ui/arena.js';

test('free cells are connected and every shortened route has clearance',()=>{
  for(const idx of [0,1]){
    const world=new World(idx);
    for(const goal of world.free){
      let p=world.free[0];
      const route=world.route(p,goal);
      assert.ok(route.length);
      for(const q of route){
        assert.ok(world.clear(p,q,RADIUS));
        p=q;
      }
      assert.equal(dist2(p,goal),0);
    }
  }
});

test('one shot cannot pass through a wall or hit two units',()=>{
  const game=new Arena({count:3,seed:1,skill:1});
  const [a,b,c]=game.players;
  for(const p of game.players)Object.assign(p,{y:4.5,shield:0,angle:0});
  a.x=2;b.x=10;c.x=11;
  assert.equal(game.perceive(a),null);
  game.shoot(a,8);
  assert.equal(b.hp,100);
  assert.equal(c.hp,100);
  assert.ok(game.lines[0].ex<=4.001);
  for(const p of game.players)p.y=2;
  assert.equal(game.perceive(a),b);
  assert.ok(a.react>0);
  game.shoot(a,8);
  assert.equal(b.hp,66);
  assert.equal(c.hp,100);
});

test('line of sight depends on field of view, noise is a memory not a lock',()=>{
  const game=new Arena({count:2});
  const [a,b]=game.players;
  Object.assign(a,{x:2,y:2,angle:Math.PI,shield:0});
  Object.assign(b,{x:6,y:2,angle:0,shield:0});
  assert.equal(game.perceive(a),null);
  game.shoot(b,5);
  assert.ok(a.hear);
  assert.equal(game.perceive(a),null);
  game.frame+=3*HZ;
  game.perceive(a);
  assert.equal(a.hear,null);
});

test('a full round uses movement, combat and respawn without any external input',()=>{
  for(let i=0;i<4;i++){
    const game=new Arena({seed:7123+i,map:i%2,count:6,seconds:120});
    const states=new Set();
    while(!game.finished){
      game.step();
      states.add(game.hero.state);
      for(const p of game.players){
        assert.ok(game.world.fits(p.x,p.y));
        assert.ok(Number.isFinite(p.angle));
        assert.ok(p.hp>=0&&p.hp<=100);
        assert.ok(p.ammo>=0&&p.ammo<=MAG);
        assert.ok(p.hits<=p.shots);
      }
    }
    const a=game.hero;
    assert.ok(a.kills>0&&a.deaths>0&&a.metres>150);
    assert.ok(['patrol','duel','aim','down','check'].every(s=>states.has(s)));
    const sum=key=>game.players.reduce((n,p)=>n+p[key],0);
    assert.equal(sum('kills'),sum('deaths'));
    assert.equal(game.time,120);
    const frame=game.frame;
    game.step();
    assert.equal(game.frame,frame);
  }
});

test('same seed and actions reproduce the exact round across pauses',()=>{
  const a=new Arena({seed:83,seconds:60}).advance(Infinity);
  const b=new Arena(a.options).advance(327).advance(520).advance(Infinity);
  assert.deepEqual(a.players,b.players);
  assert.deepEqual(a.events,b.events);
});

test('Scout is a parseable Valve KV3 with local module dependencies',()=>{
  const raw=readFileSync('internal/practice/assets/scout.kv3','utf8');
  const doc=KeyValues3.Parse(raw).toObject();
  assert.equal(doc.root.type,'decorator_bot_service');
  const files=[],actions=new Set();
  function visit(o){
    if(!o||typeof o!=='object')return;
    if(o.type) actions.add(o.type);
    if(o.file)files.push(o.file);
    for(const child of Object.values(o))visit(child);
  }
  visit(doc.root);
  assert.equal(files.length,8);
  assert.ok(files.every(f=>/^scripts\/ai\/modules\/bt_\w+\.kv3$/.test(f)));
  assert.ok(files.includes('scripts/ai/modules/bt_attack.kv3'));
  assert.ok(['action_move_to','action_buy','action_aim'].every(a=>actions.has(a)));
});
