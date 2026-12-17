import { Arena } from '../ui/arena.js';

const rounds=Number(process.argv[2]||24);
const seconds=120;
let total={};
for(const skill of [0.2,0.55,0.82,1]){
 const stat={rounds,kills:0,deaths:0,shots:0,hits:0,wins:0,metres:0,reloads:0,worstTravel:Infinity};
 for(let i=1;i<=rounds;i++){
   const a=new Arena({seed:1097*i,map:i%2,skill,seconds}).advance(Infinity);
   for(const k of ['kills','deaths','shots','hits','metres','reloads'])stat[k]+=a.hero[k];
   stat.worstTravel=Math.min(stat.worstTravel,Math.round(a.hero.metres));
   if(a.rankings[0]===a.hero)stat.wins++;
 }
 stat.metres=Math.round(stat.metres);
 stat.accuracy=Math.round(1000*stat.hits/stat.shots)/10;
 stat.kd=+(stat.kills/Math.max(1,stat.deaths)).toFixed(2);
 total[skill]=stat;
}
console.table(total);
