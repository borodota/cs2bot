import test from 'node:test';
import assert from 'node:assert/strict';
import {readMoney,displayMoney,readXP,normalized} from '../ui/amounts.js';
import {readFileSync} from 'node:fs';

test('decimal prices remain integer kopecks, including zero and unknown',()=>{
 for(const [text,expected] of [['',null],['0',0],['0,01',1],['0.5',50],['31,42',3142],['1 524,30',152430],['100000000',10000000000]]){
   assert.equal(readMoney(text),expected);
   assert.equal(readMoney(displayMoney(expected)),expected);
 }
 for(const bad of ['5,321','-10','+1','0.001','1 2 3','1e2','nan','100000000,01','10 ₽'])assert.throws(()=>readMoney(bad));
});
test('reward hints require explicit text and never infer rewards from XP',()=>{
 assert.deepEqual(readXP('Текущий опыт: 1 852 (3 148 ед. до следующего уровня)'),{xp:1852,claimed:false,ready:false});
 assert.equal(readXP('Your current XP: 1,059').xp,1059);
 assert.equal(readXP('current xp: 5001').xp,null);
 assert.equal(readXP('Текущий опыт: 5000').ready,false);
 assert.equal(readXP('Бой насмерть 2850 очков').xp,null);
 assert.equal(readXP('Получите еженедельный набор при повышении уровня!').ready,false);
 assert.equal(readXP('Вам доступны бесплатные награды.').ready,true);
 assert.equal(readXP('Еженедельные награды получены. Получите награды').ready,false);
 assert.equal(readXP('Еженедельные награды получены.').claimed,true);
 assert.equal(readXP('Weekly Care Package claimed').claimed,true);
});
test('name-only local catalogue has searchable English and Russian variants',()=>{
 const rows=readFileSync(new URL('../ui/items.tsv',import.meta.url),'utf8').trim().split('\n').map(l=>l.split('\t'));
 assert.ok(rows.length>8000);
 assert.equal(new Set(rows.map(r=>r[0])).size,rows.length);
 assert.ok(rows.every(r=>r.length===2&&r.every(v=>v.trim().length>0)));
 assert.ok(rows.find(r=>r[0]==='Kilowatt Case'&&normalized(r[1])==='кейс киловатт'));
});
