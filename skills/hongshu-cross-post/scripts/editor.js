import {bindChannelTopics} from "./channels.js";
import {biliDeclaration,originalSwitch,validateChoices} from "./original.js";
import {find, readText, displayText} from "./page.js";

// Consume URLs as a whole. Adjacent hashtags share one boundary before the first #.
function topicParts(text) {
  return text.split(/(https?:\/\/\S+|(?<![\p{L}\p{N}\p{M}_/#])(?:#[^\s#，。！？、；：,.!?;:（）【】《》]+(?:\.[^\s#，。！？、；：,.!?;:（）【】《》]+)*)+)/giu)
    .flatMap((s,i)=>i%2 && s.startsWith("#")?s.slice(1).split("#").map(name=>({name,s:"#"+name})):[{s}]);
}
export function bodyTopics(text){
  return new Set(topicParts(text).map(part=>part.name).filter(Boolean));
}
async function typeRichText(page, ed, body, names, pick) {
  for (const {s,name} of topicParts(body)) {
    if (!s) continue;
    if (name && names.includes(name)) {
      await ed.pressSequentially("#");
      await page.keyboard.insertText(name);
      await pick(s);
    } else {
      const lines = s.split("\n");
      for (let i = 0; i < lines.length; i++) {
        if (i) await ed.press("Enter");
        if (lines[i]) await page.keyboard.insertText(lines[i]);
      }
    }
  }
}

// Resolve the active editor, its popup and the exact option together. No document-wide text locator.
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

async function bindTopics(page, body, topics, verifyOnly=false) {
  const ed=page.locator('.tiptap[contenteditable=true]');
  if (!Array.isArray(topics) || !topics.length) throw Error("请列明正文中须绑定的话题，名称不含 #");
  const names=[...new Set(topics)];
  const present=bodyTopics(body);
  for (const name of names) if (!present.has(name)) throw Error("请核对正文与话题名");
  if (!verifyOnly) {
    await ed.fill("");
    await typeRichText(page, ed, body, names, async s => {
      await pickTopic(ed,s);
      // The editor appends one space; the user's next segment supplies its own separator.
      if ((await ed.innerText()).endsWith("\u00a0")) await ed.press("Backspace");
    });
  }
  const bound=await ed.locator("a.tiptap-topic[data-topic]").evaluateAll(nodes=>nodes.map(e=>{
    const t=JSON.parse(e.getAttribute("data-topic"));return t.id && t.name;
  }));
  if (names.some(n=>!bound.includes(n)) || displayText(await readText(ed))!==displayText(body))
    throw Error("话题链接或正文未回读一致，保留编辑页核对");
  return {bound};
}

function topicNames(t) {
  if(!Array.isArray(t.topics) || !t.topics.every(n=>typeof n==="string" && n.trim()===n && n && !n.startsWith("#")))
    throw Error("本平台的话题/标签需要逐项列明，无话题用空数组");
  const names=[...new Set(t.topics)];
  const actual=t.platform==="channels" ? Array.from(t.body.matchAll(/(?:^|\s)#([^\s#，。！？、]+)/gu),m=>m[1])
    : t.platform==="bilibili" ? [] : bodyTopics(t.body);
  for(const name of actual)if(!names.includes(name))throw Error("正文中有未核对的话题 "+name);
  return names;
}
export const douyinBody='.editor-comp-publish[contenteditable=true]';
export const bilibiliDescription = {css: '.ql-editor[contenteditable="true"][data-placeholder*="相关信息"]'};

export function platformBody(t) {
  if (t.platform !== "bilibili" || !t.topics.length) return t.body;
  const names = t.topics.slice().sort((a,b) => b.length-a.length)
    .map(name => name.replace(/[.*+?^$(){}|[\]\\]/g, "\\$&"));
  // URLs can contain title-like fragments. Match only complete, explicitly selected tags.
  const tag = "#(?:" + names.join("|") + ")(?=$|[\\s#，。！？、；：,.!?;:）】》])";
  const token = new RegExp("https?://[^\\s]+|(?<![A-Za-z0-9_/#])(?:" + tag + ")+", "gu");
  return t.body.split(/\r?\n/).flatMap(line => {
    let prose = "", end = 0, removed = false;
    for (const match of line.matchAll(token)) {
      if (!match[0].startsWith("#")) continue;
      removed = true;
      prose += line.slice(end, match.index);
      end = match.index + match[0].length;
      if (!prose.trim() || /[ \t]$/.test(prose))
        while (end < line.length && /[ \t]/.test(line[end])) end++;
    }
    if (!removed) return [line];
    prose = (prose + line.slice(end)).trimEnd();
    return prose && !/^[\s，、,；;]+$/u.test(prose) ? [prose] : [];
  }).join("\n").trim();
}

export function validateFields(t) {
  validateChoices(t,false);
  topicNames(t);
  if (t.platform === "bilibili") {
    for (const match of platformBody(t).matchAll(/(?:^|\s)#([\p{L}\p{N}_]+)(?=$|[\s#，。！？、；：,.!?;:])/gu))
      throw Error("请将清单里的话题「" + match[1] + "」加入 B站独立标签后重试");
  }
  if (t.platform === "douyin" && t.declaration == null) return;
  if (t.platform === "channels" && (typeof t.shortTitle!=="string" || !t.shortTitle.trim())) throw Error("请提供视频号短标题，完整标题将进入视频描述");
  if (!t.declaration || typeof t.declaration.value!=="string" || !t.declaration.value.trim())
    throw Error("请根据作者意愿和当前平台控件列出原创、自制或对应声明。缺少对应入口须报告");
}
export async function declaration(page,t,apply=false) {
  if(t.platform==="douyin" && t.declaration==null) return {mode:"平台默认，未操作"};
  if(t.platform==="xhs" || t.platform==="channels") return originalSwitch(page,t,apply);
  if(t.platform==="bilibili") return biliDeclaration(page,t,apply);
  throw Error("该平台声明项未接入，请核对平台控件");
}
export async function topics(page,cfg,t,spec,verifyOnly=false) {
  const names=topicNames(t);
  if(t.platform==="channels") return bindChannelTopics(page,t,!verifyOnly);
  if(!names.length) return {bound:[]};
  if(t.platform==="xhs") return bindTopics(page,t.body,names,verifyOnly);
  if(t.platform==="douyin"){
    const ed=await find(page,cfg,{css:douyinBody});
    if(!verifyOnly){
      await ed.focus();
      await ed.press("ControlOrMeta+a");
      await ed.press("Backspace");
      if(displayText(await ed.innerText()) || await ed.locator("[contenteditable=false]").count()) throw Error("抖音正文未清空");
      await typeRichText(page,ed,t.body,names,part=>pickTopic(ed,part));
      await ed.locator("[contenteditable=false]:visible").nth(names.length-1).waitFor();
    }
    const labels=await ed.evaluate(editor=>[...editor.querySelectorAll("[contenteditable=false]")].filter(e=>
      e.closest("[contenteditable=true]")===editor && e.getClientRects().length &&
      e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}) &&
      !e.closest('[role=listbox],[role=option],[class*=suggest i],[class*=recommend i]')).map(e=>e.innerText));
    const bound=labels.map(displayText).filter(s=>s.startsWith("#"));
    if(bound.length!==names.length || names.some(n=>!bound.includes("#"+n)))
      throw Error("未核实抖音正文中唯一且完整的已绑定话题");
    return {bound:names};
  }
  if(!spec?.tokens || !Array.isArray(spec.tokens) || spec.tokens.length!==names.length)
    throw Error("按清单为各个成品话题链接或标签芯片指定定位");
  if(!verifyOnly && t.platform==="bilibili") {
    for(const [i,name] of names.entries()) {
      if(await find(page,cfg,spec.tokens[i]).catch(()=>null)) continue;
      const input=await find(page,cfg,spec.input);
      await input.fill(name);await input.press("Enter");
    }
  }
  for(const [i,name] of names.entries()){
    const token=spec.tokens[i];
    const located=token.css?page.locator(token.css):page.getByText(token.text,{exact:true});
    await located.filter({visible:true}).first().waitFor();
    const node=await find(page,cfg,token);
    const label=(await node.innerText()).trim().replace(/^#/,"").trim();
    const structured=await node.evaluate((e,platform)=> !(platform==="bilibili" && e.closest('.ql-editor,[contenteditable=true]')) && !e.matches('[contenteditable=true],textarea,input') &&
      !!e.closest('a,[contenteditable=false],[data-topic-id],[data-entity-type],[class*=tag i],[class*=chip i],[class*=mention i],[class*=topic i]') &&
      !e.closest('[role=listbox],[role=option],[class*=suggest i],[class*=recommend i]'), t.platform);
    if(label!==name || !structured)throw Error("未核实绑定后的话题或标签："+name);
  }
  return {bound:names};
}
