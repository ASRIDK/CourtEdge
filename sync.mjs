// Use Neon over HTTPS when a network blocks native Postgres connections.
import {neon} from '@neondatabase/serverless';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
process.chdir(fileURLToPath(new URL('.',import.meta.url)));
if(!process.env.COURTEDGE_DATABASE_URL&&existsSync('.env'))process.loadEnvFile('.env');
const db=new DatabaseSync('output/courtedge.sqlite3',{readOnly:true});
const sql=neon(process.env.COURTEDGE_DATABASE_URL);
const ddl=readFileSync('schema.sql','utf8').trim().split(';').filter(s=>s.trim());
const tables=ddl.map(s=>s.match(/CREATE TABLE IF NOT EXISTS (\w+)/)?.[1]).filter(Boolean);
const prefix=[sql.query('CREATE SCHEMA IF NOT EXISTS courtedge'),sql.query('SET LOCAL search_path=courtedge')];
try{
  await sql.transaction([...prefix,...ddl.map(s=>sql.query(s))]);
  db.exec('BEGIN');
  for(const name of tables){
    const table='courtedge.'+name;
    const cols=db.prepare('PRAGMA table_info('+name+')').all().map(row=>row.name).slice(1);
    const insert='INSERT INTO '+table+' AS dest SELECT * FROM json_populate_recordset(NULL::'+table+',$1::json) '+
      'ON CONFLICT(id) DO UPDATE SET ('+cols.join(',')+')=('+cols.map(c=>'excluded.'+c).join(',')+') WHERE dest IS DISTINCT FROM excluded';
    const rows=db.prepare('SELECT * FROM '+name+' ORDER BY id').all();
    const chunks=[];
    for(let i=0;i<rows.length;i+=2000)chunks.push(sql.query(insert,[JSON.stringify(rows.slice(i,i+2000))]));
    const out=await sql.transaction([...chunks,sql.query('SELECT count(*)::integer AS n FROM '+table)]);
    console.log(name,rows.length,'local,',out.at(-1)[0].n,'remote');
  }
  db.exec('COMMIT');
} catch(error){
  console.error('Sync failed',error.code||error.cause?.code||error.name,String(error.message).replace(/postgres\S+:\/\/\S+/g,'[redacted]').slice(0,200));
  process.exitCode=1;
} finally{db.close()}
