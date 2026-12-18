/* One garment texture, reversible display placement and occlusion data. */
(function(){
 'use strict';
 const W=768,H=1152;
 const canvas=(w=W,h=H)=>Object.assign(document.createElement('canvas'),{width:w,height:h});
 const ctx=c=>c.getContext('2d',{willReadFrequently:true});
 const num=(x,min,max)=>Number.isFinite(x)&&x>=min&&x<=max;
 const cards=new WeakMap();
 const set={dx:0,dy:0,pct:100,depth:0,radius:39,cuff:581,border:110};
 function validate(obj){
  if(!obj||obj.format!=='WF01.1'||obj.rig!=='WF-01-front-v1')throw Error('需要 01 人台导出的单品 JSON。');
  const {row,params:p,texture}=obj;
  if(!row||typeof row.label!=='string'||row.label.length>80||typeof row.short!=='boolean'||!['woman','man','unisex'].includes(row.origin)||!num(row.referenceHeight,140,200))throw Error('单品档案缺少有效的比例或分类。');
  let a=row.placement;
  if(!Array.isArray(a)||a.length!==3||!num(a[0],-9000,768)||!num(a[1],-9000,1152)||!num(a[2],.02,15))throw Error('单品初始坐标无效。');
  if(!Array.isArray(row.spans)||row.spans.length>700||row.spans.some(r=>!Array.isArray(r)||r.length>200||r.length%2!==1||r.some(v=>!Number.isInteger(v)||v<0||v>1152)))throw Error('袖口遮挡数据有误。');
  if(row.svgBack&&(!num(row.svgBack.y,145,260)||!num(row.svgBack.width,15,150)||!/^#[a-f0-9]{6}$/i.test(row.svgBack.color)))throw Error('后领参数有误。');
  for(const [k,[l,h]]of Object.entries({dx:[-48,48],dy:[-60,60],pct:[72,128],depth:[0,50],radius:[24,60],cuff:[535,615],border:[80,140]})){
   if(!num(p?.[k],l,h))throw Error('单品校准参数无效。')
  }
  if(typeof texture!=='string'||texture.length>12000000||!/^data:image\/png;base64,[A-Za-z0-9+/]+=*$/.test(texture))throw Error('单品必须包含一张内嵌的透明主图。');
  return obj
 }
 async function image(uri){
  const i=new Image();i.src=uri;await i.decode();
  if(i.naturalHeight*i.naturalWidth>20000000||Math.min(i.naturalHeight,i.naturalWidth)<32)throw Error('请使用小于 2000 万像素的清晰单品图。');
  return i
 }
 function bounds(c){
  const {width:w,height:h}=c,d=ctx(c).getImageData(0,0,w,h).data;
  let l=w,t=h,r=-1,b=-1,n=0;
  for(let i=3;i<d.length;i+=4)if(d[i]>96){const j=i>>2,x=j%w,y=(j/w)|0;l=Math.min(x,l);r=Math.max(x,r);t=Math.min(y,t);b=Math.max(y,b);n++}
  if(r<0||n<800)throw Error('没有找到完整的上衣，请检查透明通道或衣服与背景的反差。');
  return {l,r,t,b,w:r-l+1,h:b-t+1,n}
 }
 async function ingest(file,type,origin,mode){
  if(!file)throw Error('请先选择一张单品图或之前导出的 JSON。');
  if(file.size>14000000)throw Error('文件超过 14 MB，请缩小后导入。');
  if(/\.json$/i.test(file.name)){
   const obj=validate(JSON.parse(await file.text()));
   const im=await image(obj.texture);
   return {...obj,im}
  }
  if(!['image/jpeg','image/png','image/webp'].includes(file.type))throw Error('支持 PNG、WebP、JPEG 与本台导出的 JSON。');
  const url=URL.createObjectURL(file);let im;
  try{im=await image(url)}finally{URL.revokeObjectURL(url)}
  const ratio=Math.min(1,1650/Math.max(im.width,im.height));
  const c=canvas(Math.round(im.width*ratio),Math.round(im.height*ratio));
  const w=c.width,h=c.height,v=ctx(c);v.imageSmoothingQuality='high';v.drawImage(im,0,0,w,h);
  const source=v.getImageData(0,0,w,h),d=source.data;
  let alpha=0,white=0,count=0;
  function edge(i){count++;if(d[4*i+3]<25)alpha++;if(Math.min(d[4*i],d[4*i+1],d[4*i+2])>236)white++}
  for(let x=0;x<w;x++){edge(x);edge(w*(h-1)+x)}
  for(let y=0;y<h;y++){edge(w*y);edge(w*y+w-1)}
  let bg='transparent';
  if(alpha/count<.83){
   if(white/count<.93)throw Error('背景或人物无法可靠分离。请先准备单件正面透明图或干净白底的立体单品图。');
   // Edge-connected flood fill keeps light graphics isolated by darker cloth.
   const seen=new Uint8Array(w*h),queue=new Int32Array(w*h);let end=0;
   function visit(k){
    if(seen[k])return;seen[k]=1;const j=k*4;
    if(Math.min(d[j],d[j+1],d[j+2])<241&&d[j+3]>=15)return;
    d[j+3]=0;queue[end++]=k
   }
   for(let x=0;x<w;x++){visit(x);visit((h-1)*w+x)}
   for(let y=0;y<h;y++){visit(y*w);visit(y*w+w-1)}
   for(let i=0;i<end;i++){
     const z=queue[i];if(z%w)visit(z-1);if(z%w!==w-1)visit(z+1);if(z>=w)visit(z-w);if(z<w*(h-1))visit(z+w)
   }
   v.putImageData(source,0,0);bg='white'
  }
  const a=bounds(c);
  if(a.n/(w*h)>.9||a.w/a.h>1.65||a.w/a.h<.29)throw Error('外轮廓和模板差距太大，请使用一件完整、袖子朝下的正面上衣。');
  const fixed=mode==='front';
  if(fixed&&(w!==768||h!==1152))throw Error('选择已对齐模式时，画布应为 768 × 1152。');
  const short=type==='short';
  const span=short?319:339;
  const s=fixed?1:span/a.w;
  const top=short?198:195;
  const placement=fixed?[0,0,1]:[383-(a.l+a.r+1)*.5*s,top-a.t*s,s];
  const center=Math.floor((383-placement[0])/s);
  let y0=a.b;for(let y=a.t;y<=a.b;y++)if(d[(y*w+center)*4+3]>125){y0=y;break}
  const q=placement[1]+s*y0,depth=q<213?26:0;
  const row={label:file.name.replace(/\.[^.]+$/,'').slice(0,38)||'自带上衣',short,origin,referenceHeight:origin==='woman'?160:172,placement,spans:[],svgBack:null,sourceType:bg,mode};
  const texture=c.toDataURL();
  const res={format:'WF01.1',rig:'WF-01-front-v1',row,params:{...set,depth},texture};
  validate(res);return {...res,im:c}
 }
 function backCollar(v,b){
   const {width,y,color}=b;
   v.fillStyle=color;v.beginPath();v.moveTo(383-width/2,y);v.quadraticCurveTo(383,y+6,383+width/2,y);
   v.lineTo(383+width/2,y+26);v.lineTo(383-width/2,y+26);v.closePath();v.fill()
 }
 // Make the white-background view from original pixels, independent of fitting controls.
 function productCard(row,im){
   const key=JSON.stringify([row.placement,row.svgBack]),previous=cards.get(im);
   if(previous&&key===previous.key)return previous.product;
   const [x,y,s]=row.placement;
   const src=row.svgBack?canvas():canvas(im.width,im.height),v=ctx(src);
   if(row.svgBack){
     backCollar(v,row.svgBack);
     v.drawImage(im,x,y,im.width*s,im.height*s)
   }else v.drawImage(im,0,0);
   const a=bounds(src),product=canvas(850,1000),o=ctx(product);
   o.fillStyle='white';o.fillRect(0,0,850,1000);
   const f=Math.min(732/a.w,878/a.h);o.imageSmoothingQuality='high';
   o.drawImage(src,a.l-2,a.t-2,a.w+4,a.h+4,425-(a.w+4)*f/2,500-(a.h+4)*f/2,(a.w+4)*f,(a.h+4)*f);
   cards.set(im,{key,product});return product
 }
 function compile(row,im,params){
  const p={...set,...params},z=p.pct/100;
  const [ox,oy,s]=row.placement;
  const ax=383+p.dx,ay=210+p.dy;
  const base=canvas(),v=ctx(base);
  v.save();v.translate(ax,ay);v.scale(z,z);v.translate(-383,-210);
  v.imageSmoothingQuality='high';v.drawImage(im,ox,oy,im.width*s,im.height*s);v.restore();
  const raw=canvas();ctx(raw).drawImage(base,0,0);
  const rear=canvas(),rv=ctx(rear);
  let rearUsed=false;
  if(row.svgBack){
   rv.save();rv.translate(ax,ay);rv.scale(z,z);rv.translate(-383,-210);
   backCollar(rv,row.svgBack);rv.restore();rearUsed=true
  }
  if(p.depth){
   const radius=p.radius*z;
   const q=new Path2D();q.moveTo(ax-radius,100);q.lineTo(ax-radius,ay-5*z);
   q.bezierCurveTo(ax-radius,ay+(p.depth+6)*z,ax+radius,ay+(p.depth+6)*z,ax+radius,ay-5*z);
   q.lineTo(ax+radius,100);q.closePath();
   rv.save();rv.clip(q);rv.drawImage(raw,0,0);rv.restore();
   v.save();v.globalCompositeOperation='destination-out';v.fillStyle='#000';v.fill(q);v.restore();rearUsed=true
  }
  const ends=canvas(),e=ctx(ends);
  if(!row.short){
   // A single binary visibility mask moves pixels in front of the palm.
   const cuts=canvas(),m=ctx(cuts);m.save();m.translate(ax,ay);m.scale(z,z);m.translate(-383,-210);
   if(row.spans?.length){
    for(const r of row.spans)for(let i=1;i<r.length;i+=2)m.fillRect(r[i],r[0],r[i+1]-r[i],1)
   }else{
    m.fillRect(0,478,383-p.border,202);m.fillRect(383+p.border,478,385-p.border,202)
   }
   m.restore();
   const region=v.getImageData(0,365,W,505),src=region.data,front=e.createImageData(W,505),d=front.data,mask=m.getImageData(0,365,W,505).data;
   for(let i=0;i<d.length;i+=4)if(src[i+3]&&mask[i+3]>=128){
    for(let k=0;k<4;k++)d[i+k]=src[i+k]
   }
   e.putImageData(front,0,365)
  }
  const gar={body:base,sleeves:ends,rear:rearUsed?rear:null,showForearms:row.short,origin:row.origin,baseHeight:row.referenceHeight,cuffY:ay+(p.cuff-210)*z,lengthAnchor:[383,210]};
  const full=canvas();if(gar.rear)ctx(full).drawImage(gar.rear,0,0);ctx(full).drawImage(raw,0,0);
  const bound=bounds(full);
  const product=productCard(row,im);
  return {gar,full,product,bound,clipped:bound.l<=1||bound.t<=1||bound.r>=W-2||bound.b>=H-2,anchor:[ax,ay]}
 }
 window.WF01={ingest,image,compile,validate,canvas,ctx,defaultParams:set};
})();
