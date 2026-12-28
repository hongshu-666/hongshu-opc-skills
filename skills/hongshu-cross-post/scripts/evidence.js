import {fail} from "./control.js";
import {privateDir,createFile,hashBytes} from "./runtime.js";
import path from "node:path";
import {readFile,access,constants} from "node:fs/promises";
import {randomUUID,createHash} from "node:crypto";
import {inflateSync} from "node:zlib";

export async function receiptDirectory(dir){
  if(typeof dir!=="string" || !path.isAbsolute(dir))fail("回执目录需要绝对路径");
  try{
    await privateDir(dir);
    await access(dir,constants.W_OK|constants.X_OK);
  }catch(e){fail("无法创建或写入回执目录："+e.code);}
}
export async function writeProof(file,png){
  try{await createFile(file,png);}
  catch(e){
    if(e.code!=="EEXIST")throw e;
    file=file.replace(/\.png$/,"")+"-"+randomUUID()+".png";
    await createFile(file,png);
  }
  return file;
}

export async function copyProof(shot,dest){
  const file=await writeProof(dest,await readFile(shot.file));
  const sha256=hashBytes(await readFile(file));
  if(sha256!==shot.sha256)fail("回执文件与截图不一致，只能续查");
  return {file,sha256};
}

// 独立解析 Chrome 的 8 位非交错 RGB/RGBA PNG。
export function pixels(png) {
  if (png.readUInt32BE(0)!==0x89504e47 || png.toString("ascii",12,16)!=="IHDR") fail("留图不是 PNG");
  const w=png.readUInt32BE(16), h=png.readUInt32BE(20), stride=({2:3,6:4})[png[25]];
  if (!stride || png[24]!==8 || png[28]!==0 || !w || !h || w*h>24000000) fail("不支持的留图像素格式或尺寸");
  const parts=[];
  for(let i=8;i+12<=png.length;){const n=png.readUInt32BE(i);if(i+n+12>png.length) fail("PNG 不完整");
    if(png.toString("ascii",i+4,i+8)==="IDAT") parts.push(png.subarray(i+8,i+8+n));i+=n+12;}
  const bytes=w*stride, data=inflateSync(Buffer.concat(parts),{maxOutputLength:(bytes+1)*h});
  if(data.length!==(bytes+1)*h) fail("截图像素不完整");
  let previous=Buffer.alloc(bytes), line=Buffer.alloc(bytes), offset=0;
  const freq=new Uint32Array(256), raster=createHash("sha256");
  for(let y=0;y<h;y++){
    const filter=data[offset++];if(filter>4)fail("PNG 滤波无效");
    for(let x=0;x<bytes;x++){
      const left=x>=stride?line[x-stride]:0, top=previous[x], corner=x>=stride?previous[x-stride]:0;
      const guess=left+top-corner, a=Math.abs(guess-left), b=Math.abs(guess-top), c=Math.abs(guess-corner);
      const pred=[0,left,top,(left+top)>>1,a<=b&&a<=c?left:b<=c?top:corner][filter];
      line[x]=(data[offset++]+pred)&255;
    }
    for(let x=0;x<bytes;x+=stride){const alpha=stride===4?line[x+3]/255:1;
      freq[Math.round(alpha*(.299*line[x]+.587*line[x+1]+.114*line[x+2])+(1-alpha)*255)]++;}
    raster.update(line);
    [previous,line]=[line,previous];
  }
  if(freq.findLastIndex(Boolean)-freq.findIndex(Boolean)<16 || w*h-Math.max(...freq)<Math.max(12,w*h*.001))
    fail("截图为空白或近似纯色，未取得有效留图");
  return {width:w,height:h,pixelHash:raster.digest("hex"),sha256:hashBytes(png)};
}
// 串行截图，核验像素。
let captureQueue=Promise.resolve();
export function capture(page,loc,file,tiles) {
  const result=captureQueue.then(()=>captureVisible(page,loc,file,tiles));
  captureQueue=result.catch(()=>{});
  return result;
}
async function captureVisible(page,loc,file,tiles) {
  await loc.scrollIntoViewIfNeeded();
  await loc.evaluate(async el=>{await el.ownerDocument.fonts.ready;});
  let lastError;
  for(let attempt=0;attempt<5;attempt++){
    const options={scale:"css",animations:"disabled",caret:"hide",style:":focus,:focus-visible{outline:none!important;box-shadow:none!important}"};
    let png;
    if(tiles){
      const clip=await tiles.evaluateAll(nodes=>{
        if(nodes.length!==2)throw Error("未见双封面");
        const [a,b]=nodes.map(e=>e.getBoundingClientRect());
        const x=Math.floor(Math.min(a.left,b.left)),y=Math.floor(Math.min(a.top,b.top));
        return {x:x+scrollX,y:y+scrollY,width:Math.ceil(Math.max(a.right,b.right))-x,height:Math.ceil(Math.max(a.bottom,b.bottom))-y};
      });
      png=await page.screenshot({...options,clip});
    }else png=await loc.screenshot(options);
    try{
      const proof=pixels(png);
      return {file:await writeProof(file,png),...proof};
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
export async function compareImages({ mode, original, preview, originals, thumbs, crops, ratio }) {
  const sample = async (b64, w, h, r, fillWhite = true) => {
    const im = await createImageBitmap(new Blob([Uint8Array.from(atob(b64), c => c.charCodeAt(0))]));
    const g = new OffscreenCanvas(w, h).getContext("2d");
    g.imageSmoothingQuality = "high";
    if (fillWhite) { g.fillStyle = "white"; g.fillRect(0, 0, w, h); }
    if (r) {
      const sw = Math.min(im.width, im.height * r), sh = sw / r;
      g.drawImage(im, (im.width - sw) / 2, (im.height - sh) / 2, sw, sh, 0, 0, w, h);
    } else g.drawImage(im, 0, 0, w, h);
    im.close();
    return g.getImageData(0, 0, w, h).data;
  };
  const difference=(a,b,i)=>Math.abs(a[i]-b[i])+Math.abs(a[i+1]-b[i+1])+Math.abs(a[i+2]-b[i+2]);
  if(mode==="batch"){
    const previews=await Promise.all(thumbs.map(s=>sample(s,64,80)));
    // 按比例串行，共用原图采样。
    const cache=new Map(),scores=[];
    for(const [i,x] of previews.entries()){
      const crop=crops[i],ratio=crop?crop.width/crop.height:null;
      if(!cache.has(ratio))cache.set(ratio,await Promise.all(originals.map(s=>sample(s,64,80,ratio))));
      scores.push(cache.get(ratio).map(y=>{
        let sum=0;
        for(let j=0;j<x.length;j+=4)sum+=difference(x,y,j);
        return sum/(64*80*3*255);
      }));
    }
    return scores;
  }
  const crop=mode==="crop",size=crop?48:96;
  const [a,b]=await Promise.all([original,preview].map(s=>sample(s,size,size,ratio,!crop)));
  if(crop){
    let all=0,bottom=0;
    for(let i=0;i<a.length;i+=4){
      const e=difference(a,b,i);
      all+=e;
      if(i>=a.length/2)bottom+=e;
    }
    return Math.max(all,2*bottom)/(size*size*3*255);
  }
  const blocks=new Array(64).fill(0);
  for(let p=0;p<size*size;p++){
    const index=Math.floor(p%size/12)+8*Math.floor(p/size/12);
    blocks[index]+=difference(a,b,p*4)/(12*12*3*255);
  }
  if(mode==="visible"){
    const center=blocks.slice(8,48).filter((_,i)=>i%8>=1&&i%8<=6);
    return center.reduce((s, v) => s + v, 0) / center.length;
  }
  blocks.sort((x, y) => y - x);
  return (blocks[0] + blocks[1]) / 2;
}
