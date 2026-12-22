// Smoke test the self-contained dashboard without network or browser dependencies.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const html = fs.readFileSync('dashboard/build/index.html','utf8');
const script = html.split('<script>')[1].split('</script>')[0];
const app = {querySelectorAll:()=>[]};
const archive = {value:0}, report={};
const doc = {querySelector(s){
  if(s==='#app')return app;
  if(s==='#archive')return app.innerHTML?.includes('id="archive"') ? archive : null;
  if(s==='.report')return report;
  return {};
}};
const env = vm.createContext({document:doc,window:{scrollTo(){}},location:{search:'',hash:''}});
vm.runInContext(script,env,{timeout:3000});
const pages=vm.runInContext('pages.map(x=>x[0])',env);
assert.equal(pages.length,12);
for(const page of pages){
  env.location.hash='#'+page;
  vm.runInContext('render()',env,{timeout:3000});
  assert.match(app.innerHTML,/<main>/);
  assert.doesNotMatch(app.innerHTML,/undefined|\[object Object\]/);
}
if(vm.runInContext('DATA.reports.length',env)){
  for(let i=0;i<vm.runInContext('DATA.reports.length',env);i++){
    archive.value=i;
    archive.onchange();
    assert.match(report.innerHTML,/<table>/);
    assert.match(report.innerHTML,/id="part-11"/);
    assert.doesNotMatch(report.innerHTML,/config\/region|collect_since|weekly|run_id|\|---|<script/i);
  }
}
console.log('Portal views:', pages.length);

for(let i=0;i<7;i++){
  env.location.hash='#banks';
  vm.runInContext('bankTab='+i+';render()',env,{timeout:3000});
  assert.match(app.innerHTML,/id="marketResults"/);
  if(i===1)assert.match(app.innerHTML,/id="product"/);
}

env.location.hash='#overview';
vm.runInContext('render()',env);
for(const title of ['Что изменилось сегодня','Главный вывод Claude','Ключевые показатели',
    'Активность конкурентов','Задачи на неделю','Приоритеты на 30 дней','Возможности роста',
    'Риски для проверки','Новые публикации','Обзор исследования']){
  assert.ok(app.innerHTML.includes(title),title);
}
assert.ok(app.innerHTML.includes('grid summary'));
if(vm.runInContext("DATA.daily?.sources?.['НБРК']?.rows?.length",env)){
  assert.ok(app.innerHTML.includes('Курсы НБРК'));
}
