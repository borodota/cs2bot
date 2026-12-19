// Prices move across the bridge only as integer kopecks, or null if unknown.
export function readMoney(value){
  const v=String(value??'').trim().replace(/[\u00a0\u202f]/g,' ');
  if(!v)return null;
  const m=/^(\d{1,9}|\d{1,3}(?: \d{3}){1,2})(?:[,.](\d{1,2}))?$/.exec(v);
  if(!m)throw new Error('В цене укажите рубли и до двух знаков после запятой');
  const n=Number(m[1].replaceAll(' ',''))*100+Number((m[2]||'').padEnd(2,'0'));
  if(n>10000000000)throw new Error('Цена превышает предел в 100 млн ₽');
  return n;
}
export function displayMoney(n){return n==null?'':Math.floor(n/100)+','+String(n%100).padStart(2,'0')}
export const normalized=s=>s.toLowerCase().replaceAll('ё','е').replace(/[^a-zа-я0-9]+/g,' ').trim();

// Conservative hints only. A score, chapter heading or full progress bar
// alone is not evidence that an item is available, nor that it was claimed.
export function readXP(source){
  const t=source.toLowerCase().replaceAll('ё','е').replace(/\s+/g,' ');
  const match=/(?:текущий опыт|(?:your )?current xp)\s*[:\-–]?\s*(\d(?:[., ]\d{3}|\d{0,3}))(?!\d|[.,]\d)/.exec(t);
  const number=match?Number(match[1].replace(/\D/g,'')):null;
  const xp=number!=null&&number<=5000?number:null;
  const claimed=/(еженедельные награды получены|weekly (?:care package|rewards?) (?:already )?(?:claimed|redeemed))/.test(t);
  const later=/(при повышении уровня|next time you rank up|недоступн|not (?:yet )?available)/.test(t);
  const ready=!claimed&&!later&&/(вам доступны бесплатные награды|получите награды|claim your rewards|you have free rewards available)/.test(t);
  return {xp,ready,claimed};
}
