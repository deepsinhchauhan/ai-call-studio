// Local static test/preview server. Never contacts the production API.
const http=require('node:http'),fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'../web/out');
http.createServer((req,res)=>{
  const url=new URL(req.url,'http://127.0.0.1');
  const file=path.resolve(root,'.'+decodeURIComponent(url.pathname==='/'?'/index.html':url.pathname));
  if(!file.startsWith(root+path.sep)){res.writeHead(403);res.end();return}
  fs.readFile(file,(err,data)=>{
    if(err){res.writeHead(404);res.end();return}
    const types={'.js':'text/javascript','.css':'text/css','.ttf':'font/ttf','.txt':'text/plain','.html':'text/html'};
    res.setHeader('Content-Type',types[path.extname(file)]||'application/octet-stream');
    res.end(data);
  });
}).listen(8876,'127.0.0.1');
