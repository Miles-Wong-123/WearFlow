/* WearFlow B | Fixed-pose Canvas 2D compositor, no external dependencies. */
(function () {
  'use strict';
  const WIDTH = 768, HEIGHT = 1152;
  const pending = new WeakMap();
  const owns = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

  function select(group, key, kind) {
    if (!group || !owns(group, key) || !group[key]) {
      throw new Error('WearFlow B 未找到' + kind + '「' + key + '」');
    }
    return group[key];
  }

  async function checked(image, id) {
    const isImage = image instanceof HTMLImageElement;
    if (isImage && !image.complete) await image.decode();
    if (!isImage && !(image instanceof HTMLCanvasElement)) {
      throw new TypeError('WearFlow B 图层格式无效 · ' + id);
    }
    const w = isImage ? image.naturalWidth : image.width;
    const h = isImage ? image.naturalHeight : image.height;
    if (w !== WIDTH || h !== HEIGHT) {
      throw new RangeError('WearFlow B 图层 ' + id + ' 原始尺寸为 ' + w + '×' + h + '，须为 768×1152');
    }
    return { id, image };
  }

  const canvas=()=>Object.assign(document.createElement('canvas'),{width:WIDTH,height:HEIGHT});
  function rotate(angle,[x,y],s=1,tx=0,ty=0){
    const a=Math.cos(angle*Math.PI/180)*s,b=Math.sin(angle*Math.PI/180)*s;
    return [a,b,-b,a,x+tx-a*x+b*y,y+ty-b*x-a*y]
  }
  function mul([a,b,c,d,e,f],[g,h,i,j,k,l]){
    return [a*g+c*h,b*g+d*h,a*i+c*j,b*i+d*j,a*k+c*l+e,b*k+d*l+f]
  }
  // The original portrait is sampled in the same front-facing coordinate
  // system as the garments. Only background and under-collar pixels are masked.
  const materials=new WeakMap();
  const clamp=(x,min=0,max=1)=>Math.min(max,Math.max(min,x));
  function matte(im,model,p){
    const c=canvas(),v=c.getContext('2d',{willReadFrequently:true}),female=model==='woman';
    const [dx,dy]=p.headOffset;
    v.drawImage(im,280,0,202,258,280,0,202,258);
    const rect=v.getImageData(0,0,WIDTH,260),d=rect.data,base=[238,237,230];
    const out=canvas(),o=out.getContext('2d'),head=o.createImageData(WIDTH,258),target=head.data;
    const start=female?202:198;
    for(let y=0;y<256;y++){
      for(let x=290;x<=477;x++){
        const outIndex=4*(y*WIDTH+x);
        let sx=x-dx,sy=y-dy,coverage=1;
        if(sy>=start){
          // Continue the neck through the collar. No pixels of the source outfit reach this area.
          const u=clamp((sy-start)/(female?24:26));
          const mid=female?373+8*u:382;
          const t=clamp((y-194)/21), blend=clamp((y-(start+dy))/15);
          const radius=(female?30.5:34.5)+(female?24:18)*t;
          const center=(female?373:382)+dx+(383-(female?373:382)-dx)*blend;
          coverage=clamp(radius+.65-Math.abs(x-center));
          if(coverage===0)continue;
          const q=(x-center)/radius;
          sx=Math.round(mid+q*((female?30:34)*(1-u)+(female?42:22)*u));
          sy=Math.round(start+(female?38:33)*(1-Math.exp(-(y-dy-start)/(female?34:31))));
        }
        const i=4*(sy*WIDTH+sx),r=d[i],g=d[i+1],b=d[i+2];
        const diff=Math.max(Math.abs(base[0]-r),Math.abs(base[1]-g),Math.abs(base[2]-b));
        let a=clamp((diff-11)/46);
        if(y-dy>=start)a=coverage;
        if(a<=0)continue;
        const flesh=clamp((r-b-6)/32)*clamp((r-58)/63);
        const grain=((x*31+y*103+Math.imul(x*y,73))%101/100-.5)*p.grain;
        const neckT=clamp((y-201)/36);
        for(let k=0;k<3;k++){
          const raw=clamp((d[i+k]-base[k]*(1-a))/a,0,255);
          const relief=neckT*(1.1*grain-4*Math.exp(-((x-383)**2)/60));
          target[outIndex+k]=raw+flesh*(p.headGain[k]+grain+relief);
        }
        target[outIndex+3]=a*255
      }
    }
    o.putImageData(head,0,0);return out
  }
  function surface(c,p,id,model){
    const v=c.getContext('2d',{willReadFrequently:true}),female=model==='woman';
    const hand=id!=='forearms';
    const x0=193,y0=hand?546:310,w=380,h=hand?140:260;
    const pic=v.getImageData(x0,y0,w,h),d=pic.data;
    let seed=21;
    function rand(){seed=Math.imul(seed,1664525)+1013904223>>>0;return seed/4294967296}
    const ref=hand?(female?(id==='left'?[199,155,136]:[205,160,141]):(id==='left'?[196,147,129]:[202,152,134])):(female?[192,155,132]:[190,148,124]);
    const target=p.skin,armRef=female?[192,155,132]:[190,148,124];
    for(let i=0;i<d.length;i+=4){
      if(!d[i+3])continue;
      const y=y0+Math.floor(i/(w*4));
      const transition=clamp((y-547)/45);
      const grain=(rand()+rand()+rand()-1.5)*p.grain*1.68;
      for(let k=0;k<3;k++){
        const warm=k===0?3:k===1?-1:0;
        const neutral=armRef[k]+(ref[k]-armRef[k])*transition;
        d[i+k]=target[k]+(d[i+k]-neutral)*(female?.83:1.03)+grain+transition*warm
      }
    }
    v.putImageData(pic,x0,y0);
    // Fine forearm hair is a material detail, never applied to the clothes or the background.
    if(!hand&&p.hair){
      v.save();v.globalCompositeOperation='source-atop';v.lineCap='round';
      for(let i=0;i<p.hair*2;i++){
        const y=375+rand()*171,sign=i%2?1:-1,x=383+sign*(130+(y-375)*.085)+(rand()-.5)*52;
        const dx=sign*(rand()*4-1),dy=rand()*4+2;
        v.beginPath();v.moveTo(x,y);v.quadraticCurveTo(x+dx*.3,y+dy*.55,x+dx,y+dy);
        v.strokeStyle='rgba(70,35,20,'+(.14+rand()*.16)+')';v.lineWidth=.38+rand()*.32;v.stroke();
      }
      v.restore()
    }
    return c
  }
  function material(im,model,id,short,scale,p){
    const key=id==='forearms'?[model,id,short,scale.toFixed(4)].join('.'):model+id;
    if(!materials.has(im))materials.set(im,new Map());
    const memo=materials.get(im);if(memo.has(key))return memo.get(key);
    const c=canvas(),v=c.getContext('2d',{willReadFrequently:true}),female=model==='woman';
    if(id==='forearms'){
      for(let y=short?315:547;y<565;y++){
        const f=clamp((550-y)/106),round=clamp((y-315)/47);
        const z=short?(1+(p.armWidth-1)*f)*(.43+.57*Math.sqrt(1-(1-round)**2)):.75;
        const offset=(scale-1)*119*f;
        for(let [mid,sign]of [[258,-1],[510,1]]){
          const anchor=mid+sign*(offset+(female?-1:1.4)*f-(1-round)*6);
          v.drawImage(im,mid-55,Math.max(351,y),110,1,anchor-55*z,y,110*z,1)
        }
      }
    }else if(id!=='neck')v.drawImage(im,0,0);
    const result=id==='neck'?matte(im,model,p):surface(c,p,id,model);
    if(memo.size>10)memo.clear();memo.set(key,result);return result
  }
  // The arm emerges inside the sleeve opening. Only the skin is masked.
  // Sample its width on the rendered sleeve, so the wrist stays anchored for either size.
  function wristOpening(sleeve,start){
    const strip=document.createElement('canvas');strip.width=768;strip.height=1;
    const v=strip.getContext('2d',{willReadFrequently:true});
    v.translate(0,-start-5);draw(v,sleeve);
    const a=v.getImageData(0,0,768,1).data;
    const opening=new Path2D();
    for(const mid of [238,526]){
      let l=mid-55,r=mid+55;
      while(l<=r&&a[4*l+3]<150)l++;
      while(r>=l&&a[4*r+3]<150)r--;
      if(r-l<12||l>mid+12||r<mid-12){opening.rect(mid-82,start,164,185);continue}
      l+=4;r-=4;
      const y=start+15;
      opening.moveTo(l,start);opening.lineTo(r,start);opening.lineTo(r,y);
      opening.bezierCurveTo(r,y+10,r+3,y+15,mid+33,y+32);
      opening.lineTo(mid+80,y+45);opening.lineTo(mid+80,740);
      opening.lineTo(mid-80,740);opening.lineTo(mid-80,y+45);
      opening.lineTo(mid-33,y+32);opening.bezierCurveTo(l-3,y+15,l,y+10,l,y);
      opening.closePath()
    }
    return opening
  }
  function draw(v,l){
    v.save();v.transform(...l.matrix);
    if(l.clip){v.beginPath();v.rect(...l.clip);v.clip()}
    if(l.opening)v.clip(l.opening);
    v.drawImage(l.image,0,0);v.restore()
  }

  // A tank behind both garments covers the waist if a cropped top ends high.
  const baseTank=canvas();
  {
    const v=baseTank.getContext('2d'),g=v.createLinearGradient(298,0,469,0);
    for(const [pos,rgb] of [[0,'#151518'],[.25,'#212124'],[.65,'#29292c'],[1,'#151518']])g.addColorStop(pos,rgb);
    v.fillStyle=g;v.beginPath();v.moveTo(307,479);v.lineTo(459,479);v.lineTo(477,582);v.lineTo(289,582);v.closePath();v.fill()
  }

  class WearFlowB {
    #manifest;
    #base;
    #assets;
    #cache = new Map();

    constructor(manifest, { baseURL = '', assets = {} } = {}) {
      if (manifest?.width !== WIDTH || manifest.height !== HEIGHT ||
          !Array.isArray(manifest.feet) || manifest.feet.length !== 2 ||
          !manifest.feet.every(Number.isFinite)) {
        throw new TypeError('WearFlow B 清单须使用 768×1152 画布和有效脚底坐标');
      }
      this.#manifest = manifest;
      this.#base = baseURL && !baseURL.endsWith('/') ? baseURL + '/' : baseURL;
      this.#assets = assets;
    }

    async #load(id, src) {
      if (typeof src !== 'string') return checked(src, id);
      if (!src) throw new TypeError('WearFlow B 缺少图层路径 · ' + id);
      const mapped = owns(this.#assets, src);
      const path = mapped ? this.#assets[src] : src;
      if (typeof path !== 'string') return checked(path, id);
      let url = path;
      if (!/^(data|blob):/i.test(path)) {
        const folder = this.#base ? new URL(this.#base, document.baseURI) : document.baseURI;
        url = new URL(path, folder).href;
      }
      let request = this.#cache.get(url);
      if (!request) {
        const img = new Image();
        if (/^https?:/i.test(url) && new URL(url).origin !== location.origin) img.crossOrigin = 'anonymous';
        img.src = url;
        request = img.decode().then(() => img);
        // Inline custom gestures may be short-lived, so only cache packaged data URIs.
        if (mapped || !/^(data|blob):/i.test(url)) {
          this.#cache.set(url, request);
          if (this.#cache.size > 64) this.#cache.delete(this.#cache.keys().next().value);
        }
      }
      let image;
      try {
        image = await request;
      } catch (cause) {
        if (this.#cache.get(url) === request) this.#cache.delete(url);
        throw new Error('WearFlow B 无法读取图层 · ' + id + ' (' + src.slice(0, 100) + ')', { cause });
      }
      return checked(image, id);
    }

    async layers(options={}){
      const m=this.#manifest, o={...m.defaults,...options}, {model,top,bottom,shoe,hands}=o;
      const person=select(m.models,model,'人台'),gar=o.garment||select(m.tops,top,'上装'),lower=select(m.bottoms,bottom,'下装');
      const shoes=select(m.shoes,shoe,'鞋'),pose=select(m.poses,o.pose,'站姿'),a=m.anchors;
      if(!gar.body||!gar.sleeves)throw Error('请先通过 WF01.compile 装配上衣主图。');
      const origin=o.origin||gar.origin||'unisex';
      const s=(gar.baseHeight||select(m.nominalFrame,origin,'录入基准'))/m.nominalFrame[model];
      if(!Number.isFinite(s)||s<=0)throw Error('无效的等比系数');
      const topBase=rotate(pose.upper,a.posePivot,1,pose.dx);
      const garment=mul(topBase,rotate(0,gar.lengthAnchor||[383,210],s));
      const legs=rotate(pose.lower,a.posePivot,1,pose.dx);
      const shoeM=(foot,anchor)=>mul(legs,rotate(foot[2],anchor,1,foot[0],foot[1]));
      const list=[
       ['shoeLeft',shoes.file,shoeM(pose.footL,[328,1042]),[0,0,384,1152]],
       ['shoeRight',shoes.file,shoeM(pose.footR,[440,1047]),[384,0,384,1152]],
       ['liner',baseTank,legs],
       ['bottom',lower.file,legs],
       ...(gar.rear?[['backNeck',gar.rear,garment]]:[]),
       ['neck',person.portrait,topBase],
       ['forearms',person.forearms,topBase],
       ['body',gar.body,garment],
       ['left',hands?.left??person.left,mul(topBase,rotate(pose.wrist[0],a.wristLeft))],
       ['right',hands?.right??person.right,mul(topBase,rotate(pose.wrist[1],a.wristRight))],
       ['sleeves',gar.sleeves,garment]
      ];
      const result=await Promise.all(list.map(async([id,path,matrix,clip])=>{
        const {image}=await this.#load(id,path);
        let layer=image;
        if(id==='forearms'||id==='neck'||((id==='left'||id==='right')&&!hands?.[id]))layer=material(image,model,id,gar.showForearms,s,person.material);
        if(!gar.showForearms&&['forearms','left','right'].includes(id)){
          const y=(gar.cuffY||581)-210;
          const start=Math.min(620,Math.round(210+y*s-10));
          clip=[0,start,768,1152-start]
        }
        const calibration=pose.handsByBottom?.[bottom]?.[model];
        if(calibration&&(id==='left'||id==='right')&&!hands?.[id])matrix[4]+=calibration[id==='left'?0:1];
        return {id,image:layer,matrix,clip}
      }));
      if(!gar.showForearms){
        const opening=wristOpening(result.find(l=>l.id==='sleeves'),result.find(l=>l.id==='left').clip[1]);
        for(const l of result)if(['forearms','left','right'].includes(l.id))l.opening=opening
      }
      return result
    }
    paint(c,list,options={}){
      const {background,scale=1}=options;
      if(!Number.isFinite(scale)||scale<=0)throw Error('无效的显示比例');
      c.width=WIDTH;c.height=HEIGHT;const v=c.getContext('2d');
      if(background){v.fillStyle=background;v.fillRect(0,0,WIDTH,HEIGHT)}
      const [x,y]=this.#manifest.feet;
      v.save();v.translate(x,y);v.scale(scale,scale);v.translate(-x,-y);
      // Paint all garment pixels exactly once. Downsampled adjacent sleeve and
      // torso tiles can otherwise produce a pale one-pixel seam.
      for(const l of list)if(!['left','right','sleeves'].includes(l.id))draw(v,l);
      const hands=list.filter(l=>l.id==='left'||l.id==='right');
      if(hands.some(l=>l.clip)){
        const band=document.createElement('canvas');band.width=WIDTH;band.height=256;
        const wrist=band.getContext('2d');wrist.translate(0,-472);
        for(const l of hands)draw(wrist,l);
        wrist.globalCompositeOperation='destination-out';
        draw(wrist,list.find(l=>l.id==='sleeves'));
        v.drawImage(band,0,472)
      }else for(const l of hands)draw(v,l);
      v.restore()
    }
    async render(c,options={}){
      const ticket=Symbol();pending.set(c,ticket);
      const stack=await this.layers(options);
      if(pending.get(c)===ticket)this.paint(c,stack,options);
    }
  }
  window.WearFlowB=WearFlowB;
})();
