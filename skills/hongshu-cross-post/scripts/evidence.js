import {fail,privateDir,createFile,hashBytes,
  isAbsolute,join,randomUUID} from "./control.js";
import {access,constants} from "node:fs/promises";

export async function receiptDirectory(dir){
  if(typeof dir!=="string" || !isAbsolute(dir))fail("回执目录需要绝对路径");
  try{
    await privateDir(dir);
    await access(dir,constants.W_OK|constants.X_OK);
  }catch(e){fail("无法创建或写入回执目录："+e.code);}
}
export async function pixels(page,png){
  if(png.readUInt32BE(0)!==0x89504e47||png.toString("ascii",12,16)!=="IHDR")fail("留图不是 PNG");
  const width=png.readUInt32BE(16),height=png.readUInt32BE(20);
  if(!width||!height||width*height>24000000)fail("不支持的留图像素尺寸");
  const pixelHash=await page.evaluate(compareImages,{mode:"proof",original:png.toString("base64"),width,height});
  return {width,height,pixelHash,sha256:hashBytes(png)};
}
// 批次持有专窗租约并逐项等待。截图从槽位取所属页面，核验后排他写入。
export async function capture(loc,dir,name,other){
  const page=loc.page();
  await loc.scrollIntoViewIfNeeded();
  await loc.evaluate(async el=>{await el.ownerDocument.fonts.ready;});
  const options={scale:"css",animations:"disabled",caret:"hide",style:":focus,:focus-visible{outline:none!important;box-shadow:none!important}"};
  let lastError;
  for(let attempt=0;attempt<5;attempt++){
    let png;
    if(other){
      const clip=await loc.or(other).evaluateAll(nodes=>{
        if(nodes.length!==2)throw Error("未见双封面");
        const [a,b]=nodes.map(e=>e.getBoundingClientRect());
        const x=Math.floor(Math.min(a.left,b.left)),y=Math.floor(Math.min(a.top,b.top));
        return {x:x+scrollX,y:y+scrollY,width:Math.ceil(Math.max(a.right,b.right))-x,height:Math.ceil(Math.max(a.bottom,b.bottom))-y};
      });
      png=await page.screenshot({...options,clip});
    }else png=await loc.screenshot(options);
    try{
      const proof=await pixels(page,png);
      let file=join(dir,name+".png");
      try{await createFile(file,png);}
      catch(e){
        if(e.code!=="EEXIST")throw e;
        file=join(dir,name+"-"+randomUUID()+".png");
        await createFile(file,png);
      }
      return {file,...proof};
    }catch(e){lastError=e;}
    await page.waitForTimeout(180);
  }
  throw lastError;
}
// 封面限槽内已加载图，图文可裁图。
export async function thumbnail(page,node,src,cover=false){
  if(!src)return null;
  if(/^(blob:|data:image\/)/.test(src))return node.evaluate(async(el,url)=>{
    const blob=await (await fetch(url)).blob();
    return new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onload=()=>resolve(reader.result.split(",")[1]);
      reader.onerror=reject;
      reader.readAsDataURL(blob);
    });
  },src);
  const url=new URL(src,cover?undefined:page.url());
  if(url.protocol!=="https:"||url.username||url.password)fail("预览图地址无效");
  if(cover&&!await node.evaluate((el,s)=>performance.getEntriesByName(s).length>0||
      [el,...el.querySelectorAll("img")].some(n=>n.currentSrc===s&&n.complete&&n.naturalWidth),src))return null;
  const response=await page.request.get(url.href,cover?{maxRedirects:0,timeout:4500}:{timeout:15000}).catch(()=>null);
  try{
    if(response?.ok()&&/^image\//i.test(response.headers()["content-type"]||""))return (await response.body()).toString("base64");
  }finally{await response?.dispose();}
  return null;
}

// 图文和封面共用浏览器采样。
export async function compareImages({ mode, original, preview, originals, thumbs, crops, ratio, width, height }) {
  async function sample(data,w,h,r,white=true){
    const bytes=Uint8Array.from(atob(data),x=>x.charCodeAt(0));
    const im=await createImageBitmap(new Blob([bytes]));
    const g=new OffscreenCanvas(w,h).getContext("2d");
    g.imageSmoothingQuality="high";
    if(white){g.fillStyle="white";g.fillRect(0,0,w,h);}
    const sw=r?Math.min(im.width,im.height*r):im.width,sh=r?sw/r:im.height;
    g.drawImage(im,(im.width-sw)/2,(im.height-sh)/2,sw,sh,0,0,w,h);
    im.close();
    return g.getImageData(0,0,w,h).data;
  }
  if(mode==="proof"){
    const data=await sample(original,width,height),freq=new Uint32Array(256),area=width*height;
    for(let i=0;i<data.length;i+=4)freq[Math.round(.299*data[i]+.587*data[i+1]+.114*data[i+2])]++;
    if(freq.findLastIndex(Boolean)-freq.findIndex(Boolean)<16||area-Math.max(...freq)<Math.max(12,area*.001))
      throw Error("截图为空白或近似纯色，未取得有效留图");
    return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),x=>x.toString(16).padStart(2,"0")).join("");
  }
  // 同一 RGB 误差按用途汇总。裁剪兼顾下半区，封面另看中心或最差两块。
  function distance(a,b){
    let sum=0,bottom=0;
    const blocks=mode!=="crop"&&mode!=="batch"&&new Float64Array(64);
    for(let i=0;i<a.length;i+=4){
      const d=Math.abs(a[i]-b[i])+Math.abs(a[i+1]-b[i+1])+Math.abs(a[i+2]-b[i+2]);
      if(!blocks){
        sum+=d;
        if(i>=a.length/2)bottom+=d;
      }else blocks[Math.floor(i/4%96/12)+8*Math.floor(i/4/96/12)]+=d/(144*765);
    }
    if(!blocks)return (mode==="crop"?Math.max(sum,2*bottom):sum)/(a.length/4*765);
    if(mode==="visible")return blocks.slice(8,48).reduce((s,d,i)=>i%8>0&&i%8<7?s+d:s,0)/30;
    blocks.sort();
    return (blocks[62]+blocks[63])/2;
  }
  if(mode==="batch"){
    const previews=await Promise.all(thumbs.map(s=>sample(s,64,80)));
    // 按比例串行，共用原图采样。
    const cache=new Map(),scores=[];
    for(const [i,x] of previews.entries()){
      const crop=crops[i],ratio=crop?crop.width/crop.height:null;
      if(!cache.has(ratio))cache.set(ratio,await Promise.all(originals.map(s=>sample(s,64,80,ratio))));
      scores.push(cache.get(ratio).map(y=>distance(x,y)));
    }
    return scores;
  }
  const crop=mode==="crop",size=crop?48:96;
  return distance(...await Promise.all([original,preview].map(s=>sample(s,size,size,ratio,!crop))));
}
