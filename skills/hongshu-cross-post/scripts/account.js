import {withLease} from "./lease.js";
import {binding,check,fail} from "./control.js";
import {config,platforms} from "./platforms.js";
import { setTimeout as delay } from "node:timers/promises";
import {find,owned,goto,visibleText,visible} from "./page.js";
import { backgroundTab, requestHuman, withBrowser } from "./runtime.js";

const challenges = [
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
    for (const text of texts)
      for (const [pattern, message] of challenges)
        if (pattern.test(text)) return message;
  }
  return null;
}

export async function boundAccount(platform,requested) {
  if(requested!=null && (typeof requested.value!=="string" || !requested.value.trim()))
    fail("指定账号时请填写要核对的完整账号标识");
  const cfg=config(platform),saved=await binding(platform);
  if(!saved?.display)fail("请先在专用浏览器绑定"+cfg.label+"本人账号");
  if(requested?.value && requested.value!==saved.display)fail("指定账号与已绑定账号不同，请核对目标账号");
  const account={value:saved.display,q:{text:saved.display},url:cfg.home};
  if(platform==="bilibili"){
    if(!/^\d+$/.test(saved.uid||""))fail("B站需要核对本人空间 UID");
    account.selfPath="/"+saved.uid;account.url="https://space.bilibili.com"+account.selfPath;
  }
  if(requested?.selfPath && requested.selfPath!==account.selfPath)fail("指定账号 ID 与已绑定账号不同");
  return requested?.q && platform!=="bilibili"?requested:account;
}

export async function fitPhotoPage(p,k){
  if(k!=="douyin"&&k!=="mp")return;
  const size=p.viewportSize()||await p.evaluate(()=>({width:innerWidth,height:innerHeight}));
  if(size.width<1400)await p.setViewportSize({width:1400,height:Math.max(850,size.height)});
}

function pause(status,message){
  throw Object.assign(Error(message),{handoff:{status,message,pageKept:true}});
}

// 连续验证复用本页。
async function identify(page,k,expected,{login,interval=800,keeper,strict,photo}){
  const cfg=config(k),bili=k==="bilibili",initial=!expected;
  if(photo||k==="mp")await fitPhotoPage(page,k);
  const url=new URL(expected?.url||(bili?"https://space.bilibili.com/":cfg.home));
  check(owned(url,cfg),"验号页必须位于官方站点");
  const visit=()=>goto(page,url.href);
  await visit();
  const limit=Date.now()+(initial?600000:900000);
  let end=Date.now()+15000,notified=false;
  for(;;){
    try{
      const prompt=await challengeOn(page,cfg);
      if(prompt){
        await requestHuman(page,prompt);
        if(!login)pause("needs_user",prompt);
        if(!notified&&typeof login==="function")await login(prompt);
        notified=true;
        do{
          await delay(interval);
          check(!page.isClosed()&&!keeper?.isClosed(),"验证窗口已关闭");
          check(Date.now()<limit,"本人验证超时");
        }while(await challengeOn(page,cfg).catch(()=>true));
        const here=new URL(page.url());
        if(!initial&&(here.origin!==url.origin||here.pathname!==url.pathname))await visit();
        end=Date.now()+15000;
        continue;
      }
      if(cfg.pattern&&expected){
        const ids=await visibleText(page,cfg.pattern).allInnerTexts();
        if(strict&&!ids.length&&Date.now()<end){await delay(250);continue;}
        if(ids.length>1||strict&&!ids.length)pause("identity_unreadable","本人账号栏不唯一");
        if(ids.length&&(strict||cfg.pattern.test(expected.value))&&ids[0].trim()!==expected.value)
          pause("account_mismatch","官网当前账号与本次绑定不同");
      }
      if(k==="mp"){
        const names=await Promise.all(cfg.identity.split(",").map(s=>visible(page,s).allInnerTexts()));
        const u=new URL(page.url());
        if(u.origin+"/"!==cfg.home||!["/","/cgi-bin/home"].includes(u.pathname)||names.some(a=>a.length>1))
          pause("identity_unreadable","公众号首页身份栏异常");
        const found=names.flat().map(s=>s.trim()).filter(Boolean);
        if(found.length){
          if(new Set(found).size>1||expected&&found[0]!==expected.value)
            pause("account_mismatch","公众号身份栏不一致或与绑定不符");
          return {display:found[0]};
        }
        if(Date.now()>=end)pause("identity_unreadable","公众号首页身份栏不完整");
        await delay(250);continue;
      }
      const q=expected?.q||{text:cfg.pattern||cfg.identity};
      const loc=await find(page,cfg,q);
      const display=(await loc.innerText()).trim(),current=new URL(page.url());
      check(owned(current,cfg),"验号页已离开官方站点");
      let uid;
      if(bili){
        uid=current.pathname.match(/^\/(\d+)\/?$/)?.[1];
        check(current.origin==="https://space.bilibili.com"&&uid,"B站本人空间未显示唯一 UID");
        if(expected&&"/"+uid!==expected.selfPath)pause("account_mismatch","本人空间 UID 与清单不同");
      }
      if(display&&(initial||display===expected.value))return uid?{display,uid}:{display};
      if(display&&!/^(?:加载中[.…]*|--+)$/.test(display))pause("account_mismatch","官网账号与目标不同");
    }catch(e){
      if(e.matchCount>1)pause("identity_unreadable","本人账号标识不唯一");
      if(e.matchCount!==0&&!/frame was detached|execution context was destroyed|Timeout.*1500ms/i.test(e.message))throw e;
    }
    if(Date.now()>=end){
      if(bili&&!notified&&!initial){
        await goto(page,cfg.home);
        if(await challengeOn(page,cfg))continue;
        await visit();
      }
      pause("identity_unreadable","官网未显示可核实的本人账号栏");
    }
    await delay(250);
  }
}

export async function verify(ctx,k,requested,options={}){
  const account=await boundAccount(k,requested);
  const page=options.page||await backgroundTab(ctx);
  const found=await identify(page,k,account,options);
  const saved=await binding(k);
  check(saved?.display===found.display&&(!found.uid||found.uid===saved.uid),"当前账号与绑定记录不符，停止");
  if(!options.keep&&!options.page)await page.close();
  return {page,account:found.display,uid:found.uid};
}

export function bind(keys){
  check(keys.length,"请指定需要绑定的平台");
  const targets=[...new Set(keys)];
  targets.forEach(config);
  return withLease("profile",async()=>{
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
