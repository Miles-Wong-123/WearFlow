const fs=require('fs');const read=n=>fs.readFileSync(n,'utf8');
const assets={};for(let f of fs.readdirSync('assets'))if(/\.(webp|png)$/.test(f))assets['assets/'+f]='data:image/'+f.split('.').pop()+';base64,'+fs.readFileSync('assets/'+f).toString('base64');
const s=read('board.html').replace('/*ENGINE*/',()=>['rig.js','asset.js','inspect.js'].map(read).join('\n')).replace('/*MANIFEST*/',()=>read('manifest.json')).replace('/*ASSETS*/',()=>JSON.stringify(assets)).replace('/*APPLICATION*/',()=>read('app.js'));fs.writeFileSync('index.html',s);
