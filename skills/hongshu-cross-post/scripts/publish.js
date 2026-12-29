import {setup,route,profileOption} from "./control.js";
const [cmd,...args]=process.argv.slice(2);
async function main(){
  const profile=profileOption(args),[op,...rest]=args;
  if(["profile","pref","config"].includes(cmd)){
    const {profiles,configure}=await import("./config.js");
    return cmd==="profile"?profiles(args,profile):configure(args,cmd,profile);
  }
  const input=await route(cmd,args,undefined,profile);
  if(cmd==="run"||cmd==="batch-worker")return (await import("./batch.js")).command(cmd,args,input);
  if(cmd==="query")return (await import("./query.js")).query(args);
  if(cmd==="stats")return (await import("./ledger.js")).stats(args);
  if(cmd==="clean")return (await import("./clean.js")).clean(args);
  if(cmd==="env"&&op==="status"||cmd==="setup"){
    const setupResult=cmd==="setup"&&await setup();
    const result=await (await import("./environment.js")).environment();
    if(cmd==="setup")return setupResult;
    if(!result.ready)process.exitCode=1;
    return result;
  }
  const {openTargets,openTargetWorker,bind}=await import("./account.js");
  if(cmd==="open")return openTargets(args);
  if(cmd==="open-worker")return openTargetWorker(op,rest);
  if(cmd==="env"&&op==="bind")return bind(rest);
  throw Error("用法：sh scripts/run.sh config show/set/clear/export/import/times | profile list | stats collect | clean scan | run 任务.json | run --preview 任务.json | run --status/--resume 批次号 | query --batch 批次号 | pref show/set/clear | open 目标...（xhs-drafts、mp、douyin、xhs、bilibili、channels）；Windows 使用 scripts/run.ps1");
}
try{
 const value=await main();
 if(value)console.log(JSON.stringify(value));
 if(value?.error||Object.values(value||{}).some(x=>x?.error))process.exitCode=1;
}catch(e){console.error(e.message.split("Call log")[0]);process.exitCode=1;}
