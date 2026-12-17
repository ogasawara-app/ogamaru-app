const assert = require('node:assert/strict');
const fs = require('node:fs');
const workflow = fs.readFileSync('.github/workflows/health.yml','utf8');
const script = workflow.split('          script: |\n')[1];
const run = new (Object.getPrototypeOf(async function(){}).constructor)(
  'require','github','context','core',script);
const calls = [];
let issues = [];
const summary = {addHeading(){return this},addRaw(){return this},addEOL(){return this},addList(){return this},write(){}};
const github = {paginate:async()=>issues,rest:{issues:{
  create:async args=>{
    calls.push('open');
    issues=[{...args,number:78,user:{login:'github-actions[bot]'}}];
    return {data:{assignees:[{login:'ogasawaraapp'}]}};
  },
  update:async args=>{
    assert.equal(args.issue_number,78);
    if(args.state==='closed'){calls.push('close');issues=[]}
    else {calls.push('edit');issues[0].body=args.body}
  },
  createComment:async()=>assert.fail('Duplicate notification comment')
}}};
async function check(errors,warnings={}) {
  await run(()=>({readFileSync:()=>JSON.stringify({errors,warnings,checked_at:'test'})}),
            github,{repo:{owner:'test',repo:'test'}},{summary,warning(){}});
}
(async()=>{
  // Issue #111: no assignment on the first miss, one if the retry fails.
  const waiting={'公開:delayed':'朝の再取得待ち'};
  await check({},waiting);
  await check({});
  assert.deepEqual(calls,[]);
  const failed={'リポジトリ:haha_unknown':'確認不能'};
  await check(failed,waiting);
  await check(failed);
  await check({},waiting);
  assert.deepEqual(calls,['open']);
  await check({});
  assert.deepEqual(calls,['open','close']);
  calls.length=0;
  const first={'公開:deploy_lag':'公開遅延'};
  const second={...first,'リポジトリ:haha_unknown':'確認不能'};
  await check(first);
  await check(second);
  await check(second);
  await check({...second,'公開:stale':'更新遅延'});
  assert.match(issues[0].body,/更新遅延/);
  for(const code of ['deploy_pending','deploy_unverified','delayed']) await check({},{['公開:'+code]:'待機'});
  assert.deepEqual(calls,['open','edit','edit']);
  await check({});
  await check({});
  await check(first);
  assert.deepEqual(calls,['open','edit','edit','close','open']);
  console.log('Incident #78 replay passed');
})().catch(error=>{console.error(error);process.exitCode=1});
