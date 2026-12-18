const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url'),{chromium}=require('playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||undefined});
 try{
  const p=await browser.newPage({offline:true,viewport:{width:1430,height:960}});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));p.on('request',r=>{if(/^https?:/.test(r.url()))errors.push(r.url())});
  await p.goto(pathToFileURL(path.join(__dirname,'../index.html')).href);
  await p.waitForFunction(()=>done===sequence&&done>0);
  const result=await p.evaluate(async()=>{
   const samples=[],cases=[],roundTrips=[];
   for(const id of Object.keys(options)){
    await select(id);
    if(done!==sequence||id!==active)throw Error('Failed to open '+id);
    const rec=registry.get(id),item=JSON.parse(JSON.stringify(portable()));
    const data=await WF01.ingest(new File([JSON.stringify(item)],id+'.json',{type:'application/json'}));
    const imported=snapshot(data.row,data.texture,data.im,data.params);
    const after=await renderItem(imported,'coal');
    roundTrips.push({id,samePNG:['woman','man'].every((m,i)=>after.people[i].canvas.toDataURL()===current.people[i].canvas.toDataURL())&&after.product.product.toDataURL()===current.product.product.toDataURL()});
    for(const bottom of Object.keys(manifest.bottoms)){
      const {product,people}=await renderItem(rec,bottom);
      const part=(p,id)=>p.list.find(l=>l.id===id);
      for(const person of people){
        const other=people.find(q=>q!==person);
        const sameFabric=['body','sleeves'].every(key=>part(person,key).image===part(other,key).image);
        const transforms=person.list.filter(l=>['backNeck','body','sleeves'].includes(l.id)).map(l=>l.matrix);
        const ref=rec.row.referenceHeight/manifest.nominalFrame[person.key];
        const scaleOnly=transforms.every(([a,b,c,d,e,f])=>a===d&&b===0&&c===0&&Math.abs(a-ref)<1e-8&&Math.abs(a*383+e-383)<1e-6&&Math.abs(d*210+f-210)<1e-6);
        const pass=sameFabric&&scaleOnly&&!product.clipped&&person.checks.every(x=>x.ok);
        samples.push({id,top:rec.row.label,bottom,model:person.key,pass,scaleOnly,sameFabric,scale:person.radix,checks:person.checks});
      }
    }
    if(['pocket','knit','jacket'].includes(id)){
      const white=current.product.product.toDataURL();
      for(const param of [{dx:48},{dy:60},{pct:72},{pct:128}]){
        const test=await renderItem({...rec,params:{...rec.params,...param}},'coal');
        const alerts=test.people.flatMap(j=>j.checks.filter(x=>!x.ok).map(x=>j.key+'.'+x.id));
        cases.push({id,param,alerts,whiteUnchanged:white===test.product.product.toDataURL()});
      }
    }
   }
   return {version:manifest.version,rig:manifest.rigId,pose:'neutral',shoe:'cream',samples,cases,roundTrips};
  });
  result.browser=browser.version();result.errors=errors;
  result.summary={samples:result.samples.length,passed:result.samples.filter(x=>x.pass).length,deliberateOffsets:result.cases.length,flaggedOffsets:result.cases.filter(x=>x.alerts.length).length,stableWhite:result.cases.filter(x=>x.whiteUnchanged).length,roundTrips:result.roundTrips.filter(x=>x.samePNG).length};
  fs.writeFileSync(path.join(__dirname,'results.json'),JSON.stringify(result,null,2)+'\n');
  console.log(result.summary);
  for(const r of result.samples)if(!r.pass)console.log(r.id,r.bottom,r.model,r.checks.filter(c=>!c.ok));
  console.log(result.cases.filter(r=>!r.alerts.length));
  assert.deepEqual(errors,[]);assert.equal(result.summary.samples,48);
  assert.equal(result.summary.roundTrips,8);assert.equal(result.summary.passed,48);
  assert.equal(result.summary.stableWhite,12);assert.equal(result.summary.flaggedOffsets,12);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
