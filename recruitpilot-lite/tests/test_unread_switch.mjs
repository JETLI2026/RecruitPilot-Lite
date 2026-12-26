import {test} from 'node:test';
import assert from 'node:assert/strict';
import {runInNewContext} from 'node:vm';
import {collectNativeUnread} from '../../_deliver/RP216/candidate/scripts/cli-native-unread.mjs';

function fixture(mode) {
  const el = (text='', attrs={})=>({textContent:text, childElementCount:0,
    getClientRects:()=>[1], getAttribute:k=>attrs[k]??null, closest:()=>null,
    classList:{contains:()=>false}, matches:()=>false});
  let job='全部职位', menuOpen=false, transition=0, current='normal';
  const names=['全部职位','实施 _ 南京 8-13K','顾问 _ 合肥 8-13K'];
  const marker=el('暂无牛人'), end=el('没有更多了');
  const row=el('',{'data-id':'synthetic-1'});
  row.getAttribute=k=>k==='data-id'?(job===names[0]?'synthetic-all':'synthetic-1'):null;
  row.querySelector=k=>({'.geek-name':el('合成候选人'),'.source-job':el(names[1]),'.time':el('今天'),'.badge-count':el('1')})[k];
  const list={...el(),scrollTop:0,clientHeight:100,scrollHeight:100,
    dispatchEvent(){},querySelectorAll(sel){return sel==='.geek-item'?[row]:sel==='*'?[end]:[];}};
  const container={...el(),querySelectorAll(sel){
    if(sel==='.user-list'){
      if(job!==names[2])return [list];
      if(transition>0){transition--;current='transition';return mode==='double'?[list,{...list}]:[];}
      current='empty';return [];
    }
    if(sel==='*' && current==='empty' && mode!=='missing')return [marker];
    return [];
  }};
  const unread=el('未读'), all=el('全部');
  unread.classList={contains:k=>k==='active'};
  const group=el();group.closest=()=>container;group.querySelectorAll=()=>[unread,all];
  const trigger=el();trigger.querySelectorAll=()=>menuOpen?[]:[el(job)];
  trigger.click=()=>{menuOpen=!menuOpen;};
  const options=names.map((label,i)=>{
    const option=el(label,{value:String(i===0?-1:i)});
    option.classList={contains:k=>k==='active'&&job===label};
    option.click=()=>{job=label;menuOpen=false;transition=2;current='normal';};
    return option;
  });
  const menu=el();menu.querySelectorAll=()=>options;
  const owner=el();owner.querySelectorAll=k=>k==='.ui-dropmenu-label'?[trigger]:menuOpen?[menu]:[];
  const ctx={document:{querySelectorAll:k=>k==='.chat-message-filter-left'?[group]:
    k==='.chat-top-filter .chat-top-job'?[owner]:[]},
    window:{getComputedStyle:()=>({display:'block',visibility:'visible',opacity:'1'})}};
  return {evaluate:async source=>runInNewContext(source,ctx)};
}
const read=(page,base,city)=>collectNativeUnread(page,100,()=>{},async()=>{}, {base,city,batches:true});
for(const mode of ['missing-then-empty','double']){
  test('nonempty -> '+mode+' -> nonempty on same page',async()=>{
    const page=fixture(mode);
    const a=await read(page,'实施','南京');
    assert.equal(a.stopReason,'完整，已证实列表尾');assert.equal(a.items.length,1);
    const b=await read(page,'顾问','合肥');
    assert.equal(b.stopReason,'完整，已证实列表尾');assert.equal(b.items.length,0);
    assert.equal(b.binding.label,'顾问 _ 合肥 8-13K');assert.equal(b.issue,'');
    const c=await read(page,'实施','南京');
    assert.equal(c.stopReason,'完整，已证实列表尾');assert.equal(c.items.length,1);
  });
}
test('missing container without explicit empty evidence remains partial',async()=>{
  const page=fixture('missing');
  const a=await read(page,'实施','南京');assert.equal(a.items.length,1);
  const b=await read(page,'顾问','合肥');
  assert.match(b.stopReason,/部分/);assert.equal(b.issue,'scope-bind:list');
  assert.equal(b.binding,undefined);
});
