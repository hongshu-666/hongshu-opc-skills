import {setup} from "./runtime.js";
import {route,profileOption} from "./control.js";
const [cmd,...args]=process.argv.slice(2);
try{
 let value;
 const profile=profileOption(args),id=args[0];
 if(["profile","pref","config"].includes(cmd)){
  const {profiles,configure}=await import("./config.js");
  value=cmd==="profile"?await profiles(args,profile):await configure(args,cmd,profile);
 }
 else{
  const input=await route(cmd,args,undefined,profile);
  if(cmd==="query")value=await (await import("./query.js")).query(args);
  else if(cmd==="run"||cmd==="batch-worker")value=await (await import("./batch.js")).command(cmd,args,input);
  else if(cmd==="stats")value=await (await import("./ledger.js")).stats(args);
  else if(cmd==="clean")value=await (await import("./clean.js")).clean(args);
  else if(cmd==="env"&&id==="status"){value=await (await import("./environment.js")).environment();if(!value.ready)process.exitCode=1;}
  else if(cmd==="open")value=await (await import("./open.js")).openTargets(args);
  else if(cmd==="open-worker")await (await import("./open.js")).openTargetWorker(id,args.slice(1));
  else if(cmd==="env"&&id==="bind")value=await (await import("./account.js")).bind(args.slice(1));
  else if(cmd==="setup"){
    value=await setup();
    const {environment}=await import("./environment.js");await environment();
  }else throw Error("用法：sh scripts/run.sh config show/set/clear/export/import/times | profile list | stats collect | clean scan | run 任务.json | run --preview 任务.json | run --status/--resume 批次号 | query --batch 批次号 | pref show/set/clear | open 目标...（xhs-drafts、mp、douyin、xhs、bilibili、channels）；Windows 使用 scripts/run.ps1");
 }
 if(value)console.log(JSON.stringify(value));
 if(value?.error||Object.values(value||{}).some(x=>x?.error))process.exitCode=1;
}catch(e){console.error(e.message.split("Call log")[0]);process.exitCode=1;}
