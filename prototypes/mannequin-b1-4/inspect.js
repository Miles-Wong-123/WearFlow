/* Front 01. All measurements are in final 768 x 1152 reference pixels.
 * Check practical overlaps, not fabric fit. The liner is never counted as a shirt. */
(() => {
  'use strict';
  const maskCanvas=document.createElement('canvas');
  maskCanvas.width=440; maskCanvas.height=530;
  const ctx=maskCanvas.getContext('2d',{willReadFrequently:true});
  const byPixel=(rgba,w,x0,y0)=>(x,y)=>rgba[4*((y-y0)*w+x-x0)+3]>=128;
  function projected(layers,x,y,w,h) {
    ctx.clearRect(0,0,w,h);
    for(const l of layers) {
      if(!l)continue;
      ctx.save();ctx.translate(-x,-y);ctx.transform(...l.matrix);
      if(l.clip){ctx.beginPath();ctx.rect(...l.clip);ctx.clip()}
      if(l.opening)ctx.clip(l.opening);
      ctx.drawImage(l.image,0,0);ctx.restore();
    }
    return byPixel(ctx.getImageData(0,0,w,h).data,w,x,y);
  }
  function span(mask,y,x0,x1){
    let l=x0,r=x1;
    while(l<=x1&&!mask(l,y))l++;
    while(r>=l&&!mask(r,y))r--;
    return r<l?null:[l,r]
  }
  function median(a){
    const s=a.slice().sort((a,b)=>a-b);
    return s[Math.floor(s.length/2)]
  }
  window.inspectWF14=function inspectWF14({canvas,list,short}){
    if(!canvas||canvas.width!==768||canvas.height!==1152||!Array.isArray(list))
      throw Error('请用 768 × 1152 标准透明画布和对应图层检查。');
    const item=id=>list.find(l=>l.id===id);
    const isShort=short??!item('forearms')?.clip;
    const out=[];
    function add(id,label,ok,reason){out.push({id,label,ok:Boolean(ok),reason})}
    const wear=projected([item('body')],160,160,440,530);
    const actual=byPixel(canvas.getContext('2d').getImageData(160,160,440,530).data,440,160,160);

    // Ignore the rear collar, so a filled-in neckline cannot pass as an open collar.
    let hole=false;
    const edge=[];
    for(let x=371;x<=395;x+=6){
      let first=280;
      for(let y=176;y<=279;y++){
        if(first===280&&wear(x,y))first=y;
        if(!actual(x,y))hole=true;
      }
      edge.push(first);
    }
    const y0=median(edge);
    const extents=[265,280,295].map(y=>span(wear,y,160,599)).filter(Boolean);
    const mid=median(extents.map(([a,b])=>(a+b)/2));
    const width=median(extents.map(([a,b])=>b-a+1));
    let issue='';
    if(hole)issue='颈部有透明断点，请上移或检查领口。';
    else if(y0<205)issue='前领偏高或未挖空，检查是否遮住脖子。';
    else if(y0>255)issue='前领偏低，检查颈部覆盖。';
    else if(extents.length<3||Math.abs(mid-383)>20)issue='肩线偏离中轴，检查左右位置。';
    else if(width<218||width>343)issue='肩部轮廓超出样例范围，检查整体比例。';
    add('neck','领口',!issue,issue||'前领与颈部衔接，领底约在 y = '+y0+'。');

    // Inspect each arm separately. A long sleeve covering the wrist must belong to
    // the foreground sleeve layer, not to the coat body or the tank below it.
    const sleeves=isShort?wear:projected([item('sleeves')],190,510,384,166);
    const limbs=projected([item('forearms'),item('left'),item('right')],190,305,384,371);
    const missed=[];
    for(const side of [0,1]){
      const x=isShort?(side?510:256):(side?526:238);
      let overlap=0,consecutive=0,peak=0;
      const lo=isShort?315:520,hi=isShort?417:649;
      for(let y=lo;y<=hi;y++){
        let row=0;
        for(let j=x-11;j<=x+11;j++)if(sleeves(j,y)&&limbs(j,y))row++;
        if(row>=8)overlap++;
      }
      // A central wrist sample also catches a detached forearm or missing hand.
      for(let y=543;y<=625;y++){
        const wrist=side?526:238;
        consecutive=actual(wrist,y)?0:consecutive+1;
        peak=Math.max(peak,consecutive);
      }
      if(overlap<4||peak>2)missed.push(side?'右':'左')
    }
    add('sleeve','袖口',!missed.length,missed.length?missed.join('、')+'侧衔接不足，检查袖长、袖片及腕点。':isShort?'双袖接住前臂，腕点连续。':'双侧袖口覆盖腕根，腕点连续。');

    // Measure actual hems independently of the dark liner that can fill a crop.
    const pants=projected([item('bottom')],200,450,370,235);
    let maxGap=0,maxBlank=0,onlyLiner=true;
    const liner=projected([item('liner')],300,450,172,130);
    for(let x=313;x<=451;x+=3){
      let gap=0,blank=0;
      for(let y=450;y<=575;y++){
        const uncovered=!wear(x,y)&&!pants(x,y);
        gap=uncovered?gap+1:0;
        blank=!actual(x,y)?blank+1:0;
        if(uncovered&&!liner(x,y))onlyLiner=false;
        maxGap=Math.max(maxGap,gap);maxBlank=Math.max(maxBlank,blank);
      }
    }
    const waistOK=maxBlank===0&&maxGap<=18&&onlyLiner;
    const reason=maxBlank?'腰部有 '+maxBlank+' px 透明断点。':
       maxGap>0?(onlyLiner?'内搭露出最多 '+maxGap+' px。':'衣摆与裤腰间有 '+maxGap+' px 空隙。'):'中央衣摆与裤腰连续。';
    add('waist','裤腰',waistOK,reason+(!waistOK?'请检查衣长。':''));

    // Use the underlying contours even under a long coat; compare with the
    // same pose's 13–14 px stock baseline. Entries refer to screen left/right.
    const gaps=[Infinity,Infinity];
    const palms=[item('left'),item('right')].map(l=>projected([l],160,580,440,100));
    for(let y=580;y<=679;y++){
      const p=span(pants,y,200,569);if(!p)continue;
      const a=span(palms[0],y,160,382),b=span(palms[1],y,383,599);
      if(a)gaps[0]=Math.min(gaps[0],p[0]-a[1]-1);
      if(b)gaps[1]=Math.min(gaps[1],b[0]-p[1]-1);
    }
    const aligned=gaps.every(d=>d>=6&&d<=28)&&Math.abs(gaps[0]-gaps[1])<=4;
    const shown=gaps.map(d=>Number.isFinite(d)?String(d):'—');
    add('gap','手裤间距',aligned,'左 '+shown[0]+' / 右 '+shown[1]+' px。'+(aligned?'':'请检查手势与裤侧。'));
    return out
  }
})();
