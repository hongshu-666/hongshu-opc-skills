import {fail} from "./control.js";
import {biliDeclaration,originalSwitch} from "./original.js";
import {find,readText,displayText,visibleText} from "./page.js";

import {topicParts,topicNames} from "./material.js";
import {config} from "./platforms.js";

export async function typeRichText(page,ed,body,names=[],xhs=false){
  const parts=names.length?topicParts(body):[{s:body}];
  for(const {s,name} of parts){
    if(name&&names.includes(name)){
      await ed.pressSequentially("#");
      await page.keyboard.insertText(name);
      await pickTopic(ed,s);
      if(xhs&&(await ed.innerText()).endsWith("\u00a0"))await ed.press("Backspace");
    }else if(s)for(const [i,line] of s.split("\n").entries()){
      if(i)await ed.press("Enter");
      if(line)await page.keyboard.insertText(line);
    }
  }
}

// 同一编辑器内核对弹窗和精确选项。
async function pickTopic(ed,part){
  await ed.evaluate(async (editor,label)=>{
    const visible=e=>e.getClientRects().length && e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
    const owner=editor.closest('[data-topic-editor],.editor-comp,.editor-comp-wrapper,.editor-container,.tiptap-wrapper,[class^="editor-container-"]');
    const xhs=editor.matches(".tiptap");
    const lists=xhs?".items,[role=listbox]":"[data-topic-list],.topic-list,.mention-list,.hashtag-list,[role=listbox]";
    const rows=xhs?".item .name":'[role=option],[data-topic-id],.topic-item,.mention-item,.hashtag-item';
    const stop=Date.now()+2500;
    do{
      if(!editor.isConnected || document.activeElement!==editor || !editor.matches(".editor-comp-publish,.tiptap"))
        throw Error("当前话题编辑器已变化");
      const references=e=>[e.getAttribute("aria-controls"),e.getAttribute("aria-owns")].join(" ").trim();
      const ids=references(editor);
      let menus=[];
      if(ids){
        for(const id of new Set(ids.split(/\s+/))){
          const nodes=document.querySelectorAll("#"+CSS.escape(id));
          if(nodes.length>1)throw Error("话题联想区归属不唯一");
          if(nodes[0]?.matches(lists))menus.push(nodes[0]);
        }
      }else if(owner && owner.querySelectorAll('[contenteditable=true]').length===1){
        menus=[...owner.querySelectorAll(lists)].filter(m=>!m.matches('[role=listbox]:not([data-topic-list]):not([aria-label*="话题"])'));
      }
      menus=menus.filter(m=>visible(m)&&!editor.contains(m)&&!m.contains(editor));
      if(menus.length>1)throw Error("当前编辑器的话题联想区不唯一");
      if(menus.length){
        const menu=menus[0];
        if(menu.id && [...document.querySelectorAll('[aria-controls],[aria-owns]')].some(e=>e!==editor && references(e).split(/\s+/).includes(menu.id)))
          throw Error("话题联想区归属不唯一");
        const matches=[...menu.querySelectorAll(rows)].filter(e=>{
          if(!visible(e)||e.closest(lists)!==menu)return false;
          const text=e.innerText.trim();
          return text===label || !xhs && text===label.slice(1) && (e.hasAttribute("data-topic-id") || menu.matches('[data-topic-list],.topic-list,.hashtag-list,[aria-label*="话题"]'));
        });
        if(matches.length>1)throw Error("话题联想项不唯一");
        if(matches.length){
          const option=matches[0];
          const forbidden='button,input,a[href],[role=button],[aria-disabled=true],[disabled],xhs-publish-btn,[class*=submit i],[class*=publish-btn i],[class*=publish-button i]';
          if(option.closest(forbidden)||option.querySelector(forbidden)||getComputedStyle(option).pointerEvents==="none")
            throw Error("话题候选不是可用的联想项");
          option.click();
          return;
        }
      }
      await new Promise(resolve=>setTimeout(resolve,100));
    }while(Date.now()<stop);
    throw Error("无法确认当前编辑器的话题联想区与对应候选，已停止");
  },part);
}

