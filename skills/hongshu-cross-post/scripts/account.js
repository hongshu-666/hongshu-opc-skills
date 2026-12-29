import {withProfile,binding,check,fail,read,replace,worker,message as errorText,config,platforms,
  backgroundTab,requestHuman,withBrowser,privateDir,root,busyHint,
  join,randomUUID,delay} from "./control.js";
import {find,owned,goto,visibleText,visible} from "./page.js";

const challenges=[
  [/(?:请|需要|进行|完成|开始|通过).{0,6}(?:人脸识别|人脸验证|刷脸验证|扫脸验证)/, "请按官网指引完成本人面部验证"],
  [/(?:请输入.{0,8}(?:短信|手机)验证码|短信验证码.{0,6}(?:已发送|发送至)|短信登录)/, "请在官网完成短信登录或验证，验证码只填在官网"],
  [/(?:请.{0,8}(?:扫码|扫描二维码).{0,10}(?:登录|验证|确认)|扫码(?:即可)?登录|在手机上.{0,4}确认登录)/, "请用对应手机应用扫描官网二维码或在手机上确认"],
  [/(?:请.{0,5}完成.{0,4}(?:安全验证|身份验证)|拖动.{0,6}滑块)/, "请在官网完成页面显示的安全验证"]
];

export async function challengeOn(tab, cfg) {
  const top=new URL(tab.url());
  // 允许官方登录跳转。
  if(cfg===platforms.bilibili && top.hostname==="passport.bilibili.com" && top.pathname.startsWith("/login"))
    return "请在B站官网完成扫码登录";
  if(cfg===platforms.channels && top.hostname==="channels.weixin.qq.com" && top.pathname==="/login.html" &&
      await visibleText(tab,"登录视频号助手").count())
    return "请用微信扫描视频号助手的登录码";
  // 仅读可见提示，不读码。
  for (const frame of tab.frames()) {
    if (!owned(frame, cfg)) continue;
    if (frame.parentFrame() && !(await (await frame.frameElement()).isVisible())) continue;
    const dialog=visible(frame,'dialog,[role=dialog],.weui-desktop-dialog,[class*=login-container i],[class*=login-modal i],.login__type__container,[class*=captcha i]');
    const texts = await dialog.allInnerTexts();
    if (!texts.length) {
      // 非登录页避开侧栏。
      const onLogin = /\/(?:login|passport|verify|captcha)(?:\/|$)/i.test(new URL(frame.url()).pathname);
      if (onLogin) texts.push(await frame.locator("body").innerText({timeout:1500}));
      else texts.push(...await visibleText(frame,/^(?:短信登录|(?:微信)?扫码(?:即可)?登录|请(?:使用微信)?扫描二维码登录|请完成安全验证|请进行人脸识别|请在手机上确认登录)$/).allInnerTexts());
    }
    for(const text of texts){
      const hit=challenges.find(([re])=>re.test(text));
      if(hit)return hit[1];
    }
  }
  return null;
}

export async function boundAccount(platform,requested) {
  if(requested!=null && (typeof requested.value!=="string" || !requested.value.trim()))
    fail("指定账号时请填写要核对的完整账号标识");
  const cfg=config(platform),{display:value,uid}=await binding(platform)||{};
  check(value,"请先在专用浏览器绑定"+cfg.label+"本人账号");
  if(requested&&requested.value!==value)fail("指定账号与已绑定账号不同，请核对目标账号");
  const account={value,q:{text:value},url:cfg.home};
  if(platform==="bilibili"){
    check(/^\d+$/.test(uid||""),"B站需要核对本人空间 UID");
    account.selfPath="/"+uid;
    account.url="https://space.bilibili.com"+account.selfPath;
  }
  if(requested?.selfPath&&requested.selfPath!==account.selfPath)fail("指定账号 ID 与已绑定账号不同");
  return requested?.q&&platform!=="bilibili"?requested:account;
}

export async function fitPhotoPage(p,k){
  if(k!=="douyin"&&k!=="mp")return;
  const size=p.viewportSize()||await p.evaluate(()=>({width:innerWidth,height:innerHeight}));
  if(size.width<1400)await p.setViewportSize({width:1400,height:Math.max(850,size.height)});
}

