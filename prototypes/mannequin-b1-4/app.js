'use strict';
const by=id=>document.getElementById(id),kit=new WearFlowB(manifest,{assets}),models=['woman','man'];
const options=manifest.tops, colors=['#bababc','#aaa9af','#c2bfc5','repeating-linear-gradient(#12395a 0px 2px,#e5e2cf 2px 4px)','#a6ac8e','#efe3c6','#702f33','#202023'];
const registry=new Map(),buttons=[...document.querySelectorAll('.downloads button, #savePair')];
const spec={pct:['整件等比缩放',72,128,'%'],dx:['左右移动',-48,48,' px'],dy:['上下移动',-60,60,' px'],depth:['后领遮挡深度',0,50,' px'],radius:['领口半宽',24,60,' px'],cuff:['袖口基准高度',535,615,' px'],border:['衣身与袖口分界',80,140,' px']};
let sequence=0,done=0,active='pocket',equal=false,scene='full',guide=false,focusID='neck',current=null,issue='',turn=0;
const on=(el,f)=>el.setAttribute('aria-pressed',String(f));
function snapshot(row,texture,im,params=WF01.defaultParams){
 return {row,texture,im,params:{...params},initial:{...params}}
}
for(const [idx,[k,row]]of Object.entries(options).entries()){
 let b=document.createElement('button');b.dataset.key=k;let i=document.createElement('i');i.className='dot';i.style.background=colors[idx];b.append(i,document.createTextNode(row.label));by('stock').appendChild(b);
 b.onclick=()=>select(k)
}
for(const [k,row]of Object.entries(manifest.bottoms))by('bottom').add(new Option(row.label,k));
for(const [k,[name,min,max]]of Object.entries(spec)){
 let l=document.createElement('label');l.className='control';l.id='block-'+k;
 const val=document.createElement('output'),slider=document.createElement('input');slider.id=k;slider.type='range';slider.min=min;slider.max=max;slider.step=1;val.id='val-'+k;
 l.append(val,document.createTextNode(name),slider);by(['pct','dx','dy'].includes(k)?'params':'neckFields').appendChild(l);
 slider.oninput=()=>{const rec=registry.get(active);if(!rec)return;rec.params[k]=+slider.value;sync();refresh()}
}
function sync(){
 const a=registry.get(active);if(!a)return;
 for(const [k,s]of Object.entries(spec)){
  const val=a.params[k];by(k).value=val;by('val-'+k).textContent=val+s[3]
 }
 by('block-cuff').hidden=a.row.short;by('block-border').hidden=a.row.short||!!a.row.spans.length;
 by('radius').disabled=!a.params.depth;
 by('return').hidden=!registry.has('custom')||active==='custom';
 for(const b of document.querySelectorAll('[data-key]'))on(b,b.dataset.key===active);
 by('item').textContent=a.row.label;by('moreHint').textContent='后领深度为 0 时沿用原领口。'+(a.row.short?'':'袖口基准仅控制手腕从哪里露出。')+'调整遮挡不改商品图。';
 by('meta').textContent=(a.row.short?'短袖':'长袖')+'  ·  '+({unisex:'通用',man:'男台',woman:'女台'})[a.row.origin]+'基准　/　'+(a.row.short?'手臂从袖口露出':a.row.spans.length?'用原袖口遮罩覆盖腕根':'根据左右分界估算袖口');
}
function display(){
 by('views').classList.toggle('relative',!equal);by('views').dataset.view=scene;
 for(const b of document.querySelectorAll('[data-scene]'))on(b,b.dataset.scene===scene);
 by('equal').hidden=scene!=='full';on(by('equal'),equal);on(by('guide'),guide);
 if(!current)return;
 for(let item of current.people){
  const {key,canvas,radix,list}=item,n=by(key),v=n.getContext('2d');
  v.clearRect(0,0,768,1152);v.drawImage(canvas,0,0);
  by(key+'Scale').textContent='台内比例 '+Math.round(radix*1000)/10+'%'+(scene==='full'&&!equal&&key==='woman'?' · 整台 93%':'');
  if(guide){
   v.save();v.strokeStyle='#15856a';v.fillStyle='#086249';v.lineWidth=2.3;v.setLineDash([9,6]);
   for(const [x,y,w,h]of [[332,181,102,78],[205,533,69,62],[491,533,69,62],[297,513,172,54]]){
    v.strokeRect(x,y,w,h)
   }
   v.setLineDash([]);
   const anchor=current.product.anchor,m=list.find(l=>l.id==='body').matrix;
   const marks=[[anchor[0]*m[0]+m[4],anchor[1]*m[3]+m[5]],manifest.anchors.wristLeft,manifest.anchors.wristRight];
   for(const [x,y] of marks){v.beginPath();v.arc(x,y,6,0,Math.PI*2);v.fill();v.strokeStyle='white';v.stroke()}
   v.restore()
  }
 }
}
function info(){
 const rec=registry.get(active),ppl=current.people,rows=ppl[0].checks,cols=ppl[1].checks;
 const linerVisible=ppl.some(p=>p.checks.some(c=>c.id==='waist'&&c.reason.startsWith('内搭露出')));
 const bad=rows.filter((r,i)=>!r.ok||!cols[i].ok).map(x=>x.id);
 if(!rows.find(r=>r.id===focusID))focusID='neck';
 const check=by('checks');check.replaceChildren();
 rows.forEach((r,i)=>{
  const b=document.createElement('button'),warn=bad.includes(r.id),a=document.createElement('strong');a.textContent=warn?'复核':r.id==='waist'&&linerVisible?'内搭可见':'通过';b.className='check'+(warn?' warn':'');b.append(a,document.createTextNode(r.label));b.setAttribute('aria-current',String(focusID===r.id));
  b.onclick=()=>{focusID=r.id;scene=r.id==='neck'||(r.id==='sleeve'&&rec.row.short)?'chest':'hands';display();info()};check.append(b)
 });
 const why=by('reason');why.replaceChildren();
 for(let i of ppl){let t=document.createElement('span');t.textContent=manifest.models[i.key].label+' · '+i.checks.find(x=>x.id===focusID).reason;why.append(t)}
 const tag=by('status'),needsHuman=!!rec.row.sourceType;
 const warn=bad.length>0||needsHuman||current.product.clipped;
 tag.textContent=bad.length?bad.length+' 项待复核':current.product.clipped?'需检查边界':needsHuman?'采样通过，待目检':'4 项采样通过';
 tag.classList.toggle('warn',warn);
 by('sourceNote').textContent=(current.product.clipped?'图层可能超出画布，请检查边界。 ':'')+(needsHuman?(rec.row.sourceType==='white'?'已尝试移除相连白底，检查白边与腋下残留。':'已沿用透明边缘。')+'请核对领口、袖口、印花和原款比例。':'点击各项查看测量结果。以标准画布计量，全身默认按 160 ∶ 172 示意。')
}
async function renderItem(rec,bottom,shoe='cream'){
 const product=WF01.compile(rec.row,rec.im,rec.params);
 const people=await Promise.all(models.map(async key=>{
  const opts={model:key,pose:'neutral',garment:product.gar,bottom,shoe},list=await kit.layers(opts),canvas=WF01.canvas();
  kit.paint(canvas,list,opts);
  const checks=inspectWF14({canvas,list,short:rec.row.short});
  const radix=list.find(l=>l.id==='body').matrix[0]*rec.params.pct/100;
  return {key,canvas,list,checks,radix}
 }));
 return {product,people,bottom}
}
async function refresh(){
 const seq=++sequence,rec=registry.get(active);if(!rec)return;
 buttons.forEach(b=>b.disabled=true);
 try{
   const built=await renderItem(rec,by('bottom').value);if(seq!==sequence)return;
   current=built;let first=built.people.flatMap(p=>p.checks).find(r=>!r.ok);
   if(first)focusID=first.id;else if(focusID==='neck'&&built.people.some(p=>p.checks.some(c=>c.id==='waist'&&c.reason.startsWith('内搭露出'))))focusID='waist';
   by('product').getContext('2d').drawImage(built.product.product,0,0);
   display();info();done=seq;buttons.forEach(b=>b.disabled=false);by('notice').textContent='';
 }catch(e){if(seq===sequence){by('notice').textContent=e.message;by('status').textContent='预览未更新'}}
}
async function select(k){
 const ticket=++turn;by('notice').textContent='';
 try{
  if(!registry.has(k)){
   const row=options[k],src=assets[row.source];registry.set(k,snapshot(row,src,await WF01.image(src)))
  }
  if(ticket!==turn)return;active=k;focusID='neck';sync();await refresh()
 }catch(e){by('notice').textContent=e.message}
}
by('bottom').onchange=refresh;
by('reset').onclick=()=>{scene='full';guide=false;equal=false;by('bottom').value='coal';for(const r of registry.values())r.params={...r.initial};select('pocket')};
by('return').onclick=()=>select('custom');
by('undo').onclick=()=>{const rec=registry.get(active);rec.params={...rec.initial};sync();refresh()};
by('putOn').onclick=async()=>{
 const button=by('putOn'),ticket=++turn;button.disabled=true;by('notice').textContent='正在读取单品…';
 try{
   const data=await WF01.ingest(by('file').files[0],by('type').value,by('origin').value,by('inputMode').value);
   if(ticket!==turn)return;
   WF01.compile(data.row,data.im,data.params);
   registry.set('custom',snapshot(data.row,data.texture,data.im,data.params));
   scene='full';by('fine').open=true;await select('custom');
 }catch(e){by('notice').textContent='导入未完成。'+e.message+' 仍显示上一件。'}finally{button.disabled=false}
};
by('guide').onclick=()=>{guide=!guide;display()};
by('equal').onclick=()=>{equal=!equal;display()};
for(const b of document.querySelectorAll('[data-scene]'))b.onclick=()=>{scene=b.dataset.scene;display()};
function save(u,name){const a=document.createElement('a');a.download=name;a.href=u;document.body.appendChild(a);a.click();a.remove()}
function json(obj,name){const u=URL.createObjectURL(new Blob([JSON.stringify(obj)],{type:'application/json'}));save(u,name);setTimeout(()=>URL.revokeObjectURL(u),3500)}
function portable(){
 const r=registry.get(active);let {source,...row}=r.row;
 return {format:'WF01.1',rig:manifest.rigId,row,params:r.params,texture:r.texture}
}
by('saveAsset').onclick=()=>json(portable(),'WF01-'+active+'.json');
by('saveProduct').onclick=()=>save(current.product.product.toDataURL(),'WF01-'+active+'-white.png');
by('saveRaw').onclick=()=>save(current.product.full.toDataURL(),'WF01-'+active+'-registered.png');
by('saveReport').onclick=()=>json({version:manifest.version,rig:manifest.rigId,garment:active,label:registry.get(active).row.label,params:registry.get(active).params,reviewImported:!!registry.get(active).row.sourceType,potentialClip:current.product.clipped,bottom:current.bottom,views:current.people.map(x=>({model:x.key,scale:x.radix,checks:x.checks}))},'WF01-checks.json');
function sameFrame(canvases,uniform){
 const pair=document.createElement('canvas');pair.width=980;pair.height=1184;
 const v=pair.getContext('2d'), bg=v.createRadialGradient(486,455,8,490,558,858);
 bg.addColorStop(0,'#f9f8f6');bg.addColorStop(.63,'#f3f1ed');bg.addColorStop(1,'#e7e4e0');
 v.fillStyle=bg;v.fillRect(0,0,pair.width,pair.height);
 function shade(x,y,rx,ry,strength){
   v.save();v.translate(x,y);v.scale(rx,ry);const g=v.createRadialGradient(0,0,0,0,0,1);
   g.addColorStop(0,'rgba(37,22,12,'+strength+')');g.addColorStop(1,'rgba(60,50,40,0)');
   v.fillStyle=g;v.fillRect(-1,-1,2,2);v.restore()
 }
 for(let [i,k]of models.entries()){
    const s=uniform?1:manifest.comparisonScale[k], x=i?705:275;
    v.save();v.translate(x,1132);v.scale(s,s);v.translate(-384,-1112);
    shade(384,1110,192,22,.14);shade(316,1109,72,9,.3);shade(454,1108,81,10,.24);
    v.drawImage(canvases[k],0,0);v.restore();
 }
 return pair
}
by('savePair').onclick=()=>save(sameFrame(Object.fromEntries(current.people.map(p=>[p.key,p.canvas])),equal).toDataURL(),'WF01-'+active+'-pair.png');
select(active);
