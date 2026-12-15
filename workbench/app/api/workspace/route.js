import {promises as fs} from 'node:fs';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
export const runtime='nodejs';
export const dynamic='force-dynamic';
const root=()=>fs.realpath(process.env.CROFT_WORKSPACE||process.cwd());
async function resolve(file){const base=await root();const p=await fs.realpath(path.resolve(base,file));if(!p.startsWith(base+path.sep))throw Error('Outside workspace');return p;}
function error(e){return Response.json({error:String(e.message||e)},{status:400});}
function allowed(req){const host=req.headers.get('host');const origin=req.headers.get('origin');return ['127.0.0.1','localhost'].includes(host?.split(':')[0])&&(!origin||new URL(origin).host===host);}
export async function GET(req){try{if(!allowed(req))throw Error('Local requests only');const file=new URL(req.url).searchParams.get('file');if(file){const p=await resolve(file);if((await fs.stat(p)).size>2000000)throw Error('File too large');const data=await fs.readFile(p);if(data.includes(0))throw Error('Binary file');return Response.json({text:new TextDecoder('utf-8',{fatal:true}).decode(data)});}
const base=await root(),files=[];async function walk(dir,depth){if(depth>8||files.length>=1500)return;for(const e of await fs.readdir(dir,{withFileTypes:true})){if(files.length>=1500)break;if(e.name.startsWith('.')||['node_modules','target'].includes(e.name))continue;const p=path.join(dir,e.name);if(e.isDirectory())await walk(p,depth+1);else if(e.isFile())files.push(path.relative(base,p));}}await walk(base,0);let git='';try{git=execFileSync('git',['status','--short'],{cwd:base,encoding:'utf8',timeout:3000});}catch{}return Response.json({files:files.sort(),git});}catch(e){return error(e)}}
export async function PUT(req){try{if(!allowed(req)||!req.headers.get('origin')||!req.headers.get('content-type')?.startsWith('application/json'))throw Error('Local same-origin JSON required');const {file,text}=await req.json();if(typeof file!=='string'||typeof text!=='string'||Buffer.byteLength(text)>2000000)throw Error('Invalid file or content');const p=await resolve(file);if(!(await fs.stat(p)).isFile())throw Error('Not a file');await fs.writeFile(p,text,'utf8');return Response.json({ok:true});}catch(e){return error(e)}}