function pause(status,message){
  throw Object.assign(Error(message),{handoff:{status,message,pageKept:true}});
}

const mismatch=msg=>pause("account_mismatch",msg);
const unreadable=msg=>pause("identity_unreadable",msg);
// 连续验证复用本页。
async function identify(p,k,expected,{login,interval=800,keeper,strict,photo}){
  const cfg=config(k),bili=k==="bilibili",initial=!expected;
  if(photo||k==="mp")await fitPhotoPage(p,k);
  const url=new URL(expected?.url||(bili?"https://space.bilibili.com/":cfg.home));
  check(owned(url,cfg),"验号页必须位于官方站点");
  const visit=()=>goto(p,url.href);
  await visit();
  const limit=Date.now()+(initial?600000:900000);
  let end=Date.now()+15000,notified=false;
  for(;;){
    try{
      const prompt=await challengeOn(p,cfg);
      if(prompt){
        await requestHuman(p,prompt);
        if(!login)pause("needs_user",prompt);
        if(!notified&&typeof login==="function")await login(prompt);
        notified=true;
        do{
          await delay(interval);
          check(!p.isClosed()&&!keeper?.isClosed(),"验证窗口已关闭");
          check(Date.now()<limit,"本人验证超时");
        }while(await challengeOn(p,cfg).catch(()=>true));
        const here=new URL(p.url());
        if(!initial&&(here.origin!==url.origin||here.pathname!==url.pathname))await visit();
        end=Date.now()+15000;
        continue;
      }
      if(cfg.pattern&&expected){
        const ids=await visibleText(p,cfg.pattern).allInnerTexts();
        if(strict&&!ids.length&&Date.now()<end){await delay(250);continue;}
        if(ids.length>1||strict&&!ids.length)unreadable("本人账号栏不唯一");
        if(ids.length&&(strict||cfg.pattern.test(expected.value))&&ids[0].trim()!==expected.value)
          mismatch("官网当前账号与本次绑定不同");
      }
      if(k==="mp"){
        const names=await Promise.all(cfg.identity.split(",").map(s=>visible(p,s).allInnerTexts()));
        const u=new URL(p.url());
        if(u.origin+"/"!==cfg.home||!["/","/cgi-bin/home"].includes(u.pathname)||names.some(a=>a.length>1))
          unreadable("公众号首页身份栏异常");
        const found=names.flat().map(s=>s.trim()).filter(Boolean);
        if(found.length){
          if(new Set(found).size>1||expected&&found[0]!==expected.value)
            mismatch("公众号身份栏不一致或与绑定不符");
          return {display:found[0]};
        }
        if(Date.now()>=end)unreadable("公众号首页身份栏不完整");
        await delay(250);continue;
      }
      const q=expected?.q||{text:cfg.pattern||cfg.identity};
      const loc=await find(p,cfg,q);
      const display=(await loc.innerText()).trim(),current=new URL(p.url());
      check(owned(current,cfg),"验号页已离开官方站点");
      let uid;
      if(bili){
        uid=current.pathname.match(/^\/(\d+)\/?$/)?.[1];
        check(current.origin==="https://space.bilibili.com"&&uid,"B站本人空间未显示唯一 UID");
        if(expected&&"/"+uid!==expected.selfPath)mismatch("本人空间 UID 与清单不同");
      }
      if(display&&(initial||display===expected.value))return uid?{display,uid}:{display};
      if(display&&!/^(?:加载中[.…]*|--+)$/.test(display))mismatch("官网账号与目标不同");
    }catch(e){
      if(e.matchCount>1)unreadable("本人账号标识不唯一");
      if(e.matchCount!==0&&!/frame was detached|execution context was destroyed|Timeout.*1500ms/i.test(e.message))throw e;
    }
    if(Date.now()>=end){
      if(bili&&!notified&&!initial){
        await goto(p,cfg.home);
        if(await challengeOn(p,cfg))continue;
        await visit();
      }
      unreadable("官网未显示可核实的本人账号栏");
    }
    await delay(250);
  }
}

