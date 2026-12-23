eval(fs.readFileSync('live.js','utf8'))
try{eval(fs.readFileSync('nav.js','utf8')+'\n'+fs.readFileSync('core.js','utf8'))}finally{globalThis.live.publish(true)}