export const channelBody='.input-editor[contenteditable]';
async function bindChannelTopics(page,t,apply){
  const ed=page.locator(channelBody),tags=ed.locator('span.hl.topic[data-type="topic"]');
  if(apply){
    await ed.fill(t.title);
    await ed.press("End");
    if(t.topics.length)await ed.press("Enter");
    for(const name of t.topics){
      await ed.pressSequentially("#");
      await ed.pressSequentially(name,{delay:65});
      await page.waitForTimeout(1050); // 等联想框稳定
      await ed.press("End");
      await ed.press("Space");
    }
  }
  if(t.topics.length)await tags.nth(t.topics.length-1).waitFor();
  const bound=await tags.allTextContents();
  if(JSON.stringify(bound)!==JSON.stringify(t.topics.map(name=>"#"+name))||displayText(await ed.innerText())!==displayText(t.body))
    fail("视频号描述或已绑定的话题与清单不同");
  return {bound};
}
export const xhsBody='.tiptap[contenteditable=true]';
export const douyinBody='.editor-comp-publish[contenteditable=true]';
export const bilibiliDescription = {css: '.ql-editor[contenteditable="true"][data-placeholder*="相关信息"]'};

export async function declaration(page,t,apply=false) {
  if(t.platform==="douyin" && t.declaration==null) return {mode:"平台默认，未操作"};
  if(t.platform==="xhs" || t.platform==="channels") return originalSwitch(page,t,apply);
  if(t.platform==="bilibili") return biliDeclaration(page,t,apply);
  fail("该平台声明项未接入，请核对平台控件");
}
export async function topics(page,t,verifyOnly=false) {
  const cfg=config(t.platform),names=topicNames(t,true);
  if(t.platform==="channels") return bindChannelTopics(page,t,!verifyOnly);
  if(!names.length) return {bound:[]};
  const xhs=t.platform==="xhs";
  if(xhs||t.platform==="douyin"){
    const ed=xhs?page.locator(xhsBody):await find(page,cfg,{css:douyinBody});
    if(!verifyOnly){
      if(xhs)await ed.fill("");
      else{
        await ed.focus();
        await ed.press("ControlOrMeta+a");
        await ed.press("Backspace");
        if(displayText(await ed.innerText())||await ed.locator("[contenteditable=false]").count())fail("抖音正文未清空");
      }
      await typeRichText(page,ed,t.body,names,xhs);
      if(!xhs)await ed.locator("[contenteditable=false]:visible").nth(names.length-1).waitFor();
    }
    if(xhs){
      const bound=await ed.locator("a.tiptap-topic[data-topic]").evaluateAll(nodes=>nodes.map(e=>{
        const {id,name}=JSON.parse(e.dataset.topic);
        return id&&name;
      }));
      if(names.some(n=>!bound.includes(n))||displayText(await readText(ed))!==displayText(t.body))
        fail("话题链接或正文未回读一致，保留编辑页核对");
      return {bound};
    }
    const labels=await ed.evaluate(editor=>[...editor.querySelectorAll("[contenteditable=false]")].filter(e=>
      e.closest("[contenteditable=true]")===editor && e.getClientRects().length &&
      e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}) &&
      !e.closest('[role=listbox],[role=option],[class*=suggest i],[class*=recommend i]')).map(e=>e.innerText));
    const bound=labels.map(displayText).filter(s=>s.startsWith("#"));
    if(bound.length!==names.length || names.some(n=>!bound.includes("#"+n)))
      fail("未核实抖音正文中唯一且完整的已绑定话题");
    return {bound:names};
  }
  if(t.platform!=="bilibili"||names.length!==t.topics.length)fail("请逐项列明独立标签，不能重复");
  if(!verifyOnly)for(const text of names){
    if(await find(page,cfg,{text}).catch(()=>null))continue;
    const input=await find(page,cfg,{css:'input[placeholder*="回车键Enter创建标签"]'});
    await input.fill(text);await input.press("Enter");
  }
  for(const name of names){
    await visibleText(page,name).first().waitFor();
    const node=await find(page,cfg,{text:name});
    const label=(await node.innerText()).trim().replace(/^#/,"").trim();
    const structured=await node.evaluate(e=>!e.closest('.ql-editor,[contenteditable=true]') && !e.matches('[contenteditable=true],textarea,input') &&
      !!e.closest('a,[contenteditable=false],[data-topic-id],[data-entity-type],[class*=tag i],[class*=chip i],[class*=mention i],[class*=topic i]') &&
      !e.closest('[role=listbox],[role=option],[class*=suggest i],[class*=recommend i]'));
    if(label!==name || !structured)fail("未核实绑定后的话题或标签："+name);
  }
  return {bound:names};
}