export async function verify(ctx,k,requested,options={}){
  const account=await boundAccount(k,requested);
  const page=options.page||await backgroundTab(ctx);
  const {display,uid}=await identify(page,k,account,options),saved=await binding(k);
  check(saved?.display===display&&(!uid||uid===saved.uid),"当前账号与绑定记录不符，停止");
  if(!options.keep&&!options.page)await page.close();
  return {page,account:display,uid};
}

export function bind(keys){
  check(keys.length,"请指定需要绑定的平台");
  const targets=[...new Set(keys)];
  targets.forEach(config);
  return withProfile(async()=>{
    for(const visible of [false,true]){
      try{return await withBrowser(async ctx=>{
        const accounts=new Map();
        for(const k of targets){
          const page=await backgroundTab(ctx);
          const login=message=>console.log(JSON.stringify({platform:k,status:"needs_user",message}));
          accounts.set(k,await identify(page,k,null,{login,interval:1000}));
        }
        await (await import("./config.js")).register(accounts);
        return Object.fromEntries(accounts);
      },visible);}catch(e){if(visible||!e.handoff?.requiresVisibleLogin)throw e;}
    }
  });
}

const drafts="xhs-drafts",folder=join(root,"open");
const report=id=>join(folder,id+".json");
function targets(args){
  const keys=[drafts,...Object.keys(platforms)];
  check(args.length&&args.every(k=>keys.includes(k)),"open 支持 "+keys.join("、")+"，空格分隔");
  return [...new Set(args)];
}
export async function openTargets(args){
  const id=randomUUID(),end=Date.now()+45000;
  await privateDir(folder);
  await worker("open-worker",id,...targets(args));
  do{
    const info=await read(report(id));
    if(info)return {...info,requestId:id};
    await delay(200);
  }while(Date.now()<end);
  return {opened:false,status:"starting",requestId:id,message:"专用浏览器仍在启动，请留意窗口"};
}
async function openPages(list,send){
  const i=list.indexOf(drafts),single=i===0&&list.length===1;
  const expected=single?await boundAccount("xhs"):null;
  return withBrowser(async ctx=>{
    if(!single)ctx.setDefaultNavigationTimeout(12000);
    const rows=list.map(target=>({target})),first=ctx.pages()[0];
    const tabs=await Promise.all(list.map((_,i)=>!i&&first?.url()==="about:blank"?first:ctx.newPage()));
    const report=(status,message)=>send(single?
      status?{opened:false,status,message}:{opened:true,account:rows[0].account,draftCount:rows[0].draftCount}:
      {opened:true,targets:rows});
    await Promise.all(rows.map(async(row,i)=>{
      if(row.target===drafts)return;
      const res=await goto(tabs[i],config(row.target).home,12000).catch(()=>null);
      if(res&&res.status()<400)row.state="opened";
      else Object.assign(row,{state:"load_failed",message:"加载失败，请在专窗刷新"});
    }));
    if(i>=0){
      const keeper=tabs[i],status="needs_login",login=message=>{
        rows[i]={target:drafts,state:status,message};
        return report(status,message);
      };
      try{
        const {account}=await verify(ctx,"xhs",expected,{login,keeper});
        const {openXhsDrafts}=await import("./photo-receipt.js");
        const {count:draftCount}=await openXhsDrafts(keeper);
        rows[i]={target:drafts,state:"opened",account,draftCount};
      }catch(e){
        if(single)throw e;
        rows[i]={target:drafts,state:"failed",message:errorText(e)};
      }
    }
    check(ctx.pages().length,"专用浏览器已关闭");
    await tabs.find(p=>!p.isClosed())?.bringToFront().catch(()=>{});
    await report();
    while(ctx.pages().length)await delay(500);
  },true);
}
export async function openTargetWorker(id,args){
  check(/^[a-f0-9-]{36}$/.test(id||""),"打开后台请求编号无效");
  const list=targets(args),send=data=>replace(report(id),data);
  try{await withProfile(()=>openPages(list,send));
  }catch(e){
    await send(e.code==="BUSY"?{opened:false,status:"busy",error:busyHint+"加开后台可在当前专用窗口新建标签。"}
      :{opened:false,error:errorText(e)});
  }
}
