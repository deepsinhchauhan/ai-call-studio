const {test}=require('node:test');
const assert=require('node:assert/strict');
const state=require('../web/out/call-state.js');
const old={id:'a',started_at:'2026-12-02T10:00:00.000001',ended_at:'2026-12-02T14:00:00',status:'active'};
const recent={id:'b',started_at:'2026-12-02T11:00:00',ended_at:'2026-12-02T11:01:00',status:'ended'};

test('start time wins over end time and active status',()=>assert.deepEqual(state.sortCalls([old,recent]),[recent,old]));
test('sort does not mutate input',()=>{const input=[old,recent];state.sortCalls(input);assert.deepEqual(input,[old,recent])});
test('microseconds and ID break timestamp ties',()=>{
  const a={...old,id:'a',started_at:'2026-12-02T10:00:00.000001'};
  const b={...old,id:'b',started_at:'2026-12-02T10:00:00.000002'};
  assert.deepEqual(state.sortCalls([a,b]).map(c=>c.id),['b','a']);
  assert.equal(state.sortCalls([a,{...a,id:'z'}])[0].id,'z');
});
test('UTC and offset times compare chronologically',()=>assert.equal(state.toDate('2026-12-02T15:30:00+05:30').getTime(),state.toDate('2026-12-02T10:00:00').getTime()));
test('invalid timestamps sort last',()=>assert.equal(state.sortCalls([{id:'x',started_at:'bad'},recent])[0].id,'b'));
test('newest call selected on initial load',()=>assert.equal(state.selection([old,recent],null,false,'Overview').id,'b'));
test('manual history selection survives polls',()=>assert.deepEqual(state.selection([old,recent],'a',true,'Overview'),{id:'a',manual:true}));
test('missing selection falls back to newest',()=>assert.deepEqual(state.selection([old,recent],'deleted',true,'Overview'),{id:'b',manual:false}));
test('live page explicitly selects in-progress call',()=>assert.equal(state.selection([recent,old],'b',true,'Live calls').id,'a'));
test('empty live page clears selection',()=>assert.equal(state.selection([recent],'b',true,'Live calls').id,null));
test('scroll follows only near-bottom readers',()=>{
  const snapshot=state.scrollSnapshot({scrollTop:0,scrollHeight:1000,clientHeight:400},'a');
  assert.equal(state.scrollTarget(snapshot,'a',1200),0);
  assert.equal(state.scrollTarget(snapshot,'b',1200),1200);
  assert.equal(state.scrollTarget({...snapshot,following:true},'a',1200),1200);
});
